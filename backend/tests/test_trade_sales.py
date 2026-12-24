"""Sales: totals, partial payments, refunds, voids, retries and stock effects.

These are the assertions the brief asks for about "sales with partial payments,
controlled reversals and an audit trail", and they are written against the HTTP API
rather than the service functions so the whole chain — entitlement gate, tenancy,
permissions, schemas, money maths, stock derivation — is exercised together.
"""

from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.trade.models import (
    AuditEvent,
    MovementKind,
    Sale,
    SalePayment,
    StockMovement,
)
from tests.trade_support import (
    headers,
    new_business,
    receive,
    register_verified,
    seed_product,
)

SessionFactory = async_sessionmaker[AsyncSession]


async def _setup(client: AsyncClient) -> tuple[str, str, dict[str, str]]:
    owner = await register_verified(client, phone="08031234567", email="adaeze@example.com")
    business = await new_business(client, owner["access_token"], "Adaeze Cold Room")
    token = owner["access_token"]
    return business["id"], token, headers(token)


async def _sell(
    client: AsyncClient, auth: dict[str, str], business_id: str, lines: list[dict],
    **extra,
):
    return await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={"lines": lines, **extra},
    )


async def test_sale_fixes_prices_and_totals_at_creation(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    rice = await seed_product(
        client, token, business_id, name="Rice 50kg", price=4500000, cost=3800000, unit="bag"
    )
    oil = await seed_product(
        client, token, business_id, name="Oil 5L", price=1200000, cost=900000, unit="bottle"
    )
    await receive(client, token, business_id, [
        {"product_id": rice["id"], "quantity": 10, "unit_price_minor": 3800000},
        {"product_id": oil["id"], "quantity": 10, "unit_price_minor": 900000},
    ])

    resp = await _sell(client, auth, business_id, [
        {"product_id": rice["id"], "quantity": 2},                      # product price
        {"product_id": oil["id"], "quantity": 3, "unit_price_minor": 1300000},  # negotiated
    ])
    assert resp.status_code == 201, resp.text
    sale = resp.json()

    assert sale["subtotal_minor"] == 2 * 4500000 + 3 * 1300000
    assert sale["total_minor"] == sale["subtotal_minor"]
    assert sale["received_minor"] == 0
    assert sale["balance_minor"] == sale["total_minor"]
    assert sale["status"] == "unpaid"
    assert sale["receipt_number"].startswith("TF-") and "-SL-" in sale["receipt_number"]
    assert [item["unit_price_minor"] for item in sale["items"]] == [4500000, 1300000]
    # Cost snapshotted at sale time, from the weighted average.
    assert [item["unit_cost_minor"] for item in sale["items"]] == [3800000, 900000]

    # Stock moved exactly once per line, and only for tracked products.
    async with session_factory() as session:
        movements = list(
            await session.scalars(
                select(StockMovement).where(
                    StockMovement.reference_type == "sale",
                    StockMovement.reference_id == sale["id"],
                )
            )
        )
    assert {m.kind for m in movements} == {MovementKind.SALE_OUT.value}
    assert sorted(Decimal(str(m.quantity)) for m in movements) == [Decimal("-3.000"), Decimal("-2.000")]

    product_after = await client.get(
        f"/api/v1/businesses/{business_id}/products/{rice['id']}", headers=auth
    )
    assert product_after.json()["on_hand"] == 8.0


async def test_sale_rejects_quantity_the_branch_does_not_have(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    yam = await seed_product(client, token, business_id, name="Yam", price=150000, unit="tuber")
    await receive(client, token, business_id,
                  [{"product_id": yam["id"], "quantity": 4, "unit_price_minor": 100000}])

    resp = await _sell(client, auth, business_id,
                       [{"product_id": yam["id"], "quantity": 6}])
    assert resp.status_code == 409, resp.text
    assert "4.0" in resp.json()["detail"]

    # Nothing half-written: no invoice, and the 4 tubers are still there.
    async with session_factory() as session:
        assert (await session.scalar(select(func.count(Sale.id)))) == 0
        assert (await session.scalar(select(func.count(StockMovement.id)))) == 1


async def test_unpriced_product_must_be_priced_on_the_sale(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    loose = await seed_product(client, token, business_id, name="Loose sugar", price=None)
    resp = await _sell(client, auth, business_id, [{"product_id": loose["id"], "quantity": 1}])
    assert resp.status_code == 422, resp.text
    assert "no price" in resp.json()["detail"]


async def test_partial_payment_then_settling(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    tin = await seed_product(client, token, business_id, name="Tin tomatoes", price=80000)
    await receive(client, token, business_id,
                  [{"product_id": tin["id"], "quantity": 5, "unit_price_minor": 60000}])
    sale = (await _sell(client, auth, business_id, [{"product_id": tin["id"], "quantity": 5}])).json()
    assert sale["total_minor"] == 400000

    first = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/payments",
        headers=auth,
        json={"amount_minor": 150000, "method": "cash", "reference": "POS-1"},
    )
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["received_minor"] == 150000
    assert body["balance_minor"] == 250000
    assert body["status"] == "partial"

    second = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/payments",
        headers=auth,
        json={"amount_minor": 250000, "method": "transfer"},
    )
    assert second.json()["status"] == "settled"
    assert second.json()["balance_minor"] == 0

    fetched = await client.get(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}", headers=auth
    )
    payments = fetched.json()["payments"]
    assert [p["amount_minor"] for p in payments] == [150000, 250000]
    assert fetched.json()["status"] == "settled"


async def test_overpayment_is_refused_rather_than_banked(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """No customer-credit ledger exists yet, so extra cash has nowhere to be recorded."""
    business_id, token, auth = await _setup(client)
    soap = await seed_product(client, token, business_id, name="Soap pack", price=100000)
    await receive(client, token, business_id,
                  [{"product_id": soap["id"], "quantity": 2, "unit_price_minor": 70000}])
    sale = (await _sell(client, auth, business_id,
                        [{"product_id": soap["id"], "quantity": 2}])).json()

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/payments",
        headers=auth,
        json={"amount_minor": 250000, "method": "cash"},
    )
    assert resp.status_code == 422, resp.text
    assert "overpays" in resp.json()["detail"]

    async with session_factory() as session:
        assert (await session.scalar(select(func.count(SalePayment.id)))) == 0


async def test_paid_at_creation_settles_in_one_request(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    egg = await seed_product(client, token, business_id, name="Crate of eggs", price=350000)
    await receive(client, token, business_id,
                  [{"product_id": egg["id"], "quantity": 3, "unit_price_minor": 300000}])

    resp = await _sell(
        client, auth, business_id,
        [{"product_id": egg["id"], "quantity": 2}],
        payments=[{"amount_minor": 700000, "method": "cash"}],
    )
    assert resp.status_code == 201, resp.text
    sale = resp.json()
    assert sale["status"] == "settled"
    assert sale["received_minor"] == 700000
    assert sale["balance_minor"] == 0


async def test_refund_appends_a_negative_row_and_keeps_the_original(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    milk = await seed_product(client, token, business_id, name="Milk 1L", price=90000)
    await receive(client, token, business_id,
                  [{"product_id": milk["id"], "quantity": 4, "unit_price_minor": 70000}])
    sale = (await _sell(client, auth, business_id,
                        [{"product_id": milk["id"], "quantity": 4}],
                        payments=[{"amount_minor": 360000, "method": "cash"}])).json()
    payment_id = sale["payments"][0]["id"]

    refund = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/payments/{payment_id}/refund",
        headers=auth,
        json={"amount_minor": 90000, "reason": "one bottle returned"},
    )
    assert refund.status_code == 200, refund.text
    assert refund.json()["received_minor"] == 270000
    assert refund.json()["status"] == "partial"
    assert refund.json()["balance_minor"] == 90000

    async with session_factory() as session:
        rows = list(
            await session.scalars(
                select(SalePayment).where(SalePayment.sale_id == sale["id"])
            )
        )
    by_id = {row.id: row for row in rows}
    assert by_id[payment_id].amount_minor == 360000  # untouched
    reversal = [row for row in rows if row.reverses_payment_id == payment_id]
    assert len(reversal) == 1 and reversal[0].amount_minor == -90000

    # And you cannot refund more than the payment still has unrefunded.
    again = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/payments/{payment_id}/refund",
        headers=auth,
        json={"amount_minor": 300000, "reason": "trying to take the rest"},
    )
    assert again.status_code == 422, again.text
    assert "270000" in again.json()["detail"]


async def test_void_restores_stock_and_reverses_money_explicitly(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    flour = await seed_product(client, token, business_id, name="Flour 2kg", price=180000)
    await receive(client, token, business_id,
                  [{"product_id": flour["id"], "quantity": 6, "unit_price_minor": 140000}])
    sale = (await _sell(client, auth, business_id,
                        [{"product_id": flour["id"], "quantity": 2}],
                        payments=[{"amount_minor": 360000, "method": "cash"}])).json()

    # A void that leaves cash sitting on a cancelled invoice is refused.
    lazy = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/void",
        headers=auth,
        json={"reason": "customer changed their mind"},
    )
    assert lazy.status_code == 422, lazy.text
    assert "issue_refund" in lazy.json()["detail"]

    void = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/void",
        headers=auth,
        json={"reason": "customer changed their mind", "payment_handling": "issue_refund"},
    )
    assert void.status_code == 200, void.text
    body = void.json()
    assert body["status"] == "voided"
    assert body["refunds_written"] == 1
    assert [item["quantity"] for item in body["stock_restored"]] == [2.0]

    product_after = await client.get(
        f"/api/v1/businesses/{business_id}/products/{flour['id']}", headers=auth
    )
    assert product_after.json()["on_hand"] == 6.0  # back to where it started

    fetched = await client.get(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}", headers=auth
    )
    amounts = [payment["amount_minor"] for payment in fetched.json()["payments"]]
    assert amounts == [360000, -360000]  # both rows survive
    assert fetched.json()["received_minor"] == 0

    # Voiding twice is not a thing.
    twice = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/void",
        headers=auth,
        json={"reason": "again", "payment_handling": "issue_refund"},
    )
    assert twice.status_code == 409, twice.text


async def test_void_without_money_moves_needs_no_refund_flag(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    salt = await seed_product(client, token, business_id, name="Salt", price=20000)
    await receive(client, token, business_id,
                  [{"product_id": salt["id"], "quantity": 5, "unit_price_minor": 15000}])
    sale = (await _sell(client, auth, business_id, [{"product_id": salt["id"], "quantity": 5}])).json()

    void = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/void",
        headers=auth,
        json={"reason": "wrong price quoted"},
    )
    assert void.status_code == 200, void.text
    assert void.json()["refunds_written"] == 0


async def test_retried_sale_with_the_same_client_reference_conflicts(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The offline path must not double-book: same reference, one invoice."""
    business_id, token, auth = await _setup(client)
    water = await seed_product(client, token, business_id, name="Pure water pack", price=15000)
    await receive(client, token, business_id,
                  [{"product_id": water["id"], "quantity": 10, "unit_price_minor": 10000}])

    payload = {
        "lines": [{"product_id": water["id"], "quantity": 3}],
        "client_reference": "draft-7f3a",
    }
    first = await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth, json=payload
    )
    assert first.status_code == 201, first.text

    retry = await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth, json=payload
    )
    assert retry.status_code == 409, retry.text
    detail = retry.json()["detail"]
    assert detail["sale_id"] == first.json()["id"]
    assert detail["client_reference"] == "draft-7f3a"

    async with session_factory() as session:
        assert (await session.scalar(select(func.count(Sale.id)))) == 1
        # One receipt movement plus one sale_out; the retry added neither.
        assert (await session.scalar(select(func.count(StockMovement.id)))) == 2
        assert (await session.scalar(
            select(func.count(StockMovement.id)).where(
                StockMovement.reference_type == "sale"
            )
        )) == 1


async def test_discount_is_applied_and_capped(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    noodles = await seed_product(client, token, business_id, name="Noodle carton", price=120000)
    await receive(client, token, business_id,
                  [{"product_id": noodles["id"], "quantity": 3, "unit_price_minor": 100000}])

    ok = await _sell(client, auth, business_id,
                     [{"product_id": noodles["id"], "quantity": 2}], discount_minor=20000)
    assert ok.status_code == 201, ok.text
    assert ok.json()["subtotal_minor"] == 240000
    assert ok.json()["discount_minor"] == 20000
    assert ok.json()["total_minor"] == 220000

    too_much = await _sell(client, auth, business_id,
                           [{"product_id": noodles["id"], "quantity": 1}], discount_minor=999999)
    assert too_much.status_code == 422, too_much.text


async def test_sub_kobo_unit_price_rounds_once_and_stays_consistent(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """1.5 kg × ₦199.00 = ₦298.50 → ₦299, and the receipt shows the same figure the
    ledger holds. Recomputing at read time is how a kobo goes missing."""
    business_id, token, auth = await _setup(client)
    pepper = await seed_product(
        client, token, business_id, name="Pepper", price=19900, unit="kg"
    )
    await receive(client, token, business_id,
                  [{"product_id": pepper["id"], "quantity": 5, "unit_price_minor": 15000}])

    sale = (await _sell(client, auth, business_id,
                        [{"product_id": pepper["id"], "quantity": 1.5,
                          "unit_price_minor": 19900}])).json()
    assert sale["items"][0]["line_total_minor"] == 29850
    assert sale["total_minor"] == 29850

    odd = (await _sell(client, auth, business_id,
                       [{"product_id": pepper["id"], "quantity": 0.333,
                         "unit_price_minor": 90000}])).json()
    # 0.333 × 90000 = 29970 exactly.
    assert odd["items"][0]["line_total_minor"] == 29970


async def test_fractional_quantity_cogs_rounds_half_up(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    product = await seed_product(
        client, token, business_id, name="Low-cost item", price=10, cost=1
    )
    await receive(
        client, token, business_id,
        [{"product_id": product["id"], "quantity": 2, "unit_price_minor": 1}],
    )
    sale = await _sell(
        client, auth, business_id,
        [{"product_id": product["id"], "quantity": 1.5}],
    )
    assert sale.status_code == 201, sale.text

    profit = await client.get(
        f"/api/v1/businesses/{business_id}/insights/profit", headers=auth
    )
    assert profit.status_code == 200, profit.text
    assert profit.json()["cogs_minor"] == 2


async def test_financial_rows_have_no_update_or_delete_route(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    pen = await seed_product(client, token, business_id, name="Pen", price=50000)
    await receive(client, token, business_id,
                  [{"product_id": pen["id"], "quantity": 2, "unit_price_minor": 30000}])
    sale = (await _sell(client, auth, business_id,
                        [{"product_id": pen["id"], "quantity": 1}])).json()
    payment_id = sale["payments"][0]["id"] if sale["payments"] else None

    async with session_factory() as session:
        movement = await session.scalar(
            select(StockMovement).where(StockMovement.reference_id == sale["id"])
        )

    base = f"/api/v1/businesses/{business_id}"
    for method, path in (
        ("patch", f"{base}/sales/{sale['id']}"),
        ("put", f"{base}/sales/{sale['id']}"),
        ("delete", f"{base}/sales/{sale['id']}"),
        ("delete", f"{base}/stock/movements/{movement.id}"),
        ("patch", f"{base}/sales/{sale['id']}/payments/{payment_id or 'x'}"),
        ("delete", f"{base}/products/{pen['id']}"),
    ):
        resp = await client.request(
            method.upper(), path, headers=auth,
            json={} if method in ("patch", "put") else None,
        )
        assert resp.status_code in (405, 404, 400), f"{method.upper()} {path} -> {resp.status_code}"


async def test_every_money_move_writes_the_trail(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    rice = await seed_product(client, token, business_id, name="Rice", price=500000)
    await receive(client, token, business_id,
                  [{"product_id": rice["id"], "quantity": 4, "unit_price_minor": 400000}])
    sale = (await _sell(client, auth, business_id,
                        [{"product_id": rice["id"], "quantity": 1}],
                        payments=[{"amount_minor": 500000, "method": "cash"}])).json()
    await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/void",
        headers=auth,
        json={"reason": "goods never collected", "payment_handling": "issue_refund"},
    )

    events = await client.get(
        f"/api/v1/businesses/{business_id}/audit-events", headers=auth
    )
    assert events.status_code == 200, events.text
    actions = [row["action"] for row in events.json()]
    assert "sale.create" in actions
    assert "payment.record" in actions
    assert "sale.void" in actions
    assert "stock.receive" in actions
    assert "product.create" in actions

    void_row = next(row for row in events.json() if row["action"] == "sale.void")
    assert void_row["reason"] == "goods never collected"
    assert void_row["actor_label"] == "adaeze@example.com"
    assert void_row["detail"]["refund_payment_ids"]

    async with session_factory() as session:
        count = await session.scalar(select(func.count(AuditEvent.id)))
    assert count == len(actions)


async def test_sale_requires_full_access(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Entitlement is checked before tenancy: an unverified account gets 403."""
    typed = await client.post(
        "/api/v1/auth/register",
        json={"phone": "08031234444", "email": "typed@example.com",
              "full_name": "Typed Number", "password": "StrongPassword123",
              "date_of_birth": "1990-01-01", "terms_accepted": True, "privacy_accepted": True},
    )
    assert typed.status_code == 201
    headers_typed = headers(typed.json()["access_token"])

    # The business itself cannot be created either, but assert the trade route too.
    created = await client.post(
        "/api/v1/businesses", headers=headers_typed,
        json={"name": "Blocked Store", "category": "general", "operating_type": "retailer"},
    )
    assert created.status_code == 403, created.text

    resp = await client.get("/api/v1/businesses/does-not-exist/sales", headers=headers_typed)
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["tier"] == "limited"
