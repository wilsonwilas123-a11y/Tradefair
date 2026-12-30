"""Shared setup for the trade tests.

Not named `test_*` so pytest does not collect it. The helpers here exist because
almost every trade test needs the same three things — an entitled user, a business,
and sometimes a second employee with a narrower role — and duplicating that across
four files is how a test suite ends up asserting a setup that no longer matches the
product.

`add_member` writes the role and membership rows directly, so a test about the gates on the
trade endpoints does not have to depend on the staff-management endpoints working. What it
will not do is edit a role that already exists — see its docstring.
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
    """Full access the way the product requires it: register, verify by OTP, consent to tracking."""
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "email": email,
            "full_name": full_name,
            "password": PASSWORD,
            "country_code": country_code,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    verified = await complete_phone_verification(
        client, data["access_token"], phone, country_code=country_code
    )
    # Phone verification alone no longer unlocks features — tracking consent does.
    consented = await client.post(
        "/api/v1/auth/me/tracking-consent",
        headers=headers(verified["access_token"]),
        json={"granted": True},
    )
    assert consented.status_code == 200, consented.text
    assert consented.json()["entitlements"]["access_tier"] == "full", consented.text
    # Payout routes need the SMS step-up on every session tier. Trade tests exercise the
    # payout flows themselves, so they start from a stepped-up session; the gate's own
    # refusals are asserted in tests/test_payout_step_up.py.
    await step_up_session(client, verified["access_token"])
    return verified


async def step_up_session(client: AsyncClient, token: str) -> None:
    """Complete the real SMS step-up on this session (request, then verify with the code)."""
    import re
    from unittest.mock import patch

    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    with patch("app.modules.auth.session_stepup.send_sms", fake_sms):
        requested = await client.post("/api/v1/auth/session/step-up/request", headers=headers(token))
    assert requested.status_code == 200, requested.text
    code = re.search(r"code (\d{6})", sent[-1]).group(1)
    ok = await client.post("/api/v1/auth/session/step-up/verify", headers=headers(token),
                           json={"code": code})
    assert ok.status_code == 200, ok.text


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
    permissions: list[str] | None = None,
    role_name: str = "Clerk",
) -> str:
    """Give a user a role inside a business and return the role id.

    It never changes a role that already exists. `roles` is unique on
    `(business_id, name)` and the two rows `create_business()` ships (Owner, Cashier) are
    the definition of what those roles mean, so silently overwriting their permissions to
    stage a case — which is what the previous version of this helper did — made a "cashier
    cannot read the books" test assert against a role the test itself had edited. The result
    was green either way, and proved nothing.

    `permissions=None` means *use the role called `role_name` exactly as it exists*: the only
    honest way to exercise the built-in Cashier. A list means *a custom role with exactly
    these*, and the call fails rather than quietly reusing a same-named role whose
    permissions differ.
    """
    from sqlalchemy import select as _select

    wanted = sorted(set(permissions)) if permissions is not None else None

    async with session_factory() as session:
        role = await session.scalar(
            _select(Role).where(Role.business_id == business_id, Role.name == role_name)
        )
        if role is None:
            if wanted is None:
                raise AssertionError(
                    f"business {business_id} has no role called {role_name!r}; pass "
                    "permissions= to create a custom one"
                )
            role = Role(
                business_id=business_id, name=role_name, permissions=wanted, is_system=False
            )
            session.add(role)
            # The membership references role.id, and a pending row has none until it is
            # flushed. Without this the insert fails NOT NULL on business_memberships.role_id.
            await session.flush()
        elif wanted is not None and sorted(role.permissions or []) != wanted:
            hint = (
                "it is a built-in role, so change the test instead of the role"
                if role.is_system
                else "pick a distinct role_name"
            )
            raise AssertionError(
                f"role {role_name!r} already has permissions "
                f"{sorted(role.permissions or [])}, not {wanted}; this helper will not "
                f"rewrite a role — {hint}"
            )

        existing = await session.scalar(
            _select(BusinessMembership).where(
                BusinessMembership.business_id == business_id,
                BusinessMembership.user_id == user_id,
            )
        )
        if existing is not None:
            # (business_id, user_id) is unique: re-attach rather than violate it.
            existing.role_id = role.id
            existing.is_active = True
            membership = existing
        else:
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
    category: str | None = None,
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
            **({"category": category} if category else {}),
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
