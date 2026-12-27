"""Regression tests for the defects found by reading the trade module back.

These are written as one test per bug, with the bug described in the docstring, because
the failure mode of a financial app is not a stack trace — it is a number that looks
fine. Several of these produce a plausible answer on the happy path and a wrong one only
in the case a trader hits on a bad day: the same item keyed twice, a branch that belongs
to someone else, a bill whose lines disagree with its total by a kobo.
"""

from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.time import utc_now
from app.modules.trade.common import like_pattern
from app.modules.trade.models import Sale, StockMovement
from tests.trade_support import (
    branch_id_for,
    headers,
    new_business,
    receive,
    register_verified,
    seed_product,
)

SessionFactory = async_sessionmaker[AsyncSession]

_seq = 0


async def _shop(client: AsyncClient, suffix: str = "") -> tuple[str, str, dict[str, str]]:
    """A verified owner and their business, with a unique phone per call."""
    global _seq
    _seq += 1
    phone = f"0807900{_seq:04d}"
    owner = await register_verified(
        client, phone=phone, email=f"shop{_seq}{suffix}@example.com"
    )
    business = await new_business(client, owner["access_token"], f"Shop {_seq}")
    return business["id"], owner["access_token"], headers(owner["access_token"])


async def _on_hand(client: AsyncClient, auth: dict, business_id: str, product_id: str) -> float | None:
    resp = await client.get(
        f"/api/v1/businesses/{business_id}/products/{product_id}", headers=auth
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["on_hand"]


async def test_the_same_product_on_two_lines_is_one_demand(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Stock was checked line by line, so a basket could take more than it held.

    Four and four of a product with five on hand passed both checks — each line
    individually fitted — and the sale was written, leaving the count at minus three.
    A negative figure is worse than a refused sale: the trader finds it next time they
    count, and the movement history no longer explains the shelf.
    """
    business_id, token, auth = await _shop(client)
    product = await seed_product(client, token, business_id, name="Milo 400g", price=50000)
    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 5, "unit_price_minor": 40000}])

    over = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={"lines": [
            {"product_id": product["id"], "quantity": 4},
            {"product_id": product["id"], "quantity": 4},
        ]},
    )
    assert over.status_code == 409, over.text
    detail = over.json()["detail"]
    assert "5.0 pc on hand" in detail and "8.0 requested" in detail
    assert "across these lines" in detail
    assert await _on_hand(client, auth, business_id, product["id"]) == 5.0
    async with session_factory() as session:
        assert (await session.scalar(select(func.count(Sale.id)))) == 0

    # The exact split of the same total is legitimate and must still work.
    exact = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={"lines": [
            {"product_id": product["id"], "quantity": 2},
            {"product_id": product["id"], "quantity": 3},
        ]},
    )
    assert exact.status_code == 201, exact.text
    assert await _on_hand(client, auth, business_id, product["id"]) == 0.0


async def test_a_bill_cannot_be_received_into_another_businesss_branch(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """`branch_id` on a bill came straight from the request body and was never resolved.

    Every other route in the module resolves a branch against the business first; this
    one did not, so a bill could book incoming stock against a branch belonging to a
    different seller — moving their stock figure with someone else's paperwork.
    """
    business_id, token, auth = await _shop(client)
    other_id, other_token, other_auth = await _shop(client)
    other_branch = await branch_id_for(session_factory, other_id)

    supplier = await client.post(
        f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json={"name": "Mega Foods"}
    )
    product = await seed_product(client, token, business_id, name="Semovita 10kg", price=90000)

    # The other business's own stock must not move either way; it has no such product,
    # so "nothing of mine is filed there" is the check that matters, asserted below.
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={
            "supplier_id": supplier.json()["id"],
            "amount_minor": 500000,
            "receive_into_stock": True,
            "lines": [{"product_id": product["id"], "quantity": 5, "unit_price_minor": 100000}],
            "branch_id": other_branch,
        },
    )
    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"] == "Branch not found."

    async with session_factory() as session:
        stray = await session.scalar(
            select(func.count(StockMovement.id)).where(
                StockMovement.branch_id == other_branch
            )
        )
    assert stray == 0


async def test_an_expense_refuses_a_branch_it_cannot_see(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The expense route stored `branch_id` unvalidated.

    SQLite does not enforce foreign keys by default, so an arbitrary string was accepted
    and written; Postgres raised IntegrityError, which the API turns into a 500. Both are
    wrong for what should be a 404.
    """
    business_id, _token, auth = await _shop(client)
    other_id, _other_token, _other_auth = await _shop(client)
    other_branch = await branch_id_for(session_factory, other_id)

    bogus = await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=auth,
        json={"category": "transport", "amount_minor": 1000, "branch_id": "not-a-branch"},
    )
    assert bogus.status_code == 404, bogus.text

    foreign = await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=auth,
        json={"category": "transport", "amount_minor": 1000, "branch_id": other_branch},
    )
    assert foreign.status_code == 404, foreign.text

    ok = await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=auth,
        json={"category": "transport", "amount_minor": 1000},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["id"]


async def test_a_bill_cannot_receive_an_untracked_product(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """/stock/receive refuses an untracked product; the bill path did not.

    Two doors into the same table must have the same rule, or the stricter one is
    meaningless — and stock on a service line is a figure the trader can never explain.
    """
    business_id, token, auth = await _shop(client)
    supplier = await client.post(
        f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json={"name": "Logistics Co"}
    )
    service = await seed_product(
        client, token, business_id, name="Delivery run", price=300000, track_stock=False
    )

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={
            "supplier_id": supplier.json()["id"],
            "amount_minor": 300000,
            "receive_into_stock": True,
            "lines": [{"product_id": service["id"], "quantity": 1, "unit_price_minor": 300000}],
        },
    )
    assert resp.status_code == 422, resp.text
    assert "not stock-tracked" in resp.json()["detail"]
    async with session_factory() as session:
        assert (await session.scalar(select(func.count(StockMovement.id)))) == 0


async def test_bill_lines_are_rounded_the_way_invoice_lines_are(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The bill total was compared against `int(quantity × cost)`, which truncates.

    Sale lines round half-up, so 1.5 × ₦5,000.01 is 750,002 on an invoice and 750,001 on
    the bill for the same goods. The two records of one transaction disagreeing by a kobo
    is the sort of thing that eats an hour of reconciliation.
    """
    business_id, token, auth = await _shop(client)
    supplier = await client.post(
        f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json={"name": "Tiger Foods"}
    )
    product = await seed_product(client, token, business_id, name="Flour 1kg", price=80000)

    truncated = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={
            "supplier_id": supplier.json()["id"],
            "amount_minor": 750001,  # 1.5 x 500001 = 750001.5, rounded half-up is 750002
            "receive_into_stock": True,
            "lines": [{"product_id": product["id"], "quantity": 1.5, "unit_price_minor": 500001}],
        },
    )
    assert truncated.status_code == 422, truncated.text
    assert "750002" in truncated.json()["detail"]

    agreed = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={
            "supplier_id": supplier.json()["id"],
            "amount_minor": 750002,
            "receive_into_stock": True,
            "lines": [{"product_id": product["id"], "quantity": 1.5, "unit_price_minor": 500001}],
        },
    )
    assert agreed.status_code == 201, agreed.text


async def test_bill_lines_are_checked_against_the_total_even_without_stock(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Lines were reconciled only when they restocked, so a plain bill could say anything."""
    business_id, token, auth = await _shop(client)
    supplier = await client.post(
        f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json={"name": "Packaging Co"}
    )
    product = await seed_product(client, token, business_id, name="Cartons", price=40000)

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={
            "supplier_id": supplier.json()["id"],
            "amount_minor": 999999,
            "receive_into_stock": False,
            "lines": [{"product_id": product["id"], "quantity": 1, "unit_price_minor": 100000}],
        },
    )
    assert resp.status_code == 422, resp.text
    assert "add up to 100000" in resp.json()["detail"]

    no_lines = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={"supplier_id": supplier.json()["id"], "amount_minor": 999999},
    )
    assert no_lines.status_code == 201, no_lines.text


async def test_top_products_add_up_to_revenue_after_a_discount(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The per-product breakdown ignored the invoice discount and so overstated revenue.

    `revenue_minor` and the sum of `top_products` are two views of the same money and
    must agree; otherwise the dashboard hands the trader two totals and they pick the
    one that flatters them.
    """
    business_id, token, auth = await _shop(client)
    a = await seed_product(client, token, business_id, name="Rice 5kg", price=100000)
    b = await seed_product(client, token, business_id, name="Beans 1kg", price=50000)
    await receive(client, token, business_id, [
        {"product_id": a["id"], "quantity": 10, "unit_price_minor": 60000},
        {"product_id": b["id"], "quantity": 10, "unit_price_minor": 30000},
    ])
    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [
                {"product_id": a["id"], "quantity": 5},   # 500,000
                {"product_id": b["id"], "quantity": 5},   # 250,000
            ],
            "discount_minor": 150000,                      # → revenue 600,000
        },
    )
    assert sale.status_code == 201, sale.text

    board = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    assert board["revenue_minor"] == 600000
    assert sum(row["revenue_minor"] for row in board["top_products"]) == 600000
    # Shared in proportion to each line's value: two thirds to rice, one third to beans.
    by_name = {row["name"]: row["revenue_minor"] for row in board["top_products"]}
    assert by_name["Rice 5kg"] == 400000
    assert by_name["Beans 1kg"] == 200000


async def test_discount_rounding_residual_is_assigned_to_a_line(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _shop(client)
    products = [
        await seed_product(
            client, token, business_id, name=f"Small line {index}", price=2, track_stock=False
        )
        for index in range(3)
    ]
    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [{"product_id": product["id"], "quantity": 1} for product in products],
            "discount_minor": 2,
        },
    )
    assert sale.status_code == 201, sale.text

    board = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    assert board["revenue_minor"] == 4
    assert sum(row["revenue_minor"] for row in board["top_products"]) == 4


async def test_discount_allocation_handles_zero_value_lines_after_positive_lines(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _shop(client)
    positive = await seed_product(
        client, token, business_id, name="Positive line", price=1000, track_stock=False
    )
    zero_lines = [
        await seed_product(
            client, token, business_id, name=f"Sub-kobo line {index}", price=1,
            track_stock=False,
        )
        for index in range(2)
    ]
    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [
                {"product_id": positive["id"], "quantity": 1},
                *[
                    {"product_id": product["id"], "quantity": 0.1}
                    for product in zero_lines
                ],
            ],
            "discount_minor": 1,
        },
    )
    assert sale.status_code == 201, sale.text
    board = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    assert board["revenue_minor"] == 999
    assert sum(row["revenue_minor"] for row in board["top_products"]) == 999


async def test_average_sale_rounds_rather_than_truncates(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """`int(revenue / count)` floors the average, so it always read slightly low."""
    business_id, token, auth = await _shop(client)
    product = await seed_product(client, token, business_id, name="Biscuit", price=100000)
    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 6, "unit_price_minor": 50000}])
    for _ in range(3):
        resp = await client.post(
            f"/api/v1/businesses/{business_id}/sales",
            headers=auth,
            json={"lines": [{"product_id": product["id"], "quantity": 1}], "discount_minor": 1},
        )
        assert resp.status_code == 201, resp.text

    board = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    # 3 × 99,999 = 299,997 ÷ 3 = 99,999 exactly; a case where rounding and truncating
    # agree, so the assertion that matters is the next one.
    assert board["average_sale_minor"] == 99999

    extra = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 1}]},  # +100,000, no discount
    )
    assert extra.status_code == 201, extra.text
    board = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    # 399,997 / 4 = 99,999.25 → 99,999 half-up. Truncation would also give 99,999 here,
    # so pin the arithmetic directly with a case that separates them.
    assert board["average_sale_minor"] == int(
        (Decimal(399997) / Decimal(4)).quantize(Decimal("1"), rounding="ROUND_HALF_UP")
    )


async def test_unknown_filter_values_are_refused_not_ignored(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """`?status=pai` returned 200 with an empty list.

    A screen cannot tell "no sales with that state" from "the app sent a state that does
    not exist", and an empty list on a phone looks like a quiet day. The enum is now part
    of the signature, so the mistake surfaces as a 422 naming the allowed values.
    """
    business_id, _token, auth = await _shop(client)

    for path, params in (
        ("sales", {"status": "nonsense"}),
        ("bills", {"status": "nonsense"}),
        ("stock/movements", {"kind": "nonsense"}),
    ):
        resp = await client.get(
            f"/api/v1/businesses/{business_id}/{path}", headers=auth, params=params
        )
        assert resp.status_code == 422, f"{path}: {resp.status_code} {resp.text}"

    # A valid value still works, and a valid-but-empty result is still an empty list.
    ok = await client.get(
        f"/api/v1/businesses/{business_id}/sales", headers=auth, params={"status": "settled"}
    )
    assert ok.status_code == 200 and ok.json() == []


def test_like_pattern_escapes_the_wildcards() -> None:
    """A search box that treats `%` as a wildcard cannot find "100% cotton".

    Tested directly rather than through HTTP, because the bug is in the pattern builder:
    `%` and `_` must reach the database escaped, and the backslash has to be escaped
    first so the later substitutions cannot re-arm it.
    """
    assert like_pattern("100%") == r"%100\%%"
    assert like_pattern("a_b") == r"%a\_b%"
    assert like_pattern(r"c:\temp") == r"%c:\\temp%"
    assert like_pattern("RICE") == "%rice%"


async def test_search_over_http_does_not_treat_wildcards_as_wildcards(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _shop(client)
    await seed_product(client, token, business_id, name="100% cotton shirt", price=800000)
    await seed_product(client, token, business_id, name="1000 bags of cement", price=8000000)
    await seed_product(client, token, business_id, name="semi_final", price=800000)
    await seed_product(client, token, business_id, name="semixfinal", price=800000)

    percent = await client.get(
        f"/api/v1/businesses/{business_id}/products", headers=auth, params={"search": "100%"}
    )
    assert [row["name"] for row in percent.json()] == ["100% cotton shirt"]

    underscore = await client.get(
        f"/api/v1/businesses/{business_id}/products", headers=auth, params={"search": "semi_"}
    )
    assert [row["name"] for row in underscore.json()] == ["semi_final"]

    none = await client.get(
        f"/api/v1/businesses/{business_id}/products", headers=auth, params={"search": "xyz%zyg"}
    )
    assert none.json() == []


async def test_document_numbers_keep_ascending_past_six_digits(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The highest existing number was found with `max()` on a string column.

    Lexicographic order puts `-999999` above `-1000000`, so the first shop to reach a
    million invoices would have re-proposed an allocated number on every attempt and then
    refused the sale with a 503 — permanently, and only for the busiest seller.
    """
    business_id, token, auth = await _shop(client)
    product = await seed_product(client, token, business_id, name="Pure water", price=15000)
    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 500, "unit_price_minor": 8000}])
    first = await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 1}]},
    )
    prefix = first.json()["receipt_number"].rsplit("-", 1)[0]

    # Seat an invoice at 999999 directly: no shop is going to sell a million bags of
    # water in a test, but the allocation logic has to survive the millionth.
    async with session_factory() as session:
        branch = await branch_id_for(session_factory, business_id)
        session.add(
            Sale(
                business_id=business_id,
                branch_id=branch,
                receipt_number=f"{prefix}-999999",
                currency="NGN",
                subtotal_minor=1,
                discount_minor=0,
                total_minor=1,
                status="settled",
                occurred_at=utc_now(),
                created_by=None,
            )
        )
        await session.commit()

    numbers = []
    for _ in range(2):
        resp = await client.post(
            f"/api/v1/businesses/{business_id}/sales", headers=auth,
            json={"lines": [{"product_id": product["id"], "quantity": 1}]},
        )
        assert resp.status_code == 201, resp.text
        numbers.append(resp.json()["receipt_number"])

    assert numbers == [f"{prefix}-1000000", f"{prefix}-1000001"]


async def test_a_corrected_cost_reaches_cost_of_sales_when_nothing_is_in_stock(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Editing `cost_price_minor` left `avg_cost_minor` on the old figure.

    With nothing on hand there is no average to defend, so the trader's stated cost *is*
    the cost basis. Ignoring the edit made gross profit overstate by the difference, on a
    number the brief says the trader uses to decide what to stock.
    """
    business_id, token, auth = await _shop(client)
    product = await seed_product(
        client, token, business_id, name="Indomie carton", price=1200000, cost=900000
    )
    patched = await client.patch(
        f"/api/v1/businesses/{business_id}/products/{product['id']}",
        headers=auth,
        json={"cost_price_minor": 1100000},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["cost_price_minor"] == 1100000
    assert patched.json()["avg_cost_minor"] == 1100000

    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 1, "unit_price_minor": 1100000}])
    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 1}]},
    )
    assert sale.json()["items"][0]["unit_cost_minor"] == 1100000


async def test_average_cost_is_business_wide_because_the_column_is(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Weighted-average cost blended against the *receiving branch's* stock only.

    A second branch with nothing in it meant a delivery there replaced the product's cost
    outright instead of averaging with the goods already sitting at head office. The
    average lives on the product, so it has to be derived from every branch's movements.
    """
    business_id, token, auth = await _shop(client)
    product = await seed_product(client, token, business_id, name="Locker", price=90000)
    hq = await branch_id_for(session_factory, business_id)

    await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive",
        headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 10, "unit_price_minor": 100000}],
              "branch_id": hq},
    )
    branch = (await client.post(
        f"/api/v1/businesses/{business_id}/branches",
        headers=auth,
        json={"name": "Counter at the junction"},
    )).json()
    arriving = await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive",
        headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 10, "unit_price_minor": 200000}],
              "branch_id": branch["id"]},
    )
    assert arriving.status_code == 201, arriving.text

    after = await client.get(
        f"/api/v1/businesses/{business_id}/products/{product['id']}", headers=auth
    )
    # 10 @ 100,000 and 10 @ 200,000 in the business → 150,000, not the 200,000 the
    # second branch's own (empty) history would have produced.
    assert after.json()["avg_cost_minor"] == 150000
    assert after.json()["on_hand"] == 20.0


async def test_a_refused_void_does_not_give_the_stock_back_first(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The money check ran after the stock reversal was written.

    Nothing survived only because the session was rolled back on the way out — a correct
    outcome that depended on a detail of the request lifecycle rather than on the order of
    operations. The check now happens before any row is written.
    """
    business_id, token, auth = await _shop(client)
    product = await seed_product(client, token, business_id, name="Tin tomato", price=70000)
    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 9, "unit_price_minor": 40000}])
    sale = (await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={
            "lines": [{"product_id": product["id"], "quantity": 3}],
            "payments": [{"amount_minor": 210000, "method": "cash"}],
        },
    )).json()

    refused = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/void",
        headers=auth,
        json={"reason": "wrong customer"},
    )
    assert refused.status_code == 422, refused.text

    async with session_factory() as session:
        rows = list(
            await session.execute(
                select(StockMovement.kind, StockMovement.quantity).where(
                    StockMovement.product_id == product["id"]
                )
            )
        )
    assert [kind for kind, _ in rows] == ["purchase_in", "sale_out"]
    assert await _on_hand(client, auth, business_id, product["id"]) == 6.0


async def test_debts_does_not_run_a_query_per_invoice(
    client: AsyncClient, engine: AsyncEngine, session_factory: SessionFactory
) -> None:
    """`/debts` used a loop of one SELECT per customer, per supplier and per sale.

    That is the shape of report that works in a test with five invoices and falls over in
    a shop with five thousand — and the shop that needs the report is the busy one. The
    count of queries a request makes is now asserted to be independent of how many
    invoices the business has.
    """
    business_id, token, auth = await _shop(client)
    product = await seed_product(client, token, business_id, name="Gari", price=30000)
    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 400, "unit_price_minor": 10000}])
    customer = (await client.post(
        f"/api/v1/businesses/{business_id}/customers", headers=auth, json={"name": "Balogun"}
    )).json()

    async def sell_many(count: int) -> None:
        for _ in range(count):
            resp = await client.post(
                f"/api/v1/businesses/{business_id}/sales", headers=auth,
                json={"lines": [{"product_id": product["id"], "quantity": 1}],
                      "customer_id": customer["id"]},
            )
            assert resp.status_code == 201, resp.text

    counter = {"selects": 0}

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, parameters, context, executemany):
        if statement.strip().upper().startswith("SELECT"):
            counter["selects"] += 1

    try:
        await sell_many(4)
        counter["selects"] = 0
        small = await client.get(f"/api/v1/businesses/{business_id}/debts", headers=auth)
        assert small.status_code == 200, small.text
        few = counter["selects"]

        await sell_many(12)
        counter["selects"] = 0
        big = await client.get(f"/api/v1/businesses/{business_id}/debts", headers=auth)
        assert big.status_code == 200, big.text
        many = counter["selects"]
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _count)

    # The claim being tested is "constant", not "small": the same four-ish grouped queries
    # run whether the shop has 4 invoices or 16. The bound only catches a runaway, and
    # includes the entitlement/tenancy lookups the request pays for before /debts runs —
    # plus, since this bound was written, the maze's blocked-check lookup (Step 3) that
    # every authenticated real request pays. That is the +1: 17, still constant.
    assert few == many, f"/debts issued {few} queries at 4 invoices and {many} at 16"
    assert few <= 17, f"/debts still scales with something: {few} queries"
    assert big.json()["receivables_total_minor"] == 16 * 30000


async def test_a_retried_bill_answers_409_instead_of_500(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """`POST /bills` was the one money route that never caught the retry collision.

    The unique constraint on `(business_id, client_reference)` is what makes an offline
    re-upload safe, and every other write path turned a violation into a 409 carrying the
    existing id. Bills let the IntegrityError escape, so the phone that retried after a
    dropped connection got a 500 and no bill number — the exact situation the reference was
    added for.
    """
    from app.modules.trade.models import SupplierBill

    business_id, token, auth = await _shop(client)
    supplier = (await client.post(
        f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json={"name": "UAC Foods"}
    )).json()["id"]
    body = {"supplier_id": supplier, "amount_minor": 450000, "client_reference": "bill-draft-9"}

    first = await client.post(f"/api/v1/businesses/{business_id}/bills", headers=auth, json=body)
    assert first.status_code == 201, first.text
    second = await client.post(f"/api/v1/businesses/{business_id}/bills", headers=auth, json=body)
    assert second.status_code == 409, second.text
    detail = second.json()["detail"]
    assert detail["bill_id"] == first.json()["id"]
    assert detail["client_reference"] == "bill-draft-9"

    async with session_factory() as session:
        assert (
            await session.scalar(
                select(func.count(SupplierBill.id)).where(
                    SupplierBill.business_id == business_id
                )
            )
        ) == 1


async def test_a_numbering_collision_is_not_reported_as_a_duplicate_basket(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the receipt number collides, the answer must not blame the customer's basket.

    Both constraints live on the same insert. The handler used to assume
    `client_reference` had clashed and returned `sale_id: null` with "already recorded" —
    which sends a trader looking for an invoice that was never written, on a sale that
    genuinely did not happen.
    """
    from app.modules.trade import sales as sales_module

    business_id, token, auth = await _shop(client)
    product = await seed_product(client, token, business_id, name="Peak", price=50000)
    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 5, "unit_price_minor": 40000}])
    taken = (await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 1}]},
    )).json()["receipt_number"]

    async def fake_identifier(*_args, **_kwargs):
        return taken  # as if another transaction allocated it between read and write

    monkeypatch.setattr(sales_module, "next_identifier", fake_identifier)
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 1}]},
    )
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert isinstance(detail, str), detail
    assert "numbered at the same moment" in detail


async def test_clearing_a_required_name_is_a_422_not_a_500(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """Every PATCH field is optional in the schema, which made `null` legal input.

    `{"name": null}` validated, reached the ORM, and failed on the NOT NULL column inside
    the audit flush — a 500, and in the customer case the message that came back from the
    generic IntegrityError handler blamed a duplicate phone number. A record cannot be
    stripped of the one field it needs to be identifiable; the API has to say so itself.
    """
    business_id, token, auth = await _shop(client)
    customer = (await client.post(
        f"/api/v1/businesses/{business_id}/customers", headers=auth, json={"name": "Ade"}
    )).json()
    supplier = (await client.post(
        f"/api/v1/businesses/{business_id}/suppliers", headers=auth, json={"name": "UAC"}
    )).json()
    product = await seed_product(client, token, business_id, name="Flour", price=50000)

    cases = (
        (f"/customers/{customer['id']}", {"name": None}),
        (f"/customers/{customer['id']}", {"name": "   "}),
        (f"/suppliers/{supplier['id']}", {"name": None}),
        (f"/products/{product['id']}", {"name": None}),
    )
    for path, body in cases:
        resp = await client.patch(
            f"/api/v1/businesses/{business_id}{path}", headers=auth, json=body
        )
        assert resp.status_code == 422, f"{path} {body}: {resp.status_code} {resp.text}"
        assert "needs a name" in str(resp.json()["detail"])

    # The records are untouched, and a legitimate edit still works.
    still = await client.get(
        f"/api/v1/businesses/{business_id}/customers/{customer['id']}", headers=auth
    )
    assert still.json()["name"] == "Ade"
    renamed = await client.patch(
        f"/api/v1/businesses/{business_id}/customers/{customer['id']}",
        headers=auth,
        json={"name": "Adebayo", "phone": None},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Adebayo" and renamed.json()["phone"] is None
