"""Notification fan-out: push-token registry, Expo sender pruning, and the
SMS+email+push legs firing together on payout lifecycle notices."""

import json

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.payments import paystack as paystack_module
from app.core.email import EmailDeliveryError, send_email
from app.core.notify import notify_user
from app.core import push as push_module
from app.modules.auth.models import PushToken, User
from tests.test_payout_change_lifecycle import _change, _live_seller
from tests.trade_support import headers, register_verified

TOKEN = "ExponentPushToken[test-device-token-1]"
PAYSTACK_SECRET = "sk_test_unit_secret"


class _FakePaystack:
    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        if request.url.path == "/subaccount":
            return httpx.Response(200, json={"status": True, "data": {
                "subaccount_code": f"ACCT_{body['account_number'][-4:]}",
                "settlement_bank": "Access Bank", "account_name": "MAMA PUT"}})
        if request.url.path == "/transaction/initialize":
            return httpx.Response(200, json={"status": True, "data": {
                "authorization_url": "https://checkout.paystack.com/abc", "reference": body["reference"]}})
        return httpx.Response(404, json={"status": False, "message": "nope"})


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", PAYSTACK_SECRET)
    monkeypatch.setattr(paystack_module, "TRANSPORT", httpx.MockTransport(_FakePaystack()))


async def _token_row(session_factory, token: str) -> PushToken | None:
    async with session_factory() as db:
        return await db.scalar(select(PushToken).where(PushToken.token == token))


async def test_push_token_register_reassign_and_revoke(client, session_factory) -> None:
    a = await register_verified(client, phone="08080001101", email="pa@e.ng", full_name="Push A")
    b = await register_verified(client, phone="08080001102", email="pb@e.ng", full_name="Push B")
    ah, bh = headers(a["access_token"]), headers(b["access_token"])
    assert (await client.put("/api/v1/auth/me/push-tokens", headers=ah,
                             json={"token": "short"})).status_code == 422
    assert (await client.put("/api/v1/auth/me/push-tokens", json={"token": TOKEN})).status_code == 401
    res = await client.put("/api/v1/auth/me/push-tokens", headers=ah,
                           json={"token": TOKEN, "platform": "ios", "device_id": "dev-a"})
    assert res.status_code == 200, res.text
    row = await _token_row(session_factory, TOKEN)
    assert row is not None and row.user_id == a["user"]["id"] and row.revoked_at is None
    # Same device token under a new sign-in moves to that account:
    assert (await client.put("/api/v1/auth/me/push-tokens", headers=bh,
                             json={"token": TOKEN})).status_code == 200
    row = await _token_row(session_factory, TOKEN)
    assert row.user_id == b["user"]["id"]
    # The previous owner can no longer revoke it:
    assert (await client.delete(f"/api/v1/auth/me/push-tokens/{TOKEN}", headers=ah)).status_code == 204
    row = await _token_row(session_factory, TOKEN)
    assert row.revoked_at is None
    assert (await client.delete(f"/api/v1/auth/me/push-tokens/{TOKEN}", headers=bh)).status_code == 204
    row = await _token_row(session_factory, TOKEN)
    assert row.revoked_at is not None
    # Idempotent:
    assert (await client.delete(f"/api/v1/auth/me/push-tokens/{TOKEN}", headers=bh)).status_code == 204


async def test_payout_change_notice_reaches_sms_email_and_push(client, fake, monkeypatch, session_factory) -> None:
    emails: list[tuple[str, str, str]] = []
    pushes: list[tuple[list[str], str, str]] = []
    sms_sent: list[str] = []

    async def fake_email(to: str, subject: str, text: str) -> None:
        emails.append((to, subject, text))

    async def fake_push(tokens, title, body, data=None):
        pushes.append((list(tokens), title, body))
        return []

    async def fake_sms(phone: str, message: str) -> None:
        sms_sent.append(message)

    monkeypatch.setattr("app.core.notify.send_email", fake_email)
    monkeypatch.setattr("app.core.notify.send_push", fake_push)
    monkeypatch.setattr("app.modules.payments.service.send_sms", fake_sms)

    tok, biz, base, th, _lid = await _live_seller(client, "08080002201")
    assert (await client.put("/api/v1/auth/me/push-tokens", headers=th,
                             json={"token": TOKEN, "platform": "android"})).status_code == 200
    res = await _change(client, base, th, sms_sent, "1000001234", session_factory=session_factory)
    assert res.status_code == 200, res.text
    assert any("use code" in m for m in sms_sent)          # the OTP itself stays SMS-only
    assert any("was requested" in m for m in sms_sent)     # ...and the notice rides SMS too
    assert emails and emails[-1][0] == "08080002201@e.ng"
    assert emails[-1][1] == "Payout account change requested"
    assert pushes and pushes[-1][0] == [TOKEN]
    assert pushes[-1][1] == "Payout account change requested"


async def test_dead_push_token_is_pruned_on_send(client, session_factory, monkeypatch) -> None:
    user = await register_verified(client, phone="08080003301", email="prune@e.ng", full_name="Prune Me")
    th = headers(user["access_token"])
    dead, alive = "ExponentPushToken[dead-token-0001]", "ExponentPushToken[alive-token-001]"
    for tok in (dead, alive):
        assert (await client.put("/api/v1/auth/me/push-tokens", headers=th,
                                 json={"token": tok})).status_code == 200

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        tickets = [
            ({"status": "error", "message": "not registered",
              "details": {"error": "DeviceNotRegistered"}} if m["to"] == dead
             else {"status": "ok", "id": "ticket-1"})
            for m in body
        ]
        return httpx.Response(200, json={"data": tickets})

    monkeypatch.setattr(push_module, "TRANSPORT", httpx.MockTransport(handler))
    async with session_factory() as db:
        orm_user = await db.get(User, user["user"]["id"])
        await notify_user(db, orm_user, push_title="Hi", push_body="Body")
    assert (await _token_row(session_factory, dead)).revoked_at is not None
    assert (await _token_row(session_factory, alive)).revoked_at is None


async def test_email_unconfigured_logs_in_dev_and_raises_in_prod(monkeypatch) -> None:
    await send_email("someone@e.ng", "Subject", "Body")  # test env: console fallback, no raise
    monkeypatch.setattr(get_settings(), "APP_ENV", "production")
    with pytest.raises(EmailDeliveryError):
        await send_email("someone@e.ng", "Subject", "Body")
