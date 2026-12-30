from datetime import datetime, timedelta
import hashlib
import logging
import secrets
import uuid
from typing import Any

from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
import jwt
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.codes import generate_code, normalize_code
from app.core.config import LOCAL_ENVIRONMENTS, get_settings
from app.core.rate_limit import otp_request_limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_secret,
    verify_secret,
)
from app.core.security_middleware import validate_password_strength
from app.core.entitlements import (
    EntitlementDecision,
    audit as audit_entitlement,
    evaluate as evaluate_entitlements,
)
from app.core.sms import SmsDeliveryError, send_sms, sms_is_configured
from app.core.time import utc_now
from app.core import uploads
from app.core import age_verification as age_verification_provider
from app.core.request_signing import (
    current_signing_kid,
    encrypt_signing_lock,
    generate_signing_lock,
)
from app.core.age_policy import assess as assess_age
from app.modules.billing.models import EligibilityAuditLog
from app.modules.auth.identifiers import resolve_identifier_type
from app.modules.auth.models import (
    AgeVerificationSession,
    GuardianVerification,
    ParentalConsent,
    User,
    UserSession,
)
from app.modules.auth.schemas import (
    AgePolicyFields,
    ProfileUpdate,
    LoginRequest,
    PasswordResetConfirm,
    PasswordResetConfirmResponse,
    OAuthLoginRequest,
    PasswordResetRequest,
    PasswordResetResponse,
    PhoneOtpRequest,
    PhoneOtpRequestResponse,
    PhoneOtpVerifyRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
    normalize_phone,
    is_under_18,
)
from app.modules.perks.models import UserConsent
from app.modules.businesses.models import Business

# A fixed hash used to equalize timing when an identifier does not exist.
_DUMMY_PASSWORD_HASH = hash_secret("tradefair-timing-equalizer-not-a-real-password")

logger = logging.getLogger("tradefair.auth")

_RESET_GENERIC_MESSAGE = "If an account with this identifier exists, a reset link has been sent."
_RESET_MAX_ATTEMPTS = 5  # guesses allowed against a issued token before it is burned


def to_user_out(user: User, decision: EntitlementDecision | None = None) -> UserOut:
    """Serialize a user with their entitlement state.

    A missing decision fails **closed** to "limited": callers must load the
    database state rather than guess from the phone number.
    """
    return UserOut(
        id=user.id,
        phone=user.phone,
        email=user.email,
        full_name=user.full_name,
        is_under_18=is_under_18(user.date_of_birth),
        country_code=user.country_code,
        age_band=assess_age(user.date_of_birth, user.country_code).band,
        needs_parental_consent=assess_age(
            user.date_of_birth, user.country_code
        ).needs_parental_consent,
        age_verified=user.age_verified_at is not None,
        access_tier=decision.tier if decision is not None else "limited",
        access_features=sorted(decision.features) if decision is not None else [],
        entitlement_source=decision.source if decision is not None else None,
        is_active=user.is_active,
        is_phone_verified=user.is_phone_verified,
        is_email_verified=user.is_email_verified,
        is_admin=user.is_admin,
        has_pin=user.pin_hash is not None,
        avatar_url=user.avatar_url,
        default_delivery_lat=user.default_delivery_lat,
        default_delivery_lng=user.default_delivery_lng,
        default_delivery_address=user.default_delivery_address,
        google_id=user.google_id,
        apple_id=user.apple_id,
        created_at=user.created_at,
    )


def _issue_random_lock(session: UserSession) -> tuple[str, str] | None:
    """Fresh TRUE-RANDOM signing lock for this session under the current
    master kid (v2+): generated, encrypted onto the session row, and
    returned for the device. The previous generation is kept one refresh
    so requests in flight during rotation still verify; an extracted lock
    dies at the following refresh. Returns None under the legacy v1
    master, where TokenResponse derives the frozen per-user lock.
    """
    kid = current_signing_kid()
    if kid == "v1":
        return None
    lock = generate_signing_lock()
    session.signing_key_prev_enc = session.signing_key_enc
    session.signing_key_enc = encrypt_signing_lock(lock, kid)
    session.signing_kid = kid
    return lock, kid


async def _issue_session_tokens(
    db: AsyncSession,
    user: User,
    device_name: str | None,
    ip_address: str | None,
    session_trust: str = "visual",
) -> TokenResponse:
    settings = get_settings()
    jti = str(uuid.uuid4())
    now = utc_now()
    session = UserSession(
        user_id=user.id,
        refresh_jti=jti,
        trust_level=session_trust,
        device_name=device_name,
        ip_address=ip_address,
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        last_used_at=now,
    )
    db.add(session)
    await db.flush()

    # The scope claim is display metadata derived from the same evaluation the
    # server enforces; require_full_access never trusts it, so a forged or stale
    # claim cannot widen access.
    decision = await evaluate_entitlements(db, user)
    scope = "full" if decision.is_full else "limited"
    access_token = create_access_token(
        subject=user.id,
        session_id=session.id,
        extra_claims={"scope": scope},
    )
    refresh_token = create_refresh_token(subject=user.id, session_id=session.id, jti=jti)
    issued = _issue_random_lock(session)
    await db.commit()
    await db.refresh(user)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        session_id=session.id,
        access_scope=scope,
        user=to_user_out(user, decision),
        **({"signing_key": issued[0], "signing_key_id": issued[1]} if issued else {}),
    )


async def register_user(
    db: AsyncSession,
    payload: RegisterRequest,
    ip_address: str | None = None,
) -> TokenResponse:
    existing = await db.scalar(
        select(User).where(
            or_(User.phone == payload.phone, User.email == payload.email)
        )
    )
    if existing is not None:
        if existing.phone == payload.phone:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this phone number already exists.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    # No phone is verified at signup — including +234. Ownership is proven by the
    # OTP challenge (`POST /auth/phone/request-otp` then `verify-otp`), which is
    # what makes the Nigerian full-access arrangement abuse-resistant: a typed
    # number, a VOIP number or a selected country cannot unlock anything.
    # New users land in the same restricted state an unverified international
    # user does, and the app prompts for the one-minute code.
    user = User(
        phone=payload.phone,
        email=payload.email,
        full_name=payload.full_name.strip(),
        date_of_birth=payload.date_of_birth,
        country_code=(payload.country_code or "NG").upper(),
        password_hash=hash_secret(payload.password),
        is_phone_verified=False,
        phone_verified_at=None,
    )
    db.add(user)
    await db.flush()
    await _record_age_policy_consents(db, user, payload)
    return await _issue_session_tokens(db, user, payload.device_name, ip_address)


async def _record_age_policy_consents(
    db: AsyncSession, user: User, payload: AgePolicyFields
) -> None:
    rows = [
        UserConsent(user_id=user.id, kind="terms_of_service", granted=True, version="v1"),
        UserConsent(user_id=user.id, kind="privacy_policy", granted=True, version="v1"),
    ]
    db.add_all(rows)


async def complete_age_policy(
    db: AsyncSession, user: User, payload: AgePolicyFields
) -> User:
    if user.date_of_birth is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Date of birth has already been provided for this account.",
        )
    user.date_of_birth = payload.date_of_birth
    if payload.country_code:
        user.country_code = payload.country_code
    await _record_age_policy_consents(db, user, payload)
    await db.commit()
    await db.refresh(user)
    return user


async def _find_user_by_business_name(
    db: AsyncSession,
    business_name: str,
    password: str,
) -> User | None:
    """Resolve a business name to its owner, using the password as the tiebreaker.

    Business names are not unique and matching is case-sensitive: the name
    must match exactly what the user saved. When two owners share a name, the
    password decides which account is signing in. All failures are reported
    as generic invalid credentials so the endpoint cannot be used to
    enumerate names.
    """
    candidates = (
        await db.scalars(
            select(User)
            .join(Business, Business.owner_id == User.id)
            .where(Business.name == business_name)
            .distinct()
            .limit(10)
        )
    ).all()

    if not candidates:
        return None

    matches = [
        candidate
        for candidate in candidates
        if candidate.password_hash is not None
        and verify_secret(password, candidate.password_hash)
    ]
    if len(matches) > 1 or (not matches and len(candidates) == 10):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )
    return matches[0] if matches else None


async def authenticate_user(
    db: AsyncSession,
    payload: LoginRequest,
    ip_address: str | None = None,
    session_trust: str = "visual",
) -> TokenResponse:
    identifier = payload.phone_or_email.strip()
    identifier_type = resolve_identifier_type(identifier, payload.identifier_type)
    user: User | None = None
    password_verified = False

    if identifier_type == "business_name":
        user = await _find_user_by_business_name(db, identifier, payload.password)
        password_verified = user is not None
    elif identifier_type == "email":
        user = await db.scalar(select(User).where(User.email == identifier.lower()))
    else:
        try:
            normalized = normalize_phone(identifier, payload.country_code)
        except ValueError:
            normalized = identifier
        user = await db.scalar(select(User).where(User.phone == normalized))

    if user is None:
        # Burn the same hashing work as a real account to blunt timing probes.
        verify_secret(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )

    if not password_verified:
        if user.password_hash is None:
            verify_secret(payload.password, _DUMMY_PASSWORD_HASH)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials.",
            )
        if not verify_secret(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials.",
            )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )

    # Phone-less accounts sign in with a restricted token and finish linking.
    return await _issue_session_tokens(db, user, payload.device_name, ip_address, session_trust)


def _clear_phone_otp(user: User) -> None:
    user.pending_phone = None
    user.phone_otp_hash = None
    user.phone_otp_expires_at = None
    user.phone_otp_attempts = 0


def _as_utc(value: datetime | None) -> datetime | None:
    from datetime import timezone

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


async def _assert_phone_change_allowed(db: AsyncSession, user: User) -> None:
    """Cap verified-number changes per rolling window.

    Entitlement follows the verified phone, so changing it is a privilege
    escalation vector: count the changes recorded in the eligibility audit trail
    and refuse beyond the limit rather than trusting a client-side timer.
    """
    limit = get_settings().PHONE_CHANGE_LIMIT_30_DAYS
    if limit <= 0:
        return
    since = utc_now() - timedelta(days=30)
    rows = await db.scalars(
        select(EligibilityAuditLog).where(
            EligibilityAuditLog.user_id == user.id,
            EligibilityAuditLog.event == "phone.changed",
            EligibilityAuditLog.created_at >= since,
        )
    )
    used = len(list(rows))
    if used >= limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "This account has changed its phone number too often. "
                "Contact support to change it again."
            ),
        )


async def request_phone_link_otp(
    db: AsyncSession,
    user: User,
    payload: PhoneOtpRequest,
    *,
    allow_change: bool = False,
) -> PhoneOtpRequestResponse:
    settings = get_settings()

    # Accounts verifying their own signup phone are allowed. An account that
    # already holds a verified number may only add or change it through the
    # explicit change flow (allow_change=True), which is rate limited and audited.
    if user.phone and user.is_phone_verified:
        if not allow_change:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Your account already has a phone number.",
            )
        await _assert_phone_change_allowed(db, user)

    now = utc_now()
    sent_at = _as_utc(user.phone_otp_sent_at)
    if sent_at is not None:
        elapsed = (now - sent_at).total_seconds()
        if elapsed < settings.OTP_RESEND_SECONDS:
            wait = int(settings.OTP_RESEND_SECONDS - elapsed) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait} seconds before requesting another code.",
                headers={"Retry-After": str(wait)},
            )

    user_key = f"otp:user:{user.id}"
    if not await otp_request_limiter.allow(
        user_key,
        settings.OTP_REQUESTS_PER_WINDOW,
        settings.OTP_REQUEST_WINDOW_SECONDS,
    ):
        retry = await otp_request_limiter.retry_after(
            user_key, settings.OTP_REQUEST_WINDOW_SECONDS
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification requests. Please try again later.",
            headers={"Retry-After": str(retry)},
        )

    phone_key = f"otp:phone:{payload.phone}"
    if not await otp_request_limiter.allow(
        phone_key,
        settings.OTP_REQUESTS_PER_WINDOW,
        settings.OTP_REQUEST_WINDOW_SECONDS,
    ):
        retry = await otp_request_limiter.retry_after(
            phone_key, settings.OTP_REQUEST_WINDOW_SECONDS
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification requests. Please try again later.",
            headers={"Retry-After": str(retry)},
        )

    taken = await db.scalar(
        select(User).where(User.phone == payload.phone, User.id != user.id)
    )
    if taken is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This phone number is already linked to another account.",
        )

    otp = f"{secrets.randbelow(1_000_000):06d}"
    user.pending_phone = payload.phone
    user.phone_otp_hash = hash_secret(otp)
    user.phone_otp_expires_at = now + timedelta(seconds=settings.OTP_TTL_SECONDS)
    user.phone_otp_attempts = 0
    user.phone_otp_sent_at = now
    await db.commit()

    message = (
        f"Your TradeFair verification code is {otp}. "
        f"It expires in {max(1, settings.OTP_TTL_SECONDS // 60)} minutes."
    )
    try:
        await send_sms(payload.phone, message)
    except SmsDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="We could not send the code right now. Please try again.",
        ) from exc

    return PhoneOtpRequestResponse(
        message="Verification code sent.",
        expires_in=settings.OTP_TTL_SECONDS,
        resend_after=settings.OTP_RESEND_SECONDS,
    )


async def verify_phone_link_otp(
    db: AsyncSession,
    user: User,
    payload: PhoneOtpVerifyRequest,
    current_session_id: str,
    ip_address: str | None = None,
    *,
    allow_change: bool = False,
) -> TokenResponse:
    settings = get_settings()

    if user.phone and user.is_phone_verified and not allow_change:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your account already has a phone number.",
        )

    if (
        user.pending_phone != payload.phone
        or user.phone_otp_hash is None
        or user.phone_otp_expires_at is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request a new verification code.",
        )

    now = utc_now()
    expires_at = _as_utc(user.phone_otp_expires_at)
    if expires_at is None or expires_at <= now:
        _clear_phone_otp(user)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This code has expired. Request a new one.",
        )

    if user.phone_otp_attempts >= settings.OTP_MAX_ATTEMPTS:
        _clear_phone_otp(user)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Request a new code.",
        )

    user.phone_otp_attempts += 1
    if not verify_secret(payload.otp, user.phone_otp_hash):
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification code.",
        )

    # Re-check at verification time in case another account claimed it meanwhile.
    taken = await db.scalar(
        select(User).where(User.phone == payload.phone, User.id != user.id)
    )
    if taken is not None:
        _clear_phone_otp(user)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This phone number is already linked to another account.",
        )

    previous_phone = user.phone
    was_verified = user.is_phone_verified
    user.phone = payload.phone
    user.is_phone_verified = True
    user.phone_verified_at = now
    if was_verified and previous_phone != payload.phone:
        user.phone_changed_at = now
    _clear_phone_otp(user)
    # A verified phone change recalculates eligibility immediately and records
    # both the previous number and the resulting tier: +234 <-> international
    # switching is the cheapest way to try to buy full access, so it must be
    # visible to whoever reads the audit trail.
    decision = await evaluate_entitlements(db, user)
    await audit_entitlement(
        db,
        user.id,
        (
            # The first OTP ever passed is a verification even when the account
            # already carried a self-declared number from signup — that number was
            # typed, never proven, so it must not be recorded as a "re-verification".
            "phone.verified"
            if not was_verified
            else "phone.reverified"
            if previous_phone == payload.phone
            else "phone.changed"
        ),
        decision,
        extra={
            "previous_phone_e164": previous_phone,
            "previously_verified": was_verified,
            "new_phone_e164": payload.phone,
            "country_code": payload.country_code,
        },
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This phone number is already linked to another account.",
        ) from exc

    # The current session is replaced by a fresh one at the SAME trust tier.
    # Re-issuing at a hard-coded tier would let an accessible-tier session
    # (the step-up-gated tier) exit the gate just by completing phone OTP.
    # Only the session row decides the tier, never the request body.
    current = await db.scalar(
        select(UserSession).where(
            UserSession.id == current_session_id,
            UserSession.user_id == user.id,
        )
    )
    carried_tier = current.trust_level if current is not None else "accessible"
    await revoke_session(db, user.id, current_session_id)
    return await _issue_session_tokens(
        db, user, None, ip_address, session_trust=carried_tier
    )


async def _find_user_by_identifier(
    db: AsyncSession,
    identifier: str,
    identifier_type: str,
) -> User | None:
    if identifier_type == "email":
        return await db.scalar(select(User).where(User.email == identifier))
    if identifier_type == "phone":
        return await db.scalar(select(User).where(User.phone == identifier))
    return None


async def request_password_reset(
    db: AsyncSession,
    payload: PasswordResetRequest,
) -> PasswordResetResponse:
    """Issue a single-use reset token for an existing account.

    Enumeration-safe and timing-equalized: an unknown identifier runs a dummy
    Argon2 verify and returns the same message, so response content and latency
    do not reveal whether the account exists.

    The token itself is a signed JWT (RS256, see app/core/keys.py) and is stored
    only as an Argon2 hash with an expiry — a database leak must not hand out
    live reset links. Delivery is SMS for phone identifiers; there is no email
    provider in this build. Outside local environments a request that cannot be
    delivered fails with 503 and creates no token. The token is returned in the
    response only when APP_ENV is not production.
    """
    settings = get_settings()
    is_local = settings.APP_ENV in LOCAL_ENVIRONMENTS
    can_deliver = payload.identifier_type == "phone" and sms_is_configured(settings)
    # Decided before the account lookup, so the answer is the same whether or not
    # the account exists and cannot be used to enumerate users.
    if not is_local and not can_deliver:
        logger.error("password reset unavailable: no delivery provider for this channel")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset delivery is not available. Please contact support.",
        )
    user = await _find_user_by_identifier(db, payload.identifier, payload.identifier_type)

    if user is None:
        verify_secret("tradefair-timing-equalizer", _DUMMY_PASSWORD_HASH)
        return PasswordResetResponse(message=_RESET_GENERIC_MESSAGE)

    if not user.is_active:
        verify_secret("tradefair-timing-equalizer", _DUMMY_PASSWORD_HASH)
        return PasswordResetResponse(message=_RESET_GENERIC_MESSAGE)

    ttl = settings.PASSWORD_RESET_TOKEN_TTL_MINUTES
    # A short code, not a JWT: it travels by SMS and is typed by hand. Safety comes from
    # the hash at rest, the expiry and the attempt cap, not from the token's length.
    reset_token = generate_code()

    user.password_reset_hash = hash_secret(normalize_code(reset_token))
    user.password_reset_expires_at = utc_now() + timedelta(minutes=ttl)
    user.password_reset_attempts = 0
    await db.commit()

    if can_deliver and user.phone:
        try:
            await send_sms(
                user.phone,
                f"TradeFair password reset code: {reset_token}. "
                f"Valid for {ttl} minutes. Never share this code.",
            )
        except SmsDeliveryError:
            # The gateway's message can echo the request, so it is not logged.
            logger.warning("reset SMS failed for user %s", user.id)

    # The token is a bearer credential that changes a password. Returning it outside
    # production was meant as a local convenience but the condition was written as
    # "anything except production", so staging — which can hold real accounts — handed
    # it to any caller who POSTed an identifier. It is now echoed only where the whole
    # app is a sandbox, and a test pins that.
    return PasswordResetResponse(
        message=_RESET_GENERIC_MESSAGE,
        expires_in_minutes=ttl,
        reset_token=reset_token if is_local else None,
    )


async def lookup_login_user(
    db: AsyncSession, identifier: str, identifier_type: str | None, country_code: str | None = None,
) -> User | None:
    """The account a sign-in identifier points at, or None. Used for the per-account lock only.

    Normalises the identifier the same way the password path does, so a phone typed as ``08012340000``
    finds the same account as ``+2348012340000``. Without this the lock check misses that account.
    """
    itype = resolve_identifier_type(identifier.strip(), identifier_type)
    lookup = identifier.strip()
    if itype == "email":
        lookup = lookup.lower()
    elif itype == "phone":
        try:
            lookup = normalize_phone(lookup, country_code or "NG")
        except ValueError:
            pass
    return await _find_user_by_identifier(db, lookup, itype)


async def record_failed_password(db: AsyncSession, user_id) -> int | None:
    """One wrong password for a real account. Returns tries left, or None if this failure locks the account."""
    user = await db.get(User, user_id)
    if user is None:
        return None
    if user.login_locked_at is not None:
        return None
    user.failed_login_count = (user.failed_login_count or 0) + 1
    limit = get_settings().LOGIN_MAX_FAILED_ATTEMPTS
    if user.failed_login_count >= limit:
        user.login_locked_at = utc_now()
        await db.commit()
        logger.info("account locked after %d failed sign-ins for user %s", user.failed_login_count, user_id)
        return None
    await db.commit()
    return limit - user.failed_login_count


async def clear_login_failures(db: AsyncSession, user_id) -> None:
    """A successful password sign-in resets the count (a locked account never reaches this point)."""
    user = await db.get(User, user_id)
    if user is not None and user.failed_login_count:
        user.failed_login_count = 0
        await db.commit()


async def confirm_password_reset(
    db: AsyncSession,
    payload: PasswordResetConfirm,
) -> PasswordResetConfirmResponse:
    """Redeem a reset token: verify it, set the new password, kill all sessions.

    Every failure returns the same generic message and consumes the same work
    (a dummy hash when no token is stored), so this endpoint cannot be used to
    probe which part of the check failed. A successful reset revokes every
    session for the account — an attacker's live token dies with the old
    password.
    """
    invalid = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This reset link is not valid or has expired.",
    )

    user = await _find_user_by_identifier(db, payload.identifier, payload.identifier_type)

    # _as_utc because SQLite hands back naive datetimes for timezone-aware
    # columns; comparing them against utc_now() raises TypeError (the OTP flow
    # already relies on this helper for the same reason).
    stored_expiry = _as_utc(user.password_reset_expires_at) if user else None

    if (
        user is None
        or user.password_reset_hash is None
        or stored_expiry is None
        or stored_expiry <= utc_now()
        or user.password_reset_attempts >= _RESET_MAX_ATTEMPTS
    ):
        # Burn comparable CPU whether or not an account/token exists.
        verify_secret(payload.token, _DUMMY_PASSWORD_HASH)
        raise invalid

    async def _count_failure() -> None:
        """Every rejected attempt counts, whatever stage rejected it.

        Signature failures included: the point is a bounded number of tries
        against a live token, not which check happened to catch the guess.
        """
        user.password_reset_attempts += 1
        if user.password_reset_attempts >= _RESET_MAX_ATTEMPTS:
            user.password_reset_hash = None
            user.password_reset_expires_at = None
            user.password_reset_attempts = 0
        await db.commit()

    if not verify_secret(normalize_code(payload.token), user.password_reset_hash):
        await _count_failure()
        raise invalid

    is_valid, errors = validate_password_strength(payload.new_password)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="; ".join(errors),
        )

    user.password_hash = hash_secret(payload.new_password)
    user.password_changed_at = utc_now()
    user.password_reset_hash = None
    user.password_reset_expires_at = None
    user.password_reset_attempts = 0
    # A completed reset is the only way out of a login lock, by design.
    user.failed_login_count = 0
    user.login_locked_at = None
    revoked = await revoke_all_sessions(db, user.id)  # commits
    logger.info("password reset completed for user %s (%d sessions revoked)", user.id, revoked)
    return PasswordResetConfirmResponse(
        message="Password updated. Please sign in again.",
        sessions_revoked=revoked,
    )


async def refresh_user_session(
    db: AsyncSession,
    refresh_token: str,
) -> TokenResponse:
    # `get_settings()` is called per function in this module rather than imported as a module-level
    # singleton, so tests can point it at a different value with an env override and a monkeypatched
    # lru_cache without touching anything another test is reading.
    settings = get_settings()
    try:
        claims = decode_token(refresh_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        ) from exc

    if claims.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
        )

    session_id = claims.get("sid")
    jti = claims.get("jti")
    user_id = claims.get("sub")
    if not isinstance(session_id, str) or not isinstance(jti, str) or not isinstance(user_id, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed refresh token.",
        )

    session = await db.scalar(select(UserSession).where(UserSession.id == session_id))
    now = utc_now()
    if (
        session is not None
        and session.user_id == user_id
        and session.revoked_at is None
        and session.refresh_jti != jti
    ):
        # A rotated-away refresh token presented again. Either the response
        # to the legitimate rotation was lost (that device already cannot
        # continue with this token and must sign in again) or a copied
        # token is being replayed. Treat it as theft: revoke the session
        # family so the current token, in whoever's hands, stops working.
        session.revoked_at = now
        await db.commit()
        logger.warning(
            "Refresh-token reuse detected for session %s; session revoked", session.id
        )
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.refresh_jti != jti
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer valid.",
        )

    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        from datetime import timezone
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired.",
        )

    # Idle ceiling. Checked before rotation, and the session is revoked rather than merely refused: a
    # token that has passed twenty days without use should not be refreshable by *any* path later, and
    # leaving it live means the next presentation re-runs this work and re-leaks the same credential.
    idle_days = settings.SESSION_IDLE_LOGOUT_DAYS
    last_used = _as_utc(session.last_used_at)
    if idle_days > 0 and last_used is not None:
        if now - last_used > timedelta(days=idle_days):
            session.revoked_at = now
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired after inactivity. Please sign in again.",
            )

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )

    # Rotate refresh JTI — and with it the signing lock: fresh random
    # lock under the current master, previous generation kept one cycle.
    new_jti = str(uuid.uuid4())
    session.refresh_jti = new_jti
    session.last_used_at = now
    issued = _issue_random_lock(session)
    await db.commit()

    access_token = create_access_token(subject=user.id, session_id=session.id)
    new_refresh_token = create_refresh_token(subject=user.id, session_id=session.id, jti=new_jti)
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh_token,
        session_id=session.id,
        user=to_user_out(user),
        **({"signing_key": issued[0], "signing_key_id": issued[1]} if issued else {}),
    )


async def list_user_sessions(db: AsyncSession, user_id: str) -> list[UserSession]:
    result = await db.scalars(
        select(UserSession)
        .where(UserSession.user_id == user_id)
        .order_by(UserSession.created_at.desc())
    )
    return list(result.all())


async def revoke_session(db: AsyncSession, user_id: str, session_id: str) -> None:
    session = await db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
        )
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found.",
        )
    if session.revoked_at is None:
        session.revoked_at = utc_now()
        await db.commit()


async def revoke_all_sessions(db: AsyncSession, user_id: str) -> int:
    sessions = await list_user_sessions(db, user_id)
    now = utc_now()
    count = 0
    for s in sessions:
        if s.revoked_at is None:
            s.revoked_at = now
            count += 1
    await db.commit()
    return count


async def revoke_other_sessions(db: AsyncSession, user_id: str, keep_session_id: str | None) -> int:
    """Revoke every session except one (the caller's own, when reported).
    Used by the payout-compromise report: a victim reporting from their own
    device keeps that session while every other device is signed out."""
    sessions = await list_user_sessions(db, user_id)
    now = utc_now()
    count = 0
    for s in sessions:
        if s.revoked_at is None and s.id != keep_session_id:
            s.revoked_at = now
            count += 1
    await db.commit()
    return count


async def register_push_token(db: AsyncSession, user: User, token: str,
                              platform: str | None, device_id: str | None) -> None:
    """Upsert a device push token for this user. A token already registered
    under another account moves to this one (device re-login / hand-me-down);
    registering also clears any previous revocation."""
    from app.modules.auth.models import PushToken

    now = utc_now()
    row = await db.scalar(select(PushToken).where(PushToken.token == token))
    if row is None:
        row = PushToken(user_id=user.id, token=token)
        db.add(row)
    row.user_id = user.id
    row.revoked_at = None
    row.last_seen_at = now
    if platform:
        row.platform = platform
    if device_id:
        row.device_id = device_id
    await db.commit()


async def revoke_push_token(db: AsyncSession, user: User, token: str) -> None:
    """Revoke one of the caller's own tokens (device sign-out). Idempotent and
    scoped to the caller: revoking someone else's token is a no-op."""
    from app.modules.auth.models import PushToken

    await db.execute(
        update(PushToken)
        .where(PushToken.user_id == user.id, PushToken.token == token, PushToken.revoked_at.is_(None))
        .values(revoked_at=utc_now())
    )
    await db.commit()


# ------------------------------------------------------------ account deletion ----

_DELETED_EMAIL = "deleted@tradefair.invalid"
# Payment/audit records that survive deletion (owner decision: retain payment
# records, scrubbed of identity) — their user references move to the tombstone.
_RETAIN_USER_COLS = {
    ("payments", "buyer_id"),
    ("withdrawals", "user_id"),
    ("marketplace_orders", "buyer_id"),
    ("platform_admin_audit", "actor_id"),
}
_BUSINESS_HISTORY_TABLES = ("marketplace_orders", "payments", "withdrawals", "sales", "partner_charges")


def _fk_columns_to(target_table: str) -> list[tuple[object, object, str | None]]:
    """(table, column, ondelete) for every FK pointing at ``target_table``.

    Deletion drives off live metadata instead of a hand-kept table list, so a
    future model with a user/business FK is handled by the same rules — and
    the explicit deletes work identically on engines with FK enforcement on
    (Postgres) or off (SQLite in tests)."""
    from app.db.base import Base

    found = []
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table.name == target_table:
                found.append((table, fk.parent, fk.ondelete))
    return found


async def _tombstone_user(db: AsyncSession) -> User:
    """The shared placeholder that retained payment records point at after
    their owner deletes their account. Find-or-create; it can never sign in
    (random unusable password, no phone)."""
    tomb = await db.scalar(select(User).where(User.email == _DELETED_EMAIL))
    if tomb is None:
        tomb = User(email=_DELETED_EMAIL, full_name="Deleted user",
                    password_hash=hash_secret(secrets.token_urlsafe(48)), is_phone_verified=False)
        db.add(tomb)
        await db.flush()
    return tomb


async def delete_account(db: AsyncSession, user: User, password: str) -> None:
    """Permanently delete the caller's account (owner decision 2026-12-24:
    delete everything, but retain payment records decoupled from identity).

    - Password-confirmed; administrator accounts refuse (409) so the audit
      trail of who administered the platform cannot be self-erased.
    - Owned businesses: ownership transfers to the longest-standing active
      member; with no successor the business becomes an anonymized shell if
      it has order/payment history, otherwise it is deleted with its subtree.
    - Payment records (payments, orders, withdrawals, sale ledger) and the
      platform audit trail survive with user references moved to a tombstone
      identity and free-text buyer notes scrubbed.
    - Everything personal (sessions, devices/attestations, OTPs, consents,
      push tokens, chat reads, ads, recommendations...) is hard-deleted;
      SET NULL references elsewhere are nullified explicitly.
    """
    # Register every model module so metadata-driven sweeps see all tables.
    import app.modules.admin.models  # noqa: F401
    import app.modules.billing.models  # noqa: F401
    import app.modules.businesses.models  # noqa: F401
    import app.modules.communication.models  # noqa: F401
    import app.modules.marketplace.models  # noqa: F401
    import app.modules.markets.models  # noqa: F401
    import app.modules.partners.models  # noqa: F401
    import app.modules.payments.models  # noqa: F401
    import app.modules.perks.models  # noqa: F401
    import app.modules.recommendations.models  # noqa: F401
    import app.modules.seller_ads.models  # noqa: F401
    import app.modules.trade.models  # noqa: F401

    from app.db.base import Base
    from app.modules.admin.models import SecurityEvent
    from app.modules.businesses.models import Business, BusinessMembership
    from app.modules.marketplace.models import Listing

    if user.is_admin:
        raise HTTPException(409, "Administrator accounts cannot be deleted this way. Contact support.")
    if not user.password_hash or not verify_secret(password, user.password_hash):
        raise HTTPException(403, "Password confirmation failed.")
    uid = user.id
    tombstone = await _tombstone_user(db)
    tables = Base.metadata.tables

    # 1. Businesses this user owns: transfer, anonymize as shell, or delete.
    owned = (await db.scalars(select(Business).where(Business.owner_id == uid))).all()
    for biz in owned:
        successor = await db.scalar(
            select(BusinessMembership)
            .where(BusinessMembership.business_id == biz.id, BusinessMembership.user_id != uid,
                   BusinessMembership.is_active.is_(True))
            .order_by(BusinessMembership.created_at)
            .limit(1)
        )
        if successor is not None:
            biz.owner_id = successor.user_id
            successor.is_owner = True
            continue
        has_history = False
        for name in _BUSINESS_HISTORY_TABLES:
            table = tables[name]
            hit = await db.scalar(select(table.c.id).where(table.c.business_id == biz.id).limit(1))
            if hit is not None:
                has_history = True
                break
        if has_history:
            biz.owner_id = tombstone.id
            biz.name = "Deleted business"
            biz.is_active = False
            biz.is_discoverable = False
            for col in ("phone", "email", "address", "description", "tagline", "announcement",
                        "social_links", "contact_whatsapp", "logo_url", "cover_image_url",
                        "location_address", "market_name", "street_name", "line_block",
                        "operating_hours", "bank_names", "location_lat", "location_lng"):
                setattr(biz, col, None)
            await db.execute(update(Listing).where(Listing.business_id == biz.id)
                             .values(is_published=False))
        else:
            for table, col, _ondelete in reversed(_fk_columns_to("businesses")):
                await db.execute(delete(table).where(col == biz.id))
            await db.delete(biz)
        await db.flush()

    # 2. Retained payment/audit records move to the tombstone identity.
    for table_name, column_name in _RETAIN_USER_COLS:
        table = tables[table_name]
        values = {table.c[column_name]: tombstone.id}
        if table_name == "marketplace_orders":
            values[table.c.buyer_note] = None  # free text can carry the buyer's own details
        await db.execute(update(table).where(table.c[column_name] == uid).values(values))
    invitations = tables["invitations"]
    await db.execute(delete(invitations).where(invitations.c.inviter_id == uid))

    # 3. Nullify SET NULL-style user references (both nullable-by-design FKs and
    #    plain nullable FKs with no declared action).
    for table, col, ondelete in _fk_columns_to("users"):
        if (table.name, col.name) in _RETAIN_USER_COLS or ondelete == "CASCADE":
            continue
        if ondelete == "SET NULL" or (ondelete is None and col.nullable):
            await db.execute(update(table).where(col == uid).values({col: None}))

    # 4. The deleter's buyer-side conversations go with their contents.
    conversations = tables["chat_conversations"]
    conv_ids = (await db.scalars(
        select(conversations.c.id).where(conversations.c.buyer_id == uid))).all()
    if conv_ids:
        for child in ("chat_messages", "chat_attachments", "chat_reads"):
            child_table = tables[child]
            await db.execute(delete(child_table).where(child_table.c.conversation_id.in_(conv_ids)))

    # 5. CASCADE user children (sessions, tokens, grants, memberships, reads,
    #    step-ups, ads, recommendations...), children before parents.
    for table, col, ondelete in reversed(_fk_columns_to("users")):
        if ondelete == "CASCADE":
            await db.execute(delete(table).where(col == uid))

    # 6. Record the deletion, then remove the user (every session dies with it).
    db.add(SecurityEvent(reason="account_deleted", method="DELETE", path="/auth/me",
                         user_id=tombstone.id, ip_address=""))
    await db.delete(user)
    await db.commit()


async def set_user_pin(
    db: AsyncSession,
    user: User,
    current_password: str,
    pin: str,
) -> None:
    if not verify_secret(current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )
    user.pin_hash = hash_secret(pin)
    await db.commit()


def verify_user_pin(user: User, pin: str) -> bool:
    if user.pin_hash is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PIN has not been configured for this account.",
        )
    return verify_secret(pin, user.pin_hash)


async def _verify_google_token(id_token: str) -> dict[str, Any]:
    """Verify Google ID token and return user info."""
    settings = get_settings()
    try:
        # Verify the ID token
        idinfo = google_id_token.verify_oauth2_token(
            id_token,
            google_requests.Request(),
            settings.GOOGLE_CLIENT_ID,
        )

        # Verify the token is from the correct issuer
        if idinfo["iss"] not in ["accounts.google.com", "https://accounts.google.com"]:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token issuer.",
            )

        return {
            "provider_id": idinfo["sub"],
            "email": idinfo.get("email"),
            "full_name": idinfo.get("name"),
            "avatar_url": idinfo.get("picture"),
            "email_verified": idinfo.get("email_verified", False),
        }
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token.",
        ) from exc


async def _verify_apple_token(id_token: str) -> dict[str, Any]:
    """Verify Apple ID token and return user info.

    Apple uses a different approach - we need to fetch their public keys
    and verify the JWT signature. For simplicity, we use the PyJWT library
    with the Apple public keys endpoint.
    """
    settings = get_settings()
    try:
        # Fetch Apple's public keys
        import httpx
        async with httpx.AsyncClient() as client:
            keys_response = await client.get("https://appleid.apple.com/auth/keys")
            keys_response.raise_for_status()
            keys = keys_response.json()["keys"]

        # Find the matching key
        unverified_header = jwt.get_unverified_header(id_token)
        key = None
        for k in keys:
            if k["kid"] == unverified_header.get("kid"):
                key = jwt.algorithms.RSAAlgorithm.from_jwk(k)
                break

        if key is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unable to find matching key for Apple token.",
            )

        # Verify and decode the token
        payload = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=settings.APPLE_CLIENT_ID,
            issuer="https://appleid.apple.com",
        )

        return {
            "provider_id": payload["sub"],
            "email": payload.get("email"),
            "full_name": None,  # Apple doesn't provide name in token
            "avatar_url": None,
            "email_verified": payload.get("email_verified", False),
        }
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Apple ID token.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Apple token verification failed.",
        ) from exc


# Trust tier for sessions opened by a provider-verified OAuth/Apple ID token.
# The provider performs identity and anti-bot checks, so the maze is not applied
# (accepted decision). The tier is still its own label, not "visual", so it reads
# accurately in the audit trail. It is not in TRUSTED_SESSION_TIERS, so sensitive
# routes require a step-up first.
TRUST_OAUTH_DELEGATED = "oauth_delegated"


async def authenticate_oauth_user(
    db: AsyncSession,
    payload: OAuthLoginRequest,
    ip_address: str | None = None,
) -> TokenResponse:
    """Authenticate user via Google or Apple OAuth."""
    settings = get_settings()

    if payload.provider == "google":
        if not settings.GOOGLE_CLIENT_ID:
            # 503, not 500: nothing broke here, the feature is simply not wired up.
            # A 5xx on an unauthenticated route pages whoever owns error alerting and
            # teaches an attacker that the endpoint is reachable but half-built.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Google sign-in is not configured on this deployment.",
            )
        user_info = await _verify_google_token(payload.id_token)
    elif payload.provider == "apple":
        if not settings.APPLE_CLIENT_ID:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Apple sign-in is not configured on this deployment.",
            )
        user_info = await _verify_apple_token(payload.id_token)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported OAuth provider.",
        )

    provider_id = user_info["provider_id"]
    email = user_info.get("email")
    full_name = payload.full_name or user_info.get("full_name") or "User"
    # The provider-verified picture wins over anything the client claims. A
    # client-supplied avatar_url is only a fallback for providers whose token
    # carries no picture (Apple) — never an override.
    avatar_url = user_info.get("avatar_url") or payload.avatar_url

    # Try to find existing user by OAuth provider ID
    if payload.provider == "google":
        user = await db.scalar(select(User).where(User.google_id == provider_id))
    else:
        user = await db.scalar(select(User).where(User.apple_id == provider_id))

    # If not found by provider ID, try by email
    if user is None and email:
        email = email.lower()
        user = await db.scalar(select(User).where(User.email == email))
        # Link only when both sides have proven they own the address. Otherwise whoever
        # registered someone else's email first would end up sharing that account.
        # Apple sends this claim as a string in some tokens.
        if user is not None and not (
            str(user_info.get("email_verified")).lower() == "true" and user.is_email_verified
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account already uses this email. Sign in with your password instead.",
            )

    if user is None:
        # Create new user
        if (
            payload.date_of_birth is None
            or payload.terms_accepted is not True
            or payload.privacy_accepted is not True
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Complete the age gate and accept the Terms and Privacy Policy before creating an account.",
            )
        user = User(
            phone=None,
            email=email,
            full_name=full_name.strip(),
            date_of_birth=payload.date_of_birth,
            country_code=payload.country_code,
            password_hash=None,  # OAuth users don't have passwords initially
            is_phone_verified=False,
            is_email_verified=str(user_info.get("email_verified")).lower() == "true",
        )
        if payload.provider == "google":
            user.google_id = provider_id
        else:
            user.apple_id = provider_id
        user.avatar_url = avatar_url
        db.add(user)
        await db.flush()
        await _record_age_policy_consents(db, user, payload)
    else:
        # Update existing user with OAuth info
        if payload.provider == "google" and not user.google_id:
            user.google_id = provider_id
        elif payload.provider == "apple" and not user.apple_id:
            user.apple_id = provider_id
        if avatar_url and not user.avatar_url:
            user.avatar_url = avatar_url
        if email and not user.is_email_verified and user_info.get("email_verified"):
            user.is_email_verified = True
        if (
            user.date_of_birth is None
            and payload.date_of_birth is not None
            and payload.terms_accepted is True
            and payload.privacy_accepted is True
        ):
            user.date_of_birth = payload.date_of_birth
            await _record_age_policy_consents(db, user, payload)
        await db.flush()

    return await _issue_session_tokens(
        db, user, payload.device_name, ip_address, TRUST_OAUTH_DELEGATED
    )


async def set_delivery_address(db: AsyncSession, user: User, *, lat: float, lng: float,
                                 formatted_address: str) -> User:
    """Save the buyer's default delivery address, resolved by the Maps picker.

    Stored verbatim (coordinates + formatted address) and reused at shipment
    time — the server never re-geocodes a saved address.
    """
    user.default_delivery_lat = lat
    user.default_delivery_lng = lng
    user.default_delivery_address = formatted_address
    await db.commit()
    await db.refresh(user)
    return user


async def update_profile(db: AsyncSession, user: User, payload: "ProfileUpdate") -> User:
    """Write the personal record only. Touches no business row, by construction.

    The storefront lives on `businesses`, membership state on `business_memberships`; neither
    table is named in this function, which is the property the tests in
    tests/test_storefront.py assert from the other side.
    """
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(user, field, value)
    await db.commit()
    await db.refresh(user)
    return user


# The profile picture is the ONE image a user may upload from their gallery
# (docs/IMAGE_UPLOAD_POLICY.md). It is re-encoded to a small JPEG with all
# EXIF stripped, served from our storage, and `avatar_url` points at that
# path — external picture links are refused by the ProfileUpdate validator.
AVATAR_URL = "/api/v1/auth/avatars/{}"
AVATAR_MAX_DIMENSION = 512


def _own_avatar_key(avatar_url: str | None) -> str | None:
    """The storage key when `avatar_url` points at a photo we served, else None
    (e.g. a Google account picture, which we do not own and must not delete)."""
    if avatar_url and avatar_url.startswith(AVATAR_URL.format("")):
        return avatar_url.rsplit("/", 1)[-1] or None
    return None


async def set_avatar_photo(db: AsyncSession, user: User, *, content_type: str, data: bytes) -> User:
    uploads.validate(content_type, data, uploads.IMAGE_TYPES)
    cleaned, _ = uploads.clean_image(data, content_type,
                                     max_dimension=AVATAR_MAX_DIMENSION, to_jpeg=True)
    old_key = _own_avatar_key(user.avatar_url)
    user.avatar_url = AVATAR_URL.format(uploads.store(cleaned))
    await db.commit()
    await db.refresh(user)
    if old_key:
        uploads.delete(old_key)
    return user


# ---------------------------------------------------------------------------
# Parental consent + provider age verification
# (docs/STORE_POLICIES_AGE_PAYMENTS.md). Consent only counts once the
# parent's own identity is verified by the provider (or an admin marks a
# manual review complete); a teen tapping "my parent agrees" grants
# nothing, anywhere strict.
# ---------------------------------------------------------------------------


def _hash_manage_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def parental_consent_out(row: ParentalConsent, *, manage_token: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": row.id,
        "teen_user_id": row.teen_user_id,
        "parent_name": row.parent_name,
        "parent_email": row.parent_email,
        "status": row.status,
        "verification_method": row.verification_method,
        "verified_at": row.verified_at,
        "revoked_at": row.revoked_at,
        "created_at": row.created_at,
    }
    if manage_token is not None:
        # Shown exactly once, at creation. Only its hash is stored.
        out["manage_token"] = manage_token
    return out


async def _latest_consent(db: AsyncSession, teen_user_id: str) -> ParentalConsent | None:
    return await db.scalar(
        select(ParentalConsent)
        .where(ParentalConsent.teen_user_id == teen_user_id)
        .order_by(ParentalConsent.created_at.desc())
        .limit(1)
    )


async def request_parental_consent(
    db: AsyncSession, teen: User, *, parent_name: str, parent_email: str
) -> dict[str, Any]:
    """Open a consent request. Returns the manage token once — the teen
    relays it to the parent (by email client, message, printout...). When
    outbound mail exists this is also emailed; nothing is faked until then.
    """
    assessment = assess_age(teen.date_of_birth, teen.country_code)
    if not assessment.enforced:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Parental consent is not required for accounts in this country.",
        )
    if teen.date_of_birth is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Complete the date-of-birth check before requesting parental consent.",
        )
    existing = await _latest_consent(db, teen.id)
    if existing is not None and existing.status in {"pending", "verified"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A parental consent request is already open for this account.",
        )
    token = secrets.token_urlsafe(32)
    row = ParentalConsent(
        teen_user_id=teen.id,
        parent_name=parent_name,
        parent_email=parent_email,
        status="pending",
        manage_token_hash=_hash_manage_token(token),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return parental_consent_out(row, manage_token=token)


async def my_parental_consent(db: AsyncSession, teen: User) -> dict[str, Any] | None:
    row = await _latest_consent(db, teen.id)
    return parental_consent_out(row) if row is not None else None


async def _consent_by_token(db: AsyncSession, token: str) -> ParentalConsent:
    row = await db.scalar(
        select(ParentalConsent).where(
            ParentalConsent.manage_token_hash == _hash_manage_token(token)
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consent link not found.")
    return row


async def parental_consent_by_token(db: AsyncSession, token: str) -> dict[str, Any]:
    row = await _consent_by_token(db, token)
    teen = await db.get(User, row.teen_user_id)
    out = parental_consent_out(row)
    out["teen_first_name"] = teen.full_name.split()[0] if teen else None
    return out


async def revoke_parental_consent(db: AsyncSession, teen: User) -> dict[str, Any]:
    row = await _latest_consent(db, teen.id)
    if row is None or row.status == "revoked":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No parental consent to revoke.")
    row.status = "revoked"
    row.revoked_at = utc_now()
    await db.commit()
    await db.refresh(row)
    return parental_consent_out(row)


async def revoke_parental_consent_by_token(db: AsyncSession, token: str) -> dict[str, Any]:
    row = await _consent_by_token(db, token)
    if row.status != "revoked":
        row.status = "revoked"
        row.revoked_at = utc_now()
        await db.commit()
        await db.refresh(row)
    return parental_consent_out(row)


async def _start_provider_session(
    db: AsyncSession,
    *,
    user: User,
    purpose: str,
    consent: ParentalConsent | None,
) -> dict[str, Any]:
    try:
        session = await age_verification_provider.create_session(purpose=purpose, threshold_age=18)
    except age_verification_provider.AgeVerificationNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except age_verification_provider.AgeVerificationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    if consent is not None:
        # Guardian checks live in their own table, keyed by the consent —
        # never by a user id (the guardian may have no account, or their
        # own unrelated adult account whose verification must not merge).
        db.add(
            GuardianVerification(
                consent_id=consent.id,
                provider="yoti",
                provider_session_id=session["provider_session_id"],
                status="pending",
            )
        )
        consent.provider_reference = session["provider_session_id"]
    else:
        db.add(
            AgeVerificationSession(
                user_id=user.id,
                purpose=purpose,
                consent_id=None,
                provider_session_id=session["provider_session_id"],
                status="pending",
            )
        )
    await db.commit()
    return {
        "provider": session["provider"],
        "provider_session_id": session["provider_session_id"],
        "flow_url": session.get("flow_url"),
        "client_session_token": session.get("client_session_token"),
        "purpose": purpose,
    }


async def start_self_verification(db: AsyncSession, user: User) -> dict[str, Any]:
    return await _start_provider_session(db, user=user, purpose="self", consent=None)


async def start_parental_verification(db: AsyncSession, token: str) -> dict[str, Any]:
    consent = await _consent_by_token(db, token)
    if consent.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This consent request is no longer pending.",
        )
    teen = await db.get(User, consent.teen_user_id)
    if teen is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teen account not found.")
    return await _start_provider_session(db, user=teen, purpose="parental", consent=consent)


async def complete_verification_callback(
    db: AsyncSession, provider_session_id: str
) -> dict[str, Any]:
    """Re-fetch the outcome from the provider and apply it. The caller's
    body contributes only the session id — results are never trusted.

    The session id resolves in exactly one of the two ledgers: a user's
    self age check (`age_verification_sessions`) or a guardian's consent
    check (`guardian_verifications`). The outcome is applied to that
    ledger only — a guardian check never marks any user age-verified,
    and a self check never verifies a consent.
    """
    self_record = await db.scalar(
        select(AgeVerificationSession).where(
            AgeVerificationSession.provider_session_id == provider_session_id
        )
    )
    guardian_record = (
        None
        if self_record is not None
        else await db.scalar(
            select(GuardianVerification).where(
                GuardianVerification.provider_session_id == provider_session_id
            )
        )
    )
    record = self_record or guardian_record
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification session not found.")
    purpose = "self" if self_record is not None else "parental"
    if record.status == "completed":
        return {"status": "completed", "purpose": purpose}
    try:
        outcome = await age_verification_provider.fetch_outcome(provider_session_id)
    except age_verification_provider.AgeVerificationNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except age_verification_provider.AgeVerificationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    record.completed_at = utc_now()
    if guardian_record is not None:
        guardian_record.method = outcome["method"]
    else:
        self_record.outcome_method = outcome["method"]
    if outcome["over_threshold"] is not True:
        record.status = "failed"
        await db.commit()
        return {"status": "failed", "purpose": purpose}

    record.status = "completed"
    if guardian_record is not None:
        guardian_record.verified_at = utc_now()
        consent = await db.get(ParentalConsent, guardian_record.consent_id)
        if consent is not None and consent.status == "pending":
            consent.status = "verified"
            consent.verification_method = outcome["method"]
            consent.verified_at = utc_now()
    else:
        user = await db.get(User, self_record.user_id)
        if user is not None:
            user.age_verified_at = utc_now()
            user.age_verified_method = outcome["method"]
    await db.commit()
    return {"status": "completed", "purpose": purpose}


async def admin_verify_parental_consent(
    db: AsyncSession, consent_id: str, *, actor: User
) -> dict[str, Any]:
    """Manual-review path: an admin who has seen the parent's ID (in
    person or through the provider's manual review queue) marks the
    consent verified. Recorded as manual_review, never silently."""
    row = await db.get(ParentalConsent, consent_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consent not found.")
    if row.status == "revoked":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Consent was revoked.")
    row.status = "verified"
    row.verification_method = "manual_review"
    row.verified_at = utc_now()
    # The guardian ledger records the manual check too, in the guardian
    # table — like every guardian verification, never on a user row.
    now = utc_now()
    db.add(
        GuardianVerification(
            consent_id=row.id,
            provider="manual",
            provider_session_id=None,
            status="completed",
            method="manual_review",
            verified_at=now,
            completed_at=now,
        )
    )
    await db.commit()
    await db.refresh(row)
    return parental_consent_out(row)
