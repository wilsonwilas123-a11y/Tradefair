"""Step-up for accessible-path sessions: a one-time SMS code bound to the session.

Why SMS and not another maze: an accessible sign-in exists for users who cannot use the
pointer maze, so a second maze would lock them out of admin and payout routes. An SMS
code is a different factor and is usable without a pointer. Reuses the OTP settings
(OTP_TTL_SECONDS, OTP_MAX_ATTEMPTS, OTP_REQUESTS_PER_WINDOW) and the same SMS sender as
the payout confirmations. The pending code lives on the session row, so it dies with
the session.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import otp_request_limiter
from app.core.sms import SmsDeliveryError, send_sms
from app.core.time import as_utc, utc_now
from app.core.deps import STEPPED_UP_SESSION_TIERS
from app.modules.auth.models import User, UserSession

log = logging.getLogger("tradefair.trust")

# Verify failures carry a machine-readable code so each client can say what went wrong:
# wrong_code (try again), expired / no_code / too_many_attempts (request a new code).
_CODE_WRONG = "wrong_code"


def _verify_failure(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=403, detail={"code": code, "message": message})
_NOT_NEEDED = "This session does not need a confirmation code."


async def _load_session(db: AsyncSession, session_id: str, *, lock: bool = False) -> UserSession:
    query = select(UserSession).where(UserSession.id == session_id)
    if lock:
        query = query.with_for_update()
    session = await db.scalar(query)
    if session is None or session.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Session has been revoked or does not exist.")
    return session


def _assert_verified_phone(user: User) -> None:
    if not user.phone or not user.is_phone_verified:
        raise HTTPException(
            status_code=403,
            detail="Add and verify a phone number on your account to confirm this session.",
        )


async def request_session_stepup(db: AsyncSession, user: User, session_id: str) -> dict[str, Any]:
    settings = get_settings()
    session = await _load_session(db, session_id)
    # Every session that is not yet stepped up may request the code: accessible, OAuth
    # and visual sessions alike. Payout routes require the step-up for all tiers, so a
    # visual session must be able to complete it too.
    if session.trust_level in STEPPED_UP_SESSION_TIERS:
        raise HTTPException(status_code=409, detail=_NOT_NEEDED)
    _assert_verified_phone(user)

    key = f"session-stepup:{user.id}"
    if not await otp_request_limiter.allow(key, settings.OTP_REQUESTS_PER_WINDOW,
                                           settings.OTP_REQUEST_WINDOW_SECONDS):
        retry = await otp_request_limiter.retry_after(key, settings.OTP_REQUEST_WINDOW_SECONDS)
        raise HTTPException(status_code=429, detail="Too many confirmation requests. Please try again later.",
                            headers={"Retry-After": str(retry)})

    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        await send_sms(
            user.phone,
            f"TradeFair: use code {code} to confirm this sign-in. It expires in "
            f"{settings.OTP_TTL_SECONDS // 60} minutes. If you did not sign in, ignore this message "
            "and review your account security.",
        )
    except SmsDeliveryError:
        raise HTTPException(status_code=503, detail="SMS verification is unavailable right now. Try again later.")

    # A new request replaces any pending code for this session.
    session.stepup_code_hash = hashlib.sha256(code.encode()).hexdigest()
    session.stepup_expires_at = utc_now() + timedelta(seconds=settings.OTP_TTL_SECONDS)
    session.stepup_attempts = 0
    await db.commit()
    return {"sent": True, "expires_in_seconds": settings.OTP_TTL_SECONDS}


async def verify_session_stepup(db: AsyncSession, user: User, session_id: str, code: str) -> dict[str, Any]:
    settings = get_settings()
    session = await _load_session(db, session_id, lock=True)
    if session.trust_level == "stepped_up":
        return {"trust_level": "stepped_up"}
    if session.trust_level in STEPPED_UP_SESSION_TIERS:
        raise HTTPException(status_code=409, detail=_NOT_NEEDED)

    now = utc_now()
    expires = as_utc(session.stepup_expires_at)
    if not session.stepup_code_hash:
        raise _verify_failure("no_code", "No code is waiting for this session. Request a new code.")
    if expires is None or expires <= now:
        raise _verify_failure("expired", "This code has expired. Request a new code.")
    if session.stepup_attempts >= settings.OTP_MAX_ATTEMPTS:
        raise _verify_failure("too_many_attempts", "Too many wrong codes. Request a new code.")

    digest = hashlib.sha256((code or "").strip().encode()).hexdigest()
    if not hmac.compare_digest(digest, session.stepup_code_hash):
        session.stepup_attempts += 1
        if session.stepup_attempts >= settings.OTP_MAX_ATTEMPTS:
            session.stepup_code_hash = None  # burned at the cap
            await db.commit()
            raise _verify_failure("too_many_attempts", "Too many wrong codes. Request a new code.")
        await db.commit()
        raise _verify_failure(_CODE_WRONG, "That code is not right. Check the SMS and try again.")

    session.trust_level = "stepped_up"
    session.stepup_code_hash = None
    session.stepup_expires_at = None
    session.stepup_attempts = 0
    await db.commit()
    log.info("trust_tier=stepped_up session=%s user=%s", session.id, user.id)
    return {"trust_level": "stepped_up"}
