"""Regional shipping providers: routing, fees, signing, and booking wiring.

Providers are exercised against httpx MockTransport — these tests pin *our*
request construction and response parsing, not a live courier's behaviour.
Live verification happens with real sandbox/test keys per docs/LOGISTICS_PARTNERS.md.
"""

import hashlib
import hmac
import json

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.partners.models import DeliveryRequest, Partner
from app.modules.partners.providers import (
    BobGoProvider,
    EasyshipProvider,
    LiveLabelsDisabled,
    RateParams,
    SendcloudProvider,
    ShipmentParams,
    ShippingError,
    ShippingNotConfigured,
    ShipbubbleProvider,
    provider_by_slug,
    provider_for_country,
    regional_service_fee,
)
from tests.trade_support import headers, new_business, register_verified


def _settings(monkeypatch, **env: str):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return get_settings()


def _mock(handler):
    return httpx.MockTransport(handler)


# ------------------------------------------------------------------ routing & fees

def test_routing_by_origin_country(monkeypatch) -> None:
    _settings(monkeypatch)
    assert isinstance(provider_for_country("NG"), ShipbubbleProvider)
    assert isinstance(provider_for_country("ng"), ShipbubbleProvider)
    assert isinstance(provider_for_country("ZA"), BobGoProvider)
    assert isinstance(provider_for_country("DE"), SendcloudProvider)
    assert isinstance(provider_for_country("FR"), SendcloudProvider)
    assert isinstance(provider_for_country("US"), EasyshipProvider)
    assert isinstance(provider_for_country("JP"), EasyshipProvider)  # global fallback
    assert isinstance(provider_for_country("KE"), EasyshipProvider)  # uncovered -> fallback
    assert isinstance(provider_for_country(None), EasyshipProvider)
    assert provider_by_slug("unknown-slug") is None
    assert isinstance(provider_by_slug("shipbubble"), ShipbubbleProvider)


def test_regional_service_fees_are_relative_not_fx(monkeypatch) -> None:
    settings = _settings(monkeypatch)
    assert regional_service_fee("NG", settings) == (20000, "NGN")
    assert regional_service_fee("ZA", settings) == (2000, "ZAR")
    assert regional_service_fee("DE", settings) == (200, "EUR")
    assert regional_service_fee("US", settings) == (200, "USD")
    assert regional_service_fee("JP", settings) == (200, "USD")
    # Configurable per region without code changes.
    monkeypatch.setenv("DELIVERY_FEE_NG_MINOR", "30000")
    get_settings.cache_clear()
    assert regional_service_fee("NG") == (30000, "NGN")
    get_settings.cache_clear()


# ------------------------------------------------------------------ Shipbubble

def _shipbubble_params() -> ShipmentParams:
    return ShipmentParams(
        origin_country="NG", destination_country="NG",
        pickup_address="9 Wuse Way, Abuja", dropoff_address="2 Garki Road, Abuja",
        contact_phone="08039200001", weight_kg=2, external_reference="TFD-TEST123",
    )


async def test_shipbubble_unconfigured_refuses_honestly(monkeypatch) -> None:
    settings = _settings(monkeypatch, SHIPBUBBLE_API_KEY="")
    provider = ShipbubbleProvider(settings=settings)
    assert provider.configured is False
    with pytest.raises(ShippingNotConfigured):
        await provider.get_rates(_shipbubble_params())


async def test_shipbubble_rates_then_book_with_token(monkeypatch) -> None:
    seen: dict[str, httpx.Request] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen[request.url.path] = request
        if request.url.path.endswith("/rates"):
            return httpx.Response(200, json={"status": True, "data": {
                "request_token": "tok-1",
                "couriers": [
                    {"courier_id": "gig", "courier_name": "GIG", "service_code": "express",
                     "total": 3500, "currency": "NGN", "delivery_days": 1},
                    {"courier_id": "kwik", "courier_name": "Kwik", "service_code": "bike",
                     "total": 1800, "currency": "NGN", "delivery_days": 0},
                ]}})
        return httpx.Response(200, json={"status": True, "data": {"shipment": {"id": "sb-123"}}})

    settings = _settings(monkeypatch, SHIPBUBBLE_API_KEY="test-key")
    provider = ShipbubbleProvider(settings=settings, transport=_mock(handler))
    rates = await provider.get_rates(_shipbubble_params())
    assert [r.courier for r in rates] == ["GIG", "Kwik"]
    assert rates[1].amount_minor == 180000 and rates[1].currency == "NGN"
    assert seen["/v1/rates"].headers["authorization"] == "Bearer test-key"

    # Cheapest wins when no rate was preselected; the token from the quote is reused.
    shipment = await provider.create_shipment(_shipbubble_params())
    assert shipment.external_id == "sb-123"
    assert shipment.amount_minor == 180000  # the Kwik quote, not a retyped price
    booked = json.loads(seen["/v1/shipments"].content)
    assert booked["request_token"] == "tok-1" and booked["courier_id"] == "kwik"


async def test_shipbubble_honours_picker_courier_choice(monkeypatch) -> None:
    """The delivery-screen picker sends courier_service; booking must pick
    that courier's quote, not silently fall back to cheapest."""
    seen: dict[str, httpx.Request] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen[request.url.path] = request
        if request.url.path.endswith("/rates"):
            return httpx.Response(200, json={"status": True, "data": {
                "request_token": "tok-9",
                "couriers": [
                    {"courier_id": "kwik", "courier_name": "Kwik", "service_code": "bike",
                     "total": 1800, "currency": "NGN"},
                    {"courier_id": "gig", "courier_name": "GIG", "service_code": "express",
                     "total": 3500, "currency": "NGN"},
                ]}})
        return httpx.Response(200, json={"status": True, "data": {"shipment": {"id": "sb-77"}}})

    settings = _settings(monkeypatch, SHIPBUBBLE_API_KEY="test-key")
    provider = ShipbubbleProvider(settings=settings, transport=_mock(handler))
    params = _shipbubble_params()
    params.courier_service = "express"
    shipment = await provider.create_shipment(params)
    assert shipment.amount_minor == 350000  # GIG express, not the cheaper Kwik bike
    booked = json.loads(seen["/v1/shipments"].content)
    assert booked["courier_id"] == "gig" and booked["service_code"] == "express"


async def test_shipbubble_webhook_signature(monkeypatch) -> None:
    settings = _settings(monkeypatch, SHIPBUBBLE_API_KEY="k", SHIPBUBBLE_WEBHOOK_SECRET="whsec")
    provider = ShipbubbleProvider(settings=settings)
    body = json.dumps({"data": {"shipment_id": "sb-9", "status": "delivered"}}).encode()
    signature = hmac.new(b"whsec", body, hashlib.sha512).hexdigest()
    event = provider.verify_webhook(body, {"x-ship-signature": signature})
    assert event == {"external_id": "sb-9", "status": "delivered", "note": "delivered"}
    with pytest.raises(ShippingError):
        provider.verify_webhook(body, {"x-ship-signature": "0" * 128})


# ------------------------------------------------------------------ Bob Go

async def test_bobgo_sandbox_outside_production(monkeypatch) -> None:
    settings = _settings(monkeypatch, BOBGO_API_KEY="k", APP_ENV="development")
    assert BobGoProvider(settings=settings).base_url == BobGoProvider.SANDBOX_URL
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    assert BobGoProvider().base_url == BobGoProvider.PRODUCTION_URL
    get_settings.cache_clear()


async def test_bobgo_rates_and_pickup_point(monkeypatch) -> None:
    seen: dict[str, httpx.Request] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["req"] = request
        return httpx.Response(200, json={"data": {"rates": [
            {"courier_name": "The Courier Guy", "service_name": "Door to door",
             "amount_minor": 8500, "currency": "ZAR", "eta_days": 2}]}})

    settings = _settings(monkeypatch, BOBGO_API_KEY="bob-key", APP_ENV="development")
    provider = BobGoProvider(settings=settings, transport=_mock(handler))
    params = RateParams(origin_country="ZA", destination_country="ZA",
                        pickup_address="1 Adderley St, Cape Town", dropoff_address="2 Kloof St",
                        weight_kg=1.5, pickup_point_code="PARGO-42",
                        pickup_lat=-33.925, pickup_lng=18.424,
                        dropoff_lat=-29.858, dropoff_lng=31.021)
    rates = await provider.get_rates(params)
    assert rates[0].courier == "The Courier Guy" and rates[0].amount_minor == 8500
    sent = json.loads(seen["req"].content)
    assert sent["parcels"][0]["pickup_point_code"] == "PARGO-42"
    # Saved picker coordinates ride along verbatim — never re-geocoded server-side.
    assert sent["origin"]["latitude"] == -33.925 and sent["origin"]["longitude"] == 18.424
    assert sent["destination"]["latitude"] == -29.858 and sent["destination"]["longitude"] == 31.021
    assert str(seen["req"].url).startswith(BobGoProvider.SANDBOX_URL)


# ------------------------------------------------------------------ Sendcloud guard

async def test_sendcloud_labels_need_explicit_live_flag(monkeypatch) -> None:
    settings = _settings(monkeypatch, SENDCLOUD_PUBLIC_KEY="pub", SENDCLOUD_SECRET_KEY="sec",
                         SENDCLOUD_LIVE_LABELS="false")
    provider = SendcloudProvider(settings=settings, transport=_mock(lambda r: httpx.Response(200, json={})))
    assert provider.configured is True
    with pytest.raises(LiveLabelsDisabled):
        await provider.create_shipment(ShipmentParams(
            origin_country="NL", destination_country="DE",
            pickup_address="Herengracht 1, Amsterdam", dropoff_address="Torstrasse 1, Berlin"))


async def test_sendcloud_announce_uses_basic_auth(monkeypatch) -> None:
    seen: dict[str, httpx.Request] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["req"] = request
        return httpx.Response(200, json={"shipment": {"id": 9876, "status": "announced"}})

    settings = _settings(monkeypatch, SENDCLOUD_PUBLIC_KEY="pub", SENDCLOUD_SECRET_KEY="sec",
                         SENDCLOUD_LIVE_LABELS="true")
    provider = SendcloudProvider(settings=settings, transport=_mock(handler))
    shipment = await provider.create_shipment(ShipmentParams(
        origin_country="NL", destination_country="DE",
        pickup_address="Herengracht 1, Amsterdam", dropoff_address="Torstrasse 1, Berlin",
        external_reference="TFD-SC1"))
    assert shipment.external_id == "9876"
    assert seen["req"].url.path.endswith("/shipments/announce")
    assert seen["req"].headers["authorization"].startswith("Basic ")


# ------------------------------------------------------------------ Easyship

async def test_easyship_rates_in_cents(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"rates": [
            {"id": "svc-1", "courier_name": "USPS", "service_name": "Priority",
             "total_charge": 799, "currency": "USD", "max_delivery_time": 3}]})

    settings = _settings(monkeypatch, EASYSHIP_API_KEY="easy-key")
    provider = EasyshipProvider(settings=settings, transport=_mock(handler))
    rates = await provider.get_rates(RateParams(
        origin_country="US", destination_country="US",
        pickup_address="1 Main St, Austin", dropoff_address="2 Oak Ave, Dallas", weight_kg=1))
    assert rates[0].courier == "USPS" and rates[0].amount_minor == 799 and rates[0].eta_days == 3


# ------------------------------------------------------------------ booking wiring

class _FakeProvider:
    slug = "shipbubble"
    configured = True

    async def create_shipment(self, params):  # noqa: ANN001 - test double
        from app.modules.partners.providers import Shipment

        return Shipment(external_id="sb-fake-1", courier="GIG", amount_minor=250000, currency="NGN")


async def test_booking_via_provider_records_courier_rate_and_regional_fee(
    client, session_factory, monkeypatch
) -> None:
    import app.modules.partners.service as service
    from tests.trade_support import receive, seed_product

    monkeypatch.delenv("SHIPBUBBLE_API_KEY", raising=False)
    get_settings.cache_clear()

    owner = await register_verified(client, phone="08062000001", email="shipwire@example.com")
    tok = owner["access_token"]
    biz = await new_business(client, tok, "Ship Wire Store")
    assert biz["country_code"] == "NG"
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
        session.add(Partner(slug="shipbubble", name="Shipbubble", kind="delivery",
                            is_active=True, fee_flat_minor=100000, fee_bps=0,
                            webhook_secret="partner-secret-1"))
        await session.commit()
        pid = (await session.scalar(select(Partner).where(Partner.slug == "shipbubble"))).id
    assert (await client.put(f"{base}/partners/{pid}", headers=headers(tok))).status_code == 204

    # Rates endpoint with no API key configured: honest "not configured", but
    # the regional NGN 200 service fee is already priced.
    rates = await client.get(f"{base}/partners/{pid}/rates", headers=headers(tok),
                             params={"weight_kg": 2})
    assert rates.status_code == 200, rates.text
    body = rates.json()
    assert body["provider"] == "shipbubble" and body["configured"] is False
    assert body["service_fee_minor"] == 20000 and body["currency"] == "NGN" and body["options"] == []

    buyer = await register_verified(client, phone="08062000002", email="shipbuyer@example.com",
                                    full_name="Ship Buyer")
    order = await client.post("/api/v1/marketplace/orders", headers=headers(buyer["access_token"]),
                              json={"lines": [{"listing_id": published.json()["id"], "quantity": 2}]})
    assert order.status_code == 201, order.text
    approved = await client.post(f"{base}/orders/{order.json()['id']}/approve", headers=headers(tok), json={})
    assert approved.status_code == 200, approved.text

    # With a configured provider, booking stores the courier rate as fee_minor
    # and the regional NGN 200 as the platform fee.
    monkeypatch.setattr(service, "provider_by_slug", lambda slug: _FakeProvider())
    booked = await client.post(f"{base}/deliveries", headers=headers(tok), json={
        "order_id": order.json()["id"], "partner_id": pid,
        "pickup_address": "9 Wuse Way, Abuja", "dropoff_address": "2 Garki Road, Abuja"})
    assert booked.status_code == 201, booked.text
    data = booked.json()
    assert data["external_ref"] == "sb-fake-1"
    assert data["fee_minor"] == 250000  # courier rate returned by the provider
    assert data["platform_fee_minor"] == 20000
    assert data["history"][0]["note"].startswith("Booked with GIG via shipbubble")
    monkeypatch.undo()
