from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    BusinessContext,
    get_current_user,
    require_business_access,
    require_workspace_access,
)
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.auth.schemas import SavedLocationIn, SavedLocationOut
from app.modules.businesses.schemas import (
    BranchCreate,
    BranchOut,
    BusinessCreate,
    BusinessAccessOut,
    BusinessOut,
    BusinessUpdate,
    EmployeeCreate,
    EmployeeDeactivateRequest,
    EmployeeOut,
    EmployeeUpdate,
    OnboardingStatusOut,
    RoleCreate,
    RoleOut,
    RoleUpdate,
)
from app.modules.businesses.staff import (
    _grants,
    add_employee,
    create_role,
    delete_role,
    get_employee,
    list_employees,
    list_roles,
    set_employee_active,
    update_employee,
    update_role,
)
from app.modules.businesses.service import (
    compute_onboarding_status,
    create_branch,
    create_business,
    list_branches,
    list_user_businesses,
    set_business_location,
    update_business,
)

router = APIRouter(
    prefix="/businesses",
    tags=["Businesses"],
    dependencies=[Depends(require_workspace_access)],
)


@router.post("", response_model=BusinessOut, status_code=status.HTTP_201_CREATED)
async def create_new_business(
    payload: BusinessCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BusinessOut:
    business = await create_business(db, current_user, payload)
    return BusinessOut.model_validate(business)


@router.get("", response_model=list[BusinessOut])
async def get_my_businesses(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[BusinessOut]:
    businesses = await list_user_businesses(db, current_user.id)
    return [BusinessOut.model_validate(b) for b in businesses]


@router.get("/{business_id}", response_model=BusinessOut)
async def get_business_detail(
    ctx: BusinessContext = Depends(require_business_access()),
) -> BusinessOut:
    return BusinessOut.model_validate(ctx.business)


@router.get("/{business_id}/access", response_model=BusinessAccessOut)
async def get_my_access(ctx: BusinessContext = Depends(require_business_access())) -> BusinessAccessOut:
    """Who the caller is inside this business, decided here rather than inferred by the client.

    Read-only, membership-gated, and deliberately the *only* way to ask this: it returns the resolved
    permission set (so an owner sees the whole registry, matching what the gates actually enforce), the
    branch the caller is pinned to, and the shop's timezone so "today" is the shop's day.

    The AI assistant service is the first consumer. It must be able to refuse a question because the token
    behind it has no `financials:read`, instead of forwarding the request and paraphrasing a 403.
    """
    membership = ctx.membership
    return BusinessAccessOut(
        business_id=ctx.business.id,
        business_name=ctx.business.name,
        user_id=membership.user_id,
        role_name=membership.role.name if membership.role else "Member",
        is_owner=membership.is_owner,
        permissions=sorted(_grants(ctx)),
        branch_id=membership.branch_id,
        branch_pin=ctx.branch_pin,
        timezone=ctx.business.timezone,
    )

@router.patch("/{business_id}", response_model=BusinessOut)
async def patch_business(
    payload: BusinessUpdate,
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    db: AsyncSession = Depends(get_db),
) -> BusinessOut:
    updated = await update_business(db, ctx.business, payload)
    return BusinessOut.model_validate(updated)


@router.put("/{business_id}/location", response_model=SavedLocationOut)
async def put_business_location(
    payload: SavedLocationIn,
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    db: AsyncSession = Depends(get_db),
) -> SavedLocationOut:
    """Save (or move) the shop pin riders collect from.

    The pin is resolved by the Maps picker on the device and stored verbatim;
    booking reuses it directly. Same guard as PATCH /businesses/{id}: the
    shop's site is part of the operating record, not its public identity.
    """
    updated = await set_business_location(
        db, ctx.business, lat=payload.lat, lng=payload.lng,
        formatted_address=payload.formatted_address,
    )
    return SavedLocationOut(
        lat=updated.location_lat, lng=updated.location_lng,
        formatted_address=updated.location_address or "",
    )


@router.get("/{business_id}/onboarding", response_model=OnboardingStatusOut)
async def get_onboarding_status(
    ctx: BusinessContext = Depends(require_business_access()),
) -> OnboardingStatusOut:
    return compute_onboarding_status(ctx.business)


@router.get("/{business_id}/branches", response_model=list[BranchOut])
async def get_business_branches(
    ctx: BusinessContext = Depends(require_business_access()),
    db: AsyncSession = Depends(get_db),
) -> list[BranchOut]:
    branches = await list_branches(db, ctx.business.id)
    pin = ctx.branch_pin
    if pin is not None:
        # Not a secrets question — branch ids are the handle every scoped endpoint takes
        # as a parameter, so handing a pinned actor the full list hands them the map of
        # what to try.
        branches = [b for b in branches if b.id == pin]
    return [BranchOut.model_validate(b) for b in branches]


@router.post(
    "/{business_id}/branches",
    response_model=BranchOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_business_branch(
    payload: BranchCreate,
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    db: AsyncSession = Depends(get_db),
) -> BranchOut:
    branch = await create_branch(db, ctx.business, payload)
    return BranchOut.model_validate(branch)


# Mobile-friendly endpoint for quick business setup
@router.post("/setup", response_model=BusinessOut, status_code=status.HTTP_201_CREATED)
async def mobile_business_setup(
    payload: BusinessCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BusinessOut:
    """
    Mobile-optimized business setup endpoint for onboarding flow.
    Creates a business with minimal required fields.
    """
    business = await create_business(db, current_user, payload)
    return BusinessOut.model_validate(business)


# ------------------------------------------------------------------ staff ----
#
# Reads require `employees:read`, writes `employees:manage`, role edits `roles:manage`. The
# owner bypasses the permission check in `require_business_access`, so this is the shape an
# owner has without being granted anything; everyone else sees these as ordinary permissions
# they can be given or withheld. See app/modules/businesses/staff.py for the rules these
# routes enforce.


@router.get("/{business_id}/employees", response_model=list[EmployeeOut])
async def list_business_employees(
    ctx: BusinessContext = Depends(require_business_access("employees:read")),
    db: AsyncSession = Depends(get_db),
    include_inactive: bool = True,
) -> list[EmployeeOut]:
    rows = await list_employees(
        db, ctx.business.id, include_inactive=include_inactive, branch_id=ctx.branch_pin
    )
    return [EmployeeOut.model_validate(r) for r in rows]


@router.post(
    "/{business_id}/employees",
    response_model=EmployeeOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_business_employee(
    payload: EmployeeCreate,
    current_user: User = Depends(get_current_user),
    ctx: BusinessContext = Depends(require_business_access("employees:manage")),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    row = await add_employee(db, ctx, current_user, payload.model_dump(exclude_unset=True))
    return EmployeeOut.model_validate(row)


@router.get("/{business_id}/employees/{membership_id}", response_model=EmployeeOut)
async def get_business_employee(
    membership_id: str,
    ctx: BusinessContext = Depends(require_business_access("employees:read")),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    return EmployeeOut.model_validate(await get_employee(db, ctx.business.id, membership_id))


@router.patch("/{business_id}/employees/{membership_id}", response_model=EmployeeOut)
async def update_business_employee(
    membership_id: str,
    payload: EmployeeUpdate,
    current_user: User = Depends(get_current_user),
    ctx: BusinessContext = Depends(require_business_access("employees:manage")),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    row = await update_employee(
        db, ctx, membership_id, current_user, payload.model_dump(exclude_unset=True)
    )
    return EmployeeOut.model_validate(row)


@router.post("/{business_id}/employees/{membership_id}/deactivate", response_model=EmployeeOut)
async def deactivate_business_employee(
    membership_id: str,
    payload: EmployeeDeactivateRequest | None = None,
    current_user: User = Depends(get_current_user),
    ctx: BusinessContext = Depends(require_business_access("employees:manage")),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    row = await set_employee_active(
        db,
        ctx,
        membership_id,
        current_user,
        active=False,
        reason=payload.reason if payload else None,
    )
    return EmployeeOut.model_validate(row)


@router.post("/{business_id}/employees/{membership_id}/restore", response_model=EmployeeOut)
async def restore_business_employee(
    membership_id: str,
    current_user: User = Depends(get_current_user),
    ctx: BusinessContext = Depends(require_business_access("employees:manage")),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    row = await set_employee_active(
        db, ctx, membership_id, current_user, active=True, reason=None
    )
    return EmployeeOut.model_validate(row)


@router.get("/{business_id}/roles", response_model=list[RoleOut])
async def list_business_roles(
    ctx: BusinessContext = Depends(require_business_access("employees:read")),
    db: AsyncSession = Depends(get_db),
) -> list[RoleOut]:
    return [RoleOut.model_validate(r) for r in await list_roles(db, ctx.business.id)]


@router.post(
    "/{business_id}/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED
)
async def create_business_role(
    payload: RoleCreate,
    current_user: User = Depends(get_current_user),
    ctx: BusinessContext = Depends(require_business_access("roles:manage")),
    db: AsyncSession = Depends(get_db),
) -> RoleOut:
    row = await create_role(db, ctx, current_user, payload.model_dump(exclude_unset=True))
    return RoleOut.model_validate(row)


@router.patch("/{business_id}/roles/{role_id}", response_model=RoleOut)
async def update_business_role(
    role_id: str,
    payload: RoleUpdate,
    current_user: User = Depends(get_current_user),
    ctx: BusinessContext = Depends(require_business_access("roles:manage")),
    db: AsyncSession = Depends(get_db),
) -> RoleOut:
    row = await update_role(
        db, ctx, role_id, current_user, payload.model_dump(exclude_unset=True)
    )
    return RoleOut.model_validate(row)


@router.delete("/{business_id}/roles/{role_id}")
async def delete_business_role(
    role_id: str,
    current_user: User = Depends(get_current_user),
    ctx: BusinessContext = Depends(require_business_access("roles:manage")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await delete_role(db, ctx, role_id, current_user)
