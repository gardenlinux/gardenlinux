#!/usr/bin/env bash
# Validate every child of a published OCI image index.
#
# For EVERY child in the index:
#   Signature (cosign)
#     - A cosign signature exists AND cryptographically verifies against one of
#       the trusted Garden Linux OCI signing certificates. A child with no
#       signature, or a signature that does not verify, is a hard failure.
#
# For the Garden Linux flavor children (platform.os == gardenlinux) additionally:
#   Metadata (namespaced annotations are the source of truth; the unprefixed
#   flat keys are deprecated and ignored and will be removed later)
#     1. Required keys present: io.gardenlinux.image.cname,
#        io.gardenlinux.image.feature-set, io.gardenlinux.image.os-id,
#        io.gardenlinux.image.artifact-base-name,
#        org.opencontainers.image.{architecture,version,revision}
#     2. io.gardenlinux.image.cname is pure feature-encoding
#        (cname = {feature-encoding}) — no architecture, no version
#     3. artifact-base-name == {cname}-{arch}-{version}-{commit8}
#        where commit8 is the first 8 characters of the OCI revision
#     4. architecture is a valid value (amd64 | arm64)
#     5. os-id == gardenlinux
# (The os:linux base images are container images without flavor annotations, so
#  only the signature check applies to them.)
#
# Trusted keys: the committed Garden Linux OCI signing certificates
#   cert/gardenlinux-release-oci-sign.crt  (release images)
#   cert/gardenlinux-nightly-oci-sign.crt  (nightly images)
# are both trusted, so the same invocation verifies a release or a nightly.
# A child passes if its signature verifies against ANY trusted key.
#
# Usage: validate-oci-index.sh [-j N] <repo> <index-tag>
#
# -j N   parallel jobs (default 16; requires bash 4.3+ for wait -n)
#
# Exit codes: 0 = all children passed, 1 = one or more failures.

set -uo pipefail

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
usage() {
  echo "Usage: $0 [-j N] <repo> <index-tag>" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || { echo "ERROR: required command not found: $1" >&2; exit 1; }
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CERT_DIR="${SCRIPT_DIR}/../cert"
CERTS=(
  "${CERT_DIR}/gardenlinux-release-oci-sign.crt"
  "${CERT_DIR}/gardenlinux-nightly-oci-sign.crt"
)

# ---------------------------------------------------------------------------
# args
# ---------------------------------------------------------------------------
JOBS=16
while [[ $# -gt 0 ]]; do
  case "$1" in
    -j|--jobs) JOBS="$2"; shift 2 ;;
    -*)        usage ;;
    *)         break ;;
  esac
done

[[ $# -eq 2 ]] || usage
REPO="$1"
INDEX_TAG="$2"

require_cmd crane
require_cmd jq
require_cmd cosign
require_cmd openssl

# ---------------------------------------------------------------------------
# work dir for buffering parallel output + extracted public keys
# ---------------------------------------------------------------------------
WORK_DIR="$(mktemp -d)"
MAIN_PID=$$
trap '[[ $$ == "$MAIN_PID" ]] && rm -rf "$WORK_DIR"' EXIT
KEYS_DIR="${WORK_DIR}/keys"
mkdir -p "$KEYS_DIR"

# ---------------------------------------------------------------------------
# load trusted public keys
# ---------------------------------------------------------------------------
PUBKEYS=()
load_cert() {   # path-to-cert
  local src="$1" pem
  [[ -f "$src" ]] || { echo "WARN: cert file not found: ${src}" >&2; return; }
  pem="${KEYS_DIR}/key${#PUBKEYS[@]}.pem"
  if openssl x509 -in "$src" -pubkey -noout > "$pem" 2>/dev/null && [[ -s "$pem" ]]; then
    PUBKEYS+=("$pem")
  else
    echo "WARN: could not extract a public key from: ${src}" >&2
  fi
}

for c in "${CERTS[@]}"; do
  load_cert "$c"
done

if [[ ${#PUBKEYS[@]} -lt 1 ]]; then
  echo "ERROR: no trusted public keys available — expected committed certs under ${CERT_DIR}" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# fetch index
# ---------------------------------------------------------------------------
echo "Fetching index: ${REPO}:${INDEX_TAG}"
INDEX_JSON="$(crane manifest "${REPO}:${INDEX_TAG}" 2>/dev/null)" || {
  echo "ERROR: failed to fetch index manifest" >&2; exit 1
}

MEDIA_TYPE="$(jq -r '.mediaType // empty' <<< "$INDEX_JSON")"
if [[ "$MEDIA_TYPE" != "application/vnd.oci.image.index.v1+json" ]]; then
  echo "ERROR: not an OCI image index (mediaType=${MEDIA_TYPE})" >&2; exit 1
fi

TOTAL="$(jq '.manifests | length' <<< "$INDEX_JSON")"
FLAVOR_TOTAL="$(jq '[.manifests[] | select(.platform.os=="gardenlinux")] | length' <<< "$INDEX_JSON")"
echo "Index has ${TOTAL} children (parallelism: ${JOBS}, trusted keys: ${#PUBKEYS[@]})"
echo ""

# ---------------------------------------------------------------------------
# per-child check
# Returns: 0=pass, 1=fail
# ---------------------------------------------------------------------------
check_child() {   # digest idx_cname idx_os idx_arch
  local digest="$1" idx_cname="$2" idx_os="$3" idx_arch="$4"
  # idx_cname is "-" when the child has no cname (e.g. os:linux base images).
  local label="$idx_cname"
  [[ -z "$label" || "$label" == "-" ]] && label="${idx_os}/${idx_arch}"
  local failures=()

  # -------------------------------------------------------------------------
  # existence — the digest the index points at must resolve to a real manifest.
  # Fetched once here and reused for the metadata checks below.
  # -------------------------------------------------------------------------
  local child_manifest resolves=1
  child_manifest="$(crane manifest "${REPO}@${digest}" 2>/dev/null)" || {
    failures+=("EXISTENCE: index child digest ${digest} does not resolve to a manifest in ${REPO}")
    resolves=0
    child_manifest=""
  }

  # -------------------------------------------------------------------------
  # metadata checks — flavor children only (platform.os == gardenlinux).
  # os:linux base images are container images without flavor annotations.
  # -------------------------------------------------------------------------
  if [[ "$idx_os" == "gardenlinux" && -n "$child_manifest" ]]; then
    local gl_cname gl_feature_set gl_os_id gl_abn oci_arch oci_version oci_revision annots
    annots="$(jq -r '[
      .annotations["io.gardenlinux.image.cname"] // "",
      .annotations["io.gardenlinux.image.feature-set"] // "",
      .annotations["io.gardenlinux.image.os-id"] // "",
      .annotations["io.gardenlinux.image.artifact-base-name"] // "",
      .annotations["org.opencontainers.image.architecture"] // "",
      .annotations["org.opencontainers.image.version"] // "",
      .annotations["org.opencontainers.image.revision"] // ""
    ] | @tsv' <<< "$child_manifest")"
    IFS=$'\t' read -r gl_cname gl_feature_set gl_os_id gl_abn oci_arch oci_version oci_revision <<< "$annots"

    # 1. required namespaced key presence
    [[ -z "$gl_cname" ]]       && failures+=("METADATA: missing annotation 'io.gardenlinux.image.cname'")
    [[ -z "$gl_feature_set" ]] && failures+=("METADATA: missing annotation 'io.gardenlinux.image.feature-set'")
    [[ -z "$gl_os_id" ]]       && failures+=("METADATA: missing annotation 'io.gardenlinux.image.os-id'")
    [[ -z "$gl_abn" ]]         && failures+=("METADATA: missing annotation 'io.gardenlinux.image.artifact-base-name'")
    [[ -z "$oci_arch" ]]       && failures+=("METADATA: missing annotation 'org.opencontainers.image.architecture'")
    [[ -z "$oci_version" ]]    && failures+=("METADATA: missing annotation 'org.opencontainers.image.version'")
    [[ -z "$oci_revision" ]]   && failures+=("METADATA: missing annotation 'org.opencontainers.image.revision'")

    # 2. cname must be pure feature-encoding — no architecture, no version
    if [[ -n "$gl_cname" ]]; then
      if [[ "$gl_cname" =~ (^|-)(amd64|arm64)(-|$) ]]; then
        failures+=("METADATA: io.gardenlinux.image.cname '${gl_cname}' contains architecture — cname must be feature-encoding only")
      fi
      if [[ "$gl_cname" =~ [0-9]+\.[0-9]+ ]]; then
        failures+=("METADATA: io.gardenlinux.image.cname '${gl_cname}' contains a version — cname must be feature-encoding only")
      fi
    fi

    # 3. architecture must be a valid value
    if [[ -n "$oci_arch" && "$oci_arch" != "amd64" && "$oci_arch" != "arm64" ]]; then
      failures+=("METADATA: org.opencontainers.image.architecture '${oci_arch}' is not a valid value (amd64|arm64)")
    fi

    # 4. os-id must identify Garden Linux
    if [[ -n "$gl_os_id" && "$gl_os_id" != "gardenlinux" ]]; then
      failures+=("METADATA: io.gardenlinux.image.os-id '${gl_os_id}' != 'gardenlinux'")
    fi

    # 5. artifact-base-name must equal {cname}-{arch}-{version}-{commit8}
    if [[ -n "$gl_abn" && -n "$gl_cname" && -n "$oci_arch" && -n "$oci_version" && -n "$oci_revision" ]]; then
      local expected_abn="${gl_cname}-${oci_arch}-${oci_version}-${oci_revision:0:8}"
      if [[ "$gl_abn" != "$expected_abn" ]]; then
        failures+=("METADATA: artifact-base-name '${gl_abn}' != expected '${expected_abn}' ({cname}-{arch}-{version}-{commit8})")
      fi
    fi
  fi

  # -------------------------------------------------------------------------
  # signature check — EVERY child must carry a cosign signature that verifies
  # against one of the trusted keys. (Skipped only if the digest did not
  # resolve above — cosign can't verify a manifest that isn't there.)
  # -------------------------------------------------------------------------
  if (( resolves )); then
    local verified=0 kf
    for kf in "${PUBKEYS[@]}"; do
      if cosign verify --key "$kf" --insecure-ignore-tlog=true "${REPO}@${digest}" >/dev/null 2>&1; then
        verified=1
        break
      fi
    done
    if (( ! verified )); then
      failures+=("SIGNATURE: no valid cosign signature (did not verify against any of the ${#PUBKEYS[@]} trusted key(s))")
    fi
  fi

  _emit_result "$label" failures
  [[ ${#failures[@]} -eq 0 ]] && return 0 || return 1
}

# Print one summary line + indented failure details.
_emit_result() {   # label failures_array_name
  local label="$1"
  local -n _f="$2"   # nameref to failures array
  if [[ ${#_f[@]} -eq 0 ]]; then
    printf '  [%-6s] %s\n' "OK" "${label} — metadata OK, signature verified"
  else
    printf '  [%-6s] %s\n' "FAIL" "$label"
    for f in "${_f[@]}"; do
      printf '           %s\n' "$f"
    done
  fi
}

# ---------------------------------------------------------------------------
# background worker
# ---------------------------------------------------------------------------
run_child_job() {   # idx digest idx_cname idx_os idx_arch
  trap '' EXIT
  local idx="$1"; shift
  check_child "$@" > "$WORK_DIR/${idx}.out" 2>&1
  echo $? > "$WORK_DIR/${idx}.ec"
}

# ---------------------------------------------------------------------------
# walk every child (rolling-window parallel, requires bash 4.3+ for wait -n)
# ---------------------------------------------------------------------------
idx=0
running_jobs=0

while IFS=$'\t' read -r digest idx_cname idx_os idx_arch; do
  run_child_job "$idx" "$digest" "$idx_cname" "$idx_os" "$idx_arch" &
  (( running_jobs++ )) || true

  if (( running_jobs >= JOBS )); then
    wait -n 2>/dev/null || true
    (( running_jobs-- )) || true
  fi

  (( idx++ )) || true
done < <(
  jq -r '.manifests[] | [
    .digest,
    (.annotations["io.gardenlinux.image.cname"] // .annotations.cname // "-"),
    .platform.os,
    .platform.architecture
  ] | @tsv' <<< "$INDEX_JSON"
)

wait

# ---------------------------------------------------------------------------
# print results in original child order
# ---------------------------------------------------------------------------
for i in $(seq 0 $((idx - 1))); do
  [[ -f "$WORK_DIR/${i}.out" ]] && cat "$WORK_DIR/${i}.out"
done

# ---------------------------------------------------------------------------
# aggregate — signature and metadata are tracked as independent dimensions
# (a child can be signature-OK but metadata-noncompliant, or vice versa)
# ---------------------------------------------------------------------------
sig_fail=0 meta_fail=0 exist_fail=0
declare -a SIG_FAILED=() META_FAILED=() EXIST_FAILED=()

for i in $(seq 0 $((idx - 1))); do
  out="$WORK_DIR/${i}.out"
  [[ -f "$out" ]] || continue
  label="$(sed -n 's/^[[:space:]]*\[FAIL[[:space:]]*\][[:space:]]*//p' \
            "$out" | head -1 | sed 's/[[:space:]]*$//')"
  [[ -z "$label" ]] && label="child-${i}"
  grep -q "EXISTENCE:" "$out" 2>/dev/null && { (( exist_fail++ )); EXIST_FAILED+=("$label"); }
  grep -q "SIGNATURE:"  "$out" 2>/dev/null && { (( sig_fail++ ));   SIG_FAILED+=("$label"); }
  grep -q "METADATA:"   "$out" 2>/dev/null && { (( meta_fail++ ));  META_FAILED+=("$label"); }
done

resolve_ok=$(( TOTAL - exist_fail ))
sig_ok=$(( TOTAL - exist_fail - sig_fail ))   # signature only evaluated when the digest resolved
meta_ok=$(( FLAVOR_TOTAL - meta_fail ))

# print up to 10 labels from an array, then "(+N more)"
print_some() {   # array-name
  local -n _arr="$1"
  local n=${#_arr[@]} i
  for (( i=0; i<n && i<10; i++ )); do echo "      - ${_arr[i]}"; done
  (( n > 10 )) && echo "      - (+$((n-10)) more)"
}

# ---------------------------------------------------------------------------
# summary
# ---------------------------------------------------------------------------
echo ""
echo "============================================================"
echo " Validation summary"
echo "============================================================"
printf "  Children             : %d  (%d flavor, %d base os:linux)\n" \
  "$TOTAL" "$FLAVOR_TOTAL" "$(( TOTAL - FLAVOR_TOTAL ))"
printf "  Digests resolve      : %d / %d  (index points at real manifests)\n" "$resolve_ok" "$TOTAL"
if (( exist_fail > 0 )); then
  echo "    unresolved:"
  print_some EXIST_FAILED
fi
printf "  Signatures verified  : %d / %d  (every child must be signed)\n" "$sig_ok" "$resolve_ok"
if (( sig_fail > 0 )); then
  echo "    not signed / not verifying:"
  print_some SIG_FAILED
fi
printf "  Metadata validated   : %d / %d flavor children\n" "$meta_ok" "$FLAVOR_TOTAL"
if (( meta_fail > 0 )); then
  echo "    metadata failures:"
  print_some META_FAILED
fi

if (( exist_fail > 0 || sig_fail > 0 || meta_fail > 0 )); then
  echo ""
  echo "RESULT: FAIL — ${exist_fail} unresolved + ${sig_fail} signature + ${meta_fail} metadata issue(s)"
  exit 1
fi

echo ""
echo "RESULT: PASS — all ${TOTAL} children resolve + signed; all ${FLAVOR_TOTAL} flavor children metadata validated"
exit 0
