"""JWT signing keys: RS256 keyset with ``kid``, rotation and revocation.

Why this exists
---------------
Tokens were signed with HS256 and a single shared ``SECRET_KEY``. Every service
that needs to verify a user token would therefore need that secret, which makes
"auth holds the signing key, everyone else verifies" impossible and makes one
leaked secret a platform-wide compromise. RS256 fixes the distribution problem:
auth holds the private key, everyone else reads public keys from the keyset
directory or the JWKS endpoint.

Layout of ``JWT_KEYSET_DIR`` (a mounted secret, never committed)
----------------------------------------------------------------
    private_<kid>.pem   0600   PKCS#8 private key  (only on the signer)
    public_<kid>.pem    0644   SubjectPublicKeyInfo PEM
    keyset.json                {"active_kid": str,
                                "keys": {"<kid>": {"not_after": iso8601|null,
                                                   "revoked": bool}}}

Rotation keeps the previous key in ``keyset.json`` with a ``not_after`` in the
future, so tokens minted before the rotation stay valid until they expire on
their own — that is what keeps active sessions alive across a rotation. Setting
``revoked: true`` kills them immediately (compromised key).

Verification of a *remote* deployment uses ``JWT_JWKS_URL`` instead of private
material. The document is fetched asynchronously at startup (and on a timer)
into a process cache; request-time verification never performs network I/O.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import base64
import threading
from typing import Any
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from app.core.config import get_settings
from app.core.time import utc_now

_KEY_SIZE = 2048
_PUBLIC_EXPONENT = 65537


class KeySetError(RuntimeError):
    """Raised when no usable signing key exists (never auto-created in prod)."""


@dataclass(frozen=True)
class SigningKey:
    kid: str
    private_pem: str | None
    public_pem: str
    not_after: datetime | None
    revoked: bool

    @property
    def can_sign(self) -> bool:
        return self.private_pem is not None and not self.revoked

    def verify_valid(self, now: datetime) -> bool:
        if self.revoked:
            return False
        return self.not_after is None or now < self.not_after

    def as_jwk(self) -> dict[str, Any]:
        """Public half only. Never includes ``d`` (the private exponent)."""
        public_numbers = (
            serialization.load_pem_public_key(self.public_pem.encode()).public_numbers()
        )

        def b64(value: int, length: int | None = None) -> str:
            raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
            if length:
                raw = raw.rjust(length, b"\x00")
            return base64.urlsafe_b64encode(raw).decode().rstrip("=")

        return {
            "kty": "RSA",
            "use": "sig",
            "alg": "RS256",
            "kid": self.kid,
            "n": b64(public_numbers.n),
            "e": b64(public_numbers.e, 3),
        }


def _kid_for(public_pem: str) -> str:
    """RFC 7638 x5t#S256-style thumbprint of the public key."""
    der = serialization.load_pem_public_key(public_pem.encode()).public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return base64.urlsafe_b64encode(sha256(der).digest()).decode().rstrip("=")


def _new_keypair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=_PUBLIC_EXPONENT, key_size=_KEY_SIZE)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        .decode()
    )
    return private_pem, public_pem


class KeySet:
    """Loads, generates and caches the signing keyset for this process."""

    def __init__(self, directory: Path, *, allow_generate: bool) -> None:
        self.directory = directory
        self.allow_generate = allow_generate
        self._lock = threading.RLock()
        self._active: SigningKey | None = None
        self._by_kid: dict[str, SigningKey] = {}
        self._loaded = False

    # -- persistence -----------------------------------------------------
    def _manifest_path(self) -> Path:
        return self.directory / "keyset.json"

    def _read_manifest(self) -> dict[str, Any]:
        path = self._manifest_path()
        if not path.exists():
            return {"active_kid": None, "keys": {}}
        return json.loads(path.read_text())

    def _write_manifest(self, manifest: dict[str, Any]) -> None:
        path = self._manifest_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True))
        tmp.replace(path)

    def _generate_key(self, manifest: dict[str, Any], *, not_after: datetime | None) -> SigningKey:
        private_pem, public_pem = _new_keypair()
        kid = _kid_for(public_pem)
        self.directory.mkdir(parents=True, exist_ok=True)
        private_path = self.directory / f"private_{kid}.pem"
        private_path.write_text(private_pem)
        private_path.chmod(0o600)  # the private half must not be world-readable
        (self.directory / f"public_{kid}.pem").write_text(public_pem)
        manifest["keys"][kid] = {
            "created_at": utc_now().isoformat(),
            "not_after": not_after.isoformat() if not_after else None,
            "revoked": False,
        }
        manifest["active_kid"] = kid
        self._write_manifest(manifest)
        return SigningKey(
            kid=kid, private_pem=private_pem, public_pem=public_pem,
            not_after=not_after, revoked=False,
        )

    # -- loading ---------------------------------------------------------
    def load(self, *, force: bool = False) -> None:
        with self._lock:
            if self._loaded and not force:
                return
            manifest = self._read_manifest()
            keys: dict[str, SigningKey] = {}
            for kid, meta in manifest.get("keys", {}).items():
                public_path = self.directory / f"public_{kid}.pem"
                private_path = self.directory / f"private_{kid}.pem"
                if not public_path.exists():
                    continue  # a public key we do not hold cannot be trusted or used
                not_after_raw = meta.get("not_after")
                keys[kid] = SigningKey(
                    kid=kid,
                    private_pem=private_path.read_text() if private_path.exists() else None,
                    public_pem=public_path.read_text(),
                    not_after=datetime.fromisoformat(not_after_raw) if not_after_raw else None,
                    revoked=bool(meta.get("revoked")),
                )
            active_kid = manifest.get("active_kid")
            active = keys.get(active_kid) if active_kid else None

            if active is None or not active.can_sign:
                if not self.allow_generate:
                    raise KeySetError(
                        f"No usable signing key in {self.directory}. Generate one with "
                        "`python scripts/jwt_keys.py rotate` (development only auto-creates). "
                        "Production must mount a pre-generated keyset; the app will not "
                        "silently mint a throwaway key that disappears on restart."
                    )
                # A brand-new active key has no expiry; rotated-out keys do.
                active = self._generate_key(manifest, not_after=None)
                keys[active.kid] = active

            self._active = active
            self._by_kid = keys
            self._loaded = True

    # -- queries ---------------------------------------------------------
    @property
    def active(self) -> SigningKey:
        self.load()
        assert self._active is not None
        return self._active

    def public_key(self, kid: str | None) -> SigningKey | None:
        self.load()
        if kid is None:
            return None
        key = self._by_kid.get(kid)
        if key is None or not key.verify_valid(utc_now()):
            return None
        return key

    def jwks(self) -> dict[str, Any]:
        """Public JWKS document: every non-revoked key, including old ones."""
        self.load()
        now = utc_now()
        return {
            "keys": [k.as_jwk() for k in self._by_kid.values() if k.verify_valid(now)],
            "active_kid": self.active.kid,
            "p5c_hint": "RS256; verify with the exact algorithms list, never a mixed list.",
        }

    def rotate(self) -> SigningKey:
        """New active key; the previous one stays verifiable until its not_after."""
        with self._lock:
            self.load()
            manifest = self._read_manifest()
            settings = get_settings()
            grace = settings.JWT_ROTATED_KEY_RETENTION_DAYS
            if self._active is not None and grace:
                # Keep verifying what was minted before the switch.
                entry = manifest["keys"].setdefault(self._active.kid, {})
                entry["not_after"] = (utc_now() + timedelta(days=grace)).isoformat()
            key = self._generate_key(manifest, not_after=None)
            self._by_kid[key.kid] = key
            self._active = key
            return key

    def revoke(self, kid: str) -> bool:
        with self._lock:
            self.load()
            manifest = self._read_manifest()
            if kid not in manifest["keys"]:
                return False
            manifest["keys"][kid]["revoked"] = True
            self._write_manifest(manifest)
            if kid in self._by_kid:
                self._by_kid[kid] = SigningKey(
                    kid=kid, private_pem=None,
                    public_pem=self._by_kid[kid].public_pem,
                    not_after=self._by_kid[kid].not_after, revoked=True,
                )
            return True


_keyset: KeySet | None = None
_remote_jwks: dict[str, SigningKey] = {}
_remote_lock = threading.Lock()


def get_keyset() -> KeySet:
    global _keyset
    if _keyset is None:
        settings = get_settings()
        directory = Path(settings.JWT_KEYSET_DIR or Path("keys/jwt"))
        _keyset = KeySet(
            directory,
            allow_generate=settings.APP_ENV.lower() not in ("production", "prod"),
        )
    return _keyset


def reset_keyset_cache() -> None:
    """Drop the process cache. Tests and the rotate CLI call this."""
    global _keyset
    with _remote_lock:
        _keyset = None
        _remote_jwks.clear()


# -- remote verification (services that must not hold a private key) --------

def _parse_remote_jwks(document: dict[str, Any]) -> dict[str, SigningKey]:
    out: dict[str, SigningKey] = {}
    for jwk in document.get("keys", []):
        if jwk.get("kty") != "RSA" or jwk.get("alg", "RS256") != "RS256":
            continue  # never accept an unexpected key type or algorithm
        if "d" in jwk:
            raise KeySetError("JWKS document contains a private key; refusing to cache it.")
        public_pem = RSAAlgorithm.from_jwk(json.dumps(jwk)).public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode()
        kid = jwk.get("kid") or _kid_for(public_pem)
        out[kid] = SigningKey(
            kid=kid, private_pem=None, public_pem=public_pem, not_after=None, revoked=False
        )
    return out


def remote_public_key(kid: str | None) -> SigningKey | None:
    if kid is None:
        return None
    with _remote_lock:
        return _remote_jwks.get(kid)


async def refresh_remote_jwks(client=None) -> int:
    """Fetch and cache the auth service's JWKS. Returns the number of keys cached.

    Called at startup and on a timer so that verification never blocks on
    network I/O inside a request.
    """
    import httpx

    settings = get_settings()
    url = settings.JWT_JWKS_URL
    if not url:
        return 0
    own = client is None
    client = client or httpx.AsyncClient(timeout=settings.JWT_JWKS_FETCH_TIMEOUT_SECONDS)
    try:
        response = await client.get(url, headers={"accept": "application/json"})
        response.raise_for_status()
        parsed = _parse_remote_jwks(response.json())
    finally:
        if own:
            await client.aclose()
    with _remote_lock:
        _remote_jwks.clear()
        _remote_jwks.update(parsed)
    return len(parsed)


def resolve_verification_key(kid: str | None) -> SigningKey | None:
    """Local keyset first (monolith and auth service), then the JWKS cache."""
    key = get_keyset().public_key(kid) if kid else None
    if key is None:
        key = remote_public_key(kid)
    return key


def new_jti() -> str:
    return str(uuid.uuid4())
