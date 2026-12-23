"""gardenlinux-update tests need it in $PATH or $GARDENLINUX_UPDATE_BIN."""

import base64
import hashlib
import json
import os
import shutil
import ssl
import subprocess
import urllib.error
import urllib.request

import pytest
from plugins.oci_test_registry import (
    COSIGN_SIGNATURE_ANNOTATION,
    MEDIA_TYPE_INDEX,
    MEDIA_TYPE_UKI,
    OciTestRegistry,
    SigningKey,
)

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None, reason="openssl CLI required"
)

CNAME = "kvm-gardener_prod_usi"
ARCH = "amd64"


@pytest.fixture
def registry(tmp_path):
    workdir = tmp_path / "registry"
    workdir.mkdir()
    reg = OciTestRegistry(str(workdir))
    reg.start()
    yield reg
    reg.stop()


@pytest.fixture
def uki(tmp_path):
    path = tmp_path / "fake.efi"
    path.write_bytes(os.urandom(3 * 1024 * 1024 + 17))
    return str(path)


def _get(registry, suffix, method="GET"):
    context = ssl.create_default_context(cafile=registry.ca_file)
    url = f"https://{registry.address}/v2/{registry.repository_path}/{suffix}"
    request = urllib.request.Request(url, method=method)
    return urllib.request.urlopen(request, context=context, timeout=30)


def test_serves_release_layout(registry, uki):
    published = registry.publish_uki(uki, CNAME, ARCH, "2150.1.99")

    with _get(registry, "manifests/2150.1.99") as response:
        assert response.headers["Content-Type"] == MEDIA_TYPE_INDEX
        assert response.headers["Docker-Content-Digest"] == published.index_digest
        index = json.load(response)
    entry = index["manifests"][0]
    assert entry["digest"] == published.manifest_digest
    assert entry["platform"]["os.version"] == "2150.1.99"
    assert entry["annotations"]["io.gardenlinux.image.cname"] == CNAME
    assert entry["annotations"]["org.opencontainers.image.architecture"] == ARCH

    with _get(registry, f"manifests/{published.manifest_digest}") as response:
        body = response.read()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == published.manifest_digest
    layer = json.loads(body)["layers"][0]
    assert layer["mediaType"] == MEDIA_TYPE_UKI

    with _get(registry, f"blobs/{layer['digest']}", method="HEAD") as response:
        assert int(response.headers["Content-Length"]) == os.path.getsize(uki)
    with _get(registry, f"blobs/{layer['digest']}") as response:
        with open(uki, "rb") as fh:
            assert response.read() == fh.read()


def test_unknown_references_return_404(registry):
    for suffix in ("manifests/nope", "blobs/sha256:" + "0" * 64):
        with pytest.raises(urllib.error.HTTPError) as err:
            _get(registry, suffix)
        assert err.value.code == 404


def test_signature_verifies_with_public_key(registry, uki, tmp_path):
    published = registry.publish_uki(uki, CNAME, ARCH, "2150.1.99")
    sig_tag = published.manifest_digest.replace("sha256:", "sha256-") + ".sig"
    with _get(registry, f"manifests/{sig_tag}") as response:
        layer = json.load(response)["layers"][0]
    with _get(registry, f"blobs/{layer['digest']}") as response:
        payload = response.read()
    assert (
        json.loads(payload)["critical"]["image"]["docker-manifest-digest"]
        == published.manifest_digest
    )
    (tmp_path / "payload").write_bytes(payload)
    (tmp_path / "sig").write_bytes(
        base64.b64decode(layer["annotations"][COSIGN_SIGNATURE_ANNOTATION])
    )
    subprocess.run(
        [
            "openssl",
            "dgst",
            "-sha256",
            "-verify",
            registry.signing_key.public_key,
            "-signature",
            str(tmp_path / "sig"),
            str(tmp_path / "payload"),
        ],
        check=True,
        capture_output=True,
    )


def _update_tool() -> str:
    return (
        os.environ.get("GARDENLINUX_UPDATE_BIN")
        or shutil.which("gardenlinux-update")
        or ""
    )


@pytest.mark.skipif(not _update_tool(), reason="gardenlinux-update not available")
@pytest.mark.parametrize("trusted", [True, False])
def test_gardenlinux_update_against_registry(registry, uki, tmp_path, trusted):
    key = registry.signing_key if trusted else SigningKey.generate(str(tmp_path), "x")
    registry.publish_uki(uki, CNAME, ARCH, "2150.1.99", signing_key=key)

    os_release = tmp_path / "os-release"
    os_release.write_text(f"GARDENLINUX_CNAME={CNAME}\nGARDENLINUX_VERSION=2150.1.0\n")
    target_dir = tmp_path / "esp"
    target_dir.mkdir()
    hooks_dir = tmp_path / "hooks"
    hooks_dir.mkdir()
    marker = tmp_path / "hook-ran"
    hook = hooks_dir / "10-marker"
    hook.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
    hook.chmod(0o755)

    result = subprocess.run(
        [
            _update_tool(),
            "--repo",
            registry.repository,
            "--os-release",
            str(os_release),
            "--target-dir",
            str(target_dir),
            "--verification-key",
            registry.signing_key.public_key,
            "--hooks-dir",
            str(hooks_dir),
            "--skip-efi-check",
            "2150.1.99",
        ],
        env=registry.client_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    expected = target_dir / f"{CNAME}-{ARCH}-2150.1.99+3.efi"
    if trusted:
        assert result.returncode == 0, result.stderr
        assert "Verified OK" in result.stdout
        with open(uki, "rb") as fh:
            assert expected.read_bytes() == fh.read()
        assert marker.exists()
    else:
        assert result.returncode == 2, result.stderr
        assert "Invalid signature" in result.stderr
        assert not expected.exists()
        assert not marker.exists()
