"""Catalogue and stock: derived on-hand, receipts, counts, and what is refused.

Run: pytest -q tests/test_trade_catalogue.py
"""

from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.trade.models import StockMovement
from tests.trade_support import (
    add_member,
    headers,
    new_business,
    receive,
    register_verified,
    seed_product,
)

SessionFactory = async_sessionmaker[AsyncSession]

PHONE = "08031234567"
EMAIL = "adaeze@example.com"


async def _setup(client: AsyncClient) -> tuple[str, dict[str, str]]:
    owner = await register_verified(client, phone=PHONE, email=EMAIL)
    business = await new_business(client, owner["access_token"], "Adaeze Cold Room")
    return business["id"], headers(owner["access_token"])


async def test_catalogue_and_stock_happy_path(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")

    rice = await seed_product(
        client, token, business_id, name="Bag of rice 50kg", price=4500000, cost=3800000,
        unit="bag", sku="RICE-50", reorder_level=5,
    )
    assert rice["on_hand"] == 0.0
    assert rice["avg_cost_minor"] == 3800000
    assert rice["sale_price_minor"] == 4500000

    oil = await seed_product(
        client, token, business_id, name="Groundnut oil 5L", price=1200000, unit="bottle"
    )
    assert oil["on_hand"] == 0.0
    assert oil["avg_cost_minor"] is None  # no cost stated, and none invented

    delivery = await receive(
        client, token, business_id,
        [
            {"product_id": rice["id"], "quantity": 20, "unit_price_minor": 3800000},
            {"product_id": oil["id"], "quantity": 12, "unit_price_minor": 900000},
        ],
    )
    assert len(delivery["movements"]) == 2
    assert delivery["value_minor"] == 20 * 3800000 + 12 * 900000

    listed = await client.get(
        f"/api/v1/businesses/{business_id}/products", headers=auth
    )
    assert listed.status_code == 200, listed.text
    by_name = {row["name"]: row for row in listed.json()}
    assert by_name["Bag of rice 50kg"]["on_hand"] == 20.0
    assert by_name["Groundnut oil 5L"]["on_hand"] == 12.0

    # Weighted-average cost moves when a delivery arrives at a different price.
    await receive(
        client, token, business_id,
        [{"product_id": rice["id"], "quantity": 20, "unit_price_minor": 4200000}],
    )
    after = await client.get(
        f"/api/v1/businesses/{business_id}/products/{rice['id']}", headers=auth
    )
    assert after.json()["on_hand"] == 40.0
    assert after.json()["avg_cost_minor"] == 4000000  # (20*3.8m + 20*4.2m) / 40

    movements = await client.get(
        f"/api/v1/businesses/{business_id}/stock/movements", headers=auth,
        params={"product_id": rice["id"]},
    )
    assert movements.status_code == 200, movements.text
    rows = movements.json()
    assert [row["kind"] for row in rows] == ["purchase_in", "purchase_in"]
    assert rows[0]["quantity"] > 0  # newest first, both inbound


async def test_negative_stock_is_refused_not_assumed(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    garri = await seed_product(
        client, token, business_id, name="Garri 1kg", price=90000, unit="kg"
    )
    await receive(client, token, business_id,
                  [{"product_id": garri["id"], "quantity": 3, "unit_price_minor": 60000}])

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust",
        headers=auth,
        json={"product_id": garri["id"], "quantity": -5, "reason": "count correction"},
    )
    assert resp.status_code == 409, resp.text
    assert "below zero" in resp.json()["detail"]


async def test_stock_count_closes_the_gap_it_finds(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """`counted_quantity` is the shelf number; the movement is the difference."""
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    yam = await seed_product(client, token, business_id, name="Yam tubers", price=150000)
    await receive(client, token, business_id,
                  [{"product_id": yam["id"], "quantity": 10, "unit_price_minor": 100000}])

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust",
        headers=auth,
        json={"product_id": yam["id"], "counted_quantity": 8, "reason": "2 rotten"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["before"] == 10.0
    assert body["delta"] == -2.0
    assert body["on_hand"] == 8.0

    async with session_factory() as session:
        movement = await session.scalar(
            select(StockMovement).where(StockMovement.kind == "adjustment")
        )
        assert movement is not None
        assert Decimal(str(movement.quantity)) == Decimal("-2.000")
        assert movement.note == "2 rotten"


async def test_adjustment_requires_a_reason_and_a_real_change(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    tin = await seed_product(client, token, business_id, name="Tin of tomato", price=80000)
    await receive(client, token, business_id,
                  [{"product_id": tin["id"], "quantity": 5, "unit_price_minor": 60000}])

    missing_reason = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust",
        headers=auth,
        json={"product_id": tin["id"], "quantity": -1},
    )
    assert missing_reason.status_code == 422, missing_reason.text

    no_change = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust",
        headers=auth,
        json={"product_id": tin["id"], "counted_quantity": 5, "reason": "recounted"},
    )
    assert no_change.status_code == 422, no_change.text
    assert "changes nothing" in no_change.json()["detail"]

    both_shapes = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust",
        headers=auth,
        json={"product_id": tin["id"], "quantity": 1, "counted_quantity": 7,
              "reason": "ambiguous"},
    )
    assert both_shapes.status_code == 422, both_shapes.text


async def test_stock_cannot_be_backdated_into_the_future(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    bean = await seed_product(client, token, business_id, name="Brown beans", price=60000)
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive",
        headers=auth,
        json={
            "lines": [{"product_id": bean["id"], "quantity": 10, "unit_price_minor": 40000}],
            "occurred_at": "2099-01-01T09:00:00+01:00",
        },
    )
    assert resp.status_code == 422, resp.text
    assert "future" in resp.json()["detail"]


async def test_service_product_has_no_fake_stock(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """A delivery charge is sellable but not countable, so on-hand is null."""
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    fee = await seed_product(
        client, token, business_id, name="Delivery to Mile 2", price=150000,
        track_stock=False, unit="trip",
    )
    assert fee["track_stock"] is False
    assert fee["on_hand"] is None

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust",
        headers=auth,
        json={"product_id": fee["id"], "quantity": 1, "reason": "just in case"},
    )
    # An adjustment against an untracked product would create stock that the
    # catalogue says cannot exist.
    assert resp.status_code == 422 or resp.status_code == 409, resp.text


async def test_duplicate_sku_is_refused_per_business(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    first = await seed_product(
        client, token, business_id, name="Milk 1L", price=90000, sku="MILK-1"
    )
    clash = await client.post(
        f"/api/v1/businesses/{business_id}/products",
        headers=auth,
        json={"name": "Milk 1L import", "sale_price_minor": 95000, "sku": "MILK-1"},
    )
    assert clash.status_code == 409, clash.text
    assert first["sku"] == "MILK-1"


async def test_products_are_scoped_to_the_business(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Another trader's product id is indistinguishable from one that never existed."""
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    rice = await seed_product(client, token, business_id, name="Rice", price=100000)

    other_owner = await register_verified(
        client, phone="08031239999", email="other@example.com",
        full_name="Ibrahim Electronics",
    )
    other_business = await new_business(
        client, other_owner["access_token"], "Ibrahim Stores"
    )
    other_token = other_owner["access_token"]
    await seed_product(client, other_token, other_business["id"], name="Their rice", price=1)

    probe = await client.get(
        f"/api/v1/businesses/{other_business['id']}/products/{rice['id']}",
        headers=headers(other_token),
    )
    assert probe.status_code == 404, probe.text

    listed = await client.get(
        f"/api/v1/businesses/{other_business['id']}/products", headers=headers(other_token)
    )
    names = [row["name"] for row in listed.json()]
    assert names == ["Their rice"]


async def test_stock_read_requires_permission(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """An employee with no inventory permission cannot even see the count."""
    business_id, auth = await _setup(client)
    token = auth["Authorization"].removeprefix("Bearer ")
    await seed_product(client, token, business_id, name="Stock item", price=100000)

    clerk = await register_verified(
        client, phone="08031238888", email="clerk@example.com", full_name="Tunde Clerk"
    )
    # A custom role, not the built-in Cashier: the point of the test is that
    # `inventory:read` is missing, and editing Cashier's permissions to make it missing
    # would be testing a role this test created rather than the one the product ships.
    await add_member(
        session_factory,
        business_id=business_id,
        user_id=clerk["user"]["id"],
        permissions=["sales:create"],
        role_name="Sales only",
    )
    denied = await client.get(
        f"/api/v1/businesses/{business_id}/products", headers=headers(clerk["access_token"])
    )
    assert denied.status_code == 403, denied.text
    assert "inventory:read" in denied.json()["detail"]
