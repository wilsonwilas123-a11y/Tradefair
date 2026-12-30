from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Header, HTTPException, Path, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.entitlements import evaluate as evaluate_entitlements
from app.core.security import decode_token
from app.core.time import utc_now
from app.core.rate_limit import login_attempt_limiter
from app.db.session import get_db
from app.modules.auth.models import User, UserSession
from app.modules.businesses.models import Business, BusinessMembership, Invitation

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class BusinessContext:
    business: Business
    membership: BusinessMembership
    permissions: set[str]

    @property
    def branch_pin(self) -> str | None:
        """The branch this actor is confined to, or None for business-wide access.

        `business_memberships.branch_id` has always been stored and returned; nothing
        read it for enforcement, which is the defect this property starts. An owner is
        business-wide by definition (`create_business()` gives them `branch_id=None`),
        and a member pinned to a stall sees that stall — permissions say *what* they may
        do, the pin says *where*. A manager who legitimately needs every branch is a
        member with `branch_id=None`.
        """
        if self.membership.is_owner:
            return None
        return self.membership.branch_id

    def scope_branch(self, requested: str | None) -> str | None:
        """The branch a request may touch, honouring the caller's pin.

        Unpinned actors get what they asked for, including None (the whole business).
        A pinned actor who names no branch is defaulted to their own — otherwise every
        unscoped list would silently read the company, and the default is what the pin
        means. Naming someone else's branch is refused.
        """
        pin = self.branch_pin
        if pin is None:
            return requested
        if requested in (None, pin):
            return pin
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="That branch is outside your assignment.",
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        claims = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
        ) from exc

    if claims.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
        )

    user_id = claims.get("sub")
    session_id = claims.get("sid")
    if not isinstance(user_id, str) or not isinstance(session_id, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed access token.",
        )

    session = await db.scalar(select(UserSession).where(UserSession.id == session_id))
    if session is None or session.user_id != user_id or session.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked or does not exist.",
        )

    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        from datetime import timezone
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired.",
        )

    user = await db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )
    return user


async def get_current_session_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    try:
        claims = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
        ) from exc
    session_id = claims.get("sid")
    if not isinstance(session_id, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed access token.",
        )
    return session_id


async def require_full_access(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Full access, decided from the database on every request.

    The token's ``scope`` claim is deliberately ignored here: it is display
    metadata the client can carry around stale or forged. A user who accepted
    tracking consent, holds an admin grant, or subscribes to a plan carrying
    ``platform:full_access`` passes; an account that never consented does not.
    """
    decision = await evaluate_entitlements(db, current_user)
    if not decision.is_full:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "message": "Accept tracking consent or upgrade to continue.",
                "reasons": list(decision.reasons),
                "tier": decision.tier,
            },
        )
    return current_user


async def require_workspace_access(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Full access, or a seat in *this* business claimed with an owner's code.

    Code onboarding has to work with no SMS provider, so the employee may have no
    verified phone. The owner vouched by handing them the code; that opens this
    one workspace and nothing else. Permissions and branch scope still apply.
    """
    business_id = request.path_params.get("business_id")
    if business_id:
        seat = await db.scalar(
            select(BusinessMembership.id)
            .join(
                Invitation,
                (Invitation.business_id == BusinessMembership.business_id)
                & (Invitation.accepted_user_id == BusinessMembership.user_id),
            )
            .where(
                BusinessMembership.business_id == business_id,
                BusinessMembership.user_id == current_user.id,
                BusinessMembership.is_active.is_(True),
                Invitation.channel == "code",
                Invitation.status == "accepted",
            )
            .limit(1)
        )
        if seat is not None:
            return current_user
    elif request.method == "GET" and request.url.path.rstrip("/").endswith("/businesses"):
        # "Which businesses am I in?" only ever lists the caller's own seats.
        if await db.scalar(
            select(Invitation.id).where(
                Invitation.accepted_user_id == current_user.id,
                Invitation.channel == "code",
                Invitation.status == "accepted",
            ).limit(1)
        ):
            return current_user
    return await require_full_access(current_user, db)


def require_feature(feature: str) -> Callable[..., User]:
    """Gate one capability on a subscription/entitlement, not on the tier.

    Used for premium-but-not-full-access features, so an international subscriber
    gets exactly what was purchased and nothing more.
    """

    async def _dependency(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        decision = await evaluate_entitlements(db, current_user)
        if not decision.allows(feature):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "message": f"This feature requires an active plan: {feature}",
                    "feature": feature,
                    "reasons": list(decision.reasons),
                    "tier": decision.tier,
                },
            )
        return current_user

    return _dependency


async def require_admin_identity(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return current_user


# Admin tiers (users.admin_role, operator-assigned) whose holders must have
# TOTP enrolled before any admin route answers. Enrollment itself stays
# reachable via require_admin_enrollment_access.
ADMIN_MFA_MANDATORY_ROLES = frozenset({"superadmin", "finance"})


async def _verify_admin_second_factor(
    db: AsyncSession,
    current_user: User,
    x_tradefair_totp: str | None,
    x_tradefair_admin_challenge: str | None,
) -> bool:
    """Challenge-token shortcut, else TOTP verification (with lockout
    bookkeeping). Unenrolled admins pass here — mandatory-role gating lives
    in require_admin, enrollment access in require_admin_enrollment_access."""
    from app.modules.admin.service import verify_admin_challenge_token, verify_admin_totp

    if current_user.admin_totp_enabled:
        totp_limit_key = f"admin_totp_access:{current_user.id}"
        if await login_attempt_limiter.is_locked(totp_limit_key):
            retry_after = await login_attempt_limiter.retry_after(totp_limit_key)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many invalid administrator 2FA codes.",
                headers={"Retry-After": str(retry_after)},
            )
    if (
        x_tradefair_admin_challenge
        and verify_admin_challenge_token(current_user.id, x_tradefair_admin_challenge)
    ):
        return True
    if not await verify_admin_totp(db, current_user, x_tradefair_totp):
        if current_user.admin_totp_enabled and x_tradefair_totp:
            await login_attempt_limiter.record_failure(
                f"admin_totp_access:{current_user.id}"
            )
        return False
    if current_user.admin_totp_enabled:
        await login_attempt_limiter.clear(f"admin_totp_access:{current_user.id}")
    return True


async def require_admin(
    current_user: User = Depends(require_admin_identity),
    x_tradefair_totp: str | None = Header(default=None),
    x_tradefair_admin_challenge: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Platform administrator. ``is_admin`` is set by an operator in the database,
    never by an API payload — it is absent from every request schema.

    Holders of a mandatory-MFA role must have TOTP enrolled; the gate runs
    before the challenge-token shortcut so a challenge can never substitute
    for enrollment."""
    if current_user.admin_role in ADMIN_MFA_MANDATORY_ROLES and not current_user.admin_totp_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Two-factor authentication enrollment is required for this administrator role.",
        )
    if not await _verify_admin_second_factor(db, current_user, x_tradefair_totp, x_tradefair_admin_challenge):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A valid X-TradeFair-TOTP code is required.",
        )
    return current_user


async def require_admin_enrollment_access(
    current_user: User = Depends(require_admin_identity),
    x_tradefair_totp: str | None = Header(default=None),
    x_tradefair_admin_challenge: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Gate for the 2FA setup/verify endpoints: already-enrolled admins must
    still prove their second factor (a stolen session cannot reset TOTP),
    while unenrolled admins — including mandatory-role holders who have not
    enrolled yet — pass through so enrollment remains reachable."""
    if not current_user.admin_totp_enabled:
        return current_user
    if not await _verify_admin_second_factor(db, current_user, x_tradefair_totp, x_tradefair_admin_challenge):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A valid X-TradeFair-TOTP code is required.",
        )
    return current_user

def require_business_access(
    permission: str | None = None,
    *,
    owner_only: bool = False,
) -> Callable[..., BusinessContext]:
    async def _dependency(
        business_id: str = Path(...),
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> BusinessContext:
        business = await db.scalar(
            select(Business).where(
                Business.id == business_id,
                Business.is_active.is_(True),
            )
        )
        if business is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Business not found.",
            )

        membership = await db.scalar(
            select(BusinessMembership)
            .options(selectinload(BusinessMembership.role))
            .where(
                BusinessMembership.business_id == business_id,
                BusinessMembership.user_id == current_user.id,
                BusinessMembership.is_active.is_(True),
            )
        )
        if membership is None:
            # Same 404 as a missing business: reveal neither existence
            # nor ownership to outsiders probing UUIDs.
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Business not found.",
            )

        perms: set[str] = set(membership.role.permissions or [])
        if owner_only and not membership.is_owner:
            # Not `business:manage`: the owner surfaces (the shop's public identity, who gets
            # invited) are about who the business *is*, and a permission a manager can be given
            # is the wrong key for them. The refusal says so, because "missing permission: None"
            # would be a lie and a dead end for whoever is reading the app's error.
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the business owner can change this.",
            )
        if permission is not None and not membership.is_owner and permission not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {permission}",
            )

        return BusinessContext(
            business=business,
            membership=membership,
            permissions=perms,
        )

    return _dependency


#: Session tiers that pass the ADMIN gate (require_trusted_session) without a step-up.
#: "accessible" (text-question sign-in) must step up first. "oauth_delegated" passes:
#: the provider has done identity, and payouts are still gated separately below.
#: See docs/ACCESSIBILITY_CHALLENGE.md.
TRUSTED_SESSION_TIERS = ("visual", "oauth_delegated", "stepped_up")
#: The fully stepped-up tier. A session reaches it only through the SMS step-up,
#: whatever tier it signed in with.
STEPPED_UP_SESSION_TIERS = ("stepped_up",)
STEP_UP_REQUIRED_HEADER = {"X-Step-Up-Required": "sms"}
_STEP_UP_MESSAGE = "Confirm your identity with the code sent to your phone to continue."


def _step_up_refusal() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=_STEP_UP_MESSAGE,
        headers=STEP_UP_REQUIRED_HEADER,
    )


async def require_trusted_session(
    user: User = Depends(get_current_user),
    session_id: str = Depends(get_current_session_id),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Admin and payout routes: the session's trust tier is read from the database,
    never from the token. A session that signed in through the accessible path must
    complete the SMS step-up (POST /auth/session/step-up/*) first. Fails closed: a
    missing or unknown tier is refused."""
    tier = await db.scalar(select(UserSession.trust_level).where(UserSession.id == session_id))
    if tier in TRUSTED_SESSION_TIERS:
        return user
    raise _step_up_refusal()


async def require_payout_step_up(
    user: User = Depends(get_current_user),
    session_id: str = Depends(get_current_session_id),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Payout and fund-moving routes: EVERY session tier must complete the SMS step-up.

    Unlike the admin gate this is not a tier list of "trusted" tiers: visual and OAuth
    sessions are refused too, until POST /auth/session/step-up/verify moves the session
    to "stepped_up". Read from the database, never from the token. Fails closed.
    """
    tier = await db.scalar(select(UserSession.trust_level).where(UserSession.id == session_id))
    if tier in STEPPED_UP_SESSION_TIERS:
        return user
    raise _step_up_refusal()
