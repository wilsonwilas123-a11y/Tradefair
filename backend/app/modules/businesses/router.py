from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    BusinessContext,
    get_current_user,
    require_business_access,
    require_full_access,
)
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.businesses.schemas import (
    BranchCreate,
    BranchOut,
    BusinessCreate,
    BusinessOut,
    BusinessUpdate,
    OnboardingStatusOut,
)
from app.modules.businesses.service import (
    compute_onboarding_status,
    create_branch,
    create_business,
    list_branches,
    list_user_businesses,
    update_business,
)

router = APIRouter(
    prefix="/businesses",
    tags=["Businesses"],
    dependencies=[Depends(require_full_access)],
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


@router.patch("/{business_id}", response_model=BusinessOut)
async def patch_business(
    payload: BusinessUpdate,
    ctx: BusinessContext = Depends(require_business_access("business:manage")),
    db: AsyncSession = Depends(get_db),
) -> BusinessOut:
    updated = await update_business(db, ctx.business, payload)
    return BusinessOut.model_validate(updated)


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
