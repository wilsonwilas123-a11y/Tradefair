"""Expenses, supplier bills, the dashboard figures, debts and role gating.

The dashboard test is deliberately a single crafted month with every number worked out
by hand in the assertions, because the failure mode this feature has in real products is
subtle: revenue, cash and profit are conflated, and a trader who believes the app said
"profit" when it said "money came in" makes a purchasing decision that costs them stock.
"""

from pathlib import Path

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.trade_support import (
    add_member,
    branch_id_for,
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
    return business["id"], owner["access_token"], headers(owner["access_token"])


async def _build_month(client: AsyncClient, token: str, auth: dict, business_id: str) -> dict:
    """One trading period with a part-paid sale, a voided sale, a service line, an
    unpaid expense, a paid expense and a partly-paid supplier bill."""
    rice = await seed_product(
        client, token, business_id, name="Rice 50kg", price=4500000, cost=3800000,
        unit="bag", reorder_level=5,
    )
    oil = await seed_product(
        client, token, business_id, name="Groundnut oil 5L", price=1200000, cost=900000,
        unit="bottle", reorder_level=8,
    )
    delivery = await seed_product(
        client, token, business_id, name="Delivery to Mile 2", price=150000,
        track_stock=False, unit="trip",
    )
    customer = await client.post(
        f"/api/v1/businesses/{business_id}/customers",
        headers=auth,
        json={"name": "Mama Nkechi", "phone": "08055550001"},
    )
    assert customer.status_code == 201, customer.text

    await receive(client, token, business_id, [
        {"product_id": rice["id"], "quantity": 10, "unit_price_minor": 3800000},
        {"product_id": oil["id"], "quantity": 10, "unit_price_minor": 900000},
    ])

    # Sale 1: part-paid.
    sale_one = (await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [
                {"product_id": rice["id"], "quantity": 2},
                {"product_id": oil["id"], "quantity": 3, "unit_price_minor": 1300000},
            ],
            "customer_id": customer.json()["id"],
        },
    )).json()
    paid = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale_one['id']}/payments",
        headers=auth,
        json={"amount_minor": 5000000, "method": "cash"},
    )
    assert paid.status_code == 201, paid.text

    # Sale 2: paid then voided. Must vanish from revenue and from cash.
    sale_two = (await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [{"product_id": oil["id"], "quantity": 1}],
            "payments": [{"amount_minor": 1200000, "method": "cash"}],
        },
    )).json()
    voided = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale_two['id']}/void",
        headers=auth,
        json={"reason": "buyer could not pay the balance", "payment_handling": "issue_refund"},
    )
    assert voided.status_code == 200, voided.text

    # Sale 3: a service line with no cost basis.
    sale_three = (await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [{"product_id": delivery["id"], "quantity": 1}],
            "customer_id": customer.json()["id"],
        },
    )).json()
    assert sale_three["items"][0]["unit_cost_minor"] is None

    # Expenses: one paid, one still owed.
    transport = await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=auth,
        json={"category": "transport", "amount_minor": 250000, "method": "cash",
              "description": "keke to the market"},
    )
    assert transport.status_code == 201, transport.text
    rent = await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=auth,
        json={"category": "rent", "amount_minor": 600000, "paid": False},
    )
    assert rent.status_code == 201, rent.text
    assert rent.json()["is_paid"] is False

    # Supplier bill, partly paid, goods received with it.
    garri = await seed_product(
        client, token, business_id, name="Garri 10kg", price=450000, unit="bag"
    )
    supplier = await client.post(
        f"/api/v1/businesses/{business_id}/suppliers",
        headers=auth,
        json={"name": "Baba Garri", "phone": "08055550002", "category": "grains"},
    )
    assert supplier.status_code == 201, supplier.text
    bill = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={
            "supplier_id": supplier.json()["id"],
            "amount_minor": 1500000,
            "description": "5 bags on credit",
            "receive_into_stock": True,
            "lines": [{"product_id": garri["id"], "quantity": 5, "unit_price_minor": 300000}],
        },
    )
    assert bill.status_code == 201, bill.text
    bill_body = bill.json()
    assert bill_body["balance_minor"] == 1500000

    part = await client.post(
        f"/api/v1/businesses/{business_id}/bills/{bill_body['id']}/payments",
        headers=auth,
        json={"amount_minor": 500000, "method": "transfer"},
    )
    assert part.status_code == 201, part.text
    assert part.json()["status"] == "partial"

    return {
        "rice": rice,
        "oil": oil,
        "delivery": delivery,
        "garri": garri,
        "customer_id": customer.json()["id"],
        "supplier_id": supplier.json()["id"],
        "sale_one": sale_one,
        "sale_two": sale_two,
        "sale_three": sale_three,
        "bill": bill_body,
        "rent": rent.json(),
    }


async def test_dashboard_separates_revenue_cash_profit_and_debt(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    await _build_month(client, token, auth, business_id)

    resp = await client.get(f"/api/v1/businesses/{business_id}/dashboard", headers=auth)
    assert resp.status_code == 200, resp.text
    board = resp.json()

    # Revenue = the two live invoices: (2×4.5m + 3×1.3m) + 150k. The voided one is out.
    assert board["revenue_minor"] == 12900000 + 150000
    assert board["invoiced_gross_minor"] == board["revenue_minor"]
    assert board["discounts_minor"] == 0
    # COGS from the per-line cost snapshots: 2×3.8m + 3×0.9m. The service line has
    # no cost, and that is reported rather than assumed to be zero profit.
    assert board["cogs_minor"] == 2 * 3800000 + 3 * 900000
    assert board["uncosted_sale_lines"] == 1
    assert board["gross_profit_minor"] == board["revenue_minor"] - board["cogs_minor"]

    # Expenses are the accrual figure: transport (paid) + rent (not yet paid).
    assert board["expenses_minor"] == 250000 + 600000
    assert board["net_profit_minor"] == board["gross_profit_minor"] - board["expenses_minor"]

    # Cash: 5m in on the part-paid sale. The voided sale paid 1.2m and refunded 1.2m.
    assert board["cash_received_minor"] == 5000000
    # Out: transport expense 250k + supplier bill payment 500k. Rent is not paid yet.
    assert board["cash_paid_out_minor"] == 250000 + 500000
    assert board["cash_flow_minor"] == 5000000 - 750000

    # Debts, all-time and not window-bound.
    assert board["receivables_minor"] == (12900000 + 150000) - 5000000
    assert board["payables_minor"] == 1500000 - 500000

    assert board["sales_count"] == 2
    assert board["units_sold"] == 6.0
    assert board["average_sale_minor"] == (12900000 + 150000) // 2
    assert board["top_products"][0]["name"] == "Rice 50kg"
    assert board["top_products"][0]["revenue_minor"] == 9000000
    assert board["currency"] == "NGN"

    # Oil: 10 received, 3 sold, 1 sold then voided back → 7, under the reorder point of 8.
    flagged = {item["name"]: item for item in board["products_below_reorder"]}
    assert "Groundnut oil 5L" in flagged
    assert flagged["Groundnut oil 5L"]["on_hand"] == 7.0
    assert "Rice 50kg" not in flagged  # 8 on hand, reorder point 5


async def test_dashboard_days_are_lagos_days(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """00:30 in Lagos is 23:30 UTC the day before — and it must land on the Lagos day.

    This is the quiet failure of every report built on UTC day slices: the shop's
    first sale of the 14th disappears into the 13th, and month-end never matches the
    trader's own diary.
    """
    business_id, token, auth = await _setup(client)
    product = await seed_product(client, token, business_id, name="Cold water", price=30000)
    await receive(client, token, business_id,
                  [{"product_id": product["id"], "quantity": 5, "unit_price_minor": 20000}])

    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [{"product_id": product["id"], "quantity": 2}],
            "occurred_at": "2026-12-14T00:30:00+01:00",
        },
    )
    assert sale.status_code == 201, sale.text
    assert sale.json()["occurred_at"].startswith("2026-12-13T23:30")  # stored as UTC

    on_the_14th = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth,
        params={"date_from": "2026-12-14", "date_to": "2026-12-14"},
    )).json()
    assert on_the_14th["revenue_minor"] == 60000
    assert on_the_14th["sales_count"] == 1

    on_the_13th = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth,
        params={"date_from": "2026-12-13", "date_to": "2026-12-13"},
    )).json()
    assert on_the_13th["revenue_minor"] == 0
    assert on_the_13th["sales_count"] == 0


async def test_dashboard_window_filters_the_period(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    await _build_month(client, token, auth, business_id)

    today = "2026-12-15"
    empty = await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth,
        params={"date_from": "2020-01-01", "date_to": "2020-01-31"},
    )
    assert empty.status_code == 200, empty.text
    board = empty.json()
    assert board["revenue_minor"] == 0
    assert board["cash_received_minor"] == 0
    assert board["sales_count"] == 0
    # Balances are deliberately not window-bound: money owed is owed today.
    assert board["receivables_minor"] > 0
    assert board["payables_minor"] == 1000000
    assert board["period"]["from"] == "2020-01-01"
    assert board["generated_at"].startswith("20")
    assert today  # document the run date; nothing depends on it


async def test_debts_lists_who_owes_whom(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    built = await _build_month(client, token, auth, business_id)

    resp = await client.get(f"/api/v1/businesses/{business_id}/debts", headers=auth)
    assert resp.status_code == 200, resp.text
    debts = resp.json()

    assert debts["receivables_total_minor"] == (12900000 + 150000) - 5000000
    assert debts["receivables"][0]["name"] == "Mama Nkechi"
    assert debts["payables_total_minor"] == 1000000
    assert debts["payables"][0]["name"] == "Baba Garri"
    assert debts["oldest_days"] == 0
    assert debts["currency"] == "NGN"

    per_customer = await client.get(
        f"/api/v1/businesses/{business_id}/customers/{built['customer_id']}/balance",
        headers=auth,
    )
    assert per_customer.status_code == 200, per_customer.text
    assert per_customer.json()["invoiced_minor"] == 12900000 + 150000
    assert per_customer.json()["received_minor"] == 5000000
    assert per_customer.json()["outstanding_minor"] == 8050000

    per_supplier = await client.get(
        f"/api/v1/businesses/{business_id}/suppliers/{built['supplier_id']}/payable",
        headers=auth,
    )
    assert per_supplier.json()["outstanding_minor"] == 1000000


async def test_expense_void_keeps_the_row_and_the_reason(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    expense = (await client.post(
        f"/api/v1/businesses/{business_id}/expenses", headers=auth,
        json={"category": "generator fuel", "amount_minor": 300000},
    )).json()

    void = await client.post(
        f"/api/v1/businesses/{business_id}/expenses/{expense['id']}/void",
        headers=auth,
        json={"reason": "entered the wrong day"},
    )
    assert void.status_code == 200, void.text
    assert void.json()["status"] == "voided"
    assert void.json()["void_reason"] == "entered the wrong day"

    listed = await client.get(
        f"/api/v1/businesses/{business_id}/expenses", headers=auth
    )
    row = next(item for item in listed.json() if item["id"] == expense["id"])
    assert row["status"] == "voided"
    assert row["amount_minor"] == 300000  # still there, just excluded from the maths

    board = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    assert board["expenses_minor"] == 0

    double = await client.post(
        f"/api/v1/businesses/{business_id}/expenses/{expense['id']}/void",
        headers=auth,
        json={"reason": "again"},
    )
    assert double.status_code == 409, double.text


async def test_unpaid_expense_can_be_paid_later(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    expense = (await client.post(
        f"/api/v1/businesses/{business_id}/expenses", headers=auth,
        json={"category": "rent", "amount_minor": 600000, "paid": False},
    )).json()
    assert expense["is_paid"] is False

    board = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    assert board["expenses_minor"] == 600000
    assert board["cash_paid_out_minor"] == 0

    paid = await client.post(
        f"/api/v1/businesses/{business_id}/expenses/{expense['id']}/pay",
        headers=auth,
        json={"method": "transfer"},
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["is_paid"] is True

    after = (await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )).json()
    # Accrual unchanged, cash moved.
    assert after["expenses_minor"] == 600000
    assert after["cash_paid_out_minor"] == 600000
    assert after["cash_flow_minor"] == -600000

    again = await client.post(
        f"/api/v1/businesses/{business_id}/expenses/{expense['id']}/pay",
        headers=auth,
        json={},
    )
    assert again.status_code == 409, again.text


async def test_bill_lines_must_match_the_bill_value(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    supplier = (await client.post(
        f"/api/v1/businesses/{business_id}/suppliers", headers=auth,
        json={"name": "Mismatch Supplier"},
    )).json()
    tin = await seed_product(client, token, business_id, name="Tin sardine", price=120000)

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/bills",
        headers=auth,
        json={
            "supplier_id": supplier["id"],
            "amount_minor": 900000,          # says 900k
            "receive_into_stock": True,
            "lines": [{"product_id": tin["id"], "quantity": 5, "unit_price_minor": 100000}],  # = 500k
        },
    )
    assert resp.status_code == 422, resp.text
    assert "lines add up to 500000" in resp.json()["detail"]

    # Nothing half-booked: the refused bill did not leave stock on the shelf.
    listed = await client.get(
        f"/api/v1/businesses/{business_id}/products/{tin['id']}", headers=auth
    )
    assert listed.json()["on_hand"] == 0.0


async def test_cash_sale_without_stock_is_rejected_end_to_end(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """A sale paid with cash still cannot sell stock the branch does not have."""
    business_id, token, auth = await _setup(client)
    soda = await seed_product(client, token, business_id, name="Soda crate", price=120000)
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={
            "lines": [{"product_id": soda["id"], "quantity": 3}],
            "payments": [{"amount_minor": 360000, "method": "cash"}],
        },
    )
    assert resp.status_code == 409, resp.text
    assert "Not enough stock" in resp.json()["detail"]


# ---------------------------------------------------------- permissions ----


async def test_cashier_can_sell_but_cannot_see_the_books(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    rice = await seed_product(
        client, token, business_id, name="Rice 50kg", price=4500000, cost=3800000
    )
    await receive(client, token, business_id,
                  [{"product_id": rice["id"], "quantity": 4, "unit_price_minor": 3800000}])

    cashier = await register_verified(
        client, phone="08031237777", email="cashier@example.com", full_name="Tunde Clerk"
    )
    # Reuse the business's built-in Cashier role, which already has
    # sales:create/read + inventory:read + customers:read and nothing financial.
    await add_member(
        session_factory,
        business_id=business_id,
        user_id=cashier["user"]["id"],
        role_name="Cashier",
    )
    cashier_headers = headers(cashier["access_token"])

    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=cashier_headers,
        json={"lines": [{"product_id": rice["id"], "quantity": 1}]},
    )
    assert sale.status_code == 201, sale.text

    for path in ("dashboard", "debts", "audit-events", "expenses"):
        denied = await client.get(
            f"/api/v1/businesses/{business_id}/{path}", headers=cashier_headers
        )
        assert denied.status_code == 403, f"{path}: {denied.status_code} {denied.text}"
        assert "financials:read" in str(denied.json()["detail"])

    expense = await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=cashier_headers,
        json={"category": "lunch", "amount_minor": 200000},
    )
    assert expense.status_code == 403, expense.text
    assert "expenses:manage" in str(expense.json()["detail"])

    # Money-side reads are shut, but the till still works: the sale exists.
    mine = await client.get(
        f"/api/v1/businesses/{business_id}/sales", headers=cashier_headers
    )
    assert mine.status_code == 200 and len(mine.json()) == 1

    owner_board = await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )
    assert owner_board.status_code == 200
    assert owner_board.json()["revenue_minor"] == 4500000


async def test_voiding_needs_the_delete_permission_not_just_create(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    bean = await seed_product(client, token, business_id, name="Beans", price=60000, unit="kg")
    await receive(client, token, business_id,
                  [{"product_id": bean["id"], "quantity": 5, "unit_price_minor": 40000}])
    sale = (await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={"lines": [{"product_id": bean["id"], "quantity": 1}]},
    )).json()

    clerk = await register_verified(
        client, phone="08031236666", email="clerk2@example.com", full_name="Amaka Clerk"
    )
    await add_member(
        session_factory,
        business_id=business_id,
        user_id=clerk["user"]["id"],
        permissions=["sales:create", "sales:read", "sales:edit", "inventory:read"],
        role_name="Senior Clerk",
    )
    clerk_headers = headers(clerk["access_token"])

    # Can take a payment...
    payment = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/payments",
        headers=clerk_headers,
        json={"amount_minor": 60000, "method": "cash"},
    )
    assert payment.status_code == 201, payment.text

    # ...but cannot reverse the invoice.
    denied = await client.post(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}/void",
        headers=clerk_headers,
        json={"reason": "trying anyway"},
    )
    assert denied.status_code == 403, denied.text
    assert "sales:delete" in str(denied.json()["detail"])


async def test_tenancy_holds_across_the_trade_routes(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    rice = await seed_product(client, token, business_id, name="Rice", price=4500000)
    await receive(client, token, business_id,
                  [{"product_id": rice["id"], "quantity": 4, "unit_price_minor": 3800000}])
    sale = (await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={"lines": [{"product_id": rice["id"], "quantity": 1}]},
    )).json()

    other = await register_verified(
        client, phone="08031235555", email="other@example.com", full_name="Ibrahim Stores"
    )
    other_business = await new_business(client, other["access_token"], "Ibrahim Stores")
    other_headers = headers(other["access_token"])

    # Same route shape, another tenant: 404, identical to a nonexistent id.
    for path, ident in (
        ("sales", sale["id"]),
        ("products", rice["id"]),
    ):
        probe = await client.get(
            f"/api/v1/businesses/{other_business['id']}/{path}/{ident}",
            headers=other_headers,
        )
        assert probe.status_code == 404, f"{path}: {probe.text}"
        missing = await client.get(
            f"/api/v1/businesses/{other_business['id']}/{path}/00000000-0000-0000-0000-000000000000",
            headers=other_headers,
        )
        assert missing.status_code == 404

    # A stranger with no membership at all is refused before the business is named.
    stranger = await register_verified(
        client, phone="08031234444", email="stranger@example.com", full_name="Nobody"
    )
    stranger_probe = await client.get(
        f"/api/v1/businesses/{business_id}/sales/{sale['id']}",
        headers=headers(stranger["access_token"]),
    )
    assert stranger_probe.status_code == 404, stranger_probe.text

    # And the second business's own figures stay clean.
    other_board = await client.get(
        f"/api/v1/businesses/{other_business['id']}/dashboard", headers=other_headers
    )
    assert other_board.status_code == 200, other_board.text
    assert other_board.json()["revenue_minor"] == 0
    assert other_board.json()["receivables_minor"] == 0


async def test_branch_defaults_to_headquarters(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, token, auth = await _setup(client)
    hq = await branch_id_for(session_factory, business_id)
    product = await seed_product(client, token, business_id, name="Stock fish", price=300000)
    result = await receive(client, token, business_id,
                           [{"product_id": product["id"], "quantity": 2, "unit_price_minor": 200000}])
    assert result["branch_id"] == hq

    sale = (await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 1}]},
    )).json()
    assert sale["branch_id"] == hq


def _load_dump_script():
    """Import backend/scripts/dump_api_docs.py so the test exercises the same code the
    generator runs, rather than a re-implementation that could pass while the tool fails."""
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "backend" / "scripts" / "dump_api_docs.py"
    spec = importlib.util.spec_from_file_location("dump_api_docs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_api_documentation_matches_the_running_app(client: AsyncClient) -> None:
    """`docs/API_DOCUMENTATION.md` claims its endpoint tables are generated from the app.

    This test is that claim, checked: it renders the tables the same way the script does
    and compares them against the file on disk. A new route that is not documented, or a
    documented route that was removed, fails here instead of surprising a client later.
    """
    module = _load_dump_script()
    document = (Path(__file__).resolve().parents[2] / "docs" / "API_DOCUMENTATION.md").read_text(
        encoding="utf-8"  # locale-independent: a cp1252 runner misreads em-dashes
    )
    spec = (await client.get("/openapi.json")).json()

    assert module.BEGIN in document and module.END in document, (
        "generated block markers missing from the document"
    )
    regenerated = module.splice(document, module.render(spec))
    assert regenerated == document, (
        "docs/API_DOCUMENTATION.md is stale — run `python scripts/dump_api_docs.py`"
    )


async def test_empty_sale_and_zero_quantity_are_refused(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """An invoice with no lines is not a sale, and a zero-quantity line is a typo that
    would otherwise create a real document with a zero total."""
    business_id, token, auth = await _setup(client)
    product = await seed_product(
        client, token, business_id, name="Milk 1L", price=80000, unit="litre"
    )

    empty = await client.post(
        f"/api/v1/businesses/{business_id}/sales", headers=auth, json={"lines": []}
    )
    assert empty.status_code == 422

    zero = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": 0}]},
    )
    assert zero.status_code == 422

    negative = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=auth,
        json={"lines": [{"product_id": product["id"], "quantity": -2}]},
    )
    assert negative.status_code == 422


async def test_dashboard_rejects_a_reversed_period(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    business_id, _token, auth = await _setup(client)

    response = await client.get(
        f"/api/v1/businesses/{business_id}/dashboard",
        headers=auth,
        params={"date_from": "2026-12-20", "date_to": "2026-12-01"},
    )
    assert response.status_code == 422
    assert "is after date_to" in str(response.json()["detail"])

    # An open-ended period is fine and must still work.
    open_ended = await client.get(
        f"/api/v1/businesses/{business_id}/dashboard",
        headers=auth,
        params={"date_from": "2026-12-01"},
    )
    assert open_ended.status_code == 200


async def test_an_expense_cannot_be_paid_twice(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    """The second payment would report cash leaving the shop twice for one cost."""
    business_id, _token, auth = await _setup(client)

    created = await client.post(
        f"/api/v1/businesses/{business_id}/expenses",
        headers=auth,
        json={"category": "transport", "amount_minor": 40000, "paid": True},
    )
    assert created.status_code == 201, created.text
    expense_id = created.json()["id"]
    # `is_paid` is the money state; `status` is the record lifecycle (recorded/voided).
    assert created.json()["is_paid"] is True
    assert created.json()["status"] == "recorded"

    again = await client.post(
        f"/api/v1/businesses/{business_id}/expenses/{expense_id}/pay",
        headers=auth,
        json={},
    )
    assert again.status_code == 409, again.text
    assert "already marked paid" in str(again.json()["detail"]).lower()

    # The ledger still shows one payment, and the cash figure is not doubled.
    dashboard = await client.get(
        f"/api/v1/businesses/{business_id}/dashboard", headers=auth
    )
    assert dashboard.json()["cash_paid_out_minor"] == 40000
    assert dashboard.json()["expenses_minor"] == 40000
