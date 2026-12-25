"""Monetization: plan catalog, stacked purchases, Paystack webhooks, chat TTL, verified sellers."""

import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.entitlements import ai_daily_limit, evaluate
from app.core.payments import (
    PaymentVerificationError,
    PaystackProvider,
    VerifiedPaymentEvent,
    reset_provider_cache,
)
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.billing.models import Plan, Subscription, SubscriptionStatus
from app.modules.billing.service import apply_verified_event, seed_catalog
from app.modules.communication.models import Message
from tests.trade_support import headers, new_business, receive, register_verified, seed_product


async def _grant(session_factory, user_id: str, plan_key: str, *, days: int | None = 30) -> None:
    async with session_factory() as session:
        plan = await session.scalar(select(Plan).where(Plan.key == plan_key))
        assert plan is not None, plan_key
        session.add(Subscription(
            user_id=user_id, plan_id=plan.id, status=SubscriptionStatus.ACTIVE.value,
            current_period_start=utc_now(),
            current_period_end=utc_now() + timedelta(days=days) if days else None,
        ))
        await session.commit()


def test_ai_daily_limit_maps_features_to_allowance() -> None:
    assert ai_daily_limit([]) == 20
    assert ai_daily_limit(["ai:daily:20"]) == 20
    assert ai_daily_limit(["ai:daily:200"]) == 200
    assert ai_daily_limit(["ai:daily:200", "ai:daily:1000"]) == 1000
    assert ai_daily_limit(["ai:daily:1000", "ai:daily:unlimited"]) is None
    assert ai_daily_limit(["ai:daily:notanumber", "chat:persist"]) == 20


async def test_seed_catalog_is_idempotent_and_complete(session_factory) -> None:
    async with session_factory() as session:
        await seed_catalog(session)
        await session.commit()
        await seed_catalog(session)  # second run must not duplicate or drift
        await session.commit()
        plans = list(await session.scalars(select(Plan).order_by(Plan.key)))
    by_key = {p.key: p for p in plans}
    assert set(by_key) == {
        "free", "ai-lite", "ai-max", "ai-unlimited",
        "chat-persist", "remove-ads", "verified-seller",
    }
    assert by_key["free"].is_default is True and by_key["free"].price_minor_units is None
    assert by_key["ai-lite"].price_minor_units == 50000 and by_key["ai-lite"].currency == "NGN"
    assert by_key["ai-lite"].billing_interval == "month"
    assert by_key["chat-persist"].price_minor_units == 400000
    assert by_key["remove-ads"].billing_interval == "month"  # subscription, not one-time
    assert by_key["verified-seller"].price_minor_units == 100000  # N1,000, one-time
    assert by_key["verified-seller"].billing_interval == "none"


async def test_entitlements_union_live_subscriptions(client, session_factory) -> None:
    """Additive purchases stack: AI tier + chat persistence are both honoured."""
    async with session_factory() as session:
        await seed_catalog(session)
        await session.commit()
    user = await register_verified(client, phone="08061000001", email="union@example.com")
    uid = user["user"]["id"]
    await _grant(session_factory, uid, "ai-lite")
    await _grant(session_factory, uid, "chat-persist")

    view = (await client.get("/api/v1/billing/entitlements",
                             headers=headers(user["access_token"]))).json()
    assert "ai:daily:200" in view["features"]
    assert "chat:persist" in view["features"]
    assert ai_daily_limit(view["features"]) == 200

    # Expiring one leaves the other untouched.
    async with session_factory() as session:
        plan = await session.scalar(select(Plan).where(Plan.key == "chat-persist"))
        sub = await session.scalar(select(Subscription).where(
            Subscription.user_id == uid, Subscription.plan_id == plan.id))
        sub.current_period_end = utc_now() - timedelta(days=1)
        await session.commit()
    view = (await client.get("/api/v1/billing/entitlements",
                             headers=headers(user["access_token"]))).json()
    assert "chat:persist" not in view["features"]
    assert "ai:daily:200" in view["features"]


async def test_apply_verified_event_stacks_plans_and_renews_per_plan(client, session_factory) -> None:
    async with session_factory() as session:
        await seed_catalog(session)
        await session.commit()
    user = await register_verified(client, phone="08061000002", email="stack@example.com")
    uid = user["user"]["id"]

    def event(plan_key: str, suffix: str) -> VerifiedPaymentEvent:
        return VerifiedPaymentEvent(
            provider="paystack", provider_event_id=f"evt-{suffix}",
            event_type="checkout.completed",
            reference=f"{plan_key}:{uid}:{suffix}",
            external_reference=suffix, occurred_at=utc_now(),
        )

    async with session_factory() as session:
        assert (await apply_verified_event(session, event("ai-lite", "buy1")))["applied"] is True
        assert (await apply_verified_event(session, event("chat-persist", "buy2")))["applied"] is True
        # Redelivery is a no-op; a genuine renewal (new event id) extends ai-lite's own row.
        assert (await apply_verified_event(session, event("ai-lite", "buy1")))["applied"] is False
        assert (await apply_verified_event(session, event("ai-lite", "renew1")))["applied"] is True
        subs = list(await session.scalars(select(Subscription).where(Subscription.user_id == uid)))
        assert len(subs) == 2  # one row per plan, not per purchase
        db_user = await session.get(User, uid)
        decision = await evaluate(session, db_user)
    assert "ai:daily:200" in decision.features
    assert "chat:persist" in decision.features


async def test_paystack_webhook_signature_amount_and_event_mapping(monkeypatch) -> None:
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_secret")
    get_settings.cache_clear()
    reset_provider_cache()
    try:
        provider = PaystackProvider()
        payload = {
            "event": "charge.success",
            "data": {
                "id": 1234567, "reference": "tf_abc", "status": "success",
                "amount": 50000, "currency": "NGN",
                "metadata": {"user_id": "u1", "plan_key": "ai-lite",
                             "expected_amount_minor": 50000},
            },
        }
        body = json.dumps(payload).encode()
        signature = hmac.new(b"sk_test_secret", body, hashlib.sha512).hexdigest()
        verified = provider.verify_webhook(body, signature)
        assert verified.provider == "paystack"
        assert verified.event_type == "checkout.completed"
        assert verified.reference == "ai-lite:u1:tf_abc"
        assert verified.provider_event_id == "charge:1234567"

        with pytest.raises(PaymentVerificationError):
            provider.verify_webhook(body, "0" * 128)
        tampered = json.dumps({**payload, "data": {**payload["data"], "amount": 100}}).encode()
        tamper_sig = hmac.new(b"sk_test_secret", tampered, hashlib.sha512).hexdigest()
        with pytest.raises(PaymentVerificationError):
            provider.verify_webhook(tampered, tamper_sig)
    finally:
        monkeypatch.delenv("PAYSTACK_SECRET_KEY", raising=False)
        get_settings.cache_clear()
        reset_provider_cache()


async def _seller_with_listing(client, phone: str, name: str):
    owner = await register_verified(client, phone=phone, email=f"{phone}@e.ng", full_name=name)
    tok = owner["access_token"]
    biz = await new_business(client, tok, f"{name} Wholesale")
    base = f"/api/v1/businesses/{biz['id']}"
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000,
                              cost=4000000, category="Grains")
    await receive(client, tok, biz["id"],
                  [{"product_id": rice["id"], "quantity": 20, "unit_price_minor": 4000000}])
    res = await client.put(f"{base}/listings/{rice['id']}", headers=headers(tok), json={
        "description": "Long grain parboiled", "min_order_quantity": 2,
        "price_tiers": [{"min_quantity": 10, "unit_price_minor": 4500000}]})
    assert res.status_code == 200, res.text
    await client.patch(f"{base}/storefront", headers=headers(tok), json={"is_discoverable": True})
    return owner, biz, res.json()


async def test_free_chat_clears_after_five_hours_persist_keeps(client, session_factory) -> None:
    async with session_factory() as session:
        await seed_catalog(session)
        await session.commit()
    owner, biz, listing = await _seller_with_listing(client, "08061000011", "Chat Seller")
    buyer = await register_verified(client, phone="08061000012", email="buyer5h@example.com",
                                    full_name="Old Chat Buyer")
    bh = headers(buyer["access_token"])
    conv = await client.post("/api/v1/chat/conversations", headers=bh,
                             json={"seller_code": biz["seller_code"]})
    assert conv.status_code == 201, conv.text
    cid = conv.json()["id"]
    sent = await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=bh,
                             json={"body": "Still available?"})
    assert sent.status_code == 201, sent.text

    async with session_factory() as session:
        message = await session.scalar(select(Message).where(Message.conversation_id == cid))
        assert message is not None
        message.created_at = (utc_now() - timedelta(hours=6)).replace(tzinfo=None)
        await session.commit()

    # Owner pays for persistence: history survives for them, the free buyer sees it cleared.
    await _grant(session_factory, owner["user"]["id"], "chat-persist")
    seller_view = await client.get(f"/api/v1/chat/conversations/{cid}/messages",
                                   headers=headers(owner["access_token"]))
    assert [m["body"] for m in seller_view.json()] == ["Still available?"]
    buyer_view = await client.get(f"/api/v1/chat/conversations/{cid}/messages", headers=bh)
    assert buyer_view.json() == []
    inbox = (await client.get("/api/v1/chat/conversations", headers=bh)).json()
    assert inbox[0]["last_message"] is None

    # Without a paying side anywhere, the free read purges the expired rows.
    async with session_factory() as session:
        sub = await session.scalar(select(Subscription).where(Subscription.user_id == owner["user"]["id"]))
        await session.delete(sub)
        await session.commit()
    await client.get(f"/api/v1/chat/conversations/{cid}/messages", headers=headers(owner["access_token"]))
    async with session_factory() as session:
        remaining = await session.scalar(select(Message).where(Message.conversation_id == cid))
        assert remaining is None


async def test_verified_seller_sorts_first_and_badges(client, session_factory) -> None:
    async with session_factory() as session:
        await seed_catalog(session)
        await session.commit()
    verified_owner, _biz_b, verified_listing = await _seller_with_listing(
        client, "08061000021", "Verified Seller")
    plain_owner, _biz_a, plain_listing = await _seller_with_listing(
        client, "08061000022", "Plain Seller")
    await _grant(session_factory, verified_owner["user"]["id"], "verified-seller", days=None)

    items = (await client.get("/api/v1/marketplace/listings")).json()["items"]
    assert [i["id"] for i in items] == [verified_listing["id"], plain_listing["id"]]
    assert items[0]["seller"]["verified"] is True
    assert items[1]["seller"]["verified"] is False

    detail = (await client.get(f"/api/v1/marketplace/listings/{verified_listing['id']}")).json()
    assert detail["seller"]["verified"] is True
