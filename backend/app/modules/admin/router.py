from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    ADMIN_MFA_MANDATORY_ROLES, require_admin, require_admin_enrollment_access, require_admin_identity,
    require_trusted_session,
)
from app.db.session import get_db
from app.modules.admin import service
from app.modules.admin.schemas import (
    AdminAuditOut,
    AdminDashboardOut,
    AdminTwoFactorSetupOut,
    AdminTwoFactorChallengeOut,
    AdminTwoFactorVerifyIn,
    FeatureSwitchOut,
    FeatureSwitchUpdate,
    MazeBlockOut,
    PayoutUnfreezeIn,
    SecurityEventOut,
)
from app.modules.auth.models import User
from app.modules.auth.service import admin_verify_parental_consent
from app.modules.payments import service as payments_service

router = APIRouter(prefix="/admin", tags=["Administration"],
                   # Every admin route needs a full-trust session (see deps.require_trusted_session).
                   dependencies=[Depends(require_trusted_session)])


@router.get("/dashboard", response_model=AdminDashboardOut)
async def get_dashboard(
    _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> AdminDashboardOut:
    return AdminDashboardOut(**await service.dashboard(db))


@router.get("/switches", response_model=list[FeatureSwitchOut])
async def get_switches(
    _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> list[FeatureSwitchOut]:
    return [FeatureSwitchOut.model_validate(row) for row in await service.list_switches(db)]


@router.get("/switches/{key}", response_model=FeatureSwitchOut)
async def get_switch(
    key: str, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> FeatureSwitchOut:
    return FeatureSwitchOut.model_validate(await service.get_switch(db, key))


@router.patch("/switches/{key}", response_model=FeatureSwitchOut)
async def patch_switch(
    key: str,
    payload: FeatureSwitchUpdate,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> FeatureSwitchOut:
    return FeatureSwitchOut.model_validate(
        await service.update_switch(db, actor, key, payload.enabled)
    )


@router.get("/audit", response_model=list[AdminAuditOut])
async def get_audit(
    actor_id: str | None = None,
    action: str | None = Query(default=None, min_length=1, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[AdminAuditOut]:
    rows = await service.list_audit(db, actor_id=actor_id, action=action, limit=limit)
    return [AdminAuditOut.model_validate(row) for row in rows]


@router.get("/security-events", response_model=list[SecurityEventOut])
async def get_security_events(
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(require_admin_identity),
    db: AsyncSession = Depends(get_db),
) -> list[SecurityEventOut]:
    """Requests the signing checker flagged (bad/absent/replayed signature).

    Admin-only and server-side: flagged traffic is never echoed to the
    device beyond the generic 401. Rows older than
    ``ADMIN_LOG_RETENTION_HOURS`` (24 h by default) are swept automatically.
    """
    rows = await service.list_security_events(db, limit=limit)
    return [SecurityEventOut.model_validate(row) for row in rows]


@router.post("/parental-consents/{consent_id}/verify")
async def verify_parental_consent_manual(
    consent_id: str,
    actor: User = Depends(require_admin_identity),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Manual-review path: an admin who has seen the parent's ID marks the
    consent verified (recorded as ``manual_review``). This is the operable
    route while no provider keys are issued — never a silent shortcut."""
    return await admin_verify_parental_consent(db, consent_id, actor=actor)


@router.post("/2fa/setup", response_model=AdminTwoFactorSetupOut)
async def setup_two_factor(
    response: Response,
    actor: User = Depends(require_admin_enrollment_access),
    db: AsyncSession = Depends(get_db),
) -> AdminTwoFactorSetupOut:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return AdminTwoFactorSetupOut(**await service.begin_two_factor(db, actor))


@router.post("/2fa/verify", status_code=status.HTTP_204_NO_CONTENT)
async def verify_two_factor(
    payload: AdminTwoFactorVerifyIn,
    actor: User = Depends(require_admin_enrollment_access),
    db: AsyncSession = Depends(get_db),
) -> None:
    await service.confirm_two_factor(db, actor, payload.code)


@router.post("/2fa/challenge", response_model=AdminTwoFactorChallengeOut)
async def challenge_two_factor(
    payload: AdminTwoFactorVerifyIn,
    actor: User = Depends(require_admin_identity),
    db: AsyncSession = Depends(get_db),
) -> AdminTwoFactorChallengeOut:
    challenge, expires_in = await service.create_admin_challenge(db, actor, payload.code)
    return AdminTwoFactorChallengeOut(challenge=challenge, expires_in=expires_in)


@router.post("/2fa/disable", status_code=status.HTTP_204_NO_CONTENT)
async def disable_two_factor(
    payload: AdminTwoFactorVerifyIn,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    # require_admin verifies the header as the active access challenge; the body
    # code is independently consumed to protect the security-setting mutation.
    if actor.admin_role in ADMIN_MFA_MANDATORY_ROLES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Two-factor authentication is mandatory for this administrator role and cannot be disabled.")
    await service.disable_two_factor(db, actor, payload.code)


@router.get("/maze/blocks", response_model=list[MazeBlockOut])
async def get_maze_blocks(
    _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> list[MazeBlockOut]:
    """Active honeytoken auto-blocks (maze Step 3) awaiting manual review."""
    return [MazeBlockOut.model_validate(row) for row in await service.list_maze_blocks(db)]


@router.post("/maze/blocks/{block_id}/unblock", response_model=MazeBlockOut)
async def unblock_maze_block(
    block_id: str,
    actor: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> MazeBlockOut:
    """Clear one auto-block (the until-unblocked escalation release)."""
    return MazeBlockOut.model_validate(
        await service.unblock_maze_block(db, actor, block_id))


@router.post("/businesses/{business_id}/payout-unfreeze")
async def unfreeze_business_payout(business_id: str, payload: PayoutUnfreezeIn,
                                   actor: User = Depends(require_admin),
                                   db: AsyncSession = Depends(get_db)) -> dict:
    """Support unfreeze after an owner compromise report. Activating a pending
    payout change inside its hold requires override_hold plus the reference
    of a logged, approved exception; the action is audit-logged either way."""
    return await payments_service.admin_unfreeze_payout(
        db, actor, business_id, reason=payload.reason,
        activate_pending=payload.activate_pending, override_hold=payload.override_hold,
        exception_reference=payload.exception_reference)
