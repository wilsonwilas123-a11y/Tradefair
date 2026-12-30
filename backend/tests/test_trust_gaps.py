"""Trust-tier gaps closed after the audit.

- Phone-OTP completion must keep the session's tier (it used to reset to "visual").
- OAuth sessions carry their own tier, "oauth_delegated", which is gated like
  accessible until a step-up. The step-up must work for that tier too.
- A rejected OAuth token raises IP depth only, never the distinct-account count.
- The step-up header is readable cross-origin (CORS expose_headers).
"""

import re
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.core import maze_depth
from app.core.config import get_settings
from app.core.kv import reset_kv
from app.modules.auth import service
from app.modules.auth.models import User, UserSession
from app.modules.auth.service import TRUST_OAUTH_DELEGATED
from tests.test_hardening_v2 import _accessible_issue, _stored_answers, device
from tests.test_trust_tiers import _accessible_token, _admin_with_session, _session_trust, _set_trust
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def cheap_and_clean(monkeypatch):
    reset_kv()
    maze_depth.reset_depth_store()
    s = get_settings()
    monkeypatch.setattr(s, "CHALLENGE_POW_BASE_BITS", 8)
    monkeypatch.setattr(s, "CHALLENGE_POW_CAP_BITS", 8)
    monkeypatch.setattr(s, "MAZE_PUZZLE_REQUIRED", True)
    monkeypatch.setattr(s, "ACCESSIBLE_FP_LIMIT_PER_MINUTE", 50)
    monkeypatch.setattr(s, "ACCESSIBLE_IP_LIMIT_PER_MINUTE", 50)
    yield
    reset_kv()


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(get_settings(), "GOOGLE_CLIENT_ID", "test-client")

    async def fake(_token):
        return {"provider_id": "g-trust-1", "email": "trust@example.com", "full_name": "Trust",
                "avatar_url": None, "email_verified": True}

    monkeypatch.setattr(service, "_verify_google_token", fake)


def _oauth_body(**extra):
    return {"provider": "google", "id_token": "x" * 40, "date_of_birth": "1990-01-01",
            "terms_accepted": True, "privacy_accepted": True, **extra}


# --- phone OTP keeps the tier -------------------------------------------------------

async def test_phone_otp_completion_keeps_an_accessible_session_limited(client: AsyncClient,
                                                                       session_factory, monkeypatch):
    """Before the fix: an accessible session that finished phone OTP came back as visual
    and could open admin routes without the step-up."""
    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    monkeypatch.setattr("app.modules.auth.service.send_sms", fake_sms)
    from tests.test_auth import PASSWORD, _register

    await _register(client, phone="08031250001", email="linkgap@example.com", verified=False)
    token, fid = await _accessible_token(client, device(61))
    login = (await client.post("/api/v1/auth/login", json={
        "phone_or_email": "linkgap@example.com", "password": PASSWORD,
        "challenge_token": token, "fingerprint_id": fid})).json()
    assert await _session_trust(session_factory, login["session_id"]) == "accessible"

    requested = await client.post("/api/v1/auth/phone/request-otp", headers=headers(login["access_token"]),
                                  json={"phone": "08031250099", "country_code": "NG"})
    assert requested.status_code == 202, requested.text
    otp = re.search(r"(\d{6})", sent[-1]).group(1)
    done = await client.post("/api/v1/auth/phone/verify-otp", headers=headers(login["access_token"]),
                             json={"phone": "08031250099", "country_code": "NG", "otp": otp})
    assert done.status_code == 200, done.text
    new_session = done.json()["session_id"]
    assert await _session_trust(session_factory, new_session) == "accessible"
    refused = await client.get("/api/v1/admin/dashboard", headers=headers(done.json()["access_token"]))
    assert refused.status_code == 403
    assert refused.headers.get("X-Step-Up-Required") == "sms"


async def test_phone_otp_completion_keeps_a_stepped_up_session_stepped_up(client, session_factory, monkeypatch):
    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    monkeypatch.setattr("app.modules.auth.service.send_sms", fake_sms)
    from tests.test_auth import PASSWORD, _register

    await _register(client, phone="08031250002", email="stepped@example.com", verified=False)
    token, fid = await _accessible_token(client, device(62))
    login = (await client.post("/api/v1/auth/login", json={
        "phone_or_email": "stepped@example.com", "password": PASSWORD,
        "challenge_token": token, "fingerprint_id": fid})).json()
    await _set_trust(session_factory, login["session_id"], "stepped_up")
    requested = await client.post("/api/v1/auth/phone/request-otp", headers=headers(login["access_token"]),
                                  json={"phone": "08031250097", "country_code": "NG"})
    assert requested.status_code == 202, requested.text
    otp = re.search(r"(\d{6})", sent[-1]).group(1)
    done = await client.post("/api/v1/auth/phone/verify-otp", headers=headers(login["access_token"]),
                             json={"phone": "08031250097", "country_code": "NG", "otp": otp})
    assert done.status_code == 200, done.text
    assert await _session_trust(session_factory, done.json()["session_id"]) == "stepped_up"


# --- OAuth tier -----------------------------------------------------------------------

async def test_oauth_session_is_labelled_delegated_not_visual(client, session_factory, google):
    resp = await client.post("/api/v1/auth/oauth/login", json=_oauth_body())
    assert resp.status_code == 200, resp.text
    assert await _session_trust(session_factory, resp.json()["session_id"]) == TRUST_OAUTH_DELEGATED


async def test_oauth_session_reaches_admin_but_not_payouts_without_step_up(client, session_factory, google):
    """oauth_delegated passes the admin gate (the provider did identity) but every payout
    route still demands the SMS step-up."""
    resp = await client.post("/api/v1/auth/oauth/login", json=_oauth_body())
    body = resp.json()
    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.id == body["user"]["id"]))
        user.is_admin = True
        user.admin_role = None
        await db.commit()
    admin = await client.get("/api/v1/admin/dashboard", headers=headers(body["access_token"]))
    assert admin.status_code == 200, admin.text
    payout = await client.get("/api/v1/businesses/00000000-0000-0000-0000-000000000000/payout-account",
                              headers=headers(body["access_token"]))
    assert payout.status_code == 403
    assert payout.headers.get("X-Step-Up-Required") == "sms"


async def test_oauth_session_step_up_works_with_a_verified_phone(client, session_factory, google, monkeypatch):
    """Before the fix the step-up refused every non-accessible tier with 409, so an OAuth
    user received the step-up header and then could never confirm it."""
    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    monkeypatch.setattr("app.modules.auth.session_stepup.send_sms", fake_sms)
    resp = await client.post("/api/v1/auth/oauth/login", json=_oauth_body())
    body = resp.json()
    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.id == body["user"]["id"]))
        user.phone = "08031250003"
        user.is_phone_verified = True
        user.is_admin = True  # the admin dashboard is the sensitive route under test
        user.admin_role = None
        await db.commit()

    requested = await client.post("/api/v1/auth/session/step-up/request", headers=headers(body["access_token"]))
    assert requested.status_code == 200, requested.text
    code = re.search(r"code (\d{6})", sent[0]).group(1)
    ok = await client.post("/api/v1/auth/session/step-up/verify", headers=headers(body["access_token"]),
                           json={"code": code})
    assert ok.status_code == 200, ok.text
    assert await _session_trust(session_factory, body["session_id"]) == "stepped_up"
    assert (await client.get("/api/v1/admin/dashboard",
                             headers=headers(body["access_token"]))).status_code == 200


async def test_oauth_step_up_without_a_phone_explains_what_to_do(client, google):
    body = (await client.post("/api/v1/auth/oauth/login", json=_oauth_body())).json()
    resp = await client.post("/api/v1/auth/session/step-up/request", headers=headers(body["access_token"]))
    assert resp.status_code == 403
    assert "Add and verify a phone number" in resp.text
    assert "visual check" not in resp.text


# --- OAuth rate controls ---------------------------------------------------------------

async def test_rejected_oauth_token_raises_ip_depth_but_not_distinct_accounts(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "GOOGLE_CLIENT_ID", "test-client")

    async def reject(_token):
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="bad token")

    monkeypatch.setattr(service, "_verify_google_token", reject)
    peer = "127.0.0.1"  # the test client's peer address, which the router reads
    for _ in range(3):
        resp = await client.post("/api/v1/auth/oauth/login", json=_oauth_body())
        assert resp.status_code == 401
    assert await maze_depth.ip_depth(peer) >= 3
    # Only failures with an identified account count toward the 50-account IP ban.
    assert await maze_depth.ip_distinct_accounts(peer) == 0


async def test_banned_ip_is_refused_oauth_sign_in(client, google):
    await maze_depth.ban_ip("127.0.0.1")
    resp = await client.post("/api/v1/auth/oauth/login", json=_oauth_body())
    assert resp.status_code == 429


# --- CORS exposes the step-up header --------------------------------------------------

async def test_step_up_header_is_exposed_to_cross_origin_scripts(client, session_factory):
    user = await _admin_with_session(client, session_factory, phone="08031250004",
                                     email="cors@example.ng", tier="accessible")
    resp = await client.get("/api/v1/admin/dashboard",
                            headers={**headers(user["access_token"]), "Origin": "http://localhost:3000"})
    assert resp.status_code == 403
    assert resp.headers.get("X-Step-Up-Required") == "sms"
    assert "x-step-up-required" in resp.headers.get("access-control-expose-headers", "").lower()


# --- the trust log records fails as well as passes ----------------------------------

async def test_wrong_accessible_answers_are_logged_as_a_fail(client, caplog):
    """The sign-in trust log used to record only passes. A wrong attempt now writes a
    result=fail line with its reason, beside the result=pass line."""
    import logging

    fp = device(71)
    resp, _ = await _accessible_issue(client, fp)
    cid = resp.json()["challenge_id"]
    answers = await _stored_answers(cid)
    wrong = ["definitely-not-the-answer" for _ in answers]
    with caplog.at_level(logging.INFO, logger="tradefair.trust"):
        bad = await client.post(f"/api/v1/auth/challenge/accessible/{cid}/answer",
                                json={"answers": wrong, "fingerprint": fp})
    assert bad.status_code in (403, 422), bad.text
    messages = [r.getMessage() for r in caplog.records if r.name == "tradefair.trust"]
    assert any("result=fail reason=wrong_answers" in m for m in messages), messages


async def test_passing_accessible_answer_is_logged_as_a_pass(client, caplog):
    import logging

    fp = device(72)
    resp, _ = await _accessible_issue(client, fp)
    cid = resp.json()["challenge_id"]
    answers = await _stored_answers(cid)
    with caplog.at_level(logging.INFO, logger="tradefair.trust"):
        ok = await client.post(f"/api/v1/auth/challenge/accessible/{cid}/answer",
                               json={"answers": answers, "fingerprint": fp})
    assert ok.status_code == 200, ok.text
    messages = [r.getMessage() for r in caplog.records if r.name == "tradefair.trust"]
    assert any("trust_tier=accessible result=pass" in m for m in messages), messages
