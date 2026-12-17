"""Two differences between `accept_invitation` and `accept_code`.

Both are written as the behaviour the contact-invitation path already has, so a failure here is a
divergence between two routes that grant the same thing, not an invention of a new requirement.

1. A code accepted by a *deactivated* ex-employee reinstates the membership — and must not wipe the
   branch the seat was pinned to. `accept_invitation` writes `invitation.branch_id or
   membership.branch_id`; the code route assigns `invitation.branch_id` outright, and codes are
   usually created without a branch.
2. Accepting the same code twice *by the person it was issued to* is a client retry, not an attack.
   The contact route returns the existing membership with `already_member: true`; the code route
   refuses with 400 and charges the attempt to the throttle, so five retries of a request that
   actually succeeded lock the user out of their own join for 15 minutes.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.modules.businesses.models import BusinessMembership, Invitation
from tests.trade_support import headers, new_business, register_verified

OWNER = ("08034008101", "code-o@e.ng")
WORKER = ("08034008102", "code-w@e.ng")

PERMS = [
    "sales:create", "sales:read", "sales:edit", "sales:delete", "financials:read",
    "inventory:read", "inventory:manage", "stock_transfers:approve", "customers:read",
    "customers:manage", "suppliers:read", "suppliers:manage", "expenses:manage",
    "employees:read", "employees:manage", "roles:manage", "business:manage",
]


async def _setup(client: AsyncClient) -> tuple[dict, dict, str, str, str]:
    owner = await register_verified(client, phone=OWNER[0], email=OWNER[1], full_name="Code Owner")
    business = await new_business(client, owner["access_token"], "Code Shop")
    roles = await client.get(
        f"/api/v1/businesses/{business['id']}/roles", headers=headers(owner["access_token"])
    )
    role_id = roles.json()[0]["id"]
    branches = await client.get(
        f"/api/v1/businesses/{business['id']}/branches", headers=headers(owner["access_token"])
    )
    branch_id = branches.json()[0]["id"]
    worker = await register_verified(client, phone=WORKER[0], email=WORKER[1], full_name="Code Worker")
    return owner, worker, business["id"], role_id, branch_id


async def _code(client: AsyncClient, owner: dict, business_id: str, role_id: str) -> str:
    res = await client.post(
        f"/api/v1/businesses/{business_id}/invitations",
        headers=headers(owner["access_token"]),
        json={"role_id": role_id, "by_code": True},
    )
    assert res.status_code == 201, res.text
    return res.json()["token"]


async def _fire_membership(
    session_factory, business_id: str, user_id: str, branch_id: str, role_id: str
) -> str:
    """A previously-activated, now-deactivated seat, pinned to a branch."""
    async with session_factory() as session:
        row = BusinessMembership(
            business_id=business_id, user_id=user_id, role_id=role_id, is_owner=False,
            is_active=False, branch_id=branch_id,
        )
        session.add(row)
        await session.commit()
        return row.id


async def test_reaccepting_my_own_code_is_not_a_failure(client: AsyncClient) -> None:
    """A retried POST is the same person, and they are already in."""
    owner, worker, business_id, role_id, _branch = await _setup(client)
    code = await _code(client, owner, business_id, role_id)

    first = await client.post(
        "/api/v1/me/invitations/code/accept",
        headers=headers(worker["access_token"]),
        json={"code": code},
    )
    assert first.status_code == 200, first.text
    membership_id = first.json()["membership_id"]

    retry = await client.post(
        "/api/v1/me/invitations/code/accept",
        headers=headers(worker["access_token"]),
        json={"code": code},
    )
    assert retry.status_code == 200, (
        f"a retry of a join that already worked should not read as a failure: "
        f"{retry.status_code} {retry.text[:160]}"
    )
    assert retry.json()["already_member"] is True
    assert retry.json()["membership_id"] == membership_id


async def test_five_retries_do_not_lock_the_user_out(client: AsyncClient) -> None:
    """The idempotent answer must not charge the guessing throttle."""
    owner, worker, business_id, role_id, _branch = await _setup(client)
    code = await _code(client, owner, business_id, role_id)
    await client.post(
        "/api/v1/me/invitations/code/accept",
        headers=headers(worker["access_token"]),
        json={"code": code},
    )
    for _ in range(6):
        res = await client.post(
            "/api/v1/me/invitations/code/accept",
            headers=headers(worker["access_token"]),
            json={"code": code},
        )
        assert res.status_code != 429, "successful joins are not guessing attempts"


async def test_a_code_without_a_branch_keeps_the_seat_on_its_branch(
    client: AsyncClient, session_factory
) -> None:
    owner, worker, business_id, role_id, branch_id = await _setup(client)
    await _fire_membership(
        session_factory, business_id, worker["user"]["id"], branch_id, role_id
    )
    code = await _code(client, owner, business_id, role_id)

    res = await client.post(
        "/api/v1/me/invitations/code/accept",
        headers=headers(worker["access_token"]),
        json={"code": code},
    )
    assert res.status_code == 200, res.text

    async with session_factory() as session:
        row = await session.scalar(
            select(BusinessMembership).where(
                BusinessMembership.business_id == business_id,
                BusinessMembership.user_id == worker["user"]["id"],
            )
        )
        assert row is not None and row.is_active is True
        assert row.branch_id == branch_id, (
            "the reinstated seat lost the branch it was pinned to; /sales is scoped by branch, "
            "so this silently moves the employee's sales to unscoped"
        )
