"""Google Play Integrity gatekeeper (`GET /auth/challenge`, `POST /auth/init`) and
Redis-backed device security state store.

Flow
----
1. App calls ``GET /auth/challenge`` -> server generates a cryptographically
   secure single-use nonce and stores ``challenge:{nonce}`` in Redis with a
   120-second TTL.
2. App passes that exact nonce to Google Play Integrity API on the device, then
   calls ``POST /auth/init`` with:
     - ``X-Play-Integrity`` header: Play Integrity verdict token
     - ``X-TF-Device`` header: persistent device identifier
     - ``nonce`` (JSON body ``{"nonce": "..."}``)
3. Server decodes the token via Google Play Integrity API v1, verifies:
     - ``nonce`` exists in Redis ``challenge:{nonce}`` (immediately deleted upon verification)
     - ``tokenPayloadExternal.requestDetails`` nonce/requestHash matches
     - ``appIntegrity.appRecognitionVerdict == "PLAY_RECOGNIZED"``
     - ``"MEETS_DEVICE_INTEGRITY"`` in ``deviceIntegrity.deviceRecognitionVerdict``
4. Server generates a 32-byte hex session signing key, stores it in Redis at
   ``device_key:{device_id}``, and returns it to the device.
5. Any verification failure returns ``403 Forbidden``.
"""

from __future__ import annotations

import asyncio
from functools import lru_cache
import logging
import re
import secrets
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, status
import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.attestation import (
    _google_access_token,
    _normalize_cert_digest,
    _service_account_info,
    pinned_cert_digests,
)
from app.core.config import get_settings

log = logging.getLogger("tradefair.integrity")

CHALLENGE_TTL_SECONDS = 120
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_NONCE_RE = re.compile(r"^[A-Za-z0-9._-]{16,128}$")

router = APIRouter(tags=["Device Integrity"])


class DeviceInitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nonce: str = Field(..., min_length=16, max_length=128)


class _MemorySecurityStore:
    """Async process-local fallback used only when ``REDIS_URL`` is unset."""

    def __init__(self) -> None:
        self._kv: dict[str, tuple[str, float | None]] = {}
        self._lock = asyncio.Lock()

    def _evict_if_expired(self, key: str, now: float) -> None:
        entry = self._kv.get(key)
        if entry is not None and entry[1] is not None and entry[1] <= now:
            del self._kv[key]

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool:
        async with self._lock:
            now = time.time()
            self._evict_if_expired(key, now)
            if nx and key in self._kv:
                return False
            expiry = (now + ex) if ex is not None else None
            self._kv[key] = (value, expiry)
            return True

    async def get(self, key: str) -> str | None:
        async with self._lock:
            now = time.time()
            self._evict_if_expired(key, now)
            entry = self._kv.get(key)
            return entry[0] if entry is not None else None

    async def getdel(self, key: str) -> str | None:
        async with self._lock:
            now = time.time()
            self._evict_if_expired(key, now)
            entry = self._kv.pop(key, None)
            return entry[0] if entry is not None else None

    async def delete(self, *keys: str) -> int:
        async with self._lock:
            removed = 0
            for key in keys:
                if key in self._kv:
                    del self._kv[key]
                    removed += 1
            return removed

    async def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        async with self._lock:
            now = time.time()
            self._evict_if_expired(key, now)
            entry = self._kv.get(key)
            current = int(entry[0]) if entry is not None else 0
            next_val = current + 1
            expiry = entry[1] if (entry is not None and entry[1] is not None) else (now + ttl_seconds)
            self._kv[key] = (str(next_val), expiry)
            return next_val

    def reset(self) -> None:
        self._kv.clear()


class _RedisSecurityStore:
    """Shared Redis backend for device keys, challenges, nonces, failures, and motion hashes."""

    def __init__(self, client: Any) -> None:
        self._client = client

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool:
        result = await self._client.set(key, value, ex=ex, nx=nx)
        return bool(result)

    async def get(self, key: str) -> str | None:
        val = await self._client.get(key)
        return str(val) if val is not None else None

    async def getdel(self, key: str) -> str | None:
        getdel_fn = getattr(self._client, "getdel", None)
        if callable(getdel_fn):
            val = await getdel_fn(key)
            return str(val) if val is not None else None
        pipe = self._client.pipeline(transaction=True)
        pipe.get(key)
        pipe.delete(key)
        res = await pipe.execute()
        val = res[0] if res else None
        return str(val) if val is not None else None

    async def delete(self, *keys: str) -> int:
        if not keys:
            return 0
        return int(await self._client.delete(*keys))

    async def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        count = int(await self._client.incr(key))
        if count == 1:
            await self._client.expire(key, ttl_seconds)
        return count


_memory_security_store = _MemorySecurityStore()


@lru_cache(maxsize=4)
def _redis_security_store(redis_url: str) -> _RedisSecurityStore:
    from redis.asyncio import Redis as AsyncRedis

    return _RedisSecurityStore(AsyncRedis.from_url(redis_url, decode_responses=True))


def get_security_store() -> _RedisSecurityStore | _MemorySecurityStore:
    url = get_settings().REDIS_URL
    if url:
        return _redis_security_store(url)
    return _memory_security_store


def _forbidden(detail: str = "Device integrity verification failed.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


async def decode_and_verify_play_integrity(
    integrity_token: str,
    *,
    expected_nonce: str,
    http: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Decode a Google Play Integrity API v1 token and verify required verdicts."""
    settings = get_settings()
    package = (settings.PLAY_INTEGRITY_PACKAGE_NAME or "").strip()
    info = _service_account_info()
    if not package or info is None or not integrity_token.strip():
        raise _forbidden()

    owns_client = http is None
    client = http or httpx.AsyncClient(timeout=15)
    try:
        try:
            access_token = await _google_access_token(info, client)
            resp = await client.post(
                f"https://playintegrity.googleapis.com/v1/{package}:decodeIntegrityToken",
                json={"integrityToken": integrity_token},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            payload = resp.json().get("tokenPayloadExternal") if resp.status_code == 200 else None
        except Exception as exc:
            log.warning("play integrity decode failed: %s", exc)
            raise _forbidden() from exc
    finally:
        if owns_client:
            await client.aclose()

    if not isinstance(payload, dict):
        raise _forbidden()

    request_details = payload.get("requestDetails") or {}
    if request_details.get("requestPackageName") != package:
        raise _forbidden()

    token_nonce = request_details.get("nonce")
    token_hash = request_details.get("requestHash")
    if expected_nonce not in (token_nonce, token_hash):
        raise _forbidden()

    if (payload.get("testingDetails") or {}).get("isTestingResponse"):
        raise _forbidden()

    app_integrity = payload.get("appIntegrity") or {}
    if app_integrity.get("appRecognitionVerdict") != "PLAY_RECOGNIZED":
        raise _forbidden()

    pinned = pinned_cert_digests()
    if pinned:
        reported = {
            _normalize_cert_digest(str(d))
            for d in (app_integrity.get("certificateSha256Digest") or [])
        }
        if not any(d in reported for d in pinned):
            raise _forbidden()

    device_verdicts = (payload.get("deviceIntegrity") or {}).get("deviceRecognitionVerdict") or []
    if "MEETS_DEVICE_INTEGRITY" not in device_verdicts:
        raise _forbidden()

    return {
        "package_name": package,
        "app_recognition_verdict": app_integrity.get("appRecognitionVerdict"),
        "device_recognition_verdict": list(device_verdicts),
    }


@router.get("/auth/challenge")
async def get_integrity_challenge() -> dict[str, Any]:
    """Generate a single-use cryptographic challenge nonce with a 120s TTL in Redis."""
    nonce = secrets.token_urlsafe(32)
    store = get_security_store()
    await store.set(f"challenge:{nonce}", "1", ex=CHALLENGE_TTL_SECONDS)
    return {"nonce": nonce, "expires_in": CHALLENGE_TTL_SECONDS}


@router.post("/auth/init")
async def init_device_session(
    body: DeviceInitRequest | None = None,
    nonce_query: str | None = Query(default=None, alias="nonce"),
    x_play_integrity: str = Header(default="", alias="X-Play-Integrity"),
    x_tf_device: str = Header(default="", alias="X-TF-Device"),
) -> dict[str, str]:
    """Verify Play Integrity token against a single-use Redis nonce and issue a 32-byte hex HMAC key."""
    nonce = (body.nonce if body is not None else (nonce_query or "")).strip()
    device_id = x_tf_device.strip()
    token = x_play_integrity.strip()

    if not token or not _DEVICE_ID_RE.match(device_id) or not _NONCE_RE.match(nonce):
        raise _forbidden()

    store = get_security_store()
    # Consume immediately so a nonce can never be verified twice.
    consumed = await store.getdel(f"challenge:{nonce}")
    if consumed is None:
        raise _forbidden()

    await decode_and_verify_play_integrity(token, expected_nonce=nonce)

    signing_key = secrets.token_hex(32)
    settings = get_settings()
    await store.set(
        f"device_key:{device_id}",
        signing_key,
        ex=max(60, settings.DEVICE_KEY_TTL_SECONDS),
    )
    await store.delete(f"device_fail:{device_id}")

    return {
        "signing_key": signing_key,
        "device_id": device_id,
    }
