"""Offline sync Stage 6b: client_reference on the widened write set.

Products, customers, suppliers, stock receives and stock adjustments
join sales/expenses/bills as queue-safe writes: replaying the same
`client_reference` answers 409 with the id(s) of the row(s) the first
attempt created, and books nothing twice. These tests pin, per route:

- the 409 shape (`{message, <entity>_id, client_reference}`; receives
  answer `movement_ids` since one op writes many movements);
- exactly-once effects (row counts, on-hand quantities);
- that the reference collision is distinguished from the *other*
  unique constraints on the same table (SKU, phone) — a retry of our
  own op and a genuine clash with someone else's row are different
  answers, exactly as sales.py already distinguishes duplicate
  baskets from receipt-number collisions;
- for adjustments, that the replay check runs before any delta maths:
  a counted_quantity retry adopts the first movement instead of
  recomputing against the new on-hand figure.
"""

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.trade.models import Customer, Product, StockMovement, Supplier
from tests.trade_support import (
    headers,
    new_business,
    receive,
    register_verified,
    seed_product,
)

SessionFactory = async_sessionmaker[AsyncSession]


async def _setup(client: AsyncClient):
    owner = await register_verified(
        client, phone="08031240001", email="refs@example.com", full_name="Refs Owner"
    )
    business = await new_business(client, owner["access_token"], "Refs Shop")
    return business["id"], owner["access_token"], headers(owner["access_token"])


async def _count(session_factory: SessionFactory, model, business_id: str, reference: str) -> int:
    async with session_factory() as db:
        return int(await db.scalar(
            select(func.count(model.id)).where(
                model.business_id == business_id, model.client_reference == reference
            )
        ))


# ------------------------------------------------------------------ primaries ----


async def test_product_retry_answers_409_with_existing_id(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, _token, auth = await _setup(client)
    payload = {"name": "Yam Tubers", "sku": "YAM-1", "client_reference": "prod-offline-1"}

    first = await client.post(f"/api/v1/businesses/{business_id}/products", headers=auth, json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["client_reference"] == "prod-offline-1"

    retry = await client.post(f"/api/v1/businesses/{business_id}/products", headers=auth, json=payload)
    assert retry.status_code == 409, retry.text
    detail = retry.json()["detail"]
    assert detail["product_id"] == first.json()["id"]
    assert detail["client_reference"] == "prod-offline-1"
    assert await _count(session_factory, Product, business_id, "prod-offline-1") == 1

    # A *different* reference with the same SKU is a genuine clash, not a replay:
    # refused as a string detail, and no second row either way.
    clash = await client.post(
        f"/api/v1/businesses/{business_id}/products", headers=auth,
        json={"name": "Yam Again", "sku": "YAM-1", "client_reference": "prod-other-2"},
    )
    assert clash.status_code == 409, clash.text
    assert "SKU" in clash.json()["detail"]


async def test_customer_retry_answers_409_with_existing_id(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, _token, auth = await _setup(client)
    payload = {
        "name": "Mama Nkechi", "phone": "08030000001", "client_reference": "cust-offline-1",
    }

    first = await client.post(f"/api/v1/businesses/{business_id}/customers", headers=auth, json=payload)
    assert first.status_code == 201, first.text

    retry = await client.post(f"/api/v1/businesses/{business_id}/customers", headers=auth, json=payload)
    assert retry.status_code == 409, retry.text
    detail = retry.json()["detail"]
    assert detail["customer_id"] == first.json()["id"]
    assert detail["client_reference"] == "cust-offline-1"
    assert await _count(session_factory, Customer, business_id, "cust-offline-1") == 1

    # Same phone under a new reference is the phone clash, told apart from a replay.
    clash = await client.post(
        f"/api/v1/businesses/{business_id}/customers", headers=auth,
        json={"name": "Other Nkechi", "phone": "08030000001", "client_reference": "cust-other-2"},
    )
    assert clash.status_code == 409, clash.text
    assert "phone" in clash.json()["detail"]


async def test_supplier_retry_answers_409_with_existing_id(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, _token, auth = await _setup(client)
    payload = {
        "name": "Lagos Mills", "phone": "08030000002", "client_reference": "supp-offline-1",
    }

    first = await client.post(f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json=payload)
    assert first.status_code == 201, first.text

    retry = await client.post(f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json=payload)
    assert retry.status_code == 409, retry.text
    detail = retry.json()["detail"]
    assert detail["supplier_id"] == first.json()["id"]
    assert detail["client_reference"] == "supp-offline-1"
    assert await _count(session_factory, Supplier, business_id, "supp-offline-1") == 1


# ---------------------------------------------------------------------- stock ----


async def test_stock_receive_replay_books_no_second_delivery(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    product = await seed_product(
        client, token, business_id, name="Rice 50kg", price=4500000, cost=3800000
    )
    payload = {
        "lines": [{"product_id": product["id"], "quantity": 10, "unit_price_minor": 3800000}],
        "client_reference": "recv-offline-1",
    }

    first = await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive", headers=auth, json=payload)
    assert first.status_code == 201, first.text
    first_ids = [m["movement_id"] for m in first.json()["movements"]]

    retry = await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive", headers=auth, json=payload)
    assert retry.status_code == 409, retry.text
    detail = retry.json()["detail"]
    assert detail["movement_ids"] == first_ids
    assert detail["client_reference"] == "recv-offline-1"

    on_hand = (await client.get(
        f"/api/v1/businesses/{business_id}/products/{product['id']}", headers=auth,
    )).json()["on_hand"]
    assert on_hand == 10.0  # received once, not twice

    # Without a reference the same delivery books again: the guard is the
    # reference, which is exactly why unreferenced writes must not be queued.
    unreferenced = {k: v for k, v in payload.items() if k != "client_reference"}
    again = await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive", headers=auth, json=unreferenced)
    assert again.status_code == 201, again.text
    on_hand = (await client.get(
        f"/api/v1/businesses/{business_id}/products/{product['id']}", headers=auth,
    )).json()["on_hand"]
    assert on_hand == 20.0


async def test_stock_adjust_replay_adopts_first_movement(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    product = await seed_product(
        client, token, business_id, name="Beans 100kg", price=9000000, cost=7000000
    )
    await receive(client, token, business_id, [
        {"product_id": product["id"], "quantity": 50, "unit_price_minor": 7000000}
    ])
    payload = {
        "product_id": product["id"], "quantity": -2, "reason": "Water damage",
        "client_reference": "adj-offline-1",
    }

    first = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust", headers=auth, json=payload)
    assert first.status_code == 201, first.text

    retry = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust", headers=auth, json=payload)
    assert retry.status_code == 409, retry.text
    detail = retry.json()["detail"]
    assert detail["movement_id"] == first.json()["movement_id"]
    assert detail["client_reference"] == "adj-offline-1"
    assert await _count(session_factory, StockMovement, business_id, "adj-offline-1") == 1

    on_hand = (await client.get(
        f"/api/v1/businesses/{business_id}/products/{product['id']}", headers=auth,
    )).json()["on_hand"]
    assert on_hand == 48.0


async def test_counted_adjust_replay_adopts_instead_of_recomputing(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The counted form is absolute, so a naive replay would compute a second
    delta against the already-adjusted figure (or 422 'changes nothing').
    The reference check runs first: retry answers 409 with the first movement,
    and the shelf count stays where the first attempt put it."""
    business_id, token, auth = await _setup(client)
    product = await seed_product(
        client, token, business_id, name="Garri 50kg", price=3000000, cost=2500000
    )
    await receive(client, token, business_id, [
        {"product_id": product["id"], "quantity": 40, "unit_price_minor": 2500000}
    ])
    payload = {
        "product_id": product["id"], "counted_quantity": 37, "reason": "Stock take",
        "client_reference": "count-offline-1",
    }

    first = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust", headers=auth, json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["on_hand"] == 37.0

    retry = await client.post(
        f"/api/v1/businesses/{business_id}/stock/adjust", headers=auth, json=payload)
    assert retry.status_code == 409, retry.text
    assert retry.json()["detail"]["movement_id"] == first.json()["movement_id"]

    on_hand = (await client.get(
        f"/api/v1/businesses/{business_id}/products/{product['id']}", headers=auth,
    )).json()["on_hand"]
    assert on_hand == 37.0
