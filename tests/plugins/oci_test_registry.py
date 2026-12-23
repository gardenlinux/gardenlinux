"""Read-only TLS OCI registry on 127.0.0.1 serving signed Garden Linux release indices."""

import base64
import hashlib
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Iterator, List, Optional, Tuple, Union
from urllib.parse import urlparse

import pytest

logger = logging.getLogger(__name__)

MEDIA_TYPE_INDEX = "application/vnd.oci.image.index.v1+json"
MEDIA_TYPE_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
MEDIA_TYPE_CONFIG = "application/vnd.oci.image.config.v1+json"
MEDIA_TYPE_UKI = "application/io.gardenlinux.uki"
MEDIA_TYPE_SIMPLE_SIGNING = "application/vnd.dev.cosign.simplesigning.v1+json"
COSIGN_SIGNATURE_ANNOTATION = "dev.cosignproject.cosign/signature"

DEFAULT_REPOSITORY_PATH = "gardenlinux/inplace-update-test"

_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_PATH_RE = re.compile(r"^/v2/(?P<name>.+)/(?P<kind>manifests|blobs)/(?P<ref>[^/]+)$")


def sha256_digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> Tuple[str, int]:
    hasher = hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(4 * 1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
            size += len(chunk)
    return "sha256:" + hasher.hexdigest(), size


def canonical_json(obj: dict) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


def _openssl(*args: str) -> None:
    openssl = shutil.which("openssl")
    if openssl is None:
        raise FileNotFoundError("openssl CLI not found")
    subprocess.run([openssl, *args], check=True, capture_output=True)


@dataclass(frozen=True)
class SigningKey:

    private_key: str
    public_key: str

    @classmethod
    def generate(cls, directory: str, name: str) -> "SigningKey":
        private_key = os.path.join(directory, f"{name}.key")
        public_key = os.path.join(directory, f"{name}.pub.pem")
        _openssl(
            "genpkey",
            "-algorithm",
            "RSA",
            "-pkeyopt",
            "rsa_keygen_bits:2048",
            "-out",
            private_key,
        )
        _openssl("pkey", "-in", private_key, "-pubout", "-out", public_key)
        return cls(private_key, public_key)

    def sign(self, payload: bytes) -> bytes:
        with tempfile.TemporaryDirectory() as tmp:
            payload_file = os.path.join(tmp, "payload")
            signature_file = os.path.join(tmp, "signature")
            with open(payload_file, "wb") as fh:
                fh.write(payload)
            _openssl(
                "dgst",
                "-sha256",
                "-sign",
                self.private_key,
                "-out",
                signature_file,
                payload_file,
            )
            with open(signature_file, "rb") as fh:
                return fh.read()


@dataclass(frozen=True)
class PublishedFlavor:
    tag: str
    index_digest: str
    manifest_digest: str
    layer_digest: str
    layer_size: int


class OciTestRegistry:

    def __init__(self, workdir: str, repository_path: str = DEFAULT_REPOSITORY_PATH):
        self.workdir = workdir
        self.repository_path = repository_path
        self._manifests: Dict[str, Tuple[str, bytes]] = {}
        self._tags: Dict[str, str] = {}
        self._blobs: Dict[str, Union[bytes, str]] = {}
        self._lock = threading.Lock()
        self.requests: List[Tuple[str, str, int]] = []
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

        self.ca_file = os.path.join(workdir, "tls.crt")
        self._tls_key = os.path.join(workdir, "tls.key")
        self.signing_key = SigningKey.generate(workdir, "signing")

    def add_blob(self, data: bytes) -> str:
        digest = sha256_digest(data)
        with self._lock:
            self._blobs[digest] = data
        return digest

    def add_blob_file(self, path: str) -> Tuple[str, int]:
        digest, size = sha256_file(path)
        with self._lock:
            self._blobs[digest] = path
        return digest, size

    def add_manifest(
        self, manifest: dict, media_type: str, tag: Optional[str] = None
    ) -> Tuple[str, int]:
        data = canonical_json(manifest)
        digest = sha256_digest(data)
        with self._lock:
            self._manifests[digest] = (media_type, data)
            if tag is not None:
                self._tags[tag] = digest
        return digest, len(data)

    def sign_manifest(self, manifest_digest: str, key: SigningKey) -> str:
        payload = canonical_json(
            {
                "critical": {
                    "identity": {"docker-reference": self.repository},
                    "image": {"docker-manifest-digest": manifest_digest},
                    "type": "cosign container image signature",
                },
                "optional": None,
            }
        )
        payload_digest = self.add_blob(payload)
        signature = base64.b64encode(key.sign(payload)).decode()
        config = canonical_json(
            {
                "architecture": "",
                "created": "0001-01-01T00:00:00Z",
                "history": [{"created": "0001-01-01T00:00:00Z"}],
                "os": "",
                "rootfs": {"type": "layers", "diff_ids": [payload_digest]},
                "config": {},
            }
        )
        config_digest = self.add_blob(config)
        signature_manifest = {
            "schemaVersion": 2,
            "mediaType": MEDIA_TYPE_MANIFEST,
            "config": {
                "mediaType": MEDIA_TYPE_CONFIG,
                "size": len(config),
                "digest": config_digest,
            },
            "layers": [
                {
                    "mediaType": MEDIA_TYPE_SIMPLE_SIGNING,
                    "size": len(payload),
                    "digest": payload_digest,
                    "annotations": {COSIGN_SIGNATURE_ANNOTATION: signature},
                }
            ],
        }
        tag = manifest_digest.replace("sha256:", "sha256-", 1) + ".sig"
        digest, _ = self.add_manifest(signature_manifest, MEDIA_TYPE_MANIFEST, tag)
        return digest

    def publish_uki(
        self,
        uki_path: str,
        cname: str,
        arch: str,
        version: str,
        tag: Optional[str] = None,
        signing_key: Optional[SigningKey] = None,
    ) -> PublishedFlavor:
        tag = tag or version
        layer_digest, layer_size = self.add_blob_file(uki_path)
        config = b"{}"
        config_digest = self.add_blob(config)
        artifact_base_name = f"{cname}-{arch}-{version}-local"
        manifest = {
            "schemaVersion": 2,
            "mediaType": MEDIA_TYPE_MANIFEST,
            "config": {
                "mediaType": MEDIA_TYPE_CONFIG,
                "size": len(config),
                "digest": config_digest,
            },
            "layers": [
                {
                    "mediaType": MEDIA_TYPE_UKI,
                    "size": layer_size,
                    "digest": layer_digest,
                    "annotations": {
                        "org.opencontainers.image.title": f"{artifact_base_name}.uki"
                    },
                }
            ],
            "annotations": {
                "io.gardenlinux.image.cname": cname,
                "org.opencontainers.image.architecture": arch,
                "org.opencontainers.image.version": version,
            },
        }
        manifest_digest, manifest_size = self.add_manifest(
            manifest, MEDIA_TYPE_MANIFEST
        )
        self.sign_manifest(manifest_digest, signing_key or self.signing_key)
        index = {
            "schemaVersion": 2,
            "mediaType": MEDIA_TYPE_INDEX,
            "manifests": [
                {
                    "mediaType": MEDIA_TYPE_MANIFEST,
                    "digest": manifest_digest,
                    "size": manifest_size,
                    "platform": {
                        "architecture": arch,
                        "os": "gardenlinux",
                        "os.version": version,
                    },
                    "annotations": {
                        "io.gardenlinux.image.cname": cname,
                        "org.opencontainers.image.architecture": arch,
                        "io.gardenlinux.image.artifact-base-name": artifact_base_name,
                        "cname": artifact_base_name,
                        "version": version,
                    },
                }
            ],
        }
        index_digest, _ = self.add_manifest(index, MEDIA_TYPE_INDEX, tag)
        return PublishedFlavor(
            tag, index_digest, manifest_digest, layer_digest, layer_size
        )

    def lookup(self, kind: str, name: str, ref: str):
        if name != self.repository_path:
            return None
        with self._lock:
            if kind == "manifests":
                digest = ref if _DIGEST_RE.match(ref) else self._tags.get(ref)
                if digest is None or digest not in self._manifests:
                    return None
                media_type, data = self._manifests[digest]
                return media_type, digest, data
            if ref in self._blobs:
                return "application/octet-stream", ref, self._blobs[ref]
        return None

    def requested(self, path_suffix: str, method: Optional[str] = None) -> bool:
        return any(
            p.endswith(path_suffix) and status == 200 and method in (None, m)
            for m, p, status in self.requests
        )

    @property
    def address(self) -> str:
        if self._server is None:
            raise RuntimeError("registry not started")
        host, port = self._server.server_address[:2]
        return f"{host}:{port}"

    @property
    def repository(self) -> str:
        if self._server is None:
            return f"127.0.0.1/{self.repository_path}"
        return f"{self.address}/{self.repository_path}"

    def start(self) -> None:
        _openssl(
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "2",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1,DNS:localhost",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-keyout",
            self._tls_key,
            "-out",
            self.ca_file,
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.ca_file, self._tls_key)

        registry = self

        class Handler(_RegistryRequestHandler):
            pass

        Handler.registry = registry

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        server.socket = context.wrap_socket(server.socket, server_side=True)
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, name="oci-test-registry", daemon=True
        )
        self._thread.start()
        logger.info("OCI test registry listening on https://%s", self.address)

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self._server = None
        self._thread = None

    def client_env(self) -> Dict[str, str]:
        env = dict(os.environ)
        env["SSL_CERT_FILE"] = self.ca_file
        env.pop("SSL_CERT_DIR", None)
        return env


class _RegistryRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    registry: OciTestRegistry
    server_version = "gardenlinux-oci-test-registry"

    def log_message(self, format, *args):  # noqa: A002
        logger.debug("oci-test-registry: " + format, *args)

    def _send_error(self, status: int, code: str, message: str) -> None:
        body = json.dumps({"errors": [{"code": code, "message": message}]}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _handle(self) -> None:
        path = urlparse(self.path).path
        status = 200
        try:
            if path in ("/v2", "/v2/"):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", "2")
                self.send_header("Docker-Distribution-API-Version", "registry/2.0")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(b"{}")
                return

            match = _PATH_RE.match(path)
            found = (
                self.registry.lookup(match["kind"], match["name"], match["ref"])
                if match
                else None
            )
            if found is None:
                status = 404
                kind = match["kind"] if match else ""
                code = "MANIFEST_UNKNOWN" if kind == "manifests" else "BLOB_UNKNOWN"
                self._send_error(404, code, f"{path} not found")
                return

            media_type, digest, content = found
            size = (
                os.path.getsize(content) if isinstance(content, str) else len(content)
            )
            self.send_response(200)
            self.send_header("Content-Type", media_type)
            self.send_header("Content-Length", str(size))
            self.send_header("Docker-Content-Digest", digest)
            self.end_headers()
            if self.command == "HEAD":
                return
            if isinstance(content, str):
                with open(content, "rb") as fh:
                    shutil.copyfileobj(fh, self.wfile, 4 * 1024 * 1024)
            else:
                self.wfile.write(content)
        finally:
            self.registry.requests.append((self.command, path, status))

    def do_GET(self):  # noqa: N802
        self._handle()

    def do_HEAD(self):  # noqa: N802
        self._handle()


@pytest.fixture(scope="module")
def oci_test_registry() -> Iterator[OciTestRegistry]:
    if shutil.which("openssl") is None:
        pytest.skip("openssl CLI required to generate test registry keys")
    workdir = tempfile.mkdtemp(prefix="gl-oci-test-registry-")
    registry = OciTestRegistry(workdir)
    registry.start()
    try:
        yield registry
    finally:
        registry.stop()
        shutil.rmtree(workdir, ignore_errors=True)
