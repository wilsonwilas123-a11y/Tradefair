"""Saved locations: buyer default delivery address and the seller shop pin.

Both are resolved by the Google Maps picker on the device and stored
verbatim ({lat, lng, formatted_address}); the server never re-geocodes.
These tests pin the storage/API contract and the booking-time snapshot —
not Google's behaviour.
"""

from sqlalchemy import select

from app.modules.partners.models import Partner
from tests.trade_support import headers, new_business, receive, register_verified, seed_product

SHOP_PIN = {"location_lat": 6.465, "location_lng": 3.394, "location_address": "9 Wuse Way, Abuja, Nigeria"}
BUYER_HOME = {"lat": 6.428, "lng": 3.421, "formatted_address": "2 Garki Road, Abuja, Nigeria"}


async def test_buyer_default_delivery_address_round_trips(client) -> None:
    user = await register_verified(client, phone="08063000001", email="homebuyer@example.com")
    tok = user["access_token"]

    me = (await client.get("/api/v1/auth/me", headers=headers(tok))).json()
    assert me["default_delivery_lat"] is None and me["default_delivery_address"] is None

    saved = await client.put("/api/v1/auth/me/delivery-address", headers=headers(tok), json=BUYER_HOME)
    assert saved.status_code == 200, saved.text
    assert saved.json() == BUYER_HOME

    # Re-reading the profile returns the same pin — no re-geocoding, no drift.
    me = (await client.get("/api/v1/auth/me", headers=headers(tok))).json()
    assert me["default_delivery_lat"] == BUYER_HOME["lat"]
    assert me["default_delivery_lng"] == BUYER_HOME["lng"]
    assert me["default_delivery_address"] == BUYER_HOME["formatted_address"]


async def test_delivery_address_validation(client) -> None:
    user = await register_verified(client, phone="08063000002", email="homebad@example.com")
    tok = headers(user["access_token"])
    for bad in (
        {"lat": 999, "lng": 3.4, "formatted_address": "Somewhere"},          # latitude out of range
        {"lat": 6.4, "lng": -999, "formatted_address": "Somewhere"},         # longitude out of range
        {"lat": 6.4, "lng": 3.4, "formatted_address": "   "},                # blank address
        {"lat": 6.4, "lng": 3.4},                                            # missing address
        {"lat": 6.4, "lng": 3.4, "formatted_address": "Ok", "extra": 1},     # unknown field
    ):
        resp = await client.put("/api/v1/auth/me/delivery-address", headers=tok, json=bad)
        assert resp.status_code == 422, (bad, resp.text)


async def test_business_create_accepts_complete_pin_only(client) -> None:
    user = await register_verified(client, phone="08063000003", email="pinshop@example.com")
    tok = headers(user["access_token"])
    base = {"name": "Pin Shop", "category": "frozen_food", "operating_type": "both",
            "state": "Lagos", "city": "Ikeja"}

    created = await client.post("/api/v1/businesses", headers=tok, json={**base, **SHOP_PIN})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["location_lat"] == SHOP_PIN["location_lat"]
    assert body["location_lng"] == SHOP_PIN["location_lng"]
    assert body["location_address"] == SHOP_PIN["location_address"]

    # A partial pin (coordinates without the formatted address) is refused,
    # not stored half-usable.
    partial = await client.post("/api/v1/businesses", headers=tok, json={
        **base, "name": "Partial Shop", "location_lat": 6.4, "location_lng": 3.3})
    assert partial.status_code == 422, partial.text


async def test_business_location_update_requires_manage_access(client) -> None:
    owner = await register_verified(client, phone="08063000004", email="pinowner@example.com")
    biz = await new_business(client, owner["access_token"], "Movable Pin Store")
    url = f"/api/v1/businesses/{biz['id']}/location"
    payload = {"lat": 6.465, "lng": 3.394, "formatted_address": "9 Wuse Way, Abuja, Nigeria"}

    saved = await client.put(url, headers=headers(owner["access_token"]), json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json() == payload

    fetched = (await client.get(f"/api/v1/businesses/{biz['id']}",
                                 headers=headers(owner["access_token"]))).json()
    assert fetched["location_lat"] == payload["lat"]
    assert fetched["location_address"] == payload["formatted_address"]

    # A stranger (valid account, no membership) cannot move someone else's pin.
    stranger = await register_verified(client, phone="08063000005", email="pinstranger@example.com")
    denied = await client.put(url, headers=headers(stranger["access_token"]), json=payload)
    assert denied.status_code in (403, 404), denied.text


async def test_booking_snapshots_saved_coordinates(client, session_factory) -> None:
    """Pickup = seller shop pin, drop-off = buyer default address, both stored
    on the job at booking time so map pins survive later profile changes."""
    owner = await register_verified(client, phone="08063000006", email="snapowner@example.com")
    tok = owner["access_token"]
    created = await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Snapshot Stores", "category": "frozen_food", "operating_type": "both",
        "state": "Lagos", "city": "Ikeja", **SHOP_PIN})
    assert created.status_code == 201, created.text
    biz = created.json()
    base = f"/api/v1/businesses/{biz['id']}"

    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000,
                              cost=4000000, category="Grains")
    await receive(client, tok, biz["id"],
                  [{"product_id": rice["id"], "quantity": 20, "unit_price_minor": 4000000}])
    published = await client.put(f"{base}/listings/{rice['id']}", headers=headers(tok), json={
        "description": "Long grain", "min_order_quantity": 2,
        "price_tiers": [{"min_quantity": 10, "unit_price_minor": 4500000}]})
    assert published.status_code == 200, published.text
    await client.patch(f"{base}/storefront", headers=headers(tok), json={"is_discoverable": True})

    async with session_factory() as session:
        session.add(Partner(slug="snap-go", name="Snap Go", kind="delivery", is_active=True,
                            fee_flat_minor=100000, fee_bps=0, webhook_secret="partner-secret-9"))
        await session.commit()
        pid = (await session.scalar(select(Partner).where(Partner.slug == "snap-go"))).id
    assert (await client.put(f"{base}/partners/{pid}", headers=headers(tok))).status_code == 204

    buyer = await register_verified(client, phone="08063000007", email="snapbuyer@example.com",
                                    full_name="Snap Buyer")
    saved = await client.put("/api/v1/auth/me/delivery-address",
                             headers=headers(buyer["access_token"]), json=BUYER_HOME)
    assert saved.status_code == 200, saved.text

    order = await client.post("/api/v1/marketplace/orders", headers=headers(buyer["access_token"]),
                              json={"lines": [{"listing_id": published.json()["id"], "quantity": 2}]})
    assert order.status_code == 201, order.text
    approved = await client.post(f"{base}/orders/{order.json()['id']}/approve", headers=headers(tok), json={})
    assert approved.status_code == 200, approved.text

    booked = await client.post(f"{base}/deliveries", headers=headers(tok), json={
        "order_id": order.json()["id"], "partner_id": pid,
        "pickup_address": SHOP_PIN["location_address"],
        "dropoff_address": BUYER_HOME["formatted_address"]})
    assert booked.status_code == 201, booked.text
    data = booked.json()
    assert data["pickup_lat"] == SHOP_PIN["location_lat"]
    assert data["pickup_lng"] == SHOP_PIN["location_lng"]
    assert data["dropoff_lat"] == BUYER_HOME["lat"]
    assert data["dropoff_lng"] == BUYER_HOME["lng"]


async def test_seller_detail_carries_shop_pin(client) -> None:
    owner = await register_verified(client, phone="08063000008", email="pinseller@example.com")
    tok = owner["access_token"]
    created = await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Pinned Seller", "category": "frozen_food", "operating_type": "both",
        "state": "Lagos", "city": "Ikeja", **SHOP_PIN})
    assert created.status_code == 201, created.text
    biz = created.json()
    base = f"/api/v1/businesses/{biz['id']}"
    await client.patch(f"{base}/storefront", headers=headers(tok), json={"is_discoverable": True})

    detail = await client.get(f"/api/v1/marketplace/sellers/{biz['seller_code']}",
                              headers=headers(tok))
    assert detail.status_code == 200, detail.text
    assert detail.json()["location_lat"] == SHOP_PIN["location_lat"]
    assert detail.json()["location_address"] == SHOP_PIN["location_address"]

