"""Shared throttling, invitation codes, expense branch ids, reset delivery."""

import asyncio
import logging

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core import throttle
from app.core.config import get_settings
from app.core.security_middleware import ip_blocker
from app.core.time import utc_now
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.modules.businesses.models import BusinessMembership, Invitation
from tests.trade_support import headers, new_business, register_verified


# ------------------------------------------------------------------ throttle ----


@pytest.fixture
async def two_instances(tmp_path):
    """Two independent engines on one database, standing in for two processes."""
    url = f"sqlite+aiosqlite:///{tmp_path / 'shared.db'}"
    engines = [create_async_engine(url, connect_args={"timeout": 30}) for _ in range(2)]
    async with engines[0].begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield [async_sessionmaker(e, expire_on_commit=False) for e in engines]
    for e in engines:
        await e.dispose()


async def test_attempts_and_blocks_expire(two_instances, monkeypatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr(throttle.time, "time", lambda: clock[0])
    async with two_instances[0]() as db:
        for _ in range(9):
            assert not await ip_blocker.record_failed_attempt(db, "1.2.3.4")
        clock[0] += 301
        assert not await ip_blocker.record_failed_attempt(db, "1.2.3.4")
        for _ in range(9):
            blocked = await ip_blocker.record_failed_attempt(db, "1.2.3.4")
        assert blocked and await ip_blocker.is_blocked(db, "1.2.3.4")
        clock[0] += 3601
        assert not await ip_blocker.is_blocked(db, "1.2.3.4")


async def test_concurrent_failures_are_all_counted_across_instances(two_instances) -> None:
    async def fail(factory):
        async with factory() as db:
            await ip_blocker.record_failed_attempt(db, "5.6.7.8")

    await asyncio.gather(*(fail(two_instances[i % 2]) for i in range(10)))
    for factory in two_instances:
        async with factory() as db:
            assert await ip_blocker.is_blocked(db, "5.6.7.8")


def _db_override(factory):
    async def override():
        async with factory() as session:
            yield session

    return override


async def test_login_lockout_applies_to_a_second_app_instance(two_instances) -> None:
    clients = []
    for factory in two_instances:
        app = create_app()

        app.dependency_overrides[get_db] = _db_override(factory)
        clients.append(AsyncClient(transport=ASGITransport(app=app), base_url="http://t"))
    body = {"phone_or_email": "nobody@e.ng", "password": "Wrong-pass-1"}
    for _ in range(get_settings().LOGIN_MAX_FAILED_ATTEMPTS):
        assert (await clients[0].post("/api/v1/auth/login", json=body)).status_code == 401
    assert (await clients[1].post("/api/v1/auth/login", json=body)).status_code == 429
    for c in clients:
        await c.aclose()


# ----------------------------------------------------------- invitation codes ----


async def _setup(client):
    owner = await register_verified(client, phone="08035001101", email="o@e.ng", full_name="Bola")
    worker = await register_verified(client, phone="08035001102", email="w@e.ng", full_name="Tunde")
    business = await new_business(client, owner["access_token"], "Mama Bola")
    base = f"/api/v1/businesses/{business['id']}"
    roles = (await client.get(f"{base}/roles", headers=headers(owner["access_token"]))).json()
    role = next(r for r in roles if r["name"] == "Cashier")
    return owner, worker, base, role["id"]


async def _code(client, owner, base, role_id):
    res = await client.post(
        f"{base}/invitations", headers=headers(owner["access_token"]), json={"role_id": role_id, "by_code": True}
    )
    assert res.status_code == 201, res.text
    assert res.json()["channel"] == "code" and res.json()["invite_url"] is None
    return res.json()


async def _submit(client, who, action, code):
    return await client.post(
        f"/api/v1/me/invitations/code/{action}",
        headers=headers(who["access_token"]),
        json={"code": code},
    )


async def test_code_previews_then_accepts_once(client, session_factory, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    owner, worker, base, role_id = await _setup(client)
    code = (await _code(client, owner, base, role_id))["token"]
    async with session_factory() as db:
        assert (await db.scalar(select(Invitation))).token_hash != code.replace("-", "")

    shown = await _submit(client, worker, "preview", code.lower())
    assert shown.status_code == 200, shown.text
    assert shown.json()["role_name"] == "Cashier" and shown.json()["permissions"]
    async with session_factory() as db:
        assert len((await db.scalars(select(BusinessMembership))).all()) == 1  # owner only

    assert (await _submit(client, worker, "accept", code)).status_code == 200
    again = await _submit(client, owner, "accept", code)
    assert again.status_code == 400 and "already been used" in again.json()["detail"]
    assert code not in caplog.text and code.replace("-", "") not in caplog.text


async def test_revoked_expired_declined_and_unknown_codes(client, session_factory) -> None:
    owner, worker, base, role_id = await _setup(client)

    revoked = await _code(client, owner, base, role_id)
    await client.delete(f"{base}/invitations/{revoked['id']}", headers=headers(owner["access_token"]))
    assert "revoked" in (await _submit(client, worker, "accept", revoked["token"])).json()["detail"]

    expired = await _code(client, owner, base, role_id)
    async with session_factory() as db:
        row = await db.scalar(select(Invitation).where(Invitation.id == expired["id"]))
        row.expires_at = utc_now()
        await db.commit()
    assert "expired" in (await _submit(client, worker, "preview", expired["token"])).json()["detail"]

    declined = await _code(client, owner, base, role_id)
    assert (await _submit(client, worker, "decline", declined["token"])).status_code == 204
    assert (await _submit(client, worker, "accept", declined["token"])).status_code == 400
    assert (await _submit(client, worker, "preview", "AAAA-BBBB-CCCC")).status_code == 400


async def test_guessing_codes_is_rate_limited(client) -> None:
    owner, worker, base, role_id = await _setup(client)
    good = (await _code(client, owner, base, role_id))["token"]
    for _ in range(5):
        assert (await _submit(client, worker, "preview", "AAAA-BBBB-CCCC")).status_code == 400
    assert (await _submit(client, worker, "preview", good)).status_code == 429


# --------------------------------------------- expenses and business records ----


async def test_expense_branch_id_and_cross_branch_refusal(client, session_factory) -> None:
    owner, worker, base, _ = await _setup(client)
    auth = headers(owner["access_token"])
    branches = []
    for name in ("North", "South"):
        res = await client.post(f"{base}/branches", headers=auth, json={"name": name})
        assert res.status_code == 201, res.text
        branches.append(res.json()["id"])
    ids = []
    for branch in branches:
        res = await client.post(
            f"{base}/expenses", headers=auth,
            json={"category": "rent", "amount_minor": 100, "branch_id": branch},
        )
        assert res.status_code == 201, res.text
        assert res.json()["branch_id"] == branch
        ids.append(res.json()["id"])

    role = await client.post(
        f"{base}/roles", headers=auth,
        json={"name": "Bookkeeper", "permissions": ["financials:read", "expenses:manage"]},
    )
    assert role.status_code == 201, role.text
    res = await client.post(
        f"{base}/invitations", headers=auth,
        json={"role_id": role.json()["id"], "branch_id": branches[0], "by_code": True},
    )
    assert (await _submit(client, worker, "accept", res.json()["token"])).status_code == 200
    mine = headers(worker["access_token"])
    listed = await client.get(f"{base}/expenses", headers=mine)
    assert listed.status_code == 200, listed.text
    assert [e["branch_id"] for e in listed.json()] == [branches[0]]
    # A forged filter cannot widen the server-side scope.
    forged = await client.get(f"{base}/expenses?branch_id={branches[1]}", headers=mine)
    assert [e["branch_id"] for e in forged.json()] == [branches[0]]
    assert (await client.post(f"{base}/expenses/{ids[1]}/void", headers=mine,
                              json={"reason": "not mine"})).status_code == 404


async def test_business_wide_records_do_not_cross_businesses(client) -> None:
    a = await register_verified(client, phone="08035002201", email="a@e.ng", full_name="Ada")
    b = await register_verified(client, phone="08035002202", email="b@e.ng", full_name="Ben")
    ba = await new_business(client, a["access_token"], "A Stores")
    bb = await new_business(client, b["access_token"], "B Stores")
    for kind in ("customers", "suppliers", "products", "bills"):
        res = await client.get(
            f"/api/v1/businesses/{ba['id']}/{kind}", headers=headers(b["access_token"])
        )
        assert res.status_code == 404, (kind, res.status_code)
    for kind in ("customers", "suppliers"):
        made = await client.post(
            f"/api/v1/businesses/{ba['id']}/{kind}", headers=headers(a["access_token"]),
            json={"name": f"Only A {kind}"},
        )
        assert made.status_code == 201, made.text
        other = await client.get(
            f"/api/v1/businesses/{bb['id']}/{kind}", headers=headers(b["access_token"])
        )
        assert other.status_code == 200 and "Only A" not in other.text


# ------------------------------------------------------------- password reset ----


@pytest.mark.parametrize("identifier,kind", [("r@e.ng", "email"), ("08035003301", "phone")])
async def test_undeliverable_reset_in_production_fails_without_a_token(
    client, monkeypatch, caplog, identifier, kind
) -> None:
    await register_verified(client, phone="08035003301", email="r@e.ng", full_name="Remi")
    settings = get_settings()
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "SMS_PROVIDER_URL", None)
    monkeypatch.setattr(settings, "SMS_PROVIDER_API_KEY", None)
    caplog.set_level(logging.DEBUG)
    res = await client.post(
        "/api/v1/auth/password/reset",
        json={"identifier": identifier, "identifier_type": kind},
    )
    assert res.status_code == 503, res.text
    assert "reset_token" not in res.text
    assert "eyJ" not in caplog.text  # no JWT anywhere in the logs


async def test_code_joined_staff_without_a_verified_phone_open_only_that_workspace(client) -> None:
    owner, _worker, base, role_id = await _setup(client)
    other = await register_verified(client, phone="08035001109", email="x@e.ng", full_name="Xavier")
    other_business = await new_business(client, other["access_token"], "Other Shop")
    res = await client.post(
        "/api/v1/auth/register",
        json={"phone": "08035001110", "email": "new@e.ng", "full_name": "New Hire",
              "password": "Str0ngPassw0rd!23", "date_of_birth": "1990-01-01",
              "terms_accepted": True, "privacy_accepted": True},
    )
    assert res.status_code == 201, res.text
    hire = res.json()
    mine = headers(hire["access_token"])
    assert (await client.get(f"{base}/products", headers=mine)).status_code == 403
    code = (await _code(client, owner, base, role_id))["token"]
    assert (await _submit(client, hire, "accept", code)).status_code == 200
    assert (await client.get(f"{base}/products", headers=mine)).status_code == 200
    elsewhere = await client.get(f"/api/v1/businesses/{other_business['id']}/products", headers=mine)
    assert elsewhere.status_code == 403

async def test_code_joined_staff_can_list_their_businesses(client) -> None:
    owner, _worker, base, role_id = await _setup(client)
    res = await client.post(
        "/api/v1/auth/register",
        json={"phone": "08035001120", "email": "n2@e.ng", "full_name": "Second Hire",
              "password": "Str0ngPassw0rd!23", "date_of_birth": "1990-01-01",
              "terms_accepted": True, "privacy_accepted": True},
    )
    hire = res.json()
    assert (await client.get("/api/v1/businesses", headers=headers(hire["access_token"]))).status_code == 403
    code = (await _code(client, owner, base, role_id))["token"]
    assert (await _submit(client, hire, "accept", code)).status_code == 200
    listed = await client.get("/api/v1/businesses", headers=headers(hire["access_token"]))
    assert listed.status_code == 200 and len(listed.json()) == 1


async def test_reset_code_is_short_enough_to_type(client) -> None:
    await register_verified(client, phone="08035003350", email="s@e.ng", full_name="Sade")
    res = await client.post("/api/v1/auth/password/reset",
                            json={"identifier": "s@e.ng", "identifier_type": "email"})
    assert len(res.json()["reset_token"]) == 14
