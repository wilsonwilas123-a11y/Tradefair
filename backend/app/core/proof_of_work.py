"""Proof-of-work gate for bootstrap auth endpoints (login/register/reset).

Design (fast-verify Hashcash-style, chosen over a memory-hard puzzle):

* ``POST /auth/pow-challenge`` issues a stateless challenge —
  ``{nonce, difficulty, expires_at, mac}`` where ``mac`` HMAC-binds
  nonce+difficulty+expiry under the server secret. Issuance itself is
  rate-limited per IP via the shared throttle (DB-backed, hashed keys).
* The client solves by finding a counter whose
  ``SHA256("<nonce>:<counter>")`` carries at least ``difficulty`` leading
  zero bits, then submits ``X-TF-PoW: <nonce>:<counter>:<difficulty>:
  <expires_at>:<mac>`` on the auth attempt. Verification is one HMAC +
  one hash + a nonce-store claim (single-use), i.e. O(1)-ish server cost —
  the property a memory-hard puzzle cannot offer, since there
  verification costs what solving costs and the login endpoint becomes
  the cheapest DoS amplifier on the platform.
* Difficulty is tiered by the account's risk score at issuance
  (``POW_BITS_LOW/MID/HIGH``; a blocked account is refused issuance
  outright, so past the cap the PDP takes over instead of an absurd
  puzzle). Unknown identifiers get the low tier — identical shape to a
  clean account, so issuance leaks nothing about existence.
* Rollout is ``POW_REQUIRED`` (default False = optional mode): a missing
  claim proceeds and records ``pow_absent`` (weight 5); a present-but-
  invalid/expired/replayed claim is refused in BOTH modes (a client that
  attempted PoW and failed is not an old build). Refusals reuse the
  signing checker's generic 401 surface so the failure oracle stays shut.

Honest limits: SHA-256 grinding is exactly what GPUs do best, so the
compute asymmetry against a equipped attacker is small by design here —
the value is the per-attempt tax on protocol-compliant clients plus
issuance friction plus PDP escalation, not raw work inequality. This
layer complements (never replaces) lockout, IP blocking and the maze;
breached-password screening remains the higher-leverage stuffing
defense. Login carries no OTP variant in this codebase (password-only),
so enforcement points are register, login and password-reset request.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time

from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle
from app.core.kv import get_kv
from app.core.config import get_settings
from app.core.request_signing import get_nonce_store
from app.core.risk import evaluate_risk, record_risk_signal

log = logging.getLogger("tradefair.pow")

HEADER_POW = "X-TF-PoW"
# Identical surface to the signing checker's refusal: one generic message,
# one code, so a PoW probe learns nothing about which check failed.
GENERIC_DETAIL = "This request could not be verified. Please update the app or sign in again."
GENERIC_CODE = "request_signature_invalid"


class PowRefused(Exception):
    """Issuance refused (rate-limited or block-tier risk). Carries Retry-After."""

    def __init__(self, retry_after: int = 0) -> None:
        super().__init__("pow issuance refused")
        self.retry_after = retry_after


def _mac(nonce: str, bits: int, expires: int, purpose: str = "bootstrap") -> str:
    """HMAC over the claim. The purpose is inside the MAC (not the header), so a claim
    issued for login cannot be replayed at register, where the floor is higher. The
    bootstrap purpose keeps the original message, so existing claims still verify."""
    secret = get_settings().SECRET_KEY.encode()
    tag = "tf-pow:v1" if purpose == "bootstrap" else f"tf-pow:v1:{purpose}"
    return hmac.new(
        secret, f"{tag}|{nonce}|{bits}|{expires}".encode(), hashlib.sha256
    ).hexdigest()


def _device_key(device_id: str) -> str:
    return hashlib.sha256(device_id.encode()).hexdigest()[:32]


def leading_zero_bits(digest: bytes) -> int:
    bits = 0
    for byte in digest:
        if byte == 0:
            bits += 8
            continue
        bits += 8 - byte.bit_length()
        break
    return bits


async def subject_for_identifier(
    db: AsyncSession, identifier: str, identifier_type, country_code: str = "NG"
) -> str | None:
    """Best-effort account id for risk recording (None when unknown).

    Mirrors the login path's normalization (phones are stored in
    normalized +<country> form, emails lowercased) because
    ``_find_user_by_identifier`` matches exactly.
    """
    try:
        from app.modules.auth.identifiers import resolve_identifier_type
        from app.modules.auth.schemas import normalize_phone
        from app.modules.auth.service import _find_user_by_identifier

        normalized = identifier.strip()
        itype = resolve_identifier_type(normalized, identifier_type)
        lookup = normalized
        if itype == "phone":
            try:
                lookup = normalize_phone(normalized, country_code or "NG")
            except ValueError:
                lookup = normalized
        elif itype == "email":
            lookup = normalized.lower()
        user = await _find_user_by_identifier(db, lookup, itype)
        return str(user.id) if user else None
    except Exception:  # noqa: BLE001 - tiering/recording must never break issuance
        return None


async def issue_pow_challenge(
    db: AsyncSession, identifier: str | None, identifier_type, ip: str,
    country_code: str = "NG", *, purpose: str = "bootstrap",
    device_id: str | None = None,
) -> dict:
    """Mint a challenge, tiered by the account's current risk decision.

    Raises PowRefused when issuance is rate-limited for this IP or the
    account already sits in the PDP block tier.
    """
    settings = get_settings()
    ip_key = f"pow-issue:{ip or 'unknown'}"
    wait = await throttle.retry_after(db, ip_key)
    if wait:
        raise PowRefused(wait)
    just_blocked = await throttle.record_failure(
        db,
        ip_key,
        limit=settings.POW_ISSUE_LIMIT,
        window=settings.POW_ISSUE_WINDOW,
        block=settings.POW_ISSUE_BLOCK,
    )
    if just_blocked:
        raise PowRefused(settings.POW_ISSUE_BLOCK)

    bits = settings.POW_BITS_LOW
    if identifier:
        subject = await subject_for_identifier(db, identifier, identifier_type, country_code)
        if subject is not None:
            score, decision = await evaluate_risk(db, subject)
            if decision == "block":
                raise PowRefused(300)
            if score >= 50:
                bits = settings.POW_BITS_HIGH
            elif score >= 20:
                bits = settings.POW_BITS_MID

    if purpose == "register":
        bits = max(bits, settings.POW_BITS_REGISTER)
    # Per-fingerprint climb (same window mechanics as app/core/hashcash.py). The primary
    # signal is this device's request count in a 60 s window: +1 bit per POW_CLIMB_STEP
    # requests. The IP signal is secondary and counts DISTINCT devices, so a shared carrier
    # NAT with many honest phones does not climb for everyone; it adds +1 only once
    # POW_CLIMB_IP_DEVICES distinct devices have been seen from one IP. A client that sends
    # no device id falls back to a per-IP request count, which is the stricter reading.
    kv = get_kv()
    step = max(1, settings.POW_CLIMB_STEP)
    if device_id:
        device_count = await kv.incr(f"pow-climb:dev:{_device_key(device_id)}", 60)
        extra = device_count // step
        if device_count == 1:
            distinct = await kv.incr(f"pow-climb:ip-devices:{ip or 'unknown'}", 60)
            if distinct >= settings.POW_CLIMB_IP_DEVICES:
                extra += 1
    else:
        extra = (await kv.incr(f"pow-climb:ip:{ip or 'unknown'}", 60)) // step
    bits = min(settings.POW_CLIMB_CAP_BITS, bits + extra) if extra else bits
    nonce = secrets.token_hex(16)
    expires = int(time.time()) + settings.POW_TTL_SECONDS
    return {
        "nonce": nonce,
        "difficulty": bits,
        "expires_at": expires,
        "mac": _mac(nonce, bits, expires, purpose),
    }


async def verify_pow(value: str, purpose: str = "bootstrap") -> str:
    """Classify a submitted claim: ok | absent | invalid | expired | replayed."""
    if not value:
        return "absent"
    parts = value.split(":")
    if len(parts) != 5:
        return "invalid"
    nonce, counter_s, bits_s, expires_s, mac = parts
    try:
        counter = int(counter_s)
        bits = int(bits_s)
        expires = int(expires_s)
    except ValueError:
        return "invalid"
    if not (1 <= bits <= 40) or counter < 0:
        return "invalid"
    if not hmac.compare_digest(_mac(nonce, bits, expires, purpose), mac.strip().lower()):
        return "invalid"
    now = int(time.time())
    if now > expires:
        return "expired"
    digest = hashlib.sha256(f"{nonce}:{counter}".encode()).digest()
    if leading_zero_bits(digest) < bits:
        return "invalid"
    claimed = await get_nonce_store().claim(f"tf:pow:{nonce}", max(expires - now, 0) + 60)
    if not claimed:
        return "replayed"
    return "ok"


async def enforce_pow(request, db: AsyncSession, user_id: str | None = None,
                     required: bool | None = None,
                     purpose: str = "bootstrap") -> JSONResponse | None:
    """Gate one bootstrap attempt. None = proceed; a response = refuse with it.

    Optional mode (``POW_REQUIRED=False``): missing claim proceeds and
    records ``pow_absent``; present-but-bad claims are refused in both
    modes. Recording is best-effort and never changes a proceed decision.
    """
    settings = get_settings()
    # Layer 5 (depth) can demand a claim for one request even when the global
    # POW_REQUIRED is off. None = use the global setting.
    required = settings.POW_REQUIRED if required is None else required
    ip = request.client.host if request.client else ""
    outcome = await verify_pow((request.headers.get(HEADER_POW) or "").strip(), purpose)
    if outcome == "ok":
        return None
    if outcome == "absent" and not required:
        await record_risk_signal(
            db, reason="pow_absent", user_id=user_id,
            method=request.method, path=request.url.path, ip_address=ip,
        )
        return None
    await record_risk_signal(
        db, reason="pow_failed", user_id=user_id,
        method=request.method, path=request.url.path, ip_address=ip,
    )
    log.warning(
        "pow refused: outcome=%s method=%s path=%s user=%s ip=%s",
        outcome, request.method, request.url.path, user_id or "-", ip,
    )
    return JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": GENERIC_DETAIL, "code": GENERIC_CODE},
    )


__all__ = [
    "HEADER_POW",
    "PowRefused",
    "enforce_pow",
    "issue_pow_challenge",
    "leading_zero_bits",
    "subject_for_identifier",
    "verify_pow",
]
