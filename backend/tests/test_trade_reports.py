"""Invoices, statements and reports."""

import csv
import io

from tests.trade_support import headers, new_business, receive, register_verified, seed_product


async def _shop(client):
    owner = await register_verified(client, phone="08036001101", email="r1@e.ng", full_name="Ngozi Eze")
    token = owner["access_token"]
    biz = await new_business(client, token, "Eze Frozen Foods")
    base = f"/api/v1/businesses/{biz['id']}"
    rice = await seed_product(client, token, biz["id"], name="Rice 50kg", price=5000000, cost=4000000,
                              reorder_level=5)
    await receive(client, token, biz["id"],
                  [{"product_id": rice["id"], "quantity": 10, "unit_price_minor": 4000000}])
    cust = await client.post(f"{base}/customers", headers=headers(token), json={"name": "Mama Tee"})
    return token, base, rice, cust.json()


async def test_invoice_statement_and_reports(client) -> None:
    token, base, rice, cust = await _shop(client)
    auth = headers(token)
    sale = await client.post(f"{base}/sales", headers=auth, json={
        "customer_id": cust["id"], "lines": [{"product_id": rice["id"], "quantity": 2}],
        "payments": [{"amount_minor": 3000000, "method": "transfer"}]})
    assert sale.status_code == 201, sale.text
    sid = sale.json()["id"]

    inv = (await client.get(f"{base}/sales/{sid}/invoice", headers=auth)).json()
    assert inv["seller"]["name"] == "Eze Frozen Foods" and inv["bill_to"]["name"] == "Mama Tee"
    assert inv["total_minor"] == 10000000 and inv["paid_minor"] == 3000000
    assert inv["amount_due_minor"] == 7000000 and inv["lines"][0]["description"] == "Rice 50kg"

    st = (await client.get(f"{base}/customers/{cust['id']}/statement", headers=auth)).json()
    assert [e["type"] for e in st["entries"]] == ["invoice", "payment"]
    assert st["closing_balance_minor"] == 7000000

    by_product = (await client.get(f"{base}/reports/sales?group_by=product", headers=auth)).json()
    assert by_product[0]["product"] == "Rice 50kg" and by_product[0]["revenue_minor"] == 10000000
    assert by_product[0]["gross_profit_minor"] == 2000000
    by_method = (await client.get(f"{base}/reports/sales?group_by=payment_method", headers=auth)).json()
    assert by_method == [{**by_method[0], "payment_method": "transfer", "revenue_minor": 3000000}]

    stock = (await client.get(f"{base}/reports/stock", headers=auth)).json()
    assert stock["products"][0]["on_hand"] == 8 and stock["cost_value_minor"] == 32000000
    assert stock["products"][0]["low_stock"] is False

    aging = (await client.get(f"{base}/reports/receivables-aging", headers=auth)).json()
    assert aging["total_minor"] == 7000000 and aging["buckets_minor"]["current"] == 7000000

    await client.post(f"{base}/expenses", headers=auth, json={"category": "rent", "amount_minor": 500000})
    await client.post(f"{base}/expenses", headers=auth,
                      json={"category": "rent", "amount_minor": 100000, "paid": False})
    exp = (await client.get(f"{base}/reports/expenses", headers=auth)).json()
    assert exp == [{"category": "rent", "count": 2, "total_minor": 600000,
                    "paid_minor": 500000, "unpaid_minor": 100000}]

    sup = await client.post(f"{base}/suppliers", headers=auth, json={"name": "Bola Wholesale"})
    await client.post(f"{base}/bills", headers=auth, json={
        "supplier_id": sup.json()["id"], "amount_minor": 900000, "amount_paid_now_minor": 400000})
    pay = (await client.get(f"{base}/reports/payables-aging", headers=auth)).json()
    assert pay["total_minor"] == 500000 and pay["bills"][0]["supplier"] == "Bola Wholesale"

    csv_res = await client.get(f"{base}/reports/sales?group_by=product&format=csv", headers=auth)
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert list(csv.DictReader(io.StringIO(csv_res.text)))[0]["revenue_minor"] == "10000000"


async def test_voided_sales_are_excluded_and_reports_need_permission(client) -> None:
    token, base, rice, _ = await _shop(client)
    auth = headers(token)
    sale = await client.post(f"{base}/sales", headers=auth, json={
        "lines": [{"product_id": rice["id"], "quantity": 1}],
        "payments": [{"amount_minor": 5000000}]})
    voided = await client.post(f"{base}/sales/{sale.json()['id']}/void", headers=auth, json={"reason": "mistake", "payment_handling": "issue_refund"})
    assert voided.status_code == 200, voided.text
    assert (await client.get(f"{base}/reports/sales", headers=auth)).json() == []
    assert (await client.get(f"{base}/sales/{sale.json()['id']}/invoice", headers=auth)).json()["amount_due_minor"] == 0

    other = await register_verified(client, phone="08036001102", email="r2@e.ng", full_name="Outsider")
    for path in ("reports/sales", "reports/stock", f"sales/{sale.json()['id']}/invoice"):
        res = await client.get(f"{base}/{path}", headers=headers(other["access_token"]))
        assert res.status_code in (403, 404), path


async def test_the_apps_sale_flow_end_to_end(client) -> None:
    """Exactly the calls RecordSaleScreen and the dashboard make."""
    owner = await register_verified(client, phone="08036001150", email="app@e.ng", full_name="App Owner")
    token = owner["access_token"]
    biz = await new_business(client, token, "Corner Shop")
    base, auth = f"/api/v1/businesses/{biz['id']}", headers(token)

    product = await client.post(f"{base}/products", headers=auth, json={
        "name": "Sachet water", "sale_price_minor": 20000, "track_stock": False})
    assert product.status_code == 201, product.text
    body = {"lines": [{"product_id": product.json()["id"], "quantity": 3, "unit_price_minor": 20000}],
            "payments": [], "client_reference": "app-test-1"}
    first = await client.post(f"{base}/sales", headers=auth, json=body)
    assert first.status_code == 201, first.text  # credit sale: no payment rows
    retry = await client.post(f"{base}/sales", headers=auth, json=body)
    assert retry.status_code == 409 and "already" in retry.json()["detail"]["message"], retry.text

    from datetime import datetime
    from app.core.time import LAGOS_TZ
    today = datetime.now(LAGOS_TZ).date().isoformat()
    dash = (await client.get(f"{base}/dashboard?date_from={today}&date_to={today}", headers=auth)).json()
    assert dash["sales_count"] == 1 and dash["revenue_minor"] == 60000
    debts = (await client.get(f"{base}/debts", headers=auth)).json()
    assert "receivables" in debts and "receivables_total_minor" in debts
    listed = (await client.get(f"{base}/products", headers=auth)).json()
    assert listed[0]["name"] == "Sachet water" and listed[0]["track_stock"] is False


async def test_business_insights(client) -> None:
    token, base, rice, _ = await _shop(client)           # 10 bags in at cost 4,000,000
    auth = headers(token)
    for _ in range(4):
        sale = await client.post(f"{base}/sales", headers=auth, json={
            "lines": [{"product_id": rice["id"], "quantity": 2}], "payments": [{"amount_minor": 10000000}]})
        assert sale.status_code == 201, sale.text
    dem = (await client.get(f"{base}/insights/demand", headers=auth)).json()
    assert dem[0]["name"] == "Rice 50kg" and dem[0]["total_units"] == 8 and len(dem[0]["weekly_units"]) == 8
    fc = (await client.get(f"{base}/insights/stock-forecast?days=28", headers=auth)).json()[0]
    assert fc["on_hand"] == 2 and fc["avg_daily_units"] == round(8 / 28, 3)
    assert fc["days_of_cover"] == 7.0 and fc["status"] == "low" and fc["stockout_date"]
    profit = (await client.get(f"{base}/insights/profit", headers=auth)).json()
    assert profit["revenue_minor"] == 40000000 and profit["gross_profit_minor"] == 8000000
    assert profit["gross_margin_pct"] == 20.0 and profit["top_products"][0]["margin_pct"] == 20.0
    buy = (await client.get(f"{base}/insights/purchasing?lead_time_days=7&cover_days=14", headers=auth)).json()
    line = buy["items"][0]
    assert line["suggested_quantity"] == 4 and line["estimated_cost_minor"] == 16000000  # 6 needed - 2 held
    assert "Sells about" in line["reason"]
    outsider = await register_verified(client, phone="08036001199", email="o@e.ng", full_name="Out Sider")
    assert (await client.get(f"{base}/insights/profit", headers=headers(outsider["access_token"]))).status_code in (403, 404)
