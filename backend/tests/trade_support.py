"""Shared setup for the trade tests.

Not named `test_*` so pytest does not collect it. The helpers here exist because
almost every trade test needs the same three things — an entitled user, a business,
and sometimes a second employee with a narrower role — and duplicating that across
four files is how a test suite ends up asserting a setup that no longer matches the
product.

`add_member` writes the role and membership rows directly. That is deliberate: the
employee-management API is a later stage, and until it exists the honest way to test
permission behaviour is to arrange the database the way an operator would.
"""

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.businesses.models import BusinessMembership, Role
from tests.conftest import complete_phone_verification

PASSWORD = "StrongPassword123"
SessionFactory = async_sessionmaker[AsyncSession]


async def register_verified(
    client: AsyncClient,
    *,
    phone: str,
    email: str,
    full_name: str = "Adaeze Okafor",
    country_code: str = "NG",
) -> dict:
    """Full access the way the product requires it: register, then verify by OTP."""
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "email": email,
            "full_name": full_name,
            "password": PASSWORD,
            "country_code": country_code,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    verified = await complete_phone_verification(
        client, data["access_token"], phone, country_code=country_code
    )
    assert verified["user"]["access_tier"] == "full", verified
    return verified


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def new_business(client: AsyncClient, token: str, name: str) -> dict:
    resp = await client.post(
        "/api/v1/businesses",
        headers=headers(token),
        json={
            "name": name,
            "category": "frozen_food",
            "operating_type": "both",
            "state": "Lagos",
            "city": "Ikeja",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def add_member(
    session_factory: SessionFactory,
    *,
    business_id: str,
    user_id: str,
    permissions: list[str],
    role_name: str = "Clerk",
) -> str:
    """Give a user a role inside a business and return the role id."""
    async with session_factory() as session:
        from sqlalchemy import select as _select

        # A business starts with system roles (Owner, Cashier); reuse rather than
        # collide, and overwrite the permissions this test actually cares about.
        role = await session.scalar(
            _select(Role).where(Role.business_id == business_id, Role.name == role_name)
        )
        if role is None:
            role = Role(business_id=business_id, name=role_name, permissions=list(permissions))
            session.add(role)
        else:
            role.permissions = list(permissions)
        await session.flush()
        membership = BusinessMembership(
            business_id=business_id,
            user_id=user_id,
            role_id=role.id,
            is_owner=False,
            is_active=True,
        )
        session.add(membership)
        await session.commit()
        return role.id


async def branch_id_for(session_factory: SessionFactory, business_id: str) -> str:
    from sqlalchemy import select

    from app.modules.businesses.models import Branch

    async with session_factory() as session:
        branch = await session.scalar(
            select(Branch).where(Branch.business_id == business_id).order_by(
                Branch.is_headquarters.desc()
            )
        )
        assert branch is not None
        return branch.id


async def seed_product(
    client: AsyncClient, token: str, business_id: str, *, name: str, price: int,
    cost: int | None = None, unit: str = "pc", sku: str | None = None,
    reorder_level: float | None = None, track_stock: bool = True,
) -> dict:
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/products",
        headers=headers(token),
        json={
            "name": name,
            "unit": unit,
            "sku": sku,
            "sale_price_minor": price,
            "cost_price_minor": cost,
            "reorder_level": reorder_level,
            "track_stock": track_stock,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def receive(
    client: AsyncClient, token: str, business_id: str, lines: list[dict],
    note: str = "delivery",
) -> dict:
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive",
        headers=headers(token),
        json={"lines": lines, "note": note},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()
