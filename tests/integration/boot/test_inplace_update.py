"""In-place update of the booted UKI, republished as <major>.<minor>.99 to a local registry. No reboot."""

import glob
import os
import shutil
import subprocess
import tempfile
from typing import Iterator

import pytest
from plugins.arch import get_current_arch
from plugins.oci_test_registry import OciTestRegistry, SigningKey
from plugins.os_release import get_os_release

ESP_UKI_DIR = "/efi/EFI/Linux"
UPDATE_TOOL = "/sbin/gardenlinux-update"
OCI_SIGNING_KEY = "/etc/gardenlinux/oci_signing_key.pem"
SPACE_HEADROOM = 1024 * 1024
ERR_SYSTEM_FAILURE = 2

pytestmark = [
    pytest.mark.feature("_usi", reason="in-place updates require USI boot mode"),
    pytest.mark.booted(reason="gardenlinux-update checks the booted EFI entry"),
    pytest.mark.root(reason="writing to the ESP requires root"),
    pytest.mark.modify(reason="places (and removes) a UKI on the ESP"),
]


def flavor() -> str:
    # VARIANT_ID is <cname>-<arch> before and after ADR 0035
    os_release = get_os_release()
    return os_release.flavor or f"{os_release.cname}-{get_current_arch()}"


def cname() -> str:
    suffix = f"-{get_current_arch()}"
    name = flavor()
    return name[: -len(suffix)] if name.endswith(suffix) else name


def update_target_version(patch: int = 99) -> str:
    os_release = get_os_release()
    semver = os_release.semver_tuple()
    if semver is None:
        pytest.skip(
            f"cannot derive an update version from {os_release.gardenlinux_version!r}"
        )
    major, minor, current_patch = semver
    return f"{major}.{minor}.{max(patch, current_patch + 1)}"


@pytest.fixture(autouse=True)
def require_root():
    if os.geteuid() != 0:
        pytest.skip("writing to the ESP requires root")


@pytest.fixture(scope="module")
def booted_uki() -> str:
    version = get_os_release().gardenlinux_version
    name = f"{flavor()}-{version}"
    # unblessed: +<left>[-<done>]
    candidates = [
        path
        for path in glob.glob(os.path.join(ESP_UKI_DIR, f"{glob.escape(name)}*.efi"))
        if os.path.basename(path) == f"{name}.efi"
        or os.path.basename(path).startswith(f"{name}+")
    ]
    assert candidates, f"booted UKI {name}.efi not found in {ESP_UKI_DIR}"
    return candidates[0]


@pytest.fixture
def placed_uki() -> Iterator[list]:
    paths: list = []
    yield paths
    for path in paths:
        if os.path.exists(path):
            os.unlink(path)


def run_update(
    registry: OciTestRegistry, version: str, hooks_dir: str
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            UPDATE_TOOL,
            "--repo",
            registry.repository,
            "--verification-key",
            registry.signing_key.public_key,
            "--hooks-dir",
            hooks_dir,
            version,
        ],
        env=registry.client_env(),
        capture_output=True,
        text=True,
        timeout=900,
    )


@pytest.fixture
def hooks_dir(tmp_path) -> Iterator[str]:
    # /tmp is noexec
    for base in (str(tmp_path), "/run", "/var/tmp", "/var/lib", "/etc/gardenlinux"):
        if not os.path.isdir(base) or not os.access(base, os.W_OK):
            continue
        if os.statvfs(base).f_flag & os.ST_NOEXEC:
            continue
        directory = tempfile.mkdtemp(prefix="gl-update-hooks-", dir=base)
        try:
            yield directory
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        return
    pytest.fail("no writable filesystem without noexec found for update hooks")


def write_hook(directory: str, marker: str) -> None:
    hook = os.path.join(directory, "10-test-marker")
    with open(hook, "w") as fh:
        fh.write(f"#!/bin/sh\nset -e\ntouch '{marker}'\n")
    os.chmod(hook, 0o755)


def test_update_tool_installed():
    assert os.access(UPDATE_TOOL, os.X_OK), f"{UPDATE_TOOL} missing or not executable"
    with open(OCI_SIGNING_KEY) as fh:
        assert "-----BEGIN PUBLIC KEY-----" in fh.read()


def test_inplace_update_places_uki_on_esp(
    oci_test_registry: OciTestRegistry,
    booted_uki: str,
    placed_uki: list,
    hooks_dir: str,
    tmp_path,
):
    target_version = update_target_version()
    published = oci_test_registry.publish_uki(
        booted_uki, cname(), get_current_arch(), target_version
    )

    expected = os.path.join(ESP_UKI_DIR, f"{flavor()}-{target_version}+3.efi")
    placed_uki.append(expected)
    assert not os.path.exists(expected), f"{expected} already exists before update"

    stat = os.statvfs(ESP_UKI_DIR)
    available = stat.f_bavail * stat.f_frsize
    assert available >= published.layer_size + SPACE_HEADROOM, (
        f"ESP has only {available} bytes free, an in-place update needs "
        f"{published.layer_size + SPACE_HEADROOM} (UKI size + 1 MiB)"
    )

    hook_marker = str(tmp_path / "hook-ran")
    write_hook(hooks_dir, hook_marker)

    result = run_update(oci_test_registry, target_version, hooks_dir)
    assert result.returncode == 0, (
        f"gardenlinux-update failed with exit code {result.returncode}:\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "Verified OK" in result.stdout

    signature_tag = published.manifest_digest.replace("sha256:", "sha256-") + ".sig"
    assert oci_test_registry.requested(
        f"/manifests/{signature_tag}"
    ), "update tool did not look up the manifest signature"
    assert oci_test_registry.requested(
        f"/blobs/{published.layer_digest}", method="GET"
    ), "update tool did not download the UKI layer"

    assert os.path.isfile(expected), f"{expected} was not placed on the ESP"
    assert os.path.getsize(expected) == published.layer_size
    with open(expected, "rb") as placed, open(booted_uki, "rb") as source:
        while True:
            a = placed.read(4 * 1024 * 1024)
            b = source.read(4 * 1024 * 1024)
            assert a == b, f"{expected} differs from the published UKI"
            if not a:
                break

    assert os.path.exists(booted_uki), "update removed the booted UKI"
    assert os.path.exists(hook_marker), "update hooks were not executed"


def test_inplace_update_rejects_untrusted_signature(
    oci_test_registry: OciTestRegistry,
    booted_uki: str,
    placed_uki: list,
    hooks_dir: str,
    tmp_path,
):
    target_version = update_target_version(patch=98)
    untrusted = SigningKey.generate(str(tmp_path), "untrusted")
    oci_test_registry.publish_uki(
        booted_uki, cname(), get_current_arch(), target_version, signing_key=untrusted
    )

    expected = os.path.join(ESP_UKI_DIR, f"{flavor()}-{target_version}+3.efi")
    placed_uki.append(expected)

    hook_marker = str(tmp_path / "hook-ran")
    write_hook(hooks_dir, hook_marker)

    result = run_update(oci_test_registry, target_version, hooks_dir)
    assert result.returncode == ERR_SYSTEM_FAILURE, (
        f"expected exit code {ERR_SYSTEM_FAILURE}, got {result.returncode}:\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "Invalid signature" in result.stderr
    assert not os.path.exists(expected), "UKI with untrusted signature was placed"
    assert not os.path.exists(hook_marker), "hooks ran for a rejected update"
