#!/usr/bin/env python3
"""Registry helper for run_inplace_update_e2e.sh. Stdlib only."""

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Iterable, List, Optional, Tuple

INDEX_MEDIA_TYPES = [
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
]
MANIFEST_MEDIA_TYPES = [
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
]

MEDIA_TYPE_RAW = "application/io.gardenlinux.image.archive.format.raw"
MEDIA_TYPE_REQUIREMENTS = "application/io.gardenlinux.image.requirements"
MEDIA_TYPE_UKI = "application/io.gardenlinux.uki"

ANNOTATION_CNAME = "io.gardenlinux.image.cname"
ANNOTATION_FEATURE_SET = "io.gardenlinux.image.feature-set"
ANNOTATION_CNAME_LEGACY = "cname"
ANNOTATION_FEATURE_SET_LEGACY = "feature_set"

RELEASE_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def parse_version(version: str) -> Tuple[int, int, int]:
    parts = version.strip().split(".")
    if len(parts) == 2:
        parts.append("0")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"not a numeric release version: {version!r}")
    return int(parts[0]), int(parts[1]), int(parts[2])


def select_previous_version(version: str, tags: Iterable[str]) -> str:
    current = parse_version(version)
    candidates = []
    for tag in tags:
        match = RELEASE_VERSION_RE.match(tag)
        if not match:
            continue
        parsed = tuple(int(g) for g in match.groups())
        if parsed[0] == current[0] and parsed < current:
            candidates.append((parsed, tag))
    if not candidates:
        raise LookupError(
            f"no published version of major {current[0]} lower than {version} found"
        )
    return max(candidates)[1]


class Registry:

    def __init__(self, repository: str, retries: int = 5):
        if "/" not in repository:
            raise ValueError(f"repository must be <host>/<path>, got {repository!r}")
        self.host, self.path = repository.split("/", 1)
        self.repository = repository
        self.retries = retries
        self._token: Optional[str] = None

    def _url(self, suffix: str) -> str:
        return f"https://{self.host}/v2/{self.path}/{suffix}"

    def _fetch_token(self, challenge: str) -> None:
        params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        realm = params.pop("realm", None)
        if realm is None:
            raise RuntimeError(f"cannot handle auth challenge {challenge!r}")
        params.setdefault("scope", f"repository:{self.path}:pull")
        token_url = realm + "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(token_url)
        user = os.environ.get("GL_REGISTRY_USERNAME")
        password = os.environ.get("GL_REGISTRY_PASSWORD")
        if user and password:
            creds = base64.b64encode(f"{user}:{password}".encode()).decode()
            request.add_header("Authorization", f"Basic {creds}")
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.load(response)
        self._token = data.get("token") or data.get("access_token")

    def open(self, suffix: str, accept: Optional[List[str]] = None):
        url = suffix if suffix.startswith("https://") else self._url(suffix)
        last_error: Optional[Exception] = None
        for attempt in range(1, self.retries + 1):
            request = urllib.request.Request(url)
            if accept:
                request.add_header("Accept", ", ".join(accept))
            if self._token:
                request.add_header("Authorization", f"Bearer {self._token}")
            try:
                return urllib.request.urlopen(request, timeout=300)
            except urllib.error.HTTPError as e:
                if e.code == 401 and "WWW-Authenticate" in e.headers:
                    self._fetch_token(e.headers["WWW-Authenticate"])
                    continue
                if e.code == 404:
                    raise
                last_error = e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last_error = e
            delay = min(60, 2**attempt)
            log(f"registry request {url} failed ({last_error}), retrying in {delay}s")
            time.sleep(delay)
        raise RuntimeError(f"registry request {url} failed: {last_error}")

    def get_json(self, suffix: str, accept: Optional[List[str]] = None) -> dict:
        with self.open(suffix, accept) as response:
            return json.load(response)

    def index(self, tag: str) -> dict:
        return self.get_json(f"manifests/{tag}", INDEX_MEDIA_TYPES)

    def manifest(self, digest: str) -> dict:
        return self.get_json(f"manifests/{digest}", MANIFEST_MEDIA_TYPES)

    def tags(self) -> List[str]:
        tags: List[str] = []
        suffix: Optional[str] = "tags/list?n=10000"
        while suffix:
            with self.open(suffix) as response:
                data = json.load(response)
                link = response.headers.get("Link")
            tags.extend(data.get("tags") or [])
            suffix = None
            if link:
                match = re.search(r"<([^>]+)>", link)
                if match:
                    next_url = match.group(1)
                    if next_url.startswith("/"):
                        next_url = f"https://{self.host}{next_url}"
                    suffix = next_url
        return tags

    def download_blob(self, digest: str, target: str) -> None:
        algorithm, expected = digest.split(":", 1)
        hasher = hashlib.new(algorithm)
        tmp_target = target + ".part"
        with self.open(f"blobs/{digest}") as response, open(tmp_target, "wb") as fh:
            while True:
                chunk = response.read(4 * 1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
                fh.write(chunk)
        if hasher.hexdigest() != expected:
            os.unlink(tmp_target)
            raise RuntimeError(f"digest mismatch for blob {digest}")
        os.replace(tmp_target, target)


def index_entries(index: dict) -> List[dict]:
    entries = []
    for entry in index.get("manifests", []):
        annotations = entry.get("annotations") or {}
        platform = entry.get("platform") or {}
        arch = (
            platform.get("architecture")
            or annotations.get("org.opencontainers.image.architecture")
            or annotations.get("architecture")
        )
        cname = annotations.get(ANNOTATION_CNAME)
        if not cname:
            # pre ADR 0035: cname = {cname}-{arch}-{version}-{commit}
            legacy = annotations.get(ANNOTATION_CNAME_LEGACY) or ""
            separator = f"-{arch}-"
            if not arch or separator not in legacy:
                continue
            cname = legacy[: legacy.rindex(separator)]
        features = set(
            f
            for f in (
                annotations.get(ANNOTATION_FEATURE_SET)
                or annotations.get(ANNOTATION_FEATURE_SET_LEGACY)
                or ""
            ).split(",")
            if f
        )
        entries.append(
            {
                "cname": cname,
                "arch": arch,
                "features": features,
                "digest": entry["digest"],
                "version": platform.get("os.version"),
            }
        )
    return entries


def find_entry(index: dict, cname: str, arch: str) -> dict:
    for entry in index_entries(index):
        if entry["cname"] == cname and entry["arch"] == arch:
            return entry
    raise LookupError(f"no manifest for {cname} ({arch}) in index")


def build_matrix(
    from_index: dict,
    to_index: dict,
    platforms: Optional[List[str]],
    archs: Optional[List[str]],
    cnames: Optional[List[str]],
) -> Dict[str, List[Dict[str, str]]]:
    available_from = {(e["cname"], e["arch"]) for e in index_entries(from_index)}
    include = []
    seen = set()
    for entry in index_entries(to_index):
        key = (entry["cname"], entry["arch"])
        if key in seen:
            continue
        seen.add(key)
        if cnames:
            if entry["cname"] not in cnames:
                continue
        else:
            if "_usi" not in entry["features"] or "_fwcfg" not in entry["features"]:
                continue
            if platforms and not (set(platforms) & entry["features"]):
                continue
        if archs and entry["arch"] not in archs:
            continue
        if key not in available_from:
            log(f"skipping {key[0]} ({key[1]}): not available in source version")
            continue
        include.append({"cname": entry["cname"], "arch": entry["arch"]})
    include.sort(key=lambda e: (e["cname"], e["arch"]))
    return {"include": include}


def split_list(value: Optional[str]) -> Optional[List[str]]:
    if not value:
        return None
    items = [v.strip() for v in re.split(r"[,\s]+", value) if v.strip()]
    return items or None


def cmd_previous_version(args: argparse.Namespace) -> int:
    registry = Registry(args.repo)
    print(select_previous_version(args.version, registry.tags()))
    return 0


def cmd_matrix(args: argparse.Namespace) -> int:
    registry = Registry(args.repo)
    matrix = build_matrix(
        registry.index(args.from_version),
        registry.index(args.to_version),
        split_list(args.platforms),
        split_list(args.archs),
        split_list(args.cnames),
    )
    print(json.dumps(matrix, separators=(",", ":")))
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    registry = Registry(args.repo)
    entry = find_entry(registry.index(args.version), args.cname, args.arch)
    manifest = registry.manifest(entry["digest"])
    os.makedirs(args.output_dir, exist_ok=True)
    wanted = {MEDIA_TYPE_RAW: ".raw", MEDIA_TYPE_REQUIREMENTS: ".requirements"}
    if args.uki:
        wanted[MEDIA_TYPE_UKI] = ".uki"
    base = f"{args.cname}-{args.arch}-{args.version}"
    found = set()
    for layer in manifest.get("layers", []):
        suffix = wanted.get(layer.get("mediaType"))
        if suffix is None or suffix in found:
            continue
        target = os.path.join(args.output_dir, base + suffix)
        if os.path.exists(target) and not args.force:
            log(f"using cached {target}")
        else:
            log(f"downloading {args.repo}@{layer['digest']} -> {target}")
            registry.download_blob(layer["digest"], target)
        found.add(suffix)
        print(target)
    missing = set(wanted.values()) - found
    if missing:
        log(f"manifest {entry['digest']} lacks layers for {sorted(missing)}")
        return 1
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Helper for the in-place update E2E test of published releases."
    )
    parser.add_argument(
        "--repo",
        default="ghcr.io/gardenlinux/gardenlinux",
        help="OCI repository holding the release indices (default: %(default)s)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("previous-version")
    p.add_argument("version")
    p.set_defaults(func=cmd_previous_version)

    p = sub.add_parser("matrix")
    p.add_argument("--from-version", required=True)
    p.add_argument("--to-version", required=True)
    p.add_argument(
        "--platforms",
        default="kvm",
        help="comma separated platform features to include when auto-selecting (default: %(default)s, empty: all)",
    )
    p.add_argument("--archs", default="", help="comma separated archs (default: all)")
    p.add_argument(
        "--cnames",
        default="",
        help="explicit comma separated list of cnames, disables auto-selection",
    )
    p.set_defaults(func=cmd_matrix)

    p = sub.add_parser("fetch")
    p.add_argument("--version", required=True)
    p.add_argument("--cname", required=True)
    p.add_argument("--arch", required=True)
    p.add_argument("--output-dir", required=True)
    p.add_argument("--uki", action="store_true", help="also download the UKI")
    p.add_argument("--force", action="store_true", help="re-download cached files")
    p.set_defaults(func=cmd_fetch)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (LookupError, ValueError) as e:
        log(f"error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
