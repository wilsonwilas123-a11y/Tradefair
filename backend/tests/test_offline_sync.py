"""Offline sync Stage 6: the pull half — a cursor-paginated change feed.

The push half already shipped (see docs/OFFLINE_SCOPE.md): sales,
expenses, bills and orders are `client_reference`-idempotent, so the
app's outbox can replay queued writes safely. What a second device —
or the same device after a week away — still could not do was ask
"what changed since I last looked?" without re-downloading every
list. `GET /businesses/{id}/sync/changes` is that question, over the
two append-only ledgers (`audit_events`, `stock_movements`).

Pinned here:
- the feed reports stock and sale changes, oldest first, and a
  consumed cursor never re-delivers;
- limit=2 paging walks both streams with no gaps and no repeats,
  and `has_more`/`next_cursor` round-trip losslessly;
- rows sharing one `created_at` are not skipped (the cursor's id
  tie-break) — the silent-data-loss case for timestamp-only cursors;
- a malformed cursor is a 422, never a guessed position;
- tenancy/permissions: stranger 404, member without
  `financials:read` 403, branch-pinned member sees only their
  branch's movements;
- the push-half contract for expenses (409 + existing id, no
  duplicate row) — sales and bills retries are already pinned in
  test_trade_sales.py / test_trade_defects.py.
"""

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.businesses.models import ALL_PERMISSIONS
from app.modules.trade import sync as sync_service
from app.modules.trade.models import AuditEvent, Expense
from tests.trade_support import (
    add_member,
    headers,
    new_business,
    receive,
    register_verified,
    seed_product,
)

SessionFactory = async_sessionmaker[AsyncSession]


async def _setup(client: AsyncClient, phone: str = "08031230001"):
    owner = await register_verified(
        client, phone=phone, email=f"sync{phone[-4:]}@example.com", full_name="Sync Owner"
    )
    business = await new_business(client, owner["access_token"], "Sync Shop")
    return business["id"], owner["access_token"], headers(owner["access_token"])


async def _stocked(client, token, business_id, *, quantity=20):
    product = await seed_product(
        client, token, business_id, name="Rice 50kg", price=4500000, cost=3800000
    )
    await receive(client, token, business_id, [
        {"product_id": product["id"], "quantity": quantity, "unit_price_minor": 3800000}
    ])
    return product


async def _changes(client, auth, business_id, **params):
    resp = await client.get(
        f"/api/v1/businesses/{business_id}/sync/changes", headers=auth, params=params or None
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _sell(client, auth, business_id, product_id, quantity=1):
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={"lines": [{"product_id": product_id, "quantity": quantity}]},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ------------------------------------------------------------------ the feed ----


async def test_empty_feed_roundtrips_its_cursor(client: AsyncClient) -> None:
    business_id, _token, auth = await _setup(client)
    first = await _changes(client, auth, business_id)
    assert first["audit_events"] == [] and first["stock_movements"] == []
    assert first["has_more"] is False
    assert first["next_cursor"]

    again = await _changes(client, auth, business_id, cursor=first["next_cursor"])
    assert again["audit_events"] == [] and again["stock_movements"] == []
    assert again["has_more"] is False


async def test_feed_reports_stock_and_sale_changes_once(client: AsyncClient) -> None:
    business_id, token, auth = await _setup(client)
    product = await _stocked(client, token, business_id)
    sale = await _sell(client, auth, business_id, product["id"], quantity=2)

    page = await _changes(client, auth, business_id)
    kinds = [m["kind"] for m in page["stock_movements"]]
    assert "purchase_in" in kinds and "sale_out" in kinds
    assert all(m["branch_id"] for m in page["stock_movements"])
    assert sale["id"] in {e["entity_id"] for e in page["audit_events"]}

    # Oldest first in both streams — the order a device applies them in.
    for stream in ("audit_events", "stock_movements"):
        stamps = [row["created_at"] for row in page[stream]]
        assert stamps == sorted(stamps), stream

    # The consumed cursor never re-delivers.
    rest = await _changes(client, auth, business_id, cursor=page["next_cursor"])
    assert rest["audit_events"] == [] and rest["stock_movements"] == []
    assert rest["has_more"] is False


async def test_pagination_walks_both_streams_without_gaps_or_repeats(
    client: AsyncClient,
) -> None:
    business_id, token, auth = await _setup(client)
    product = await _stocked(client, token, business_id)
    for _ in range(3):
        await _sell(client, auth, business_id, product["id"])
    await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=auth,
        json={"category": "transport", "amount_minor": 50000, "client_reference": "fuel-1"},
    )

    full = await _changes(client, auth, business_id, limit=500)
    assert full["has_more"] is False

    audit_ids: list[str] = []
    movement_ids: list[str] = []
    cursor: str | None = None
    for _ in range(30):
        params = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = await _changes(client, auth, business_id, **params)
        audit_ids.extend(e["id"] for e in page["audit_events"])
        movement_ids.extend(m["id"] for m in page["stock_movements"])
        if not page["has_more"]:
            break
        cursor = page["next_cursor"]
    else:  # pragma: no cover - the loop guard is the assertion
        raise AssertionError("pagination never terminated")

    assert audit_ids == [e["id"] for e in full["audit_events"]]
    assert movement_ids == [m["id"] for m in full["stock_movements"]]
    assert len(audit_ids) == len(set(audit_ids))
    assert len(movement_ids) == len(set(movement_ids))


async def test_rows_sharing_one_timestamp_are_not_skipped(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The cursor's id tie-break: three events, one instant, limit 2.

    A timestamp-only cursor (`created_at > T`) would return the first
    two rows, advance to T, and silently lose the third forever.
    """
    business_id, _token, _auth = await _setup(client, phone="08031230002")
    stamp = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    ids = [
        "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        "cccccccc-cccc-cccc-cccc-cccccccccccc",
    ]
    async with session_factory() as db:
        for row_id in ids:
            db.add(AuditEvent(
                id=row_id, business_id=business_id, entity_type="sale",
                entity_id=row_id, action="created", created_at=stamp,
            ))
        await db.commit()

    async with session_factory() as db:
        page1 = await sync_service.list_changes(db, business_id=business_id, limit=2)
        assert [r.id for r in page1["audit_events"]] == ids[:2]
        assert page1["has_more"] is True
        page2 = await sync_service.list_changes(
            db, business_id=business_id, cursor=page1["next_cursor"], limit=2)
        assert [r.id for r in page2["audit_events"]] == ids[2:]
        assert page2["has_more"] is False
        page3 = await sync_service.list_changes(
            db, business_id=business_id, cursor=page2["next_cursor"], limit=2)
        assert page3["audit_events"] == []


async def test_malformed_cursor_is_a_422_not_a_guess(client: AsyncClient) -> None:
    business_id, _token, auth = await _setup(client, phone="08031230003")
    for bad in ("garbage!!!", "aGVsbG8"):  # not base64-JSON; base64 of "hello"
        resp = await client.get(
            f"/api/v1/businesses/{business_id}/sync/changes",
            headers=auth, params={"cursor": bad},
        )
        assert resp.status_code == 422, (bad, resp.text)
        assert "cursor" in resp.json()["detail"].lower()


# ------------------------------------------------------- tenancy & permissions ----


async def test_stranger_gets_404_and_cashier_gets_403(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, _token, auth = await _setup(client, phone="08031230004")
    stranger = await register_verified(
        client, phone="08031230005", email="sync-stranger@example.com"
    )
    resp = await client.get(
        f"/api/v1/businesses/{business_id}/sync/changes",
        headers=headers(stranger["access_token"]),
    )
    assert resp.status_code == 404, resp.text  # tenancy: existence itself is not confirmed

    # The built-in Cashier role (sales/stock reads, no financials:read)
    # is a member — so this is a permission refusal, not a 404.
    cashier = await register_verified(
        client, phone="08031230006", email="sync-cashier@example.com"
    )
    await add_member(
        session_factory, business_id=business_id,
        user_id=cashier["user"]["id"], role_name="Cashier",
    )
    resp = await client.get(
        f"/api/v1/businesses/{business_id}/sync/changes",
        headers=headers(cashier["access_token"]),
    )
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"] == "Missing required permission: financials:read"


async def test_branch_pinned_member_sees_only_own_branch_movements(
    client: AsyncClient,
) -> None:
    business_id, token, auth = await _setup(client, phone="08031230007")
    branches = (await client.get(
        f"/api/v1/businesses/{business_id}/branches", headers=auth)).json()
    hq = branches[0]["id"]
    stall = (await client.post(
        f"/api/v1/businesses/{business_id}/branches", headers=auth,
        json={"name": "Stall"},)).json()["id"]
    product = await seed_product(
        client, token, business_id, name="Ice block", price=100000, cost=60000
    )
    for branch in (hq, stall):
        restock = await client.post(
            f"/api/v1/businesses/{business_id}/stock/receive",
            headers=auth,
            json={"lines": [{"product_id": product["id"], "quantity": 20,
                             "unit_price_minor": 60000}], "branch_id": branch},
        )
        assert restock.status_code == 201, restock.text

    permissions = [p for p in ALL_PERMISSIONS if p != "roles:manage"]
    role = await client.post(
        f"/api/v1/businesses/{business_id}/roles", headers=auth,
        json={"name": "Stall manager", "permissions": permissions},
    )
    assert role.status_code == 201, role.text
    pinned = await register_verified(
        client, phone="08031230008", email="sync-pinned@example.com"
    )
    hire = await client.post(
        f"/api/v1/businesses/{business_id}/employees", headers=auth,
        json={"phone": "08031230008", "role_id": role.json()["id"], "branch_id": stall},
    )
    assert hire.status_code == 201, hire.text

    owner_page = await _changes(client, auth, business_id)
    assert {m["branch_id"] for m in owner_page["stock_movements"]} == {hq, stall}

    pinned_page = await _changes(client, headers(pinned["access_token"]), business_id)
    assert pinned_page["stock_movements"], "the pinned stall's own receive must be visible"
    assert {m["branch_id"] for m in pinned_page["stock_movements"]} == {stall}


# ------------------------------------------------------------- push-half pin ----


async def test_expense_retry_answers_409_with_the_existing_id_and_books_once(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The outbox contract (OFFLINE_SCOPE): a replayed expense is a
    success wearing a 409 — same id back, and exactly one row booked."""
    business_id, _token, auth = await _setup(client, phone="08031230009")
    payload = {
        "category": "transport", "amount_minor": 50000,
        "description": "Fuel to Mile 12", "client_reference": "fuel-offline-1",
    }
    first = await client.post(
        f"/api/v1/businesses/{business_id}/expenses", headers=auth, json=payload)
    assert first.status_code == 201, first.text

    retry = await client.post(
        f"/api/v1/businesses/{business_id}/expenses", headers=auth, json=payload)
    assert retry.status_code == 409, retry.text
    detail = retry.json()["detail"]
    assert detail["expense_id"] == first.json()["id"]
    assert "already recorded" in detail["message"]

    async with session_factory() as db:
        count = await db.scalar(
            select(func.count(Expense.id)).where(
                Expense.business_id == business_id,
                Expense.client_reference == "fuel-offline-1",
            )
        )
    assert count == 1
