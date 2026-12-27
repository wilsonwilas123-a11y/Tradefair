"""Payout-account change lifecycle: SMS step-up OTP, 48h pending hold,
cancel/report-freeze, admin logged exception, and the abuse cases around
them (stolen session, unverified phone, code replay, concurrent changes).

Owner decisions 2026-12-24: 48h hold (uniform — first account included),
verified phone required, immediate notification, cancel + report freezes
payouts and revokes sessions, restart-on-change, extra verification after
recent password reset/phone change, support shortening only via a logged,
approved exception.
"""

import asyncio
import hashlib
import hmac
import json
import re
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.admin.models import PlatformAdminAudit
from app.modules.auth.models import User
from app.modules.payments import paystack
from app.modules.payments.models import PayoutAccount, PayoutStepUp
from tests.test_marketplace import _go_public, _publish, _seller
from tests.test_payments_perks import _hook
from tests.trade_support import PASSWORD, headers, register_verified

SECRET = "sk_test_unit_secret"


class FakePaystack:
    """Per-account subaccount codes: ACCT_<account last4>, so a test can tell
    exactly which destination a payment initialized against."""

    def __init__(self):
        self.calls = []
        self.inits = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body))
        assert request.headers["authorization"] == f"Bearer {SECRET}"
        if request.url.path == "/subaccount":
            return httpx.Response(200, json={"status": True, "data": {
                "subaccount_code": f"ACCT_{body['account_number'][-4:]}",
                "settlement_bank": "Access Bank", "account_name": "MAMA PUT"}})
        if request.url.path == "/transaction/initialize":
            self.inits.append(body)
            return httpx.Response(200, json={"status": True, "data": {
                "authorization_url": "https://checkout.paystack.com/abc", "reference": body["reference"]}})
        if request.url.path.startswith("/transaction/verify/"):
            ref = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(200, json={"status": True, "data": {
                "status": "success", "amount": body, "currency": "NGN", "channel": "card",
                "reference": ref}})
        return httpx.Response(404, json={"status": False, "message": "nope"})


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", SECRET)
    f = FakePaystack()
    monkeypatch.setattr(paystack, "TRANSPORT", httpx.MockTransport(f))
    return f


@pytest.fixture
def sms(monkeypatch):
    sent: list[str] = []

    async def fake_sms(phone: str, message: str) -> None:
        sent.append(message)

    monkeypatch.setattr("app.modules.payments.service.send_sms", fake_sms)
    return sent


async def _me_id(client, th) -> str:
    return (await client.get("/api/v1/auth/me", headers=th)).json()["id"]


async def _age_stepups(session_factory, user_id: str, business_id: str, seconds: int = 125) -> None:
    async with session_factory() as db:
        await db.execute(
            update(PayoutStepUp)
            .where(PayoutStepUp.user_id == user_id, PayoutStepUp.business_id == business_id)
            .values(created_at=utc_now() - timedelta(seconds=seconds))
        )
        await db.commit()


async def _request_code(client, base, th, sms, session_factory=None) -> tuple[str, dict]:
    if session_factory is not None:
        biz_id = base.rsplit("/", 1)[1]
        await _age_stepups(session_factory, await _me_id(client, th), biz_id)
    res = await client.post(f"{base}/payout-account/step-up", headers=th)
    assert res.status_code == 200, res.text
    code = re.search(r"use code (\d{6})", sms[-1]).group(1)
    return code, res.json()


async def _change(client, base, th, sms, account_number: str, session_factory=None,
                  code: str | None = None, password: str | None = None):
    if code is None:
        code, _ = await _request_code(client, base, th, sms, session_factory)
    payload: dict = {"bank_code": "044", "account_number": account_number, "step_up_code": code}
    if password is not None:
        payload["password"] = password
    return await client.put(f"{base}/payout-account", headers=th, json=payload)


async def _promote_now(session_factory, business_id: str) -> None:
    async with session_factory() as db:
        await db.execute(
            update(PayoutAccount)
            .where(PayoutAccount.business_id == business_id)
            .values(hold_until=utc_now() - timedelta(seconds=1))
        )
        await db.commit()


async def _live_seller(client, phone: str):
    tok, biz, base, rice = await _seller(client, phone=phone)
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    lid = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    return tok, biz, base, headers(tok), lid


async def _approved_order(client, th, bh, lid, base) -> dict:
    order = (await client.post("/api/v1/marketplace/orders", headers=bh,
                               json={"lines": [{"listing_id": lid, "quantity": 2}]})).json()
    res = await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={})
    assert res.status_code == 200, res.text
    return order


async def _pay(client, bh, order_id: str):
    return await client.post(f"/api/v1/marketplace/orders/{order_id}/pay", headers=bh)


async def test_put_refused_without_valid_stepup_and_code_is_single_use(client, fake, sms) -> None:
    tok, biz, base, th, _lid = await _live_seller(client, "08050001101")
    # Stolen session, no code at all:
    res = await client.put(f"{base}/payout-account", headers=th,
                           json={"bank_code": "044", "account_number": "0123456789"})
    assert res.status_code == 403, res.text
    assert (await client.get(f"{base}/payout-account", headers=th)).json()["configured"] is False
    # Wrong code:
    code, _ = await _request_code(client, base, th, sms)
    wrong = "000000" if code != "000000" else "111111"
    res = await _change(client, base, th, sms, "0123456789", code=wrong)
    assert res.status_code == 403, res.text
    # Right code: pending immediately, active only after the uniform hold.
    res = await _change(client, base, th, sms, "0123456789", code=code)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["configured"] is False and body["pending"]["account_last4"] == "6789"
    assert body["pending"]["effective_at"]
    # The same code cannot be replayed:
    res = await _change(client, base, th, sms, "0987654321", code=code)
    assert res.status_code == 403, res.text
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["pending"]["account_last4"] == "6789"  # unchanged by the replay


async def test_unverified_phone_is_refused_stepup_and_change(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, _lid = await _live_seller(client, "08050002201")
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == await _me_id(client, th))
                         .values(is_phone_verified=False))
        await db.commit()
    assert (await client.post(f"{base}/payout-account/step-up", headers=th)).status_code == 403
    res = await client.put(f"{base}/payout-account", headers=th,
                           json={"bank_code": "044", "account_number": "0123456789", "step_up_code": "123456"})
    assert res.status_code == 403, res.text


async def test_hold_routes_to_old_account_until_it_expires(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, lid = await _live_seller(client, "08050003301")
    buyer = await register_verified(client, phone="08050003302", email="hb@e.ng", full_name="Hold Buyer")
    bh = headers(buyer["access_token"])
    # First account (…1111), fast-forwarded past its hold.
    res = await _change(client, base, th, sms, "1000001111", session_factory=session_factory)
    assert res.status_code == 200, res.text
    await _promote_now(session_factory, biz["id"])
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["configured"] is True and got["account_last4"] == "1111" and got["pending"] is None
    o1 = await _approved_order(client, th, bh, lid, base)
    assert (await _pay(client, bh, o1["id"])).status_code == 201
    assert fake.inits[-1]["subaccount"] == "ACCT_1111"
    # Change to …2222: during the hold money still routes to …1111.
    res = await _change(client, base, th, sms, "1000002222", session_factory=session_factory)
    assert res.status_code == 200, res.text
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["account_last4"] == "1111" and got["pending"]["account_last4"] == "2222"
    o2 = await _approved_order(client, th, bh, lid, base)
    assert (await _pay(client, bh, o2["id"])).status_code == 201
    assert fake.inits[-1]["subaccount"] == "ACCT_1111"
    # Hold passes: the next payment routes to the new destination.
    await _promote_now(session_factory, biz["id"])
    o3 = await _approved_order(client, th, bh, lid, base)
    assert (await _pay(client, bh, o3["id"])).status_code == 201
    assert fake.inits[-1]["subaccount"] == "ACCT_2222"
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["account_last4"] == "2222" and got["pending"] is None


async def test_recent_password_change_demands_password_with_code(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, _lid = await _live_seller(client, "08050004401")
    res = await _change(client, base, th, sms, "1000003333", session_factory=session_factory)
    assert res.status_code == 200, res.text
    await _promote_now(session_factory, biz["id"])
    await client.get(f"{base}/payout-account", headers=th)  # promote
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == await _me_id(client, th))
                         .values(password_changed_at=utc_now()))
        await db.commit()
    code, info = await _request_code(client, base, th, sms, session_factory)
    assert info["extra_verification_required"] is True
    # Code alone is not enough inside the recent-change window:
    res = await _change(client, base, th, sms, "1000004444", code=code)
    assert res.status_code == 403, res.text
    res = await _change(client, base, th, sms, "1000004444", code=code, password="WrongPassword999")
    assert res.status_code == 403, res.text
    res = await _change(client, base, th, sms, "1000004444", code=code, password=PASSWORD)
    assert res.status_code == 200, res.text
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["pending"]["account_last4"] == "4444"


async def test_cancel_pending_then_report_freezes_and_revokes_sessions(client, fake, sms, monkeypatch, session_factory) -> None:
    monkeypatch.setattr(get_settings(), "OTP_REQUESTS_PER_WINDOW", 1000)
    tok, biz, base, th, lid = await _live_seller(client, "08050005501")
    buyer = await register_verified(client, phone="08050005502", email="fb@e.ng", full_name="Freeze Buyer")
    bh = headers(buyer["access_token"])
    res = await _change(client, base, th, sms, "1000005555", session_factory=session_factory)
    assert res.status_code == 200, res.text
    await _promote_now(session_factory, biz["id"])
    await client.get(f"{base}/payout-account", headers=th)
    # A second session for the same owner (the "other device" a thief holds).
    login = await client.post("/api/v1/auth/login",
                              json={"phone_or_email": "08050005501", "password": PASSWORD})
    assert login.status_code == 200, login.text
    other_refresh = login.json()["refresh_token"]
    # Cancel clears the pending change and keeps the live account.
    res = await _change(client, base, th, sms, "1000006666", session_factory=session_factory)
    assert res.status_code == 200, res.text
    res = await client.post(f"{base}/payout-account/cancel-pending", headers=th)
    assert res.status_code == 200, res.text
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["pending"] is None and got["account_last4"] == "5555"
    assert (await client.post(f"{base}/payout-account/cancel-pending", headers=th)).status_code == 409
    # Report: freeze + drop pending + revoke sessions, pending review.
    res = await _change(client, base, th, sms, "1000007777", session_factory=session_factory)
    assert res.status_code == 200, res.text
    res = await client.post(f"{base}/payout-account/report-compromise", headers=th)
    assert res.status_code == 200, res.text
    assert res.json()["frozen"] is True and res.json()["sessions_revoked"] >= 1
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["frozen"] is True and got["pending"] is None
    # The other session's refresh token is dead.
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": other_refresh})).status_code == 401
    # No payment initializes against a frozen business, and no new change queues.
    o = await _approved_order(client, th, bh, lid, base)
    assert (await _pay(client, bh, o["id"])).status_code == 409
    res = await _change(client, base, th, sms, "1000008888", session_factory=session_factory)
    assert res.status_code == 409, res.text


async def test_admin_shortening_hold_requires_logged_exception(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, _lid = await _live_seller(client, "08050006601")
    res = await _change(client, base, th, sms, "1000000001", session_factory=session_factory)
    assert res.status_code == 200, res.text
    await _promote_now(session_factory, biz["id"])
    await client.get(f"{base}/payout-account", headers=th)
    res = await _change(client, base, th, sms, "1000000002", session_factory=session_factory)
    assert res.status_code == 200, res.text  # pending inside the 48h hold
    admin = await register_verified(client, phone="08050006602", email="adm2@e.ng", full_name="Support")
    ah = headers(admin["access_token"])
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == await _me_id(client, ah)).values(is_admin=True))
        await db.commit()
    url = f"/api/v1/admin/businesses/{biz['id']}/payout-unfreeze"
    # Activating inside the hold without the exception path: refused.
    res = await client.post(url, headers=ah, json={"reason": "seller called in", "activate_pending": True})
    assert res.status_code == 409, res.text
    # override_hold without a logged-exception reference: refused.
    res = await client.post(url, headers=ah, json={"reason": "seller called in", "activate_pending": True,
                                                   "override_hold": True})
    assert res.status_code == 400, res.text
    # Logged + approved exception: activates now, and the audit row exists.
    res = await client.post(url, headers=ah, json={"reason": "verified grievance call",
                                                   "activate_pending": True, "override_hold": True,
                                                   "exception_reference": "SUP-4821"})
    assert res.status_code == 200, res.text
    assert res.json()["pending_activated"] is True
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["account_last4"] == "0002" and got["pending"] is None
    async with session_factory() as db:
        rows = (await db.scalars(select(PlatformAdminAudit)
                                 .where(PlatformAdminAudit.action == "payout_unfreeze"))).all()
    assert len(rows) == 1 and "SUP-4821" in json.dumps(rows[0].detail)


async def test_concurrent_changes_leave_one_consistent_pending(client, fake, sms, monkeypatch, session_factory) -> None:
    monkeypatch.setattr(get_settings(), "OTP_REQUESTS_PER_WINDOW", 1000)
    tok, biz, base, th, _lid = await _live_seller(client, "08050007701")
    numbers = [f"0123456{i:03d}" for i in range(10)]  # last4: 0000..0009
    codes = []
    for _ in numbers:
        code, _ = await _request_code(client, base, th, sms, session_factory)
        codes.append(code)
    results = await asyncio.gather(*(
        client.put(f"{base}/payout-account", headers=th,
                   json={"bank_code": "044", "account_number": n, "step_up_code": c})
        for n, c in zip(numbers, codes)
    ))
    assert all(r.status_code < 500 for r in results), [r.status_code for r in results]
    assert sum(r.status_code == 200 for r in results) >= 1
    got = (await client.get(f"{base}/payout-account", headers=th)).json()
    assert got["pending"] is not None
    assert got["pending"]["account_last4"] in {n[-4:] for n in numbers}
    async with session_factory() as db:
        row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == biz["id"]))
    assert row.pending_subaccount_code == f"ACCT_{got['pending']['account_last4']}"


async def test_duplicate_webhook_x5_lands_exactly_one_success(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, lid = await _live_seller(client, "08050008801")
    buyer = await register_verified(client, phone="08050008802", email="wh@e.ng", full_name="Hook Buyer")
    bh = headers(buyer["access_token"])
    res = await _change(client, base, th, sms, "1000009999", session_factory=session_factory)
    assert res.status_code == 200, res.text
    await _promote_now(session_factory, biz["id"])
    await client.get(f"{base}/payout-account", headers=th)
    o = await _approved_order(client, th, bh, lid, base)
    pay = (await _pay(client, bh, o["id"])).json()
    event = {"event": "charge.success", "data": {"reference": pay["reference"], "status": "success",
                                                 "amount": pay["amount_minor"], "currency": "NGN",
                                                 "channel": "card"}}
    for _ in range(5):
        assert (await _hook(client, event)).status_code == 200
    mine = (await client.get(f"/api/v1/marketplace/orders/{o['id']}/payments", headers=bh)).json()
    assert len(mine) == 1 and mine[0]["status"] == "success"
    done = await client.post(f"{base}/orders/{o['id']}/complete", headers=th, json={})
    assert done.status_code == 200, done.text
    sales = (await client.get(f"{base}/sales", headers=th)).json()
    assert len(sales) == 1  # exactly one success transition recorded the sale


async def test_reminder_sweep_fires_once_inside_the_window(client, fake, sms, session_factory) -> None:
    from app.modules.payments.service import remind_due_payout_changes

    tok, biz, base, th, _lid = await _live_seller(client, "08050009901")
    res = await _change(client, base, th, sms, "1000001111", session_factory=session_factory)
    assert res.status_code == 200, res.text
    await _promote_now(session_factory, biz["id"])
    await client.get(f"{base}/payout-account", headers=th)
    res = await _change(client, base, th, sms, "1000002222", session_factory=session_factory)
    assert res.status_code == 200, res.text
    sent_before = len(sms)

    async def sweep() -> int:
        async with session_factory() as db:
            return await remind_due_payout_changes(db)

    # 48h hold is far outside the 6h reminder window:
    assert await sweep() == 0
    assert len(sms) == sent_before
    # Move the hold inside the window: exactly one reminder, exactly once.
    async with session_factory() as db:
        await db.execute(update(PayoutAccount).where(PayoutAccount.business_id == biz["id"])
                         .values(hold_until=utc_now() + timedelta(hours=1)))
        await db.commit()
    assert await sweep() == 1
    assert len(sms) == sent_before + 1 and "takes effect" in sms[-1]
    assert await sweep() == 0
    assert len(sms) == sent_before + 1
    async with session_factory() as db:
        row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == biz["id"]))
    assert row.pending_reminded_at is not None
