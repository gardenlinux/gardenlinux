#!/usr/bin/env bash

# In-place update E2E test of published releases

set -eufo pipefail

help() {
	cat <<EOF
Usage: $0 [OPTIONS] --to-version <version> --cname <cname> --arch <arch>

Test an in-place update of a published Garden Linux flavor in QEMU.

OPTIONS
  --to-version <version>    version to update to (must already be published)
  --from-version <version>  version to update from; empty or unset selects the
                            highest published version of the same major below
                            --to-version
  --cname <cname>           flavor cname, e.g. kvm-gardener_prod_usi
  --arch <arch>             amd64 or arm64
  --repo <repository>       OCI repository (default: $default_repo)
  --work-dir <dir>          download / cache directory (default: .build/inplace-update-e2e)
  --timeout <seconds>       overall VM timeout (default: 3600)
  --update-tool <binary>    use this gardenlinux-update instead of the image's
  --help                    show this help

Log: log/inplace-update-e2e-<cname>-<arch>.log
EOF
}

map_arch() {
	case "$1" in
	amd64) echo x86_64 ;;
	arm64) echo aarch64 ;;
	*) echo "$1" ;;
	esac
}

default_repo="ghcr.io/gardenlinux/gardenlinux"
repo="$default_repo"
from_version=""
to_version=""
cname=""
gl_arch=""
work_dir=""
vm_timeout=3600
update_tool=""

while [ $# -gt 0 ]; do
	case "$1" in
	--help)
		help
		exit 0
		;;
	--to-version)
		to_version="$2"
		shift 2
		;;
	--from-version)
		from_version="$2"
		shift 2
		;;
	--cname)
		cname="$2"
		shift 2
		;;
	--arch)
		gl_arch="$2"
		shift 2
		;;
	--repo)
		repo="$2"
		shift 2
		;;
	--work-dir)
		work_dir="$2"
		shift 2
		;;
	--timeout)
		vm_timeout="$2"
		shift 2
		;;
	--update-tool)
		update_tool="$(realpath -- "$2")"
		shift 2
		;;
	*)
		echo "unknown argument: $1" >&2
		help >&2
		exit 1
		;;
	esac
done

if [ -z "$to_version" ] || [ -z "$cname" ] || [ -z "$gl_arch" ]; then
	help >&2
	exit 1
fi

for v in "$to_version" "$from_version"; do
	if [ -n "$v" ] && ! [[ "$v" =~ ^[0-9]+\.[0-9]+(\.[0-9]+)?$ ]]; then
		echo "invalid version: $v" >&2
		exit 1
	fi
done
if ! [[ "$cname" =~ ^[a-zA-Z0-9_-]+$ ]]; then
	echo "invalid cname: $cname" >&2
	exit 1
fi

util_dir="$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")")"
tests_dir="$(realpath -- "$util_dir/..")"
cd "$tests_dir"

work_dir="$(realpath -m -- "${work_dir:-.build/inplace-update-e2e}")"
log_dir="$tests_dir/log"
mkdir -p "$work_dir" "$log_dir"
log_file="$log_dir/inplace-update-e2e-$cname-$gl_arch.log"
result_file="$log_dir/inplace-update-e2e-$cname-$gl_arch.result"
: >"$log_file"
: >"$result_file"

if [ -z "$from_version" ]; then
	from_version="$("$util_dir/inplace_update_e2e.py" --repo "$repo" previous-version "$to_version")"
	echo "ℹ️  auto-selected previous version $from_version"
fi

echo "🔄  in-place update E2E: $cname ($gl_arch) $from_version -> $to_version via $repo"

"$util_dir/inplace_update_e2e.py" --repo "$repo" matrix \
	--from-version "$from_version" --to-version "$to_version" \
	--cnames "$cname" --archs "$gl_arch" | grep -q "\"$cname\"" || {
	echo "❌  $cname ($gl_arch) is not published in both $from_version and $to_version on $repo" >&2
	exit 1
}

echo "⬇️  fetching $cname ($gl_arch) $from_version from $repo"
mapfile -t fetched < <("$util_dir/inplace_update_e2e.py" --repo "$repo" fetch \
	--version "$from_version" --cname "$cname" --arch "$gl_arch" --output-dir "$work_dir")
image=""
requirements=""
for f in "${fetched[@]}"; do
	case "$f" in
	*.raw) image="$f" ;;
	*.requirements) requirements="$f" ;;
	esac
done
[ -n "$image" ] && [ -n "$requirements" ]

uefi="$(grep '^uefi=' "$requirements" | cut -d= -f2)"
tpm2="$(grep '^tpm2=' "$requirements" | cut -d= -f2)"
secureboot="$(grep '^secureboot=' "$requirements" | cut -d= -f2)"
req_arch="$(grep '^arch=' "$requirements" | cut -d= -f2)"
if [ "$req_arch" != "$gl_arch" ]; then
	echo "❌  image requirements arch $req_arch does not match $gl_arch" >&2
	exit 1
fi
if [ "$uefi" != true ]; then
	echo "❌  $cname is not a UEFI image, in-place updates are not supported" >&2
	exit 1
fi
echo "⚙️  image requirements: uefi=$uefi secureboot=$secureboot tpm2=$tpm2"

arch="$(map_arch "$gl_arch")"
./util/build.makefile ".build/edk2-qemu-$arch-code" ".build/edk2-qemu-$arch-vars"

tmpdir=
# shellcheck disable=SC2317 # invoked via trap
cleanup() {
	[ -z "$tmpdir" ] || rm -rf "$tmpdir"
	tmpdir=
}
trap cleanup EXIT
tmpdir="$(mktemp -d)"

if [ "$arch" = aarch64 ]; then
	qemu_serial_dev=/dev/ttyAMA0
else
	qemu_serial_dev=/dev/ttyS0
fi

update_repo_args=""
if [ "$repo" != "$default_repo" ]; then
	update_repo_args="--repo $repo"
fi

# runs on every boot, step depends on the booted version
cat >"$tmpdir/fw_cfg-script.sh" <<EOF
#!/usr/bin/env bash
set -uo pipefail

from_version="$from_version"
to_version="$to_version"
gl_arch="$gl_arch"
update_repo_args="$update_repo_args"
update_tool="$( [ -z "$update_tool" ] && echo gardenlinux-update || echo /run/gl-update-tool/gardenlinux-update)"
qemu_serial_dev="$qemu_serial_dev"
EOF
cat >>"$tmpdir/fw_cfg-script.sh" <<'EOF'

systemctl stop "serial-getty@$(basename "$qemu_serial_dev").service" 2>/dev/null || true
exec >"$qemu_serial_dev" 2>&1

trap 'sync; poweroff -f >/dev/null 2>&1' EXIT

esp_dir=/efi/EFI/Linux

result() {
	echo "GL_INPLACE_UPDATE_E2E_RESULT: $*"
	echo "$*" >/dev/virtio-ports/e2e_result || true
	sync
}

fail() {
	result "FAILURE: $*"
	echo "--- ESP content"
	ls -la "$esp_dir" || true
	echo "--- boot loader EFI variables"
	for var in /sys/firmware/efi/efivars/Loader*-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f; do
		[ -e "$var" ] || continue
		printf '%s: %s\n' "$(basename "$var")" "$(cat "$var" | tail -c +5 | tr -d '\000' | tr -c '[:print:]' '?')"
	done
	echo "--- bootctl"
	bootctl status --no-pager 2>&1 || true
	echo "--- failed units"
	systemctl --failed --no-legend || true
	exit 1
}

loader_entry() {
	local var=/sys/firmware/efi/efivars/LoaderEntrySelected-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f
	[ -r "$var" ] || return 0
	# 4 byte attributes + UTF-16LE
	cat "$var" | tail -c +5 | tr -d '\000'
}

. /etc/os-release
# VARIANT_ID is <cname>-<arch> before and after ADR 0035
flavor="${VARIANT_ID:-$GARDENLINUX_CNAME-$gl_arch}"
entry="$(loader_entry)"
entry="${entry%.efi}"
entry="${entry%%+*}"

echo "=== GL_INPLACE_UPDATE_E2E boot: version=$GARDENLINUX_VERSION loader_entry=$entry"

echo "⚙️  waiting for systemd to finish initialization"
state="$(timeout 600 systemctl is-system-running --wait || true)"
echo "system state: $state"

case "$GARDENLINUX_VERSION" in
"$from_version")
	[ "$entry" = "$flavor-$from_version" ] || fail "booted entry '$entry' is not $flavor-$from_version"
	if compgen -G "$esp_dir/$flavor-$to_version*.efi" >/dev/null; then
		fail "booted $from_version although $to_version is already on the ESP (fallback after failed boot of the new version?)"
	fi

	if [ "$update_tool" != gardenlinux-update ]; then
		echo "⚠️  using gardenlinux-update from the GL_UPDATE_TOOL disk"
		mkdir -p /run/gl-update-tool
		mount -o ro /dev/disk/by-label/GL_UPDATE_TOOL /run/gl-update-tool || fail "cannot mount GL_UPDATE_TOOL disk"
	fi
	echo "🔄  running: $update_tool $update_repo_args $to_version"
	rc=0
	# shellcheck disable=SC2086
	for attempt in 1 2 3; do
		rc=0
		"$update_tool" $update_repo_args "$to_version" || rc=$?
		# 3: network error
		[ "$rc" -eq 3 ] || break
		echo "network problem (attempt $attempt), retrying in 30s"
		sleep 30
	done
	[ "$rc" -eq 0 ] || fail "gardenlinux-update $to_version exited with $rc"

	[ -f "$esp_dir/$flavor-$to_version+3.efi" ] || fail "$esp_dir/$flavor-$to_version+3.efi not placed on the ESP"
	ls -la "$esp_dir"

	result "UPDATED: $from_version -> $to_version, rebooting"
	trap - EXIT
	sync
	systemctl reboot
	exit 0
	;;
"$to_version")
	[ "$entry" = "$flavor-$to_version" ] || fail "booted entry '$entry' is not $flavor-$to_version"

	for _ in $(seq 1 60); do
		[ -f "$esp_dir/$flavor-$to_version.efi" ] && break
		sleep 5
	done
	ls -la "$esp_dir"
	[ -f "$esp_dir/$flavor-$to_version.efi" ] || fail "$flavor-$to_version was not blessed by systemd-bless-boot"
	if compgen -G "$esp_dir/$flavor-$to_version+*.efi" >/dev/null; then
		fail "unblessed copy of $flavor-$to_version left on the ESP"
	fi
	[ -f "$esp_dir/$flavor-$from_version.efi" ] || fail "previous version $from_version is not kept on the ESP as rollback target"

	result "SUCCESS: $flavor booted $to_version after in-place update from $from_version"
	exit 0
	;;
*)
	fail "unexpected version $GARDENLINUX_VERSION booted (expected $from_version or $to_version)"
	;;
esac
EOF

qemu-img create -q -f qcow2 -F raw -b "$image" "$tmpdir/disk.qcow" 4G

if [ "$arch" = x86_64 ]; then
	qemu_machine=q35
	qemu_cpu=qemu64
	qemu_tpm_dev=tpm-tis
else
	qemu_machine=virt
	qemu_cpu=cortex-a57
	qemu_tpm_dev=tpm-tis-device
fi

qemu_accel=tcg
native_arch="$(map_arch "$(uname -m)")"
if [ "$arch" = "$native_arch" ] && [ -w /dev/kvm ]; then
	qemu_accel=kvm
	qemu_cpu=host
fi

cp ".build/edk2-qemu-$arch-code" "$tmpdir/edk2-qemu-code"
cp ".build/edk2-qemu-$arch-vars" "$tmpdir/edk2-qemu-vars"
if [ "$arch" = aarch64 ]; then
	truncate -s 64M "$tmpdir/edk2-qemu-code"
	truncate -s 64M "$tmpdir/edk2-qemu-vars"
fi

qemu_opts=(
	-machine "$qemu_machine"
	-cpu "$qemu_cpu"
	-smp 2
	-m 4096
	-accel "$qemu_accel"
	-display none
	-serial stdio
	-fw_cfg "name=opt/gardenlinux/config_script,file=$tmpdir/fw_cfg-script.sh"
	-chardev "file,id=e2e_result,path=$result_file"
	-device virtio-serial
	-device "virtserialport,chardev=e2e_result,name=e2e_result"
	-netdev "user,id=net0"
	-device "virtio-net-pci,netdev=net0"
	-drive "if=pflash,unit=0,format=raw,readonly=on,file=$tmpdir/edk2-qemu-code"
	-drive "if=pflash,unit=1,format=raw,file=$tmpdir/edk2-qemu-vars"
)
if [ "$arch" = aarch64 ]; then
	qemu_opts+=(
		-drive "if=none,id=bootdisk,format=qcow2,file=$tmpdir/disk.qcow"
		-device "virtio-blk-pci,drive=bootdisk,bootindex=1"
	)
else
	qemu_opts+=(-drive "if=virtio,format=qcow2,file=$tmpdir/disk.qcow")
fi

if [ -n "$update_tool" ]; then
	mkdir "$tmpdir/update-tool"
	cp "$update_tool" "$tmpdir/update-tool/gardenlinux-update"
	chmod 0755 "$tmpdir/update-tool/gardenlinux-update"
	PATH="$PATH:/sbin:/usr/sbin" mke2fs -q -t ext4 -L GL_UPDATE_TOOL -d "$tmpdir/update-tool" "$tmpdir/update-tool.raw" 64M
	qemu_opts+=(-drive "if=virtio,format=raw,readonly=on,file=$tmpdir/update-tool.raw")
fi

if [ "$tpm2" = true ]; then
	swtpm socket --tpmstate backend-uri="file://$tmpdir/swtpm.permall" \
		--ctrl type=unixio,path="$tmpdir/swtpm.sock" --tpm2 --daemon --terminate
	qemu_opts+=(
		-chardev "socket,id=chrtpm,path=$tmpdir/swtpm.sock"
		-tpmdev "emulator,id=tpm0,chardev=chrtpm"
		-device "$qemu_tpm_dev,tpmdev=tpm0"
	)
fi

echo "🚀  starting VM ($qemu_accel), timeout ${vm_timeout}s"
qemu_rc=0
timeout --foreground "$vm_timeout" "qemu-system-$arch" "${qemu_opts[@]}" </dev/null |
	stdbuf -i0 -o0 tee >(sed 's/\x1b\][0-9]*\x07//g;s/\x1b[\[0-9;!?=]*[a-zA-Z]//g;s/\t/    /g;s/[^[:print:]]//g' >>"$log_file") ||
	qemu_rc=$?

echo
echo "=== in-place update E2E result ($cname $gl_arch $from_version -> $to_version)"
cat "$result_file" || true
boots="$(grep -c '=== GL_INPLACE_UPDATE_E2E boot:' "$log_file" || true)"
echo "test script ran on $boots boot(s), qemu exit code $qemu_rc"

if [ "$qemu_rc" = 124 ]; then
	echo "❌  VM timed out after ${vm_timeout}s"
	exit 1
fi
if tail -n 1 "$result_file" | grep -q '^SUCCESS:'; then
	echo "✅  in-place update $from_version -> $to_version succeeded"
	exit 0
fi
echo "❌  in-place update $from_version -> $to_version failed, see $log_file"
exit 1
