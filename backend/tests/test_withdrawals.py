"""Seller withdrawals of remit_by_tradefair balances (OPay rail money that
TradeFair collected and holds): credit only from remit-rail successes, step-up
(purpose=withdrawal) gating, recipient caching, reservation accounting,
provider-failure release, and transfer webhook transitions."""

import hashlib
import hmac
import json
import re

import httpx
import pytest
from sqlalchemy import update

from app.core.config import get_settings
from app.modules.payments import opay, paystack as paystack_module
from app.modules.payments.models import PayoutAccount
from tests.test_payments_perks import SECRET, _approved_order, _hook, _payout
from tests.trade_support import headers

MERCHANT = "256619092316009"
OPAY_PRIVATE = "sk_test_opay_private"
ACCOUNT_NUMBER = "0123456789"  # the perks _payout() account; bank 044


class FakePaystack:
    def __init__(self):
        self.calls: list[tuple[str, str, dict | None]] = []
        self.fail_transfer = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body))
        assert request.headers["authorization"] == f"Bearer {SECRET}"
        if request.url.path == "/subaccount":
            return httpx.Response(200, json={"status": True, "data": {
                "subaccount_code": f"ACCT_{body['account_number'][-4:]}",
                "settlement_bank": "Access Bank", "account_name": "MAMA PUT"}})
        if request.url.path == "/transaction/initialize":
            return httpx.Response(200, json={"status": True, "data": {
                "authorization_url": "https://checkout.paystack.com/abc", "reference": body["reference"]}})
        if request.url.path.startswith("/transaction/verify/"):
            ref = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(200, json={"status": True, "data": {
                "status": "success", "amount": 20000000, "currency": "NGN", "channel": "card",
                "reference": ref}})
        if request.url.path == "/transferrecipient":
            return httpx.Response(200, json={"status": True, "data": {
                "recipient_code": f"RCPT_{body['bank_code']}_{body['account_number'][-4:]}"}})
        if request.url.path == "/transfer":
            if self.fail_transfer:
                return httpx.Response(400, json={"status": False, "message": "Insufficient balance"})
            return httpx.Response(200, json={"status": True, "data": {
                "transfer_code": "TRF_test123", "reference": body["reference"], "status": "pending"}})
        return httpx.Response(404, json={"status": False, "message": "nope"})

    def paths(self, path: str) -> list[dict]:
        return [b for _m, p, b in self.calls if p == path]


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", SECRET)
    monkeypatch.setattr(get_settings(), "OPAY_MERCHANT_ID", MERCHANT)
    monkeypatch.setattr(get_settings(), "OPAY_PUBLIC_KEY", "pk_test_opay_public")
    monkeypatch.setattr(get_settings(), "OPAY_PRIVATE_KEY", OPAY_PRIVATE)
    monkeypatch.setattr(get_settings(), "PUBLIC_BASE_URL", "https://app.tradefair.test")
    monkeypatch.setattr(get_settings(), "OTP_RESEND_SECONDS", 0)
    monkeypatch.setattr(get_settings(), "OTP_REQUESTS_PER_WINDOW", 1000)
    f = FakePaystack()
    monkeypatch.setattr(paystack_module, "TRANSPORT", httpx.MockTransport(f))

    def opay_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        return httpx.Response(200, json={"status": True, "code": "00", "data": {
            "reference": body.get("reference"), "orderNo": "211004140885521681",
            "cashierUrl": "https://cashier.opaycheckout.com/checkout?orderToken=TOKEN.abc123",
            "status": "INITIAL"}})

    monkeypatch.setattr(opay, "TRANSPORT", httpx.MockTransport(opay_handler))
    return f


def _install_sms_capture(monkeypatch) -> list[str]:
    sent: list[str] = []

    async def fake_sms(phone: str, message: str) -> None:
        sent.append(message)

    monkeypatch.setattr("app.modules.payments.service.send_sms", fake_sms)
    return sent


async def _opay_post(client, event: dict):
    body = opay.canonical_body(event)
    sig = hmac.new(OPAY_PRIVATE.encode(), body, hashlib.sha512).hexdigest()
    return await client.post("/api/v1/webhooks/opay", content=body,
                             headers={"authorization": f"Bearer {sig}", "content-type": "application/json"})


async def _remit_setup(client, monkeypatch, phone: str):
    """Seller with a promoted payout account and one successful OPay (remit)
    payment: 4 x NGN 50,000 = 20,000,000 minor, fee capped at 100,000."""
    tok, base, th, bh, order = await _approved_order(client, phone=phone)
    await _payout(client, base, th, monkeypatch)
    sent = _install_sms_capture(monkeypatch)
    pay = (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh,
                             json={"channel": "opay"})).json()
    assert pay["settlement"] == "remit_by_tradefair"
    good = {"data": {"reference": pay["reference"], "status": "SUCCESS",
                     "amount": {"total": pay["amount_minor"], "currency": "NGN"}}}
    assert (await _opay_post(client, good)).status_code == 200
    return tok, base, th, bh, order, pay, sent


async def _balance(client, base, th) -> dict:
    res = await client.get(f"{base}/withdrawals/balance", headers=th)
    assert res.status_code == 200, res.text
    return res.json()


async def _withdraw_code(client, base, th, sent: list[str], purpose: str = "withdrawal") -> str:
    res = await client.post(f"{base}/payout-account/step-up", headers=th, json={"purpose": purpose})
    assert res.status_code == 200, res.text
    assert res.json()["purpose"] == purpose
    return re.search(r"use code (\d{6})", sent[-1]).group(1)


async def _withdraw(client, base, th, amount: int, code: str | None, account: str = ACCOUNT_NUMBER):
    payload: dict = {"amount_minor": amount, "account_number": account}
    if code is not None:
        payload["step_up_code"] = code
    return await client.post(f"{base}/withdrawals", headers=th, json=payload)


async def test_remit_payment_credits_balance_at_source_does_not(client, fake, monkeypatch) -> None:
    tok, base, th, bh, order, pay, sent = await _remit_setup(client, monkeypatch, "08011110001")
    bal = await _balance(client, base, th)
    assert bal["credited_minor"] == 19_900_000 and bal["available_minor"] == 19_900_000
    assert bal["reserved_minor"] == 0 and bal["destination_last4"] == "6789"
    assert bal["min_withdrawal_minor"] == 100_000 and bal["frozen"] is False
    # A direct Paystack split payment settles at source: it must NOT credit.
    o2 = (await client.post("/api/v1/marketplace/orders", headers=bh,
                            json={"lines": [{"listing_id": (await client.get(
                                "/api/v1/marketplace/listings")).json()["items"][0]["id"], "quantity": 2}]})).json()
    await client.post(f"{base}/orders/{o2['id']}/approve", headers=th, json={})
    p2 = (await client.post(f"/api/v1/marketplace/orders/{o2['id']}/pay", headers=bh)).json()
    event = {"event": "charge.success", "data": {"reference": p2["reference"], "status": "success",
                                                 "amount": p2["amount_minor"], "currency": "NGN",
                                                 "channel": "card"}}
    assert (await _hook(client, event)).status_code == 200
    assert (await _balance(client, base, th))["credited_minor"] == 19_900_000


async def test_withdrawal_happy_path_recipient_cached_and_webhook_completes(client, fake, monkeypatch) -> None:
    tok, base, th, bh, order, pay, sent = await _remit_setup(client, monkeypatch, "08011110002")
    code = await _withdraw_code(client, base, th, sent)
    res = await _withdraw(client, base, th, 5_000_000, code)
    assert res.status_code == 200, res.text
    w = res.json()
    assert w["status"] == "processing" and w["amount_minor"] == 5_000_000
    assert w["destination_last4"] == "6789" and w["reference"].startswith("TFW-")
    recipients = fake.paths("/transferrecipient")
    assert len(recipients) == 1 and recipients[0]["bank_code"] == "044"
    assert recipients[0]["account_number"] == ACCOUNT_NUMBER and recipients[0]["type"] == "nuban"
    transfers = fake.paths("/transfer")
    assert len(transfers) == 1 and transfers[0]["amount"] == 5_000_000
    assert transfers[0]["source"] == "balance" and transfers[0]["reference"] == w["reference"]
    bal = await _balance(client, base, th)
    assert bal["reserved_minor"] == 5_000_000 and bal["available_minor"] == 14_900_000
    # Second withdrawal reuses the cached recipient:
    code2 = await _withdraw_code(client, base, th, sent)
    assert (await _withdraw(client, base, th, 1_000_000, code2)).status_code == 200
    assert len(fake.paths("/transferrecipient")) == 1
    # Webhook completes the first; replay is harmless:
    done_event = {"event": "transfer.success", "data": {
        "reference": w["reference"], "transfer_code": "TRF_test123", "amount": 5_000_000}}
    assert (await _hook(client, done_event)).status_code == 200
    listed = (await client.get(f"{base}/withdrawals", headers=th)).json()
    first = next(x for x in listed if x["id"] == w["id"])
    assert first["status"] == "succeeded" and first["completed_at"]
    assert (await _hook(client, done_event)).status_code == 200
    listed = (await client.get(f"{base}/withdrawals", headers=th)).json()
    assert next(x for x in listed if x["id"] == w["id"])["status"] == "succeeded"
    bal = await _balance(client, base, th)
    assert bal["available_minor"] == 13_900_000  # succeeded still counts against the balance


async def test_withdrawal_guards(client, fake, monkeypatch) -> None:
    tok, base, th, bh, order, pay, sent = await _remit_setup(client, monkeypatch, "08011110003")
    # Below the minimum (foreseeable refusal: the code is not burned):
    code = await _withdraw_code(client, base, th, sent)
    assert (await _withdraw(client, base, th, 99_999, code)).status_code == 400
    assert (await _withdraw(client, base, th, 200_000, code)).status_code == 200  # same code still works
    # Wrong account (last4 mismatch):
    code = await _withdraw_code(client, base, th, sent)
    assert (await _withdraw(client, base, th, 200_000, code, account="0123456000")).status_code == 400
    # A payout-account-change code does not authorize a withdrawal:
    change_code = await _withdraw_code(client, base, th, sent, purpose="payout_change")
    assert (await _withdraw(client, base, th, 200_000, change_code)).status_code == 403
    # Over the available balance:
    code = await _withdraw_code(client, base, th, sent)
    assert (await _withdraw(client, base, th, 19_900_001, code)).status_code == 409
    # No code at all:
    assert (await client.post(f"{base}/withdrawals", headers=th,
                              json={"amount_minor": 200_000, "account_number": ACCOUNT_NUMBER})).status_code == 422


async def test_provider_failure_releases_the_reservation(client, fake, monkeypatch) -> None:
    tok, base, th, bh, order, pay, sent = await _remit_setup(client, monkeypatch, "08011110004")
    fake.fail_transfer = True
    code = await _withdraw_code(client, base, th, sent)
    res = await _withdraw(client, base, th, 3_000_000, code)
    assert res.status_code == 502, res.text
    bal = await _balance(client, base, th)
    assert bal["available_minor"] == 19_900_000 and bal["reserved_minor"] == 0
    listed = (await client.get(f"{base}/withdrawals", headers=th)).json()
    assert listed[0]["status"] == "failed"
    fake.fail_transfer = False
    code = await _withdraw_code(client, base, th, sent)
    assert (await _withdraw(client, base, th, 3_000_000, code)).status_code == 200


async def test_failed_transfer_webhook_releases_reservation(client, fake, monkeypatch) -> None:
    tok, base, th, bh, order, pay, sent = await _remit_setup(client, monkeypatch, "08011110005")
    code = await _withdraw_code(client, base, th, sent)
    w = (await _withdraw(client, base, th, 4_000_000, code)).json()
    assert (await _balance(client, base, th))["available_minor"] == 15_900_000
    failed = {"event": "transfer.failed", "data": {
        "reference": w["reference"], "transfer_code": "TRF_test123", "reason": "Account closed"}}
    assert (await _hook(client, failed)).status_code == 200
    listed = (await client.get(f"{base}/withdrawals", headers=th)).json()
    assert listed[0]["status"] == "failed" and "Account closed" in (listed[0]["failure_reason"] or "")
    assert (await _balance(client, base, th))["available_minor"] == 19_900_000


async def test_frozen_and_legacy_accounts_are_refused_cleanly(client, fake, monkeypatch, session_factory) -> None:
    tok, base, th, bh, order, pay, sent = await _remit_setup(client, monkeypatch, "08011110006")
    # Legacy account (no bank_code on file): clear 409, code not burned.
    biz_id = base.rsplit("/", 1)[1]
    async with session_factory() as db:
        await db.execute(update(PayoutAccount).where(PayoutAccount.business_id == biz_id)
                         .values(bank_code=None))
        await db.commit()
    code = await _withdraw_code(client, base, th, sent)
    res = await _withdraw(client, base, th, 500_000, code)
    assert res.status_code == 409 and "predates withdrawals" in res.text
    async with session_factory() as db:
        await db.execute(update(PayoutAccount).where(PayoutAccount.business_id == biz_id)
                         .values(bank_code="044"))
        await db.commit()
    # Frozen payouts: withdrawal refused like any other money movement.
    assert (await client.post(f"{base}/payout-account/report-compromise", headers=th)).status_code == 200
    code = await _withdraw_code(client, base, th, sent)
    res = await _withdraw(client, base, th, 500_000, code)
    assert res.status_code == 409 and "frozen" in res.text
    assert headers(tok)  # silence linters about the unused seller token
