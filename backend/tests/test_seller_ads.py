"""Self-serve seller ads (₦100/day): create -> pay -> serve -> pause/expire.

Payment itself is covered by the billing adapter tests; here the purchase
rail is a fake provider, and activation is driven through the real
`apply_verified_event` branch a signed webhook would take.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.payments import (
    CheckoutSession,
    PaymentProviderNotConfigured,
    VerifiedPaymentEvent,
)
from app.core.time import utc_now
from app.modules.billing.service import apply_verified_event
from app.modules.seller_ads.models import SellerAdCampaign
from tests.trade_support import headers, new_business, register_verified


class _FakeProvider:
    name = "fake"

    async def create_checkout(self, *, user_id, plan_key, amount_minor, currency, email=None):
        return CheckoutSession(
            reference="tf_fake1", provider="fake", plan_key=plan_key,
            public_payload={"checkout_url": "https://pay.example/checkout", "reference": "tf_fake1"},
        )


async def _shop(client, phone: str, email: str):
    owner = await register_verified(client, phone=phone, email=email)
    biz = await new_business(client, owner["access_token"], "Ad Shop")
    return owner, biz, f"/api/v1/businesses/{biz['id']}/seller-ads"


async def _create(client, tok: str, base: str, **overrides):
    payload = {"title": "Fresh fish Friday", "body": "Best tilapia in town", "days": 3}
    payload.update(overrides)
    resp = await client.post(base, headers=headers(tok), json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_create_computes_amount_and_stays_pending(client) -> None:
    owner, _biz, base = await _shop(client, "08065000001", "adcreate@example.com")
    created = await _create(client, owner["access_token"], base)
    assert created["status"] == "pending_payment"
    assert created["daily_rate_minor"] == 10000
    assert created["amount_minor"] == 30000  # 3 days x ₦100
    assert created["starts_at"] is None and created["impressions"] == 0

    # A stranger cannot draft campaigns for someone else's business.
    stranger = await register_verified(client, phone="08065000002", email="adstranger@example.com")
    denied = await client.post(base, headers=headers(stranger["access_token"]),
                               json={"title": "X", "body": "Y", "days": 1})
    assert denied.status_code in (403, 404), denied.text


async def test_purchase_without_rail_is_honest_503(client, monkeypatch) -> None:
    import app.modules.seller_ads.service as ads

    owner, _biz, base = await _shop(client, "08065000003", "ad503@example.com")
    created = await _create(client, owner["access_token"], base)

    def _none(name=None):
        raise PaymentProviderNotConfigured("No rail is configured.")

    monkeypatch.setattr(ads, "get_provider", _none)
    resp = await client.post(f"{base}/{created['id']}/purchase",
                             headers=headers(owner["access_token"]), json={})
    assert resp.status_code == 503, resp.text


async def test_purchase_then_verified_webhook_activates_and_serves(client, session_factory, monkeypatch) -> None:
    import app.modules.seller_ads.service as ads

    owner, biz, base = await _shop(client, "08065000004", "adbuy@example.com")
    created = await _create(client, owner["access_token"], base)
    monkeypatch.setattr(ads, "get_provider", lambda name=None: _FakeProvider())

    bought = await client.post(f"{base}/{created['id']}/purchase",
                               headers=headers(owner["access_token"]), json={})
    assert bought.status_code == 200, bought.text
    assert bought.json()["checkout"]["checkout_url"] == "https://pay.example/checkout"
    assert bought.json()["campaign"]["status"] == "pending_payment"  # nothing served until paid

    assert (await client.get("/api/v1/ads/feed")).json() == []

    event = VerifiedPaymentEvent(
        provider="fake", provider_event_id="evt_fake1", event_type="checkout.completed",
        reference=f"seller-ad-{created['id']}:{owner['user']['id']}:tf_fake1",
        external_reference="tf_fake1", occurred_at=utc_now(),
    )
    async with session_factory() as db:
        first = await apply_verified_event(db, event)
        replay = await apply_verified_event(db, event)
    assert first["applied"] is True and first["status"] == "active"
    assert replay["applied"] is False  # duplicate delivery is a no-op

    async with session_factory() as db:
        campaign = await db.get(SellerAdCampaign, created["id"])
        assert campaign.status == "active"
        assert campaign.ends_at - campaign.starts_at == timedelta(days=3)
        assert campaign.payment_ref == "tf_fake1"

    feed = (await client.get("/api/v1/ads/feed")).json()
    assert [f["id"] for f in feed] == [created["id"]]
    assert feed[0]["business_name"] == biz["name"] and feed[0]["seller_code"] == biz["seller_code"]

    assert (await client.post(f"/api/v1/ads/{created['id']}/impression")).status_code == 204
    assert (await client.post(f"/api/v1/ads/{created['id']}/impression")).status_code == 204
    assert (await client.post(f"/api/v1/ads/{created['id']}/click")).status_code == 204
    mine = (await client.get(base, headers=headers(owner["access_token"]))).json()
    assert mine[0]["impressions"] == 2 and mine[0]["clicks"] == 1

    # Repurchasing a live campaign is refused.
    again = await client.post(f"{base}/{created['id']}/purchase",
                              headers=headers(owner["access_token"]), json={})
    assert again.status_code == 409, again.text


async def test_pause_resume_and_expiry(client, session_factory, monkeypatch) -> None:
    import app.modules.seller_ads.service as ads

    owner, _biz, base = await _shop(client, "08065000005", "adpause@example.com")
    created = await _create(client, owner["access_token"], base, days=1)
    monkeypatch.setattr(ads, "get_provider", lambda name=None: _FakeProvider())
    await client.post(f"{base}/{created['id']}/purchase", headers=headers(owner["access_token"]), json={})
    async with session_factory() as db:
        await apply_verified_event(db, VerifiedPaymentEvent(
            provider="fake", provider_event_id="evt_pause1", event_type="checkout.completed",
            reference=f"seller-ad-{created['id']}:{owner['user']['id']}:tf_fake1",
            external_reference="tf_fake1", occurred_at=utc_now()))

    paused = await client.patch(f"{base}/{created['id']}", headers=headers(owner["access_token"]),
                                json={"status": "paused"})
    assert paused.status_code == 200 and paused.json()["status"] == "paused"
    assert (await client.get("/api/v1/ads/feed")).json() == []
    # No counting while paused.
    assert (await client.post(f"/api/v1/ads/{created['id']}/impression")).status_code == 404

    resumed = await client.patch(f"{base}/{created['id']}", headers=headers(owner["access_token"]),
                                 json={"status": "active"})
    assert resumed.status_code == 200 and resumed.json()["status"] == "active"
    assert len((await client.get("/api/v1/ads/feed")).json()) == 1

    # Expire the flight: effective status flips to ended everywhere.
    async with session_factory() as db:
        campaign = await db.get(SellerAdCampaign, created["id"])
        campaign.ends_at = utc_now() - timedelta(hours=1)
        await db.commit()
    mine = (await client.get(base, headers=headers(owner["access_token"]))).json()
    assert mine[0]["status"] == "ended"
    assert (await client.get("/api/v1/ads/feed")).json() == []
    cannot_resume = await client.patch(f"{base}/{created['id']}", headers=headers(owner["access_token"]),
                                       json={"status": "active"})
    assert cannot_resume.status_code == 409, cannot_resume.text


async def test_activation_rejects_other_users_campaign(client, session_factory) -> None:
    owner, _biz, base = await _shop(client, "08065000006", "adowner2@example.com")
    created = await _create(client, owner["access_token"], base)
    other = await register_verified(client, phone="08065000007", email="adother@example.com")
    event = VerifiedPaymentEvent(
        provider="fake", provider_event_id="evt_wronguser", event_type="checkout.completed",
        reference=f"seller-ad-{created['id']}:{other['user']['id']}:tf_x",
        external_reference="tf_x", occurred_at=utc_now(),
    )
    from fastapi import HTTPException

    async with session_factory() as db:
        with pytest.raises(HTTPException) as exc:
            await apply_verified_event(db, event)
    assert exc.value.status_code == 403
    # Sanity: the campaign row the check ran against is the pending one.
    async with session_factory() as db:
        row = (await db.scalars(select(SellerAdCampaign).where(SellerAdCampaign.id == created["id"]))).one()
        assert row.status == "pending_payment"
