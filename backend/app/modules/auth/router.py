import hashlib
import logging
import asyncio
import base64
import binascii
import re
from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import attestation as att
from app.core import challenge as challenge_core
from app.core import maze_depth, maze_puzzle
from app.core.kv import get_kv
from app.core.proof_of_work import (
    PowRefused,
    enforce_pow,
    issue_pow_challenge,
    subject_for_identifier,
)
from app.core import throttle, uploads
from app.core.config import get_settings
from app.core.deps import get_current_session_id, get_current_user, require_full_access
from app.modules.auth import session_stepup
from app.core.rate_limit import build_sliding_window, login_attempt_limiter
from app.core.security_middleware import (
    ip_blocker,
    validate_password_strength,
    validate_pin_strength,
)
from app.db.session import get_db
from app.modules.auth.identifiers import login_rate_key, resolve_identifier_type
from app.modules.auth.models import DeviceAttestation, User
from app.modules.auth.schemas import PowChallengeRequest, PowChallengeResponse, PowClientEvent, SessionStepUpVerify
from app.modules.auth.schemas import (
    AgePolicyFields,
    AppAttestAssertIn,
    AppAttestAttestIn,
    AppAttestChallengeIn,
    PlayIntegrityIn,
    AgeVerificationCallbackIn,
    AgeVerificationSessionIn,
    LoginRequest,
    ParentalConsentManageIn,
    ParentalConsentRequestIn,
    OAuthLoginRequest,
    PasswordResetConfirm,
    PasswordResetConfirmResponse,
    PasswordResetRequest,
    PasswordResetResponse,
    PhoneOtpRequest,
    PhoneOtpRequestResponse,
    PhoneOtpVerifyRequest,
    PushTokenIn,
    AccountDeleteIn,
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
from app.core import age_verification as age_verification_provider
from app.core.age_policy import (
    STRICT_AGE_ASSURANCE_COUNTRIES,
    assess as assess_age,
    assurance_methods,
    latest_parental_consent,
    policy_for,
)
from app.core.entitlements import evaluate as evaluate_entitlements
from app.core.time import utc_now
from app.modules.auth.service import (
    clear_login_failures,
    lookup_login_user,
    record_failed_password,
    authenticate_oauth_user,
    authenticate_user,
    complete_age_policy,
    complete_verification_callback,
    confirm_password_reset,
    list_user_sessions,
    my_parental_consent,
    parental_consent_by_token,
    refresh_user_session,
    register_user,
    register_push_token,
    delete_account,
    revoke_push_token,
    request_parental_consent,
    revoke_parental_consent,
    revoke_parental_consent_by_token,
    request_password_reset,
    request_phone_link_otp,
    revoke_all_sessions,
    revoke_session,
    set_avatar_photo,
    set_user_pin,
    start_parental_verification,
    start_self_verification,
    to_user_out,
    update_profile,
    verify_phone_link_otp,
    verify_user_pin,
    set_delivery_address,
)

trust_log = logging.getLogger("tradefair.trust")
# Solve-timeout reports from the app. A separate logger and tag, so real timeout frequency can be
# pulled without digging through the generic auth failures. Its own limiter, so these reports can
# never use up the login or OTP budgets.
pow_log = logging.getLogger("tradefair.pow")
pow_event_limiter = build_sliding_window()
POW_EVENT_LIMIT_PER_MINUTE = 20
router = APIRouter(prefix="/auth", tags=["Authentication"])
# STRICT_AGE_ASSURANCE_COUNTRIES now lives in app.core.age_policy (imported
# above) so the status endpoint and the service gates read one table.


@router.get("/age-assurance/status")
async def age_assurance_status(country_code: str = "NG") -> dict[str, Any]:
    policy = policy_for(country_code)
    provider = age_verification_provider.provider_name()
    provider_ready = provider is not None
    if not policy.assurance_required:
        mode = "not_required"
        description = "This country uses the in-app date-of-birth age gate."
    elif provider_ready:
        mode = "provider_ready"
        description = "Age assurance is available for this country."
    else:
        # Honest state: the country requires assurance but no provider keys
        # are issued yet. The app must not claim protection it cannot run.
        mode = "provider_not_configured"
        description = (
            "This country requires age assurance. Verification opens here "
            "once the provider account is issued; until then the "
            "date-of-birth gate and teen service restrictions apply."
        )
    return {
        "required": policy.assurance_required,
        "provider": "Yoti" if policy.assurance_required else None,
        "mode": mode,
        "description": description,
        "provider_configured": provider_ready,
        "consent_age": policy.consent_age,
        "enforced": policy.enforced,
        "methods": assurance_methods(country_code),
    }


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None

    # Register has its own enforcement flag (default on) and the "register" claim purpose,
    # so a login-issued claim cannot be replayed here.
    refusal = await enforce_pow(
        request, db,
        required=get_settings().POW_REQUIRED_REGISTER,
        purpose="register",
    )
    if refusal is not None:
        return refusal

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


# Tools and libraries that a person never signs in with. A browser or the app sends a real browser
# user agent (or the platform's HTTP stack); these markers mean a script is driving the request.
_AUTOMATION_UA_MARKERS = (
    "headless", "python-requests", "python-httpx", "aiohttp", "curl/", "wget/", "go-http-client",
    "postmanruntime", "httpie", "scrapy",
)


def _account_locked() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_423_LOCKED,
        detail={
            "code": "account_locked",
            "message": "Your account is locked after too many wrong passwords. "
                       "Use Forgot password to reset it and sign in again.",
        },
    )


def _challenge_required() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": "challenge_required", "message": "Complete the security check to continue."},
    )


async def _looks_automated(request: Request, ip: str | None) -> bool:
    """True when this sign-in should carry a solved maze. Ordinary people never trip this:
    a missing user agent or a tool's user agent, or an address already failing many sign-ins."""
    ua = (request.headers.get("user-agent") or "").strip().lower()
    if not ua or any(marker in ua for marker in _AUTOMATION_UA_MARKERS):
        return True
    if ip and await maze_depth.ip_depth(ip) >= get_settings().LOGIN_PUZZLE_IP_FAILURES:
        return True
    return False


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

    # A real account locked after LOGIN_MAX_FAILED_ATTEMPTS wrong passwords stays locked until a password
    # reset. Checked before the throttle so a locked account always gets the lock message.
    known_user = await lookup_login_user(db, identifier, identifier_type, payload.country_code)
    known_user_id = known_user.id if known_user is not None else None
    if known_user is not None and known_user.login_locked_at is not None:
        raise _account_locked()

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
    # The generic throttle guards identifiers that are not real accounts. A real account is governed by its
    # persistent lock (until a password reset), so a reset must not be undone by a leftover 15-minute block.
    if locked_for and known_user is None:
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

    # Layer 5: adaptive depth. IP depth sets short delays. Account depth sets the
    # puzzle, the tarpit and the account ban. An IP is banned only when it fails
    # against many distinct accounts (credential stuffing), never for one account.
    too_many = HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many failed attempts. Please try again later.",
    )
    if ip and await maze_depth.is_ip_banned(ip):
        raise too_many
    if await maze_depth.is_account_banned(rate_key):
        raise too_many
    if ip and await maze_depth.ip_distinct_accounts(ip) >= settings.MAZE_IP_BAN_DISTINCT_ACCOUNTS:
        await maze_depth.ban_ip(ip)
        raise too_many
    acct_action = maze_depth.account_action_for(await maze_depth.account_depth(rate_key))
    if acct_action.ban:
        await maze_depth.ban_account(rate_key)
        raise too_many
    ip_wait = maze_depth.ip_delay(await maze_depth.ip_depth(ip)) if ip else 0.0
    delay = max(ip_wait, acct_action.delay_seconds)
    if delay:
        await asyncio.sleep(delay)

    async def _count_failed_attempt(*, count_ip: bool = True) -> None:
        """A failed attempt (bad password or refused puzzle/proof-of-work) feeds the
        maze depth and the per-identifier lockout. Only a bad password also feeds the
        IP blocker: a refused attempt was never checked, and IP-level bans are
        reserved for credential stuffing across many accounts (see maze_depth)."""
        await maze_depth.record_failure(ip, rate_key)
        if use_redis:
            await login_attempt_limiter.record_failure(rate_key)
        else:
            await throttle.record_failure(
                db, id_key,
                limit=settings.LOGIN_MAX_FAILED_ATTEMPTS,
                window=settings.LOGIN_LOCKOUT_SECONDS,
                block=settings.LOGIN_LOCKOUT_SECONDS,
            )
        if count_ip and ip:
            await ip_blocker.record_failed_attempt(db, ip)

    # Layer 2: every sign-in needs a solved maze from this server (single-use).
    # The token carries its trust tier (visual or accessible), signed at issue time.
    # The maze is shown only to requests that look automated. An ordinary person never sees it.
    # A refused check does not count as a password failure, because no password was checked.
    challenge_trust = await challenge_core.redeem_challenge(
        get_kv(), payload.challenge_token, payload.fingerprint_id)
    if maze_puzzle.challenge_enforced() and challenge_trust is None and await _looks_automated(request, ip):
        raise _challenge_required()

    refusal = await enforce_pow(
        request, db,
        user_id=await subject_for_identifier(db, identifier, identifier_type, payload.country_code),
        required=True if acct_action.require_puzzle else None,
    )
    if refusal is not None:
        # A refused attempt (missing or bad proof-of-work) counts as a failure.
        # Otherwise a caller could sit at depth 3 forever and never reach the ban.
        await _count_failed_attempt(count_ip=False)
        return refusal

    try:
        result = await authenticate_user(
            db, payload, ip_address=ip,
            session_trust=challenge_trust or challenge_core.TRUST_VISUAL)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            await db.rollback()
            await _count_failed_attempt()
            if known_user_id is not None:
                left = await record_failed_password(db, known_user_id)
                if left is None:
                    raise _account_locked() from exc
                noun = "try" if left == 1 else "tries"
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail={"code": "invalid_password",
                            "message": f"Incorrect password. {left} {noun} left."},
                ) from exc
            if challenge_trust == challenge_core.TRUST_ACCESSIBLE:
                trust_log.info("trust_tier=%s result=fail reason=signin_rejected session=-",
                               challenge_core.TRUST_ACCESSIBLE)
        raise

    if use_redis:
        await login_attempt_limiter.clear(rate_key)
    else:
        await throttle.clear(db, id_key)
    if ip:
        await ip_blocker.record_success(db, ip)
    await maze_depth.clear_account_depth(rate_key)  # a success resets THIS account only
    if known_user_id is not None:
        await clear_login_failures(db, known_user_id)
    if challenge_trust == challenge_core.TRUST_ACCESSIBLE:
        # The session opened with trust tier "accessible": limited until a step-up.
        trust_log.info("trust_tier=%s result=pass session=%s", challenge_core.TRUST_ACCESSIBLE,
                       result.session_id)
    return result


@router.post("/session/step-up/request")
async def request_session_step_up(
    user: User = Depends(get_current_user),
    session_id: str = Depends(get_current_session_id),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Send an SMS code that lifts an accessible-path session to full trust.
    Needed before admin and payout routes; the visual check does not need it."""
    return await session_stepup.request_session_stepup(db, user, session_id)


@router.post("/session/step-up/verify")
async def verify_session_step_up(
    payload: SessionStepUpVerify,
    user: User = Depends(get_current_user),
    session_id: str = Depends(get_current_session_id),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await session_stepup.verify_session_stepup(db, user, session_id, payload.code)


@router.post("/pow-client-event", status_code=status.HTTP_204_NO_CONTENT)
async def pow_client_event(payload: PowClientEvent, request: Request) -> Response:
    """Record a proof-of-work solve timeout from the app. Always 204, so a probe learns nothing.
    Only the event fields are logged: the device id is hashed and the user agent is stripped of
    control characters. A report over the per-IP limit is dropped without a log line."""
    ip = request.client.host if request.client else "unknown"
    if await pow_event_limiter.allow(f"pow-event:{ip}", POW_EVENT_LIMIT_PER_MINUTE, 60):
        device = (
            hashlib.sha256(payload.device_id.encode()).hexdigest()[:16] if payload.device_id else "none"
        )
        agent = re.sub(r"[\x00-\x1f\x7f]", "", payload.user_agent or "")[:200]
        pow_log.warning(
            "event=%s purpose=%s difficulty=%s budget_ms=%s elapsed_ms=%s platform=%s device=%s ip=%s ua=%s",
            payload.event, payload.purpose, payload.difficulty, payload.budget_ms,
            payload.elapsed_ms, payload.platform, device, ip, agent,
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/pow-challenge", response_model=PowChallengeResponse)
async def pow_challenge(
    payload: PowChallengeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PowChallengeResponse:
    """Issue a proof-of-work challenge for a bootstrap auth attempt.

    Bootstrap-exempt like login itself (no key exists yet). Difficulty
    tiers by the identified account's risk score; a block-tier account
    or a rate-limited IP is refused issuance with the same generic 429
    shape as login lockout.
    """
    ip = request.client.host if request.client else ""
    try:
        issued = await issue_pow_challenge(
            db, payload.identifier, payload.identifier_type, ip, payload.country_code,
            purpose=payload.purpose, device_id=payload.device_id,
        )
    except PowRefused as refused:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please try again later.",
            headers={"Retry-After": str(refused.retry_after or 60)},
        ) from refused
    return PowChallengeResponse(**issued)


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
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PasswordResetResponse:
    refusal = await enforce_pow(
        request, db,
        user_id=await subject_for_identifier(
            db, payload.identifier, payload.identifier_type, payload.country_code
        ),
    )
    if refusal is not None:
        return refusal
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
    # The provider verifies identity and anti-bot checks, so no maze is applied
    # here (accepted decision). The IP rate controls still apply: an IP that
    # keeps presenting rejected tokens gets the same blocks and delays as login.
    too_many = HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many failed attempts. Please try again later.",
    )
    if ip and (await maze_depth.is_ip_banned(ip) or await ip_blocker.is_blocked(db, ip)):
        raise too_many
    ip_wait = maze_depth.ip_delay(await maze_depth.ip_depth(ip)) if ip else 0.0
    if ip_wait:
        await asyncio.sleep(ip_wait)
    try:
        result = await authenticate_oauth_user(db, payload, ip_address=ip)
    except HTTPException as exc:
        # Count only a rejected token (401) or an account-linking conflict (409).
        # Config errors (503) and missing age-gate data (422) are not attacks.
        if ip and exc.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_409_CONFLICT):
            await db.rollback()
            await maze_depth.record_ip_failure(ip)
            await ip_blocker.record_failed_attempt(db, ip)
        raise
    if ip:
        await ip_blocker.record_success(db, ip)
    return result


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    return await refresh_user_session(db, payload.refresh_token)


@router.get("/me/route-manifest")
async def route_manifest(request: Request, current_user: User = Depends(get_current_user)) -> dict:
    """Layer 4: short-lived tokens for the caller's routes at /api/r/{token}/..."""
    from app.core import route_tokens

    return route_tokens.manifest(route_tokens.get_registry(request.app))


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


@router.put("/me/push-tokens")
async def put_push_token(payload: PushTokenIn,
                         current_user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)) -> dict:
    """Register (or refresh) this device's Expo push token for notifications."""
    await register_push_token(db, current_user, payload.token, payload.platform, payload.device_id)
    return {"registered": True}


@router.delete("/me/push-tokens/{token}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_push_token(token: str,
                            current_user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)) -> Response:
    """Revoke one of the caller's tokens (device sign-out). Always 204."""
    await revoke_push_token(db, current_user, token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(payload: AccountDeleteIn,
                    current_user: User = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db)) -> Response:
    """Permanently delete the caller's account. Password-confirmed; personal
    data is hard-deleted, payment records are retained anonymized. This cannot
    be undone."""
    await delete_account(db, current_user, payload.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/avatar", response_model=UserOut)
async def post_avatar(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Set the caller's profile picture — the one gallery upload allowed.

    The image is re-encoded to a small JPEG with all EXIF stripped before
    storage (docs/IMAGE_UPLOAD_POLICY.md); any previous uploaded photo of the
    caller's is deleted.
    """
    data = await file.read(uploads.MAX_UPLOAD + 1)
    updated = await set_avatar_photo(db, current_user, content_type=file.content_type or "", data=data)
    return to_user_out(updated, await evaluate_entitlements(db, updated))


_AVATAR_KEY = re.compile(r"[a-f0-9]{48}")


@router.get("/avatars/{key}")
async def get_avatar(key: str) -> Response:
    """Serve an uploaded profile picture. Public, like a provider picture."""
    if not _AVATAR_KEY.fullmatch(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found.")
    data = uploads.load(key)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found.")
    return Response(data, media_type="image/jpeg", headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=86400"})


# ------------------------------------------------------- device attestation ----
# Genuine-device proofs for sensitive actions (docs/ATTESTATION_AND_SIGNING.md).
# Verification itself lives in app/core/attestation.py; every failure here is
# the same generic refusal, and unconfigured providers answer an honest 503
# (the age-provider pattern) so the app can degrade gracefully.


async def _refuse_attestation(db: AsyncSession, user_id, path: str) -> None:
    """Tarpit (delay + risk signal), then the one generic refusal.

    Every attestation failure — bad verdict, wrong identity, replay,
    emulator-claimed — takes this path so probing costs wall-clock time
    maze-style instead of returning a clean fast rejection to iterate
    against. The response body never changes.
    """
    await att.tarpit_delay(db, user_id, path=path)
    raise att.generic_refusal()


def _decode_b64(value: str) -> bytes:
    try:
        return base64.b64decode(value + "=" * (-len(value) % 4), validate=False)
    except (binascii.Error, ValueError):
        raise att.generic_refusal() from None


@router.get("/attestation/status")
async def attestation_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Honest state, like /age-assurance/status: what the server could verify
    right now, and which recent grants this user holds."""
    return {
        "required": get_settings().ATTESTATION_REQUIRED,
        "play_integrity_configured": att.play_integrity_configured(),
        "play_cert_pin_configured": att.play_cert_pin_configured(),
        "app_attest_configured": att.app_attest_configured(),
        "grants": await att.recent_grant_actions(db, current_user.id),
    }


@router.post("/attestation/play-integrity")
async def attest_play_integrity(
    payload: PlayIntegrityIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Verify a Play Integrity token bound to `action` and mint a grant."""
    if payload.emulator:
        await _refuse_attestation(db, current_user.id, "/auth/attestation/play-integrity")
    if not att.play_integrity_configured():
        raise att.not_configured()
    try:
        verdict = await att.verify_play_integrity(
            payload.token,
            expected_request_hash=att.attestation_request_hash(payload.action),
        )
    except att.AttestationError:
        await _refuse_attestation(db, current_user.id, "/auth/attestation/play-integrity")
    await att.upsert_attestation(
        db, user_id=current_user.id, platform="android", key_id=payload.device_id,
        app_package=verdict["package_name"],
    )
    expires = await att.issue_grant(db, current_user.id, "android", payload.action)
    return {"attested": True, "platform": "android", "action": payload.action,
            "expires_at": expires}


@router.post("/attestation/app-attest/challenge")
async def app_attest_challenge(
    payload: AppAttestChallengeIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Issue the single-use nonce an App Attest attestation/assertion signs."""
    if not att.app_attest_configured():
        raise att.not_configured()
    nonce = await att.issue_challenge(db, current_user.id, payload.action)
    return {"nonce": base64.b64encode(nonce).decode(),
            "expires_in_seconds": int(att.CHALLENGE_TTL.total_seconds())}


@router.post("/attestation/app-attest/attest")
async def app_attest_attest(
    payload: AppAttestAttestIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Register a new App Attest credential and mint the action's grant."""
    if payload.emulator:
        await _refuse_attestation(db, current_user.id, "/auth/attestation/app-attest/attest")
    if not att.app_attest_configured():
        raise att.not_configured()
    nonce = _decode_b64(payload.nonce)
    if not await att.consume_challenge(db, current_user.id, payload.action, nonce):
        await _refuse_attestation(db, current_user.id, "/auth/attestation/app-attest/attest")
    try:
        credential = att.verify_app_attest_attestation(
            _decode_b64(payload.attestation_object),
            challenge_nonce=nonce,
            app_id=get_settings().APP_ATTEST_APP_ID or "",
            root_ca_pem=att.root_ca_pem() or b"",
        )
    except att.AttestationError:
        await _refuse_attestation(db, current_user.id, "/auth/attestation/app-attest/attest")
    await att.upsert_attestation(
        db, user_id=current_user.id, platform="ios", key_id=credential["key_id"],
        public_key_pem=credential["public_key_pem"], counter=credential["counter"],
        app_package=get_settings().APP_ATTEST_APP_ID,
    )
    expires = await att.issue_grant(db, current_user.id, "ios", payload.action)
    return {"attested": True, "platform": "ios", "action": payload.action,
            "expires_at": expires, "key_id": credential["key_id"]}


@router.post("/attestation/app-attest/assert")
async def app_attest_assert(
    payload: AppAttestAssertIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Verify a per-action assertion from a registered credential."""
    if payload.emulator:
        await _refuse_attestation(db, current_user.id, "/auth/attestation/app-attest/assert")
    if not att.app_attest_configured():
        raise att.not_configured()
    row = await db.scalar(select(DeviceAttestation).where(
        DeviceAttestation.user_id == current_user.id,
        DeviceAttestation.key_id == payload.key_id,
        DeviceAttestation.platform == "ios",
    ))
    if row is None or not row.public_key_pem:
        await _refuse_attestation(db, current_user.id, "/auth/attestation/app-attest/assert")
    nonce = _decode_b64(payload.nonce)
    if not await att.consume_challenge(db, current_user.id, payload.action, nonce):
        await _refuse_attestation(db, current_user.id, "/auth/attestation/app-attest/assert")
    try:
        new_counter = att.verify_app_attest_assertion(
            _decode_b64(payload.assertion_object),
            expected_client_data_hash=att.grant_client_data_hash(payload.action, nonce),
            public_key_pem=row.public_key_pem,
            stored_counter=row.counter,
        )
    except att.AttestationError:
        await _refuse_attestation(db, current_user.id, "/auth/attestation/app-attest/assert")
    row.counter = new_counter
    row.last_attested_at = utc_now()
    await db.commit()
    expires = await att.issue_grant(db, current_user.id, "ios", payload.action)
    return {"attested": True, "platform": "ios", "action": payload.action,
            "expires_at": expires}


@router.get("/me/age-policy/status")
async def age_policy_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    consent_row = await latest_parental_consent(db, current_user.id)
    verified = consent_row is not None and consent_row.status == "verified"
    result = assess_age(
        current_user.date_of_birth,
        current_user.country_code,
        parental_consent_verified=verified,
    )
    return {
        "complete": current_user.date_of_birth is not None,
        "is_under_18": is_under_18(current_user.date_of_birth),
        **result.as_public_dict(),
        "country_code": current_user.country_code,
        "parental_consent_status": consent_row.status if consent_row else None,
        "age_verified": current_user.age_verified_at is not None,
    }


@router.post("/me/age-policy", response_model=UserOut)
async def set_age_policy(
    payload: AgePolicyFields,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    updated = await complete_age_policy(db, current_user, payload)
    return to_user_out(updated, await evaluate_entitlements(db, updated))


# ---------------------------------------------------------------------------
# Parental consent (teen side) + parent manage links + verification flow.
# The parent never needs an account: the manage token is the capability,
# and their ID check happens inside the provider's hosted flow.
# ---------------------------------------------------------------------------


@router.post("/me/parental-consent/request", status_code=status.HTTP_201_CREATED)
async def create_parental_consent_request(
    payload: ParentalConsentRequestIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Open a consent request; returns the manage token exactly once."""
    return await request_parental_consent(
        db,
        current_user,
        parent_name=payload.parent_name,
        parent_email=payload.parent_email,
    )


@router.get("/me/parental-consent")
async def get_my_parental_consent(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Latest consent state for this teen account (no token)."""
    row = await my_parental_consent(db, current_user)
    return {"consent": row, **assess_age(current_user.date_of_birth, current_user.country_code).as_public_dict()}


@router.post("/me/parental-consent/revoke")
async def revoke_my_parental_consent(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await revoke_parental_consent(db, current_user)


@router.get("/parental-consent/manage")
async def get_parental_consent_manage(token: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Parent-side view by capability token (from the teen's link)."""
    return await parental_consent_by_token(db, token)


@router.post("/parental-consent/manage/verify")
async def start_parental_verification_endpoint(
    payload: ParentalConsentManageIn, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    """Start the parent's ID-check session (503 until provider keys issue)."""
    return await start_parental_verification(db, payload.token)


@router.post("/parental-consent/manage/revoke")
async def revoke_parental_consent_manage_endpoint(
    payload: ParentalConsentManageIn, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    return await revoke_parental_consent_by_token(db, payload.token)


@router.post("/age-assurance/session")
async def create_age_verification_session(
    payload: AgeVerificationSessionIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Start a self age check (proves 18+). 503 while unconfigured."""
    return await start_self_verification(db, current_user)


@router.post("/age-assurance/callback")
async def age_verification_callback(
    payload: AgeVerificationCallbackIn,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Apply a finished provider outcome. The server re-fetches the result
    from the provider; only the session id comes from the caller."""
    return await complete_verification_callback(db, payload.provider_session_id)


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
