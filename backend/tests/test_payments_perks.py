"""Paystack payments with split fees, the webhook, ledger recording; perks; consent."""

import hashlib
import hmac
import json
import re
from unittest.mock import ANY

import httpx
import pytest

from app.core.config import get_settings
from app.modules.payments import paystack
from tests.test_marketplace import _go_public, _publish, _seller
from tests.trade_support import headers, register_verified

SECRET = "sk_test_unit_secret"


class FakePaystack:
    """Stands in for api.paystack.co and remembers what TradeFair asked it."""

    def __init__(self):
        self.calls = []
        self.verify_amount = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body))
        assert request.headers["authorization"] == f"Bearer {SECRET}"
        if request.url.path == "/subaccount":
            return httpx.Response(200, json={"status": True, "data": {
                "subaccount_code": "ACCT_test123", "settlement_bank": "Access Bank", "account_name": "MAMA PUT"}})
        if request.url.path == "/transaction/initialize":
            return httpx.Response(200, json={"status": True, "data": {
                "authorization_url": "https://checkout.paystack.com/abc", "reference": body["reference"]}})
        if request.url.path.startswith("/transaction/verify/"):
            return httpx.Response(200, json={"status": True, "data": {
                "status": "success", "amount": self.verify_amount, "currency": "NGN", "channel": "card",
                "reference": request.url.path.rsplit("/", 1)[1]}})
        if request.url.path == "/bank":
            return httpx.Response(200, json={"status": True, "data": [{"code": "044", "name": "Access Bank"}]})
        return httpx.Response(404, json={"status": False, "message": "nope"})


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", SECRET)
    f = FakePaystack()
    monkeypatch.setattr(paystack, "TRANSPORT", httpx.MockTransport(f))
    return f


def _hook(client, event, secret=SECRET, signature=None):
    body = json.dumps(event).encode()
    sig = signature or hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
    return client.post("/api/v1/webhooks/paystack", content=body,
                       headers={"x-paystack-signature": sig, "content-type": "application/json"})


async def _approved_order(client, phone="08040001101", quantity=4):
    tok, biz, base, rice = await _seller(client, phone=phone)
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    lid = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    buyer = await register_verified(client, phone=phone[:-1] + "9", email=f"b{phone}@e.ng", full_name="Pay Buyer")
    bh, th = headers(buyer["access_token"]), headers(tok)
    order = (await client.post("/api/v1/marketplace/orders", headers=bh,
                               json={"lines": [{"listing_id": lid, "quantity": quantity}]})).json()
    await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={})
    return tok, base, th, bh, order


async def _payout(client, base, th, monkeypatch):
    """Set a payout account the way the lifecycle now demands — verified-phone
    step-up code, then (hold monkeypatched to 0) lazy promotion via GET."""
    monkeypatch.setattr(get_settings(), "PAYOUT_CHANGE_HOLD_HOURS", 0)
    sent: list[str] = []

    async def fake_sms(phone: str, message: str) -> None:
        sent.append(message)

    monkeypatch.setattr("app.modules.payments.service.send_sms", fake_sms)
    step = await client.post(f"{base}/payout-account/step-up", headers=th)
    assert step.status_code == 200, step.text
    code = re.search(r"use code (\d{6})", sent[-1]).group(1)
    res = await client.put(f"{base}/payout-account", headers=th,
                           json={"bank_code": "044", "account_number": "0123456789", "step_up_code": code})
    assert res.status_code == 200, res.text
    return (await client.get(f"{base}/payout-account", headers=th)).json()


async def test_payments_are_off_without_a_key_and_payout_account_never_keeps_the_number(client, fake, monkeypatch) -> None:
    tok, base, th, bh, order = await _approved_order(client)
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", None)
    assert (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)).status_code == 503
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", SECRET)
    assert (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)).status_code == 409  # seller not set up

    assert (await client.put(f"{base}/payout-account", headers=th, json={"bank_code": "044", "account_number": "123"})).status_code == 422
    assert (await client.put(f"{base}/payout-account", headers=bh, json={"bank_code": "044", "account_number": "0123456789"})).status_code in (403, 404)
    # A stolen session alone is no longer enough: no step-up code, no change.
    assert (await client.put(f"{base}/payout-account", headers=th, json={"bank_code": "044", "account_number": "0123456789"})).status_code == 403
    saved = await _payout(client, base, th, monkeypatch)
    assert saved["configured"] is True and saved["bank_name"] == "Access Bank"
    assert saved["account_last4"] == "6789" and saved["account_name"] == "MAMA PUT"
    assert saved["pending"] is None and saved["frozen"] is False
    assert "0123456789" not in (await client.get(f"{base}/payout-account", headers=th)).text
    assert (await client.get("/api/v1/payments/banks", headers=bh)).json() == [{"code": "044", "name": "Access Bank"}]


async def test_pay_before_completion_splits_the_fee_and_lands_on_the_invoice(client, fake, monkeypatch) -> None:
    tok, base, th, bh, order = await _approved_order(client)        # 4 x N50,000 = N200,000
    await _payout(client, base, th, monkeypatch)
    started = await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)
    assert started.status_code == 201, started.text
    pay = started.json()
    assert pay["authorization_url"].startswith("https://checkout.paystack.com/") and pay["amount_minor"] == 20000000
    assert pay["fee_minor"] == 100000                                 # 1% would be 200,000; clamped to the N1,000 cap
    _, _, init = next(c for c in fake.calls if c[1] == "/transaction/initialize")
    assert init["subaccount"] == "ACCT_test123" and init["transaction_charge"] == 100000
    assert init["bearer"] == "subaccount" and init["amount"] == 20000000 and init["currency"] == "NGN"
    assert init["metadata"]["order_id"] == order["id"]
    duplicate_checkout = await client.post(
        f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh
    )
    assert duplicate_checkout.status_code == 409
    assert "already in progress" in duplicate_checkout.json()["detail"]

    event = {"event": "charge.success", "data": {"reference": pay["reference"], "status": "success",
                                                 "amount": 20000000, "currency": "NGN", "channel": "card"}}
    assert (await _hook(client, event, signature="0" * 128)).status_code == 401
    assert (await _hook(client, event, secret="another-secret")).status_code == 401
    short = {**event, "data": {**event["data"], "amount": 100}}
    assert (await _hook(client, short)).status_code == 200            # acknowledged, but not believed
    assert (await client.get(f"/api/v1/marketplace/orders/{order['id']}/payments", headers=bh)).json()[0]["status"] == "initialized"

    assert (await _hook(client, event)).status_code == 200
    assert (await _hook(client, event)).status_code == 200            # Paystack retries: still one payment
    mine = (await client.get(f"/api/v1/marketplace/orders/{order['id']}/payments", headers=bh)).json()
    assert len(mine) == 1 and mine[0]["status"] == "success" and mine[0]["ledger_status"] == "pending"
    assert (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)).status_code == 409  # nothing left to pay

    done = await client.post(f"{base}/orders/{order['id']}/complete", headers=th, json={})
    assert done.status_code == 200, done.text
    assert (await client.get(f"{base}/debts", headers=th)).json()["receivables_total_minor"] == 0   # paid online
    sale = (await client.get(f"{base}/sales", headers=th)).json()[0]
    assert sale["payments"][0]["reference"] == pay["reference"] and sale["payments"][0]["method"] == "card"
    seller_view = (await client.get(f"{base}/payments", headers=th)).json()
    assert seller_view[0]["ledger_status"] == "recorded"


async def test_paying_after_completion_adds_to_the_existing_sale_and_verify_works(client, fake, monkeypatch, session_factory) -> None:
    tok, base, th, bh, order = await _approved_order(client, phone="08040002201", quantity=2)   # N100,000
    await _payout(client, base, th, monkeypatch)
    await client.post(f"{base}/orders/{order['id']}/complete", headers=th, json={})
    assert (await client.get(f"{base}/debts", headers=th)).json()["receivables_total_minor"] == 10000000

    pay = (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)).json()
    fake.verify_amount = pay["amount_minor"]
    verified = await client.post(f"/api/v1/marketplace/payments/{pay['reference']}/verify", headers=bh)
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "success" and verified.json()["ledger_status"] == "recorded"
    assert (await client.get(f"{base}/debts", headers=th)).json()["receivables_total_minor"] == 0
    other = await register_verified(client, phone="08040002299", email="x@e.ng", full_name="Nosy")
    assert (await client.post(f"/api/v1/marketplace/payments/{pay['reference']}/verify",
                              headers=headers(other["access_token"]))).status_code == 404

    admin = await register_verified(client, phone="08040002298", email="adm@e.ng", full_name="Admin")
    from sqlalchemy import update

    from app.modules.auth.models import User
    me = (await client.get("/api/v1/auth/me", headers=headers(admin["access_token"]))).json()
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == me["id"]).values(is_admin=True))
        await db.commit()
    summary = (await client.get("/api/v1/admin/payments/summary", headers=headers(admin["access_token"]))).json()
    assert summary == {"payments": 1, "gross_minor": 10000000, "platform_fees_minor": 100000, "ledger_failures": 0}
    assert (await client.get("/api/v1/admin/payments/summary", headers=th)).status_code == 403


async def test_cannot_pay_a_request_the_seller_has_not_approved(client, fake, monkeypatch) -> None:
    tok, biz, base, rice = await _seller(client, phone="08040003301")
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    lid = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    buyer = await register_verified(client, phone="08040003302", email="e3@e.ng", full_name="Eager")
    bh = headers(buyer["access_token"])
    order = (await client.post("/api/v1/marketplace/orders", headers=bh, json={"lines": [{"listing_id": lid, "quantity": 2}]})).json()
    await _payout(client, base, headers(tok), monkeypatch)
    assert (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)).status_code == 409


async def test_fee_clamps() -> None:
    from app.modules.payments.service import platform_fee
    assert platform_fee(200000) == 5000            # 1% is N20, floor is N50
    assert platform_fee(10000000) == 100000        # 1% is N1,000
    assert platform_fee(30000000) == 100000        # capped
    assert platform_fee(3000) == 3000              # never more than the payment itself


async def test_perks_are_optional_tracked_and_https_only(client, session_factory) -> None:
    from sqlalchemy import update

    from app.modules.auth.models import User
    admin = await register_verified(client, phone="08040004401", email="pa@e.ng", full_name="Perk Admin")
    user = await register_verified(client, phone="08040004402", email="pu@e.ng", full_name="Trader")
    ah, uh = headers(admin["access_token"]), headers(user["access_token"])
    me = (await client.get("/api/v1/auth/me", headers=ah)).json()
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == me["id"]).values(is_admin=True))
        await db.commit()

    offer = {"title": "Open a USD account", "description": "Get paid by overseas customers.",
             "partner_name": "Wise", "category": "banking", "url": "https://partner.example/ref/tradefair"}
    assert (await client.post("/api/v1/admin/perks", headers=uh, json=offer)).status_code == 403
    assert (await client.post("/api/v1/admin/perks", headers=ah, json={**offer, "url": "http://insecure.example"})).status_code == 422
    made = await client.post("/api/v1/admin/perks", headers=ah, json=offer)
    assert made.status_code == 201 and "url" not in made.json()
    listing = (await client.get("/api/v1/perks", headers=uh)).json()
    assert "commission" in listing["disclosure"] and listing["items"][0]["title"] == "Open a USD account"
    assert "partner.example" not in json.dumps(listing)               # the link is only released on a tap
    assert (await client.get("/api/v1/perks")).status_code == 401
    tapped = await client.post(f"/api/v1/perks/{made.json()['id']}/click", headers=uh)
    assert tapped.json() == {"url": offer["url"]}
    stats = (await client.get("/api/v1/admin/perks/stats", headers=ah)).json()
    assert stats[0]["clicks"] == 1
    await client.patch(f"/api/v1/admin/perks/{made.json()['id']}", headers=ah, json={"is_active": False})
    assert (await client.get("/api/v1/perks", headers=uh)).json()["items"] == []
    assert (await client.post(f"/api/v1/perks/{made.json()['id']}/click", headers=uh)).status_code == 404


async def test_consent_is_recorded_per_choice_and_can_be_withdrawn(client) -> None:
    user = await register_verified(client, phone="08040005501", email="c5@e.ng", full_name="Careful")
    h = headers(user["access_token"])
    assert (await client.get("/api/v1/me/consents", headers=h)).json() == {
        "bandwidth_sharing": None,
        "marketing": None,
        "terms_of_service": {"granted": True, "version": "v1", "at": ANY},
        "privacy_policy": {"granted": True, "version": "v1", "at": ANY},
        "ai_assistant": None,
    }
    on = await client.put("/api/v1/me/consents/bandwidth_sharing", headers=h, json={"granted": True, "version": "v1"})
    assert on.status_code == 200 and on.json()["granted"] is True
    await client.put("/api/v1/me/consents/bandwidth_sharing", headers=h, json={"granted": False, "version": "v1"})
    now = (await client.get("/api/v1/me/consents", headers=h)).json()
    assert now["bandwidth_sharing"]["granted"] is False and now["marketing"] is None
    assert (await client.put("/api/v1/me/consents/unknown", headers=h, json={"granted": True, "version": "v1"})).status_code == 404
