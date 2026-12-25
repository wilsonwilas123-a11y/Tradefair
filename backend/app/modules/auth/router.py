from fastapi import APIRouter, Depends, HTTPException, Request, status
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle
from app.core.config import get_settings
from app.core.deps import get_current_session_id, get_current_user, require_full_access
from app.core.rate_limit import login_attempt_limiter
from app.core.security_middleware import (
    ip_blocker,
    validate_password_strength,
    validate_pin_strength,
)
from app.db.session import get_db
from app.modules.auth.identifiers import login_rate_key, resolve_identifier_type
from app.modules.auth.models import User
from app.modules.auth.schemas import (
    AgePolicyFields,
    LoginRequest,
    OAuthLoginRequest,
    PasswordResetConfirm,
    PasswordResetConfirmResponse,
    PasswordResetRequest,
    PasswordResetResponse,
    PhoneOtpRequest,
    PhoneOtpRequestResponse,
    PhoneOtpVerifyRequest,
    ProfileUpdate,
    PinSetRequest,
    PinVerifyRequest,
    PinVerifyResponse,
    RefreshRequest,
    RegisterRequest,
    SessionOut,
    TokenResponse,
    SavedLocationIn,
    SavedLocationOut,
    TrackingConsentIn,
    UserOut,
    is_under_18,
)
from app.core.entitlements import evaluate as evaluate_entitlements
from app.core.time import utc_now
from app.modules.auth.service import (
    authenticate_oauth_user,
    authenticate_user,
    complete_age_policy,
    confirm_password_reset,
    list_user_sessions,
    refresh_user_session,
    register_user,
    request_password_reset,
    request_phone_link_otp,
    revoke_all_sessions,
    revoke_session,
    set_user_pin,
    to_user_out,
    update_profile,
    verify_phone_link_otp,
    verify_user_pin,
    set_delivery_address,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])

STRICT_AGE_ASSURANCE_COUNTRIES = frozenset({
    "US", "GB", "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI",
    "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL",
    "PL", "PT", "RO", "SK", "SI", "ES", "SE", "CA", "AU", "KR", "JP",
    "BR", "CN", "NZ", "CH", "NO", "IS", "LI",
})


@router.get("/age-assurance/status")
async def age_assurance_status(country_code: str = "NG") -> dict[str, Any]:
    code = country_code.upper()
    required = code in STRICT_AGE_ASSURANCE_COUNTRIES
    return {
        "required": required,
        "provider": "Yoti" if required else None,
        "mode": "provider_ready" if required else "not_required",
        "description": (
            "Yoti age assurance is ready to be activated for this country."
            if required
            else "This country uses the in-app date-of-birth age gate."
        ),
    }


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None

    # Validate password strength
    is_valid, errors = validate_password_strength(payload.password)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Password does not meet security requirements", "errors": errors},
        )

    # Light bot protection: honeypot field (hidden from humans via CSS)
    # Frontend should not send 'website' field; bots often fill all fields.
    if payload.website and payload.website.strip():
        # Silently accept but don't create account (or log for review)
        # Return success to not reveal the check
        from app.modules.auth.schemas import TokenResponse
        return TokenResponse(access_token="", refresh_token="", token_type="bearer", expires_in=0)

    return await register_user(db, payload, ip_address=ip)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    identifier = payload.phone_or_email.strip()
    identifier_type = resolve_identifier_type(identifier, payload.identifier_type)
    rate_key = login_rate_key(identifier, identifier_type, payload.country_code)

    # Per-identifier lockout survives IP rotation. Redis holds it when configured;
    # otherwise the database does, so it is still shared and survives restarts.
    settings = get_settings()
    use_redis = bool(settings.REDIS_URL)
    id_key = f"login:{rate_key}"
    if use_redis:
        locked_for = (
            await login_attempt_limiter.retry_after(rate_key)
            if await login_attempt_limiter.is_locked(rate_key)
            else 0
        )
    else:
        locked_for = await throttle.retry_after(db, id_key)
    if locked_for:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please try again later.",
            headers={"Retry-After": str(locked_for)},
        )

    # Check if IP is blocked
    if ip and await ip_blocker.is_blocked(db, ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please try again later.",
        )

    try:
        result = await authenticate_user(db, payload, ip_address=ip)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            await db.rollback()
            if use_redis:
                await login_attempt_limiter.record_failure(rate_key)
            else:
                await throttle.record_failure(
                    db, id_key,
                    limit=settings.LOGIN_MAX_FAILED_ATTEMPTS,
                    window=settings.LOGIN_LOCKOUT_SECONDS,
                    block=settings.LOGIN_LOCKOUT_SECONDS,
                )
            if ip:
                await ip_blocker.record_failed_attempt(db, ip)
        raise

    if use_redis:
        await login_attempt_limiter.clear(rate_key)
    else:
        await throttle.clear(db, id_key)
    if ip:
        await ip_blocker.record_success(db, ip)
    return result


@router.post(
    "/phone/request-otp",
    response_model=PhoneOtpRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_phone_otp(
    payload: PhoneOtpRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PhoneOtpRequestResponse:
    return await request_phone_link_otp(db, current_user, payload)


@router.post(
    "/phone/change/request-otp",
    response_model=PhoneOtpRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_phone_change_otp(
    payload: PhoneOtpRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PhoneOtpRequestResponse:
    """Begin replacing a verified number.

    The current number stays active until the new one is proven: a request that is
    never confirmed changes nothing, so an attacker who can reach this endpoint but
    not the new SIM gains no entitlement. The attempt is rate limited per account.
    """
    return await request_phone_link_otp(db, current_user, payload, allow_change=True)


@router.post("/phone/change/confirm-otp", response_model=TokenResponse)
async def confirm_phone_change_otp(
    payload: PhoneOtpVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session_id: str = Depends(get_current_session_id),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Complete the change: re-verify, recalculate entitlements, audit, re-issue."""
    ip = request.client.host if request.client else None
    return await verify_phone_link_otp(
        db,
        current_user,
        payload,
        session_id,
        ip_address=ip,
        allow_change=True,
    )


@router.post("/phone/verify-otp", response_model=TokenResponse)
async def verify_phone_otp(
    payload: PhoneOtpVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session_id: str = Depends(get_current_session_id),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    return await verify_phone_link_otp(
        db,
        current_user,
        payload,
        session_id,
        ip_address=ip,
    )


@router.post("/password/reset", response_model=PasswordResetResponse, status_code=status.HTTP_202_ACCEPTED)
async def password_reset_request(
    payload: PasswordResetRequest,
    db: AsyncSession = Depends(get_db),
) -> PasswordResetResponse:
    return await request_password_reset(db, payload)


@router.post(
    "/password/reset/confirm",
    response_model=PasswordResetConfirmResponse,
    status_code=status.HTTP_200_OK,
)
async def password_reset_confirm(
    payload: PasswordResetConfirm,
    db: AsyncSession = Depends(get_db),
) -> PasswordResetConfirmResponse:
    """Redeem a reset token with a new password.

    Single-use: success clears the stored token and revokes every session, so an
    attacker holding the old password (or a stolen token they replay) loses
    access. Failures are intentionally generic and rate-limited by the shared
    attempt counter rather than by anything the client controls.
    """
    return await confirm_password_reset(db, payload)


@router.post("/oauth/login", response_model=TokenResponse)
async def oauth_login(
    payload: OAuthLoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """
    OAuth login for Google and Apple Sign-In.
    Mobile app sends the ID token from Google/Apple SDK.
    Backend verifies the token and creates/logs in the user.
    """
    ip = request.client.host if request.client else None
    return await authenticate_oauth_user(db, payload, ip_address=ip)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    return await refresh_user_session(db, payload.refresh_token)


@router.get("/me", response_model=UserOut)
async def get_me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Evaluated on the spot, so an expired subscription or a revoked override
    shows up immediately instead of surviving until the next token refresh."""
    return to_user_out(current_user, await evaluate_entitlements(db, current_user))


@router.patch("/me", response_model=UserOut)
async def patch_me(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Change the caller's own profile. Never the business storefront it appears in."""
    updated = await update_profile(db, current_user, payload)
    return to_user_out(updated, await evaluate_entitlements(db, updated))


@router.get("/me/age-policy/status")
async def age_policy_status(
    current_user: User = Depends(get_current_user),
) -> dict[str, bool]:
    return {
        "complete": current_user.date_of_birth is not None,
        "is_under_18": is_under_18(current_user.date_of_birth),
    }


@router.post("/me/age-policy", response_model=UserOut)
async def set_age_policy(
    payload: AgePolicyFields,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    updated = await complete_age_policy(db, current_user, payload)
    return to_user_out(updated, await evaluate_entitlements(db, updated))


@router.post("/me/tracking-consent")
async def set_tracking_consent(
    payload: TrackingConsentIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Record (or withdraw) tracking consent — the key to full feature access.

    Granting sets the timestamp the entitlement evaluation reads; withdrawing
    clears it and the account falls back to limited on the next request. The
    fresh entitlement view comes back so the app can drop its consent sheet
    without a second round trip.
    """
    current_user.tracking_consent_at = utc_now() if payload.granted else None
    await db.commit()
    decision = await evaluate_entitlements(db, current_user)
    return {
        "tracking_consent_at": current_user.tracking_consent_at.isoformat()
        if current_user.tracking_consent_at
        else None,
        "entitlements": decision.as_public_dict(),
    }


@router.put("/me/delivery-address", response_model=SavedLocationOut)
async def set_my_delivery_address(
    payload: SavedLocationIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SavedLocationOut:
    """Save the caller's default delivery address (one for now).

    The Maps picker already resolved the pin to {lat, lng, formatted_address};
    it is stored verbatim and reused at shipment time — never re-geocoded.
    """
    updated = await set_delivery_address(
        db, current_user, lat=payload.lat, lng=payload.lng,
        formatted_address=payload.formatted_address,
    )
    return SavedLocationOut(
        lat=updated.default_delivery_lat, lng=updated.default_delivery_lng,
        formatted_address=updated.default_delivery_address or "",
    )


@router.get("/sessions", response_model=list[SessionOut])
async def get_sessions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SessionOut]:
    sessions = await list_user_sessions(db, current_user.id)
    return [SessionOut.model_validate(s) for s in sessions]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def logout_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await revoke_session(db, current_user.id, session_id)


@router.post("/logout-all", status_code=status.HTTP_200_OK)
async def logout_all(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    revoked_count = await revoke_all_sessions(db, current_user.id)
    return {"revoked_sessions": revoked_count}


@router.post("/pin", status_code=status.HTTP_204_NO_CONTENT)
async def set_pin(
    payload: PinSetRequest,
    current_user: User = Depends(require_full_access),
    db: AsyncSession = Depends(get_db),
) -> None:
    errors = validate_pin_strength(payload.pin)
    if errors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "PIN is too easy to guess", "errors": errors},
        )
    await set_user_pin(db, current_user, payload.current_password, payload.pin)


@router.post("/pin/verify", response_model=PinVerifyResponse)
async def verify_pin(
    payload: PinVerifyRequest,
    current_user: User = Depends(require_full_access),
) -> PinVerifyResponse:
    key = f"pin:{current_user.id}"

    if await login_attempt_limiter.is_locked(key):
        retry_after = await login_attempt_limiter.retry_after(key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect PIN attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    verified = verify_user_pin(current_user, payload.pin)
    if verified:
        await login_attempt_limiter.clear(key)
    else:
        await login_attempt_limiter.record_failure(key)

    return PinVerifyResponse(verified=verified)
