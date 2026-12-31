"""Invitation and storefront routes.

Three routers, not one, because they have three different callers and two of them have
different authentication:

* `owner_router` — `/businesses/{id}/invitations`, `/businesses/{id}/storefront`. The owner
  surfaces. The business-scoped ones resolve membership first, so a stranger probing a business
  UUID gets the same 404 the rest of the API gives, and only a *member* who is not the owner gets
  the 403 that says why.
* `invitee_router` — `/me/invitations*`. Signed in, no membership required: this is the screen a
  brand-new "Employee" signup lands on with zero businesses.
* `public_router` — `/invitations/{token}`. No authentication, reached from an SMS link before
  the person has an account. It resolves one high-entropy token into the shop's name, the
  inviter's name and the role on offer — and nothing else.
"""

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    BusinessContext,
    get_current_user,
    require_business_access,
    require_full_access,
)
from app.core.security_middleware import get_client_ip
from app.core.time import as_utc, utc_now
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.businesses.models import Business, Invitation, InvitationStatus
from app.modules.businesses.schemas import StorefrontOut, StorefrontUpdate
from app.modules.businesses.service import update_storefront
from app.modules.invitations import service
from app.modules.invitations.schemas import (
    InviteeBusinessOut,
    InviteeInvitationOut,
    InvitationAcceptResult,
    InvitationCodePreview,
    InvitationCodeSubmit,
    InvitationCreate,
    InvitationCreated,
    InvitationOut,
    PublicInvitationOut,
)
from app.modules.invitations.service import mask_contact

owner_router = APIRouter(
    prefix="/businesses/{business_id}",
    tags=["Invitations"],
    dependencies=[Depends(require_full_access)],
)
invitee_router = APIRouter(
    prefix="/me/invitations",
    tags=["Invitations"],
    dependencies=[Depends(get_current_user)],
)
public_router = APIRouter(prefix="/invitations", tags=["Invitations"])


def _invitation_out(
    invitation: Invitation, role_name: str | None, branch_name: str | None
) -> InvitationOut:
    return InvitationOut(
        id=invitation.id,
        business_id=invitation.business_id,
        channel=invitation.channel,
        contact=invitation.invitee_email or invitation.invitee_phone or "",
        role_id=invitation.role_id,
        role_name=role_name,
        permissions=list(invitation.permissions or []),
        branch_id=invitation.branch_id,
        branch_name=branch_name,
        status=InvitationStatus(invitation.status),
        message=invitation.message,
        expires_at=invitation.expires_at,
        is_expired=as_utc(invitation.expires_at) <= utc_now(),
        created_at=invitation.created_at,
        accepted_at=invitation.accepted_at,
        declined_at=invitation.declined_at,
        revoked_at=invitation.revoked_at,
    )


def _storefront_out(business: Business) -> StorefrontOut:
    return StorefrontOut(
        business_id=business.id,
        name=business.name,
        description=business.description,
        logo_url=business.logo_url,
        cover_image_url=business.cover_image_url,
        tagline=business.tagline,
        announcement=business.announcement,
        is_discoverable=business.is_discoverable,
        social_links=business.social_links,
        contact_phone=business.phone,
        contact_email=business.email,
        contact_whatsapp=business.contact_whatsapp,
        country_code=business.country_code,
        state=business.state,
        city=business.city,
        address=business.address,
        operating_hours=business.operating_hours,
        verification_status=business.verification_status,
        storefront_updated_at=business.storefront_updated_at,
        storefront_updated_by=business.storefront_updated_by,
    )


# ------------------------------------------------------------------ owner ----


@owner_router.post(
    "/invitations",
    response_model=InvitationCreated,
    status_code=status.HTTP_201_CREATED,
)
async def create_invitation(
    payload: InvitationCreate,
    ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvitationCreated:
    """Invite one contact into one role. Owner only, and the role must belong to this business."""
    invitation, token, role_name, delivered, delivery_error = await service.create_invitation(
        db, ctx, current_user, payload
    )
    base = _invitation_out(invitation, role_name, None)
    return InvitationCreated(
        **base.model_dump(),
        token=token,
        invite_url=None if invitation.channel == "code" else f"tradefair://invite/{token}",
        delivered=delivered,
        delivery_error=delivery_error,
    )


@owner_router.get("/invitations", response_model=list[InvitationOut])
async def list_invitations(
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
    db: AsyncSession = Depends(get_db),
) -> list[InvitationOut]:
    rows = await service.list_invitations(db, ctx.business.id, status_filter=status_filter)
    return [_invitation_out(inv, role_name, branch_name) for inv, role_name, branch_name in rows]


@owner_router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: str = Path(..., min_length=8, max_length=36),
    ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    invitation, _role_name, _branch_name = await service.get_business_invitation(
        db, ctx.business.id, invitation_id
    )
    await service.revoke_invitation(db, ctx, current_user, invitation)


# -------------------------------------------------------------- storefront ----


@owner_router.get("/storefront", response_model=StorefrontOut)
async def get_storefront(
    ctx: BusinessContext = Depends(require_business_access()),
) -> StorefrontOut:
    """Any member can read the shop's public face; it is what they are working behind."""
    return _storefront_out(ctx.business)


@owner_router.patch("/storefront", response_model=StorefrontOut)
async def patch_storefront(
    payload: StorefrontUpdate,
    ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StorefrontOut:
    business = await update_storefront(
        db,
        ctx.business,
        payload,
        actor=current_user,
        changed_fields=sorted(payload.model_dump(exclude_unset=True).keys()),
    )
    return _storefront_out(business)


# ---------------------------------------------------------------- invitee ----


@invitee_router.get("", response_model=list[InviteeInvitationOut])
async def my_invitations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[InviteeInvitationOut]:
    rows = await service.list_for_user(db, current_user)
    return [
        InviteeInvitationOut(
            id=inv.id,
            business=InviteeBusinessOut(
                id=business.id,
                name=business.name,
                logo_url=business.logo_url,
                city=business.city,
                country_code=business.country_code,
            ),
            inviter_name=inviter_name,
            role_name=role_name,
            permissions=list(inv.permissions or []),
            branch_name=branch_name,
            message=inv.message,
            channel=inv.channel,
            expires_at=inv.expires_at,
            status=InvitationStatus(inv.status),
        )
        for inv, role_name, business, inviter_name, branch_name in rows
    ]


# ------------------------------------------------------------------- codes ----


def _ip(request: Request) -> str | None:
    ip = get_client_ip(request)
    return None if ip == "unknown" else ip


@invitee_router.post("/code/preview", response_model=InvitationCodePreview)
async def preview_invitation_code(
    payload: InvitationCodeSubmit,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvitationCodePreview:
    """Show what a code offers. Creates nothing."""
    inv, role, business, inviter_name, branch_name = await service.preview_code(
        db, current_user, payload.code, _ip(request)
    )
    return InvitationCodePreview(
        business=InviteeBusinessOut.model_validate(business),
        inviter_name=inviter_name,
        role_name=role.name,
        permissions=sorted(role.permissions or []),
        branch_name=branch_name,
        message=inv.message,
        expires_at=inv.expires_at,
    )


@invitee_router.post("/code/accept", response_model=InvitationAcceptResult)
async def accept_invitation_code(
    payload: InvitationCodeSubmit,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvitationAcceptResult:
    result = await service.accept_code(db, current_user, payload.code, _ip(request))
    return InvitationAcceptResult(**result)


@invitee_router.post("/code/decline", status_code=status.HTTP_204_NO_CONTENT)
async def decline_invitation_code(
    payload: InvitationCodeSubmit,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await service.decline_code(db, current_user, payload.code, _ip(request))


@invitee_router.post("/{invitation_id}/accept", response_model=InvitationAcceptResult)
async def accept_invitation(
    invitation_id: str = Path(..., min_length=8, max_length=36),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvitationAcceptResult:
    result = await service.accept_invitation(db, current_user, invitation_id)
    return InvitationAcceptResult(**result)


@invitee_router.post("/{invitation_id}/decline", status_code=status.HTTP_204_NO_CONTENT)
async def decline_invitation(
    invitation_id: str = Path(..., min_length=8, max_length=36),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await service.decline_invitation(db, current_user, invitation_id)


# ------------------------------------------------------------------ public ----


@public_router.get("/{token}", response_model=PublicInvitationOut)
async def resolve_invitation(
    token: str = Path(..., min_length=16, max_length=128),
    db: AsyncSession = Depends(get_db),
) -> PublicInvitationOut:
    """The pre-auth landing page behind an invite link."""
    row = await service.resolve_token(db, token)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="That invite link is not recognised."
        )
    inv, role_name, business, inviter_name, branch_name = row
    return PublicInvitationOut(
        business=InviteeBusinessOut(
            id=business.id,
            name=business.name,
            logo_url=business.logo_url,
            city=business.city,
            country_code=business.country_code,
        ),
        inviter_name=inviter_name,
        role_name=role_name,
        permissions=list(inv.permissions or []),
        branch_name=branch_name,
        message=inv.message,
        expires_at=inv.expires_at,
        status=InvitationStatus(inv.status),
        contact_hint=mask_contact(inv.channel, inv.invitee_email or inv.invitee_phone or ""),
    )
