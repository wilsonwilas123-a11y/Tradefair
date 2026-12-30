"""The four payout-adjacent routes, each judged on what it does.

* GET  /payments/banks                              read-only reference data. Authenticated, no step-up.
* POST .../payout-account/step-up                   issues an SMS code. Ownership, verified phone,
                                                    resend cooldown, window limit, expiry, attempt cap.
* POST .../payout-account/cancel-pending            changes state, owner-only, moves no money.
* POST .../payout-account/report-compromise         freezes payouts and signs the owner out. Step-up gated.

The state-changing routes covered here (step-up request, cancel-pending, report-compromise, payout-account PUT)
each have an IDOR test: a different user, or the owner of another business, must not act on them by changing
the business id in the path. Withdrawal routes are covered by their own test modules.
"""

from datetime import timedelta

import httpx
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.auth.models import UserSession
from app.modules.payments import paystack
from app.modules.payments.models import PayoutStepUp
# The fixtures `fake` and `sms` are used as test parameters, so ruff reads them as redefinitions (F811).
# That is the normal pytest pattern and is intended here.
from tests.test_payout_change_lifecycle import (  # noqa: F401
    _change, _me_id, _request_code, fake, sms,
)
from tests.trade_support import add_member, headers, new_business, register_verified, step_up_session

WRONG = {"000000", "111111"}


async def _owner(client, phone: str, email: str, name: str) -> dict:
    user = await register_verified(client, phone=phone, email=email, full_name=name)
    tok = user["access_token"]
    biz = await new_business(client, tok, f"{name} shop")
    return {"tok": tok, "h": headers(tok), "biz": biz, "base": f"/api/v1/businesses/{biz['id']}",
            "user_id": await _me_id(client, headers(tok))}


async def _downgrade(session_factory, user_id: str, tier: str) -> None:
    """Put every session of this user on a limited tier (as a stolen or accessible sign-in would be)."""
    async with session_factory() as db:
        await db.execute(update(UserSession).where(UserSession.user_id == user_id).values(trust_level=tier))
        await db.commit()


def _refused_for_step_up(resp) -> bool:
    return resp.status_code == 403 and resp.headers.get("X-Step-Up-Required") == "sms"


async def _pending_for(client, base_biz_id: str, h: dict) -> dict:
    return (await client.get(f"/api/v1/businesses/{base_biz_id}/payout-account", headers=h)).json()


# ----------------------------------------------------------------- banks: read-only ---
async def test_banks_needs_a_session_but_no_step_up(client, session_factory, monkeypatch):
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", "sk_test_banks")
    monkeypatch.setattr(paystack, "TRANSPORT", httpx.MockTransport(
        lambda req: httpx.Response(200, json={"status": True, "data": [{"code": "044", "name": "Access Bank"}]})))
    anonymous = await client.get("/api/v1/payments/banks")
    assert anonymous.status_code == 401

    user = await register_verified(client, phone="08060010001", email="banks@e.ng", full_name="Bank Reader")
    await _downgrade(session_factory, await _me_id(client, headers(user["access_token"])), "visual")
    res = await client.get("/api/v1/payments/banks", headers=headers(user["access_token"]))
    assert res.status_code == 200, res.text
    assert res.json() == [{"code": "044", "name": "Access Bank"}]
    assert res.headers.get("X-Step-Up-Required") is None


# ------------------------------------------------------- step-up request: IDOR ---
async def test_stepup_request_cannot_be_used_against_another_business(client, session_factory, sms):
    a = await _owner(client, "08060020001", "a-stepup@e.ng", "Owner A")
    b = await _owner(client, "08060020002", "b-stepup@e.ng", "Owner B")
    before = len(sms)
    res = await client.post(f"{b['base']}/payout-account/step-up", headers=a["h"])
    assert res.status_code == 404, res.text
    assert len(sms) == before, "no code may be texted for a business the caller does not own"
    async with session_factory() as db:
        rows = (await db.scalars(select(PayoutStepUp).where(PayoutStepUp.business_id == b["biz"]["id"]))).all()
    assert rows == []


# ------------------------------------------------- step-up request: protections ---
async def test_stepup_request_has_a_resend_cooldown(client, sms):
    o = await _owner(client, "08060030001", "cool@e.ng", "Cooldown")
    first = await client.post(f"{o['base']}/payout-account/step-up", headers=o["h"])
    assert first.status_code == 200, first.text
    second = await client.post(f"{o['base']}/payout-account/step-up", headers=o["h"])
    assert second.status_code == 429
    assert int(second.headers["Retry-After"]) >= 1


async def test_stepup_request_has_a_window_limit(client, session_factory, sms, monkeypatch):
    monkeypatch.setattr(get_settings(), "OTP_RESEND_SECONDS", 0)
    monkeypatch.setattr(get_settings(), "OTP_REQUESTS_PER_WINDOW", 3)
    o = await _owner(client, "08060030002", "window@e.ng", "Window")
    for _ in range(3):
        res = await client.post(f"{o['base']}/payout-account/step-up", headers=o["h"])
        assert res.status_code == 200, res.text
    fourth = await client.post(f"{o['base']}/payout-account/step-up", headers=o["h"])
    assert fourth.status_code == 429
    assert "Too many" in fourth.text


async def test_expired_code_is_refused(client, session_factory, sms, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "OTP_RESEND_SECONDS", 0)
    o = await _owner(client, "08060030003", "expiry@e.ng", "Expiry")
    code, _ = await _request_code(client, o["base"], o["h"], sms)
    async with session_factory() as db:
        await db.execute(update(PayoutStepUp).where(PayoutStepUp.business_id == o["biz"]["id"])
                         .values(expires_at=utc_now() - timedelta(seconds=1)))
        await db.commit()
    res = await client.put(f"{o['base']}/payout-account", headers=o["h"],
                           json={"bank_code": "044", "account_number": "1000001111", "step_up_code": code})
    assert res.status_code == 403, res.text


async def test_attempt_cap_burns_the_code_even_for_the_right_answer(client, session_factory, sms, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "OTP_RESEND_SECONDS", 0)
    o = await _owner(client, "08060030004", "attempts@e.ng", "Attempts")
    code, _ = await _request_code(client, o["base"], o["h"], sms)
    cap = get_settings().OTP_MAX_ATTEMPTS
    for i in range(cap):
        guess = next(g for g in WRONG if g != code)
        res = await client.put(f"{o['base']}/payout-account", headers=o["h"],
                               json={"bank_code": "044", "account_number": "1000001111", "step_up_code": guess})
        assert res.status_code == 403, (i, res.text)
    # The code is burned: the correct answer no longer works after the cap.
    res = await client.put(f"{o['base']}/payout-account", headers=o["h"],
                           json={"bank_code": "044", "account_number": "1000001111", "step_up_code": code})
    assert res.status_code == 403, res.text
    async with session_factory() as db:
        row = await db.scalar(select(PayoutStepUp).where(PayoutStepUp.business_id == o["biz"]["id"])
                              .order_by(PayoutStepUp.created_at.desc()).limit(1))
    assert row.consumed_at is not None and row.attempts >= cap


# --------------------------------------------------------- cancel-pending: IDOR ---
async def test_cancel_pending_cannot_cancel_another_owners_change(client, session_factory, sms, fake):
    a = await _owner(client, "08060040001", "a-cancel@e.ng", "Cancel A")
    b = await _owner(client, "08060040002", "b-cancel@e.ng", "Cancel B")
    assert (await _change(client, b["base"], b["h"], sms, "1000005555", session_factory=session_factory)).status_code == 200
    assert (await _pending_for(client, b["biz"]["id"], b["h"]))["pending"] is not None

    res = await client.post(f"{b['base']}/payout-account/cancel-pending", headers=a["h"])
    assert res.status_code == 404, res.text
    assert (await _pending_for(client, b["biz"]["id"], b["h"]))["pending"] is not None, \
        "owner A must not be able to cancel owner B's pending change"


async def test_cancel_pending_refuses_a_non_owner_member_of_the_same_business(client, session_factory, sms, fake):
    o = await _owner(client, "08060040003", "owner-cancel@e.ng", "Owner C")
    assert (await _change(client, o["base"], o["h"], sms, "1000005555", session_factory=session_factory)).status_code == 200
    staff = await register_verified(client, phone="08060040004", email="staff-cancel@e.ng", full_name="Staff C")
    staff_id = await _me_id(client, headers(staff["access_token"]))
    await add_member(session_factory, business_id=o["biz"]["id"], user_id=staff_id, role_name="Cashier")

    res = await client.post(f"{o['base']}/payout-account/cancel-pending", headers=headers(staff["access_token"]))
    assert res.status_code in (403, 404), res.text
    assert (await _pending_for(client, o["biz"]["id"], o["h"]))["pending"] is not None


# ------------------------------------------------------ report-compromise: IDOR ---
async def test_report_compromise_cannot_freeze_another_owners_payouts(client, session_factory):
    a = await _owner(client, "08060050001", "a-report@e.ng", "Report A")
    b = await _owner(client, "08060050002", "b-report@e.ng", "Report B")
    res = await client.post(f"{b['base']}/payout-account/report-compromise", headers=a["h"])
    assert res.status_code == 404, res.text
    got = await _pending_for(client, b["biz"]["id"], b["h"])
    assert got.get("frozen") in (False, None), "owner A must not freeze owner B's payouts"


# -------------------------------------------- report-compromise: step-up gated ---
async def test_limited_session_cannot_freeze_payouts_or_sign_the_owner_out(client, session_factory, sms, monkeypatch):
    """The abuse: a stolen accessible/visual session freezing a real owner's business."""
    o = await _owner(client, "08060060001", "limited-report@e.ng", "Limited")
    await _downgrade(session_factory, o["user_id"], "visual")
    res = await client.post(f"{o['base']}/payout-account/report-compromise", headers=o["h"])
    assert _refused_for_step_up(res), (res.status_code, res.text)
    assert (await _pending_for(client, o["biz"]["id"], o["h"])).get("frozen") in (False, None)


async def test_owner_can_still_report_after_step_up(client, session_factory, sms, monkeypatch):
    """The owner is not locked out of the emergency route: one SMS code lifts the session."""
    monkeypatch.setattr(get_settings(), "OTP_RESEND_SECONDS", 0)
    o = await _owner(client, "08060060002", "owner-report@e.ng", "Owner Report")
    await _downgrade(session_factory, o["user_id"], "visual")
    await step_up_session(client, o["tok"])
    res = await client.post(f"{o['base']}/payout-account/report-compromise", headers=o["h"])
    assert res.status_code == 200, res.text
    assert res.json()["frozen"] is True


# ------------------------------------------------ PUT payout-account: IDOR (state) ---
async def test_payout_change_cannot_be_made_on_another_business(client, session_factory, sms, fake):
    a = await _owner(client, "08060070001", "a-put@e.ng", "Put A")
    b = await _owner(client, "08060070002", "b-put@e.ng", "Put B")
    res = await client.put(f"{b['base']}/payout-account", headers=a["h"],
                           json={"bank_code": "044", "account_number": "1000009999", "step_up_code": "123456"})
    assert res.status_code == 404, res.text
    got = await _pending_for(client, b["biz"]["id"], b["h"])
    assert got.get("pending") is None and got.get("account_last4") in (None, "")
