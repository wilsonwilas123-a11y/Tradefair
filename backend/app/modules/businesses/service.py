import secrets
import string

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import User
from app.modules.businesses.models import (
    ALL_PERMISSIONS,
    Branch,
    Business,
    BusinessMembership,
    Role,
)
from app.core.country_defaults import defaults_for_country, normalise_country
from app.core.time import utc_now
from app.modules.trade.common import write_audit
from app.modules.businesses.schemas import (
    BranchCreate,
    BusinessCreate,
    BusinessUpdate,
    OnboardingStatusOut,
    StorefrontUpdate,
)

_SELLER_CODE_ALPHABET = string.ascii_uppercase + string.digits


async def _generate_unique_seller_code(db: AsyncSession) -> str:
    for _ in range(10):
        suffix = "".join(secrets.choice(_SELLER_CODE_ALPHABET) for _ in range(8))
        candidate = f"TF-{suffix}"
        exists = await db.scalar(select(Business.id).where(Business.seller_code == candidate))
        if exists is None:
            return candidate
    raise RuntimeError("Failed to generate a unique seller_code after 10 attempts.")


async def create_business(
    db: AsyncSession,
    owner: User,
    payload: BusinessCreate,
) -> Business:
    seller_code = await _generate_unique_seller_code(db)
    country = normalise_country(payload.country_code or owner.country_code)
    default_currency, default_timezone = defaults_for_country(country)
    business = Business(
        owner_id=owner.id,
        seller_code=seller_code,
        name=payload.name.strip(),
        category=payload.category.strip(),
        operating_type=payload.operating_type.value,
        description=payload.description,
        country_code=country,
        currency=(payload.currency or default_currency).upper(),
        timezone=payload.timezone or default_timezone,
        state=payload.state,
        city=payload.city,
        address=payload.address,
        phone=payload.phone or owner.phone,
        email=payload.email or owner.email,
        operating_hours=payload.operating_hours,
        bank_names=payload.bank_names,
        has_employees=payload.has_employees,
        employees_have_phones=payload.employees_have_phones,
        has_multiple_branches=payload.has_multiple_branches,
        uses_existing_software=payload.uses_existing_software,
        existing_software_name=payload.existing_software_name,
        shop_position=payload.shop_position.value if payload.shop_position else None,
        market_name=payload.market_name,
        street_name=payload.street_name,
        line_block=payload.line_block,
        location_lat=payload.location_lat,
        location_lng=payload.location_lng,
        location_address=(payload.location_address or "").strip() or None,
    )
    db.add(business)
    await db.flush()

    hq_branch = Branch(
        business_id=business.id,
        name="Main Branch",
        is_headquarters=True,
        country_code=business.country_code,
        state=business.state,
        city=business.city,
        address=business.address,
        phone=business.phone,
        operating_hours=business.operating_hours,
    )
    owner_role = Role(
        business_id=business.id,
        name="Owner",
        is_system=True,
        permissions=list(ALL_PERMISSIONS),
    )
    staff_role = Role(
        business_id=business.id,
        name="Cashier",
        is_system=True,
        permissions=["sales:create", "sales:read", "inventory:read", "customers:read"],
    )
    db.add_all([hq_branch, owner_role, staff_role])
    await db.flush()

    membership = BusinessMembership(
        business_id=business.id,
        user_id=owner.id,
        branch_id=None,
        role_id=owner_role.id,
        is_owner=True,
        is_active=True,
    )
    db.add(membership)
    await db.commit()
    await db.refresh(business)
    return business


async def list_user_businesses(db: AsyncSession, user_id: str) -> list[Business]:
    result = await db.scalars(
        select(Business)
        .join(BusinessMembership, BusinessMembership.business_id == Business.id)
        .where(
            BusinessMembership.user_id == user_id,
            BusinessMembership.is_active.is_(True),
            Business.is_active.is_(True),
        )
        .order_by(Business.created_at.desc())
    )
    return list(result.all())


async def set_business_location(db: AsyncSession, business: Business, *, lat: float,
                                  lng: float, formatted_address: str) -> Business:
    """Save the shop pin: where a rider collects. Captured by the Maps picker
    and stored verbatim; reused at booking time without re-geocoding."""
    business.location_lat = lat
    business.location_lng = lng
    business.location_address = formatted_address
    await db.commit()
    await db.refresh(business)
    return business


async def update_business(
    db: AsyncSession,
    business: Business,
    payload: BusinessUpdate,
) -> Business:
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field in ("operating_type", "shop_position") and value is not None:
            setattr(business, field, value.value)
        else:
            setattr(business, field, value)
    await db.commit()
    await db.refresh(business)
    return business


async def list_branches(db: AsyncSession, business_id: str) -> list[Branch]:
    result = await db.scalars(
        select(Branch)
        .where(Branch.business_id == business_id, Branch.is_active.is_(True))
        .order_by(Branch.is_headquarters.desc(), Branch.created_at.asc())
    )
    return list(result.all())


async def create_branch(
    db: AsyncSession,
    business: Business,
    payload: BranchCreate,
) -> Branch:
    branch = Branch(
        business_id=business.id,
        name=payload.name.strip(),
        is_headquarters=False,
        country_code=(payload.country_code or business.country_code).upper(),
        state=payload.state,
        city=payload.city,
        address=payload.address,
        phone=payload.phone,
        operating_hours=payload.operating_hours,
    )
    if not business.has_multiple_branches:
        business.has_multiple_branches = True
    db.add(branch)
    await db.commit()
    await db.refresh(branch)
    return branch


def compute_onboarding_status(business: Business) -> OnboardingStatusOut:
    checks: list[tuple[str, bool]] = [
        ("basic_profile", bool(business.name and business.category and business.operating_type)),
        ("location", bool(business.state and business.city)),
        ("description", bool(business.description)),
        ("contact_info", bool(business.phone)),
        ("operating_hours", bool(business.operating_hours)),
        ("banks_configured", bool(business.bank_names)),
        ("verification_submitted", business.verification_status in ("pending", "verified")),
    ]
    completed = [step for step, done in checks if done]
    remaining = [step for step, done in checks if not done]
    pct = int(round((len(completed) / len(checks)) * 100))
    return OnboardingStatusOut(
        business_id=business.id,
        completed_steps=completed,
        remaining_steps=remaining,
        completion_percentage=pct,
    )


async def update_storefront(
    db: AsyncSession,
    business: Business,
    payload: "StorefrontUpdate",
    *,
    actor: User,
    changed_fields: list[str],
) -> Business:
    """Write the shop's public identity. Owner-only is enforced at the route.

    `contact_phone` / `contact_email` are the storefront names for the underlying `phone` /
    `email` columns: buyers see them as the shop's contact, and there is no second, private
    pair of columns to keep them separate from.

    `changed_fields` arrives from the caller rather than being recomputed here, because the
    audit row should record what the *request* asked for, including a field set back to null —
    which `exclude_unset` knows and a diff against the live row would not.
    """
    updates = payload.model_dump(exclude_unset=True)
    if "contact_phone" in updates:
        business.phone = updates.pop("contact_phone")
    if "contact_email" in updates:
        business.email = updates.pop("contact_email")
    for field, value in updates.items():
        setattr(business, field, value)
    business.storefront_updated_at = utc_now()
    business.storefront_updated_by = actor.id
    # The trail is the answer to "who renamed the shop", and `storefront_updated_by` alone is not
    # enough: it records only the last writer, with no history and no before/after.
    await write_audit(
        db,
        business_id=business.id,
        entity_type="business",
        entity_id=business.id,
        action="storefront.update",
        actor=actor,
        detail={"fields": sorted(changed_fields)},
    )
    await db.commit()
    await db.refresh(business)
    return business
