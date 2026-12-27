"""Payment channels: what is offered, and what each one promises about the money.

The OPay adapter is exercised against an httpx.MockTransport, the same way the Paystack code is
tested — the transport is faked, the signing, the gating, the fee maths and the ledger consequences
are all real. No test here contacts OPay, and none of them claims a live payment happened.
"""

import hashlib
import hmac
import json

import httpx
import pytest

from app.core.config import get_settings
from app.modules.payments import opay, paystack
from tests.test_payments_perks import SECRET, FakePaystack, _approved_order, _payout
from tests.trade_support import headers

MERCHANT = "256619092316009"
PUBLIC = "pk_test_opay_public"
PRIVATE = "sk_test_opay_private"


@pytest.fixture
def paystack_fake(monkeypatch):
    """Paystack stays mocked because a payout account is still created through it. The returned
    recorder lets a test assert that an OPay payment never went asking Paystack about itself."""
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", SECRET)
    fake = FakePaystack()
    monkeypatch.setattr(paystack, "TRANSPORT", httpx.MockTransport(fake))
    return fake


@pytest.fixture
def opay_ready(monkeypatch, paystack_fake):
    monkeypatch.setattr(get_settings(), "OPAY_MERCHANT_ID", MERCHANT)
    monkeypatch.setattr(get_settings(), "OPAY_PUBLIC_KEY", PUBLIC)
    monkeypatch.setattr(get_settings(), "OPAY_PRIVATE_KEY", PRIVATE)
    monkeypatch.setattr(get_settings(), "PUBLIC_BASE_URL", "https://app.tradefair.test")
    return monkeypatch


@pytest.fixture
def opay_provider(monkeypatch):
    """Swap the transport for one test and hand back what OPay was asked."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        calls.append({"method": request.method, "path": request.url.path, "body": body,
                      "auth": request.headers.get("authorization"),
                      "merchant": request.headers.get("merchantid")})
        return httpx.Response(200, json={"status": True, "code": "00", "data": {
            "reference": body["reference"], "orderNo": "211004140885521681",
            "cashierUrl": "https://cashier.opaycheckout.com/checkout?orderToken=TOKEN.abc123",
            "status": "INITIAL"}})

    monkeypatch.setattr(opay, "TRANSPORT", httpx.MockTransport(handler))
    return calls


async def test_a_channel_with_no_credentials_is_not_offered(client, paystack_fake, monkeypatch) -> None:
    tok, base, th, bh, order = await _approved_order(client, phone="08060001201")
    await _payout(client, base, th, monkeypatch)
    listed = (await client.get(f"/api/v1/marketplace/orders/{order['id']}/payment-channels", headers=bh)).json()
    assert [c["id"] for c in listed["items"]] == ["paystack"]           # OPay is not configured
    assert listed["items"][0]["settlement"] == "at_source"
    refused = await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh, json={"channel": "opay"})
    # Known rail, no credentials: unavailable (503), not a malformed request (422).
    assert refused.status_code == 503 and "OPay payments are not available" in refused.json()["detail"]
    assert (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh,
                              json={"channel": "kora"})).status_code == 422          # no such rail
    assert (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh,
                              json={"channel": "paystack", "amount": 100})).status_code == 422  # extra="forbid"
    # The unmodified call still works and still means Paystack.
    ok = await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)
    assert ok.status_code == 201 and ok.json()["provider"] == "paystack"
    assert ok.json()["settlement"] == "at_source"


async def test_the_signature_covers_the_canonically_ordered_body(client, opay_ready) -> None:
    # Keys sorted, nested too, no incidental whitespace: OPay must be able to recompute it.
    assert opay.canonical_body({"b": 1, "a": {"z": 2, "y": [3, {"n": 4, "m": 5}]}}) \
        == b'{"a":{"y":[3,{"m":5,"n":4}],"z":2},"b":1}'
    payload = {"reference": "TFP-x", "amount": {"total": 20000000, "currency": "NGN"}}
    assert opay.sign(payload) == hmac.new(PRIVATE.encode(), opay.canonical_body(payload),
                                          hashlib.sha512).hexdigest()
    assert len(opay.sign(payload)) == 128

    raw = opay.canonical_body({"reference": "TFP-x", "status": "SUCCESS"})
    assert opay.valid_callback_signature(raw, hmac.new(PRIVATE.encode(), raw, hashlib.sha512).hexdigest()) is True
    # Unsorted but otherwise identical JSON must also pass: whichever form arrives, we can check it.
    loose = b'{"status":"SUCCESS","reference":"TFP-x"}'
    assert opay.valid_callback_signature(loose, hmac.new(PRIVATE.encode(), loose, hashlib.sha512).hexdigest()) is True
    assert opay.valid_callback_signature(raw, "0" * 128) is False
    assert opay.valid_callback_signature(raw, "") is False
    assert opay.valid_callback_signature(b"not json",
                                         hmac.new(PRIVATE.encode(), b"not json", hashlib.sha512).hexdigest()) is True
    opay_ready.setattr(get_settings(), "OPAY_PRIVATE_KEY", None)
    assert opay.valid_callback_signature(raw, "a" * 128) is False       # unconfigured never verifies


async def test_opay_checkout_returns_the_providers_link_and_says_who_holds_the_money(
        client, opay_ready, opay_provider, monkeypatch) -> None:
    tok, base, th, bh, order = await _approved_order(client, phone="08060001202")
    await _payout(client, base, th, monkeypatch)
    listed = (await client.get(f"/api/v1/marketplace/orders/{order['id']}/payment-channels", headers=bh)).json()
    assert [c["id"] for c in listed["items"]] == ["paystack", "opay"]
    assert listed["items"][1]["settlement"] == "remit_by_tradefair"

    started = await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh, json={"channel": "opay"})
    assert started.status_code == 201, started.text
    pay = started.json()
    # The link belongs to OPay. TradeFair never builds a scheme URL of its own.
    assert pay["checkout_url"] == pay["authorization_url"] == "https://cashier.opaycheckout.com/checkout?orderToken=TOKEN.abc123"
    assert pay["provider"] == "opay" and pay["settlement"] == "remit_by_tradefair"
    assert pay["amount_minor"] == 20000000 and pay["fee_minor"] == 100000   # the same 1% clamp
    assert pay["status"] == "initialized"

    assert len(opay_provider) == 1
    call = opay_provider[0]
    assert call["path"].endswith("/cashier/create")
    assert call["auth"] == f"Bearer {PUBLIC}" and call["merchant"] == MERCHANT   # public key, never the secret
    body = call["body"]
    assert body["reference"] == pay["reference"] and body["country"] == "NG"
    assert body["amount"] == {"currency": "NGN", "total": 20000000}     # sorted, as it was signed
    assert body["callbackUrl"] == "https://app.tradefair.test/api/v1/webhooks/opay"
    assert body["returnUrl"].startswith("https://app.tradefair.test/api/v1/checkout/opay/return/")
    signed = opay.canonical_body(body).decode()
    assert ", " not in signed and '": "' not in signed                   # compact, exactly as signed
    assert list(body) == sorted(body)                                     # OPay can recompute the order
    assert "0123456789" not in json.dumps(body)                         # the seller's account never travels


async def test_an_opay_payment_is_only_credited_by_a_signed_matching_callback(client, opay_ready, opay_provider, monkeypatch) -> None:
    tok, base, th, bh, order = await _approved_order(client, phone="08060001203")
    await _payout(client, base, th, monkeypatch)
    pay = (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh,
                             json={"channel": "opay"})).json()
    ref = pay["reference"]

    def post(event, signature=""):
        body = opay.canonical_body(event)
        sig = signature or hmac.new(PRIVATE.encode(), body, hashlib.sha512).hexdigest()
        return client.post("/api/v1/webhooks/opay", content=body,
                           headers={"authorization": f"Bearer {sig}", "content-type": "application/json"})

    good = {"data": {"reference": ref, "status": "SUCCESS", "amount": {"total": 20000000, "currency": "NGN"}}}
    assert (await post(good, signature="0" * 128)).status_code == 401          # forged
    assert (await client.post("/api/v1/webhooks/opay", content=opay.canonical_body(good))).status_code == 401
    assert (await client.post("/api/v1/webhooks/opay", content=b"not json",
                              headers={"authorization": f"Bearer {'0' * 128}"})).status_code == 422
    assert (await post({"data": {"reference": "TFP-somebody-elses", "status": "SUCCESS",
                                 "amount": {"total": 20000000, "currency": "NGN"}}})).status_code == 200

    for event in ({"data": {"reference": ref, "status": "SUCCESS", "amount": {"total": 100, "currency": "NGN"}}},
                  {"data": {"reference": ref, "status": "SUCCESS", "currency": "NGN"}},
                  {"data": {"reference": ref, "status": "SUCCESS", "amount": {"total": 20000000, "currency": "USD"}}},
                  {"data": {"reference": ref, "status": "PENDING", "amount": {"total": 20000000, "currency": "NGN"}}}):
        assert (await post(event)).status_code == 200
        assert (await client.get(f"/api/v1/marketplace/orders/{order['id']}/payments", headers=bh)).json()[0]["status"] == "initialized"

    assert (await post(good)).status_code == 200
    after = (await client.get(f"/api/v1/marketplace/orders/{order['id']}/payments", headers=bh)).json()[0]
    assert after["status"] == "success" and after["provider"] == "opay" and after["settlement"] == "remit_by_tradefair"
    assert (await post(good)).status_code == 200                              # replay is harmless
    again = (await client.get(f"/api/v1/marketplace/orders/{order['id']}/payments", headers=bh)).json()
    assert len(again) == 1 and again[0]["paid_at"] == after["paid_at"]

    # The buyer is told who is holding the cash, because "paid" alone would be a lie here.
    room = (await client.get("/api/v1/chat/conversations", headers=bh)).json()
    msgs = (await client.get(f"/api/v1/chat/conversations/{room[0]['id']}/messages", headers=bh)).json()
    assert any("pay the seller out" in (m["body"] or "") for m in msgs)

    # No token: a browser following OPay's redirect has none. And no status: an unguessable URL must
    # not become a public receipt anyone can forward.
    page = await client.get(f"/api/v1/checkout/opay/return/{ref}")
    assert page.status_code == 200 and "Back to TradeFair" in page.text
    assert "Payment received" not in page.text and '"success"' not in page.text
    assert "text/html" in page.headers["content-type"]
    assert "Payment cancelled" in (await client.get(f"/api/v1/checkout/opay/cancel/{ref}", headers=bh)).text


async def test_verify_does_not_ask_paystack_about_an_opay_payment(client, opay_ready, opay_provider, paystack_fake, monkeypatch) -> None:
    tok, base, th, bh, order = await _approved_order(client, phone="08060001204")
    await _payout(client, base, th, monkeypatch)
    pay = (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh, json={"channel": "opay"})).json()
    assert (await client.post("/api/v1/marketplace/payments/TFP-nope/verify", headers=bh)).status_code == 404
    out = (await client.post(f"/api/v1/marketplace/payments/{pay['reference']}/verify", headers=bh)).json()
    assert out["status"] == "initialized" and out["provider"] == "opay"
    assert [c[1] for c in paystack_fake.calls if c[1].startswith("/transaction/verify")] == []
