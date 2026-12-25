"""Market intelligence from reported prices, and delivery partners with billing."""

import hashlib
import hmac
import json
import time

from app.core.config import get_settings  # noqa: F401
from tests.test_marketplace import _go_public, _publish, _seller
from tests.trade_support import headers, register_verified, seed_product


async def _user(client, n):
    return await register_verified(client, phone=f"0803900{n:04d}", email=f"m{n}@e.ng", full_name=f"Trader {n}")


async def test_recommendations_use_median_distance_and_say_how_sure_they_are(client) -> None:
    owner = await _user(client, 1)
    tok = owner["access_token"]
    biz = (await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Ada Stores", "category": "frozen_food", "operating_type": "both", "state": "Lagos", "city": "Ikeja"})).json()
    base = f"/api/v1/businesses/{biz['id']}"
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000, cost=4000000, unit="bag")
    mile12 = (await client.post("/api/v1/markets", headers=headers(tok), json={
        "name": "Mile 12", "city": "Lagos", "state": "Lagos", "latitude": 6.6018, "longitude": 3.3992})).json()
    ojota = (await client.post("/api/v1/markets", headers=headers(tok), json={
        "name": "Ojota", "city": "Lagos", "state": "Lagos", "latitude": 6.5833, "longitude": 3.3833})).json()
    dup = await client.post("/api/v1/markets", headers=headers(tok), json={
        "name": "Mile 12", "city": "Lagos", "state": "Lagos", "latitude": 6.6, "longitude": 3.4})
    assert dup.status_code == 409
    for price in (4200000, 4300000, 9900000):                       # one wild report
        r = await client.post(f"/api/v1/markets/{mile12['id']}/prices", headers=headers(tok),
                              json={"product_name": "  rice 50KG ", "unit": "bag", "price_minor": price})
        assert r.status_code == 201, r.text
    await client.post(f"/api/v1/markets/{ojota['id']}/prices", headers=headers(tok),
                      json={"product_name": "Rice 50kg", "unit": "bag", "price_minor": 4100000})

    rec = (await client.get(f"{base}/market-intel/recommendations", headers=headers(tok), params={
        "product_id": rice["id"], "quantity": 10, "origin_lat": 6.6, "origin_lng": 3.35, "cost_per_km_minor": 10000})).json()
    by = {m["market"]: m for m in rec["markets"]}
    assert by["Mile 12"]["median_price_minor"] == 4300000 and by["Mile 12"]["reports"] == 3
    assert by["Mile 12"]["confidence"] == "medium" and by["Ojota"]["confidence"] == "low"
    assert by["Ojota"]["distance_km"] > 0 and rec["transport_included"] is True
    assert by["Ojota"]["landed_cost_minor"] == 41000000 + by["Ojota"]["transport_cost_minor"]
    assert by["Ojota"]["vs_my_cost_pct"] == 2.5                      # 4.1m vs own cost 4.0m
    assert rec["markets"][0]["landed_cost_minor"] <= rec["markets"][1]["landed_cost_minor"]
    assert "road_factor" in rec["assumptions"]

    plan = (await client.post(f"{base}/market-intel/shopping-plan", headers=headers(tok), json={
        "items": [{"product_id": rice["id"], "quantity": 10}], "origin_lat": 6.6, "origin_lng": 3.35,
        "cost_per_km_minor": 10000})).json()
    assert plan["items"][0]["market"] == "Ojota" and plan["route"]["stops"][-1]["market"] == "Back to start"
    assert plan["estimated_total_minor"] == plan["goods_cost_minor"] + plan["route"]["transport_cost_minor"]

    other = await seed_product(client, tok, biz["id"], name="Unpriced oil", price=100, cost=50)
    none = (await client.post(f"{base}/market-intel/shopping-plan", headers=headers(tok), json={
        "items": [{"product_id": other["id"], "quantity": 1}], "origin_lat": 6.6, "origin_lng": 3.35})).json()
    assert none["no_price_data_for"] == ["Unpriced oil"] and none["items"] == []
    stranger = await _user(client, 2)
    assert (await client.get(f"{base}/market-intel/recommendations?product=rice",
                             headers=headers(stranger["access_token"]))).status_code == 404


def _sign(secret, body, ts=None):
    ts = str(int(ts or time.time()))
    return ts, hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


async def _make_admin(session_factory, user_id):
    from sqlalchemy import update

    from app.modules.auth.models import User
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == user_id).values(is_admin=True))
        await db.commit()


async def test_delivery_partner_flow_billing_and_webhook_security(client, session_factory) -> None:
    tok, biz, base, rice = await _seller(client, phone="08039100001")
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    listing = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]
    buyer = await register_verified(client, phone="08039100002", email="pb@e.ng", full_name="Parcel Buyer")
    admin = await register_verified(client, phone="08039100003", email="pa@e.ng", full_name="Platform Admin")
    me = (await client.get("/api/v1/auth/me", headers=headers(admin["access_token"]))).json()
    await _make_admin(session_factory, me["id"])
    ah, th, bh = headers(admin["access_token"]), headers(tok), headers(buyer["access_token"])

    forbidden = await client.post("/api/v1/admin/partners", headers=th, json={"slug": "swift", "name": "Swift", "kind": "delivery"})
    assert forbidden.status_code == 403
    created = await client.post("/api/v1/admin/partners", headers=ah, json={
        "slug": "swift-go", "name": "Swift Go", "kind": "delivery", "fee_flat_minor": 150000, "fee_bps": 100})
    assert created.status_code == 201, created.text
    secret, pid = created.json()["webhook_secret"], created.json()["id"]
    assert "webhook_secret" not in (await client.get("/api/v1/admin/partners", headers=ah)).text

    order = (await client.post("/api/v1/marketplace/orders", headers=bh,
                               json={"lines": [{"listing_id": listing["id"], "quantity": 4}]})).json()
    req = {"order_id": order["id"], "partner_id": pid, "pickup_address": "12 Allen Ave, Ikeja",
           "dropoff_address": "5 Marina, Lagos Island"}
    assert (await client.post(f"{base}/deliveries", headers=th, json=req)).status_code == 404   # not enabled
    assert (await client.put(f"{base}/partners/{pid}", headers=th)).status_code == 204
    assert (await client.post(f"{base}/deliveries", headers=th, json=req)).status_code == 409   # not approved yet
    await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={})
    delivery = await client.post(f"{base}/deliveries", headers=th, json=req)
    assert delivery.status_code == 201, delivery.text
    code = delivery.json()["tracking_code"]
    assert (await client.post(f"{base}/deliveries", headers=th, json=req)).status_code == 409   # one at a time

    def hook(payload, secret=secret, ts=None, sig=None):
        body = json.dumps(payload).encode()
        t, s = _sign(secret, body, ts)
        return client.post("/api/v1/partners/swift-go/webhook", content=body,
                           headers={"X-TradeFair-Timestamp": t, "X-TradeFair-Signature": sig or s,
                                    "Content-Type": "application/json"})

    assert (await hook({"tracking_code": code, "status": "accepted"}, secret="wrong")).status_code == 401
    assert (await hook({"tracking_code": code, "status": "accepted"}, ts=time.time() - 3600)).status_code == 401
    assert (await client.post("/api/v1/partners/nobody/webhook", content=b"{}")).status_code == 401
    assert (await hook({"tracking_code": code, "status": "delivered"})).status_code == 409      # skipped steps
    assert (await hook({"tracking_code": code, "status": "accepted"})).json()["changed"] is True
    assert (await hook({"tracking_code": code, "status": "accepted"})).json()["changed"] is False  # replay
    await hook({"tracking_code": code, "status": "picked_up"})
    assert (await client.get(f"{base}/orders/{order['id']}", headers=th)).json()["status"] == "shipped"
    assert (await hook({"tracking_code": code, "status": "delivered"})).json()["changed"] is True
    await hook({"tracking_code": code, "status": "delivered"})                                   # no second charge

    period = time.strftime("%Y-%m", time.gmtime())
    mine = (await client.get(f"{base}/partners/billing?period={period}", headers=th)).json()
    # flat fee + 1% of 4 x 50,000
    assert mine["total_minor"] == 150000 + 20000000 * 100 // 10000
    # Typed on purpose. Postgres answers `sum(bigint)` with numeric, which arrives as a Decimal and serialises
    # as the string "350000" — equal to nothing, and an arithmetic error waiting in the app. SQLite returns an
    # int, so only the Postgres tier can catch this.
    assert isinstance(mine["total_minor"], int), type(mine["total_minor"])
    assert mine["businesses"][0]["deliveries"] == 1
    assert (await client.get(f"{base}/partners/billing?period=2026-13", headers=th)).status_code == 422
    admin_view = (await client.get(f"/api/v1/admin/partners/{pid}/billing?period={period}", headers=ah)).json()
    assert admin_view["total_minor"] == mine["total_minor"]
    assert (await client.post(f"/api/v1/admin/partners/{pid}/billing/{period}/settle", headers=ah,
                              json={"status": "paid"})).json() == {"updated": 0}                 # must be invoiced first
    assert (await client.post(f"/api/v1/admin/partners/{pid}/billing/{period}/settle", headers=ah,
                              json={"status": "invoiced"})).json() == {"updated": 1}
    done = (await client.get(f"{base}/deliveries", headers=th)).json()[0]
    assert done["status"] == "delivered" and [h["status"] for h in done["history"]][-1] == "delivered"
    room = (await client.get("/api/v1/chat/conversations", headers=bh)).json()
    msgs = (await client.get(f"/api/v1/chat/conversations/{room[0]['id']}/messages", headers=bh)).json()
    assert any("picked up" in (m["body"] or "") for m in msgs)

async def test_partner_consent_and_insight_payloads_match_the_app(client, session_factory) -> None:
    """Field names the screens read by name.

    `frontend/src/services/api.ts` types these responses and `DeliveryScreen`, `ConsentScreen` and
    `InsightsScreen` index them directly, so renaming a key on the server has to fail here rather
    than render an empty card on a trader's phone.
    """
    tok, biz, base, rice = await _seller(client, phone="08039200001")
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    listing = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]
    buyer = await register_verified(client, phone="08039200002", email="cb@e.ng", full_name="Contract Buyer")
    admin = await register_verified(client, phone="08039200003", email="ca@e.ng", full_name="Contract Admin")
    me = (await client.get("/api/v1/auth/me", headers=headers(admin["access_token"]))).json()
    await _make_admin(session_factory, me["id"])
    ah, th, bh = headers(admin["access_token"]), headers(tok), headers(buyer["access_token"])

    created = await client.post("/api/v1/admin/partners", headers=ah, json={
        "slug": "abuja-riders", "name": "Abuja Riders", "kind": "delivery",
        "fee_flat_minor": 120000, "fee_bps": 150})
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    assert set((await client.get(f"{base}/partners", headers=th)).json()[0]) == {
        "id", "slug", "name", "kind", "is_active", "fee_flat_minor", "fee_bps", "region", "enabled"}
    # The list only ever carries active partners, and nothing is enabled until the owner says so.
    listed = (await client.get(f"{base}/partners", headers=th)).json()[0]
    assert listed["enabled"] is False and listed["is_active"] is True

    order = (await client.post("/api/v1/marketplace/orders", headers=bh,
                               json={"lines": [{"listing_id": listing["id"], "quantity": 4}]})).json()
    await client.put(f"{base}/partners/{pid}", headers=th)
    await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={})
    booked = await client.post(f"{base}/deliveries", headers=th, json={
        "order_id": order["id"], "partner_id": pid, "pickup_address": "9 Wuse Way, Abuja",
        "dropoff_address": "2 Garki Road, Abuja", "contact_phone": "08039200001"})
    assert booked.status_code == 201, booked.text
    assert set(booked.json()) == {"id", "order_id", "partner", "tracking_code", "status", "pickup_address",
                                  "dropoff_address", "fee_minor", "platform_fee_minor", "total_fee_minor",
                                  "created_at", "history", "external_ref",
                                  "pickup_lat", "pickup_lng", "dropoff_lat", "dropoff_lng"}
    assert set(booked.json()["history"][0]) == {"status", "note", "at"}
    # The screen only labels a fee once it exists, so it must still be null mid-flight.
    assert booked.json()["status"] == "requested" and booked.json()["fee_minor"] is None
    assert booked.json()["platform_fee_minor"] == 20000  # the NGN 200 regional TradeFair service fee
    assert booked.json()["tracking_code"].startswith("TFD-")

    # Run the job to completion the way a partner would, then close the order so a sale exists.
    secret = created.json()["webhook_secret"]
    code = booked.json()["tracking_code"]

    def hook(payload):
        body = json.dumps(payload).encode()
        ts, sig = _sign(secret, body)
        return client.post("/api/v1/partners/abuja-riders/webhook", content=body,
                           headers={"X-TradeFair-Timestamp": ts, "X-TradeFair-Signature": sig,
                                    "Content-Type": "application/json"})

    for step in ("accepted", "picked_up", "delivered"):
        assert (await hook({"tracking_code": code, "status": step})).status_code == 200, step
    settled = (await client.get(f"{base}/deliveries", headers=th)).json()[0]
    assert settled["status"] == "delivered"
    # 120,000 flat + 1.5% of 4 x 50,000 naira, floored — the same arithmetic the app previews.
    assert settled["fee_minor"] == 120000 + 20000000 * 150 // 10000
    completed = await client.post(f"{base}/orders/{order['id']}/complete", headers=th,
                                  json={"paid_method": "cash"})
    assert completed.status_code == 200, completed.text

    consents = (await client.get("/api/v1/me/consents", headers=th)).json()
    assert set(consents) == {
        "bandwidth_sharing",
        "marketing",
        "terms_of_service",
        "privacy_policy",
        "ai_assistant",
    }
    assert consents["bandwidth_sharing"] is None          # "no answer yet" is not the same as "no"
    saved = await client.put("/api/v1/me/consents/bandwidth_sharing", headers=th,
                             json={"granted": True, "version": "v1"})
    assert saved.status_code == 200, saved.text
    assert set(saved.json()) == {"kind", "granted", "version", "at"}
    assert (await client.get("/api/v1/me/consents", headers=th)).json()["bandwidth_sharing"]["granted"] is True
    assert (await client.put("/api/v1/me/consents/nope", headers=th,
                             json={"granted": True, "version": "v1"})).status_code == 404

    # Insights are plain arithmetic over the seller's own ledger and keep these shapes.
    demand = (await client.get(base + "/insights/demand", headers=th)).json()
    assert set(demand[0]) == {"product_id", "name", "weekly_units", "total_units",
                              "avg_weekly_units", "trend", "weekly_change_pct"}
    cover = (await client.get(base + "/insights/stock-forecast", headers=th)).json()
    assert set(cover[0]) == {"product_id", "name", "unit", "on_hand", "units_sold", "days_observed",
                             "avg_daily_units", "days_of_cover", "stockout_date", "status"}
    profit = (await client.get(base + "/insights/profit", headers=th)).json()
    assert set(profit) == {"days", "revenue_minor", "cogs_minor", "gross_profit_minor", "gross_margin_pct",
                           "expenses_minor", "net_profit_minor", "top_products", "weakest_products", "notes"}
    # A second product with nothing on the shelf is the case worth pinning: an empty shelf must
    # produce a restocking line, not an empty list the screen would render as "nothing to buy".
    empties = await seed_product(client, tok, biz["id"], name="Beans 100kg", price=9000000, cost=8000000, unit="bag")
    assert empties["id"] != rice["id"]
    bought = await client.post(base + "/stock/receive", headers=th, json={
        "lines": [{"product_id": empties["id"], "quantity": 2, "unit_price_minor": 8000000}]})
    assert bought.status_code == 201, bought.text
    sold_out = await client.post(base + "/sales", headers=th, json={
        "client_reference": "contract-sale-1",
        "lines": [{"product_id": empties["id"], "quantity": 2, "unit_price_minor": 9000000}],
    })
    assert sold_out.status_code == 201, sold_out.text
    # The shelf guard the trader depends on: you cannot sell what you do not have.
    oversell = await client.post(base + "/sales", headers=th, json={
        "client_reference": "contract-sale-2",
        "lines": [{"product_id": empties["id"], "quantity": 1, "unit_price_minor": 9000000}],
    })
    assert oversell.status_code == 409 and "Not enough stock" in oversell.text
    plan = (await client.get(base + "/insights/purchasing", headers=th,
                             params={"days": 28, "lead_time_days": 7, "cover_days": 14})).json()
    assert set(plan) == {"lead_time_days", "cover_days", "estimated_total_minor", "items"}
    line = next((i for i in plan["items"] if i["product_id"] == empties["id"]), None)
    assert line is not None, plan["items"]
    assert {"product_id", "name", "unit", "on_hand", "avg_daily_units", "suggested_quantity",
            "estimated_cost_minor", "status", "reason"} == set(line)
    assert line["status"] == "out_of_stock" and line["suggested_quantity"] > 0
