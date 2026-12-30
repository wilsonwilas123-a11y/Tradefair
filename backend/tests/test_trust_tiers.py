"""Trust tiers: an accessible-path sign-in is limited until an SMS step-up.

Covers the signed tier in the challenge token, the tier copied onto the session at
sign-in, the server-side gate on admin and payout routes, the step-up itself, and the
separate accessible rate limit.
"""

import logging
import re
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update

from app.core import challenge as core
from app.core import maze
from app.core.config import get_settings
from app.core.kv import get_kv, reset_kv
from app.core.deps import require_trusted_session
from app.modules.admin.models import SecurityEvent
from app.modules.auth.models import User, UserSession
from tests.test_auth import PASSWORD, _register
from tests.test_hardening_v2 import _accessible_issue, _nonce_for, _stored_answers, device
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def cheap_and_clean(monkeypatch):
    reset_kv()
    s = get_settings()
    monkeypatch.setattr(s, "CHALLENGE_POW_BASE_BITS", 8)
    monkeypatch.setattr(s, "CHALLENGE_POW_CAP_BITS", 8)
    monkeypatch.setattr(s, "MAZE_PUZZLE_REQUIRED", True)
    monkeypatch.setattr(s, "ACCESSIBLE_FP_LIMIT_PER_MINUTE", 50)
    monkeypatch.setattr(s, "ACCESSIBLE_IP_LIMIT_PER_MINUTE", 50)
    yield
    reset_kv()


async def _accessible_token(client: AsyncClient, fp: dict) -> tuple[str, str]:
    resp, _ = await _accessible_issue(client, fp)
    cid = resp.json()["challenge_id"]
    answers = await _stored_answers(cid)
    answered = await client.post(f"/api/v1/auth/challenge/accessible/{cid}/answer",
                                 json={"answers": answers, "fingerprint": fp})
    assert answered.status_code == 200, answered.text
    return answered.json()["challenge_token"], answered.json()["fingerprint_id"]


async def _session_trust(session_factory, session_id: str) -> str:
    async with session_factory() as db:
        return await db.scalar(select(UserSession.trust_level).where(UserSession.id == session_id))


async def _set_trust(session_factory, session_id: str, tier: str) -> None:
    async with session_factory() as db:
        await db.execute(update(UserSession).where(UserSession.id == session_id).values(trust_level=tier))
        await db.commit()


async def _admin_with_session(client, session_factory, *, phone: str, email: str, tier: str):
    """A phone-verified admin (no role, so no TOTP) whose session carries ``tier``."""
    user = await register_verified(client, phone=phone, email=email, full_name="Tier Admin")
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == user["user"]["id"]).values(is_admin=True, admin_role=None))
        await db.commit()
    await _set_trust(session_factory, user["session_id"], tier)
    return user


# --- the tier is signed into the challenge token -------------------------------------

async def test_token_carries_its_tier_and_redeems_once():
    fp = "f" * 32
    token = core.mint_token("c" * 32, fp, trust=core.TRUST_ACCESSIBLE)
    assert await core.redeem_challenge(get_kv(), token, fp) == core.TRUST_ACCESSIBLE
    assert await core.redeem_challenge(get_kv(), token, fp) is None  # single-use


async def test_tampering_with_the_tier_breaks_the_signature():
    fp = "f" * 32
    token = core.mint_token("c" * 32, fp, trust=core.TRUST_ACCESSIBLE)
    parts = token.split(".")
    parts[3] = core.TRUST_VISUAL  # upgrade the tier in place
    assert await core.redeem_challenge(get_kv(), ".".join(parts), fp) is None


def test_unknown_tier_cannot_be_minted():
    with pytest.raises(ValueError):
        core.mint_token("c" * 32, "f" * 32, trust="admin")


# --- the tier is copied onto the session at sign-in ----------------------------------

async def test_accessible_login_opens_a_limited_session(client: AsyncClient, session_factory, caplog):
    await _register(client, phone="08031240001", email="tier-acc@example.com")
    token, fid = await _accessible_token(client, device(40))
    with caplog.at_level(logging.INFO, logger="tradefair.trust"):
        login = await client.post("/api/v1/auth/login", json={
            "phone_or_email": "tier-acc@example.com", "password": PASSWORD,
            "challenge_token": token, "fingerprint_id": fid})
    assert login.status_code == 200, login.text
    assert await _session_trust(session_factory, login.json()["session_id"]) == "accessible"
    assert any("trust_tier=accessible" in r.getMessage() for r in caplog.records)


async def test_visual_login_opens_a_full_session(client: AsyncClient, session_factory):
    await _register(client, phone="08031240002", email="tier-vis@example.com")
    from app.core.fingerprint import fingerprint_id
    fid = fingerprint_id(device(41))
    token = core.mint_token("d" * 32, fid, trust=core.TRUST_VISUAL)
    login = await client.post("/api/v1/auth/login", json={
        "phone_or_email": "tier-vis@example.com", "password": PASSWORD,
        "challenge_token": token, "fingerprint_id": fid})
    assert login.status_code == 200, login.text
    assert await _session_trust(session_factory, login.json()["session_id"]) == "visual"


async def test_the_accessible_session_stays_limited_on_refresh(client: AsyncClient, session_factory):
    await _register(client, phone="08031240003", email="tier-refresh@example.com")
    token, fid = await _accessible_token(client, device(42))
    login = (await client.post("/api/v1/auth/login", json={
        "phone_or_email": "tier-refresh@example.com", "password": PASSWORD,
        "challenge_token": token, "fingerprint_id": fid})).json()
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    assert await _session_trust(session_factory, login["session_id"]) == "accessible"


# --- the gate on admin and payout routes ----------------------------------------------

async def test_limited_session_is_refused_admin_routes_with_a_step_up_header(client, session_factory):
    user = await _admin_with_session(client, session_factory, phone="08031240010",
                                     email="gate-admin@example.ng", tier="accessible")
    resp = await client.get("/api/v1/admin/dashboard", headers=headers(user["access_token"]))
    assert resp.status_code == 403
    assert resp.headers.get("X-Step-Up-Required") == "sms"


async def test_visual_session_is_not_stepped_up_on_admin_routes(client, session_factory):
    user = await _admin_with_session(client, session_factory, phone="08031240011",
                                     email="gate-admin2@example.ng", tier="visual")
    resp = await client.get("/api/v1/admin/dashboard", headers=headers(user["access_token"]))
    assert resp.status_code == 200, resp.text


async def test_limited_session_is_refused_payout_changes(client, session_factory):
    user = await _admin_with_session(client, session_factory, phone="08031240012",
                                     email="gate-payout@example.ng", tier="accessible")
    resp = await client.put(f"/api/v1/businesses/{'b' * 36}/payout-account",
                            headers=headers(user["access_token"]),
                            json={"bank_code": "058", "account_number": "0123456789"})
    assert resp.status_code == 403
    assert resp.headers.get("X-Step-Up-Required") == "sms"


def test_every_admin_and_payout_route_is_gated():
    """Structural guard: a new admin route cannot forget the check, and every payout
    route is either gated or on the reviewed open list below."""
    from app.main import create_app
    app = create_app()
    gated_payout = {
        ("GET", "/api/v1/businesses/{business_id}/payout-account"),
        ("PUT", "/api/v1/businesses/{business_id}/payout-account"),
        ("GET", "/api/v1/businesses/{business_id}/withdrawals/balance"),
        ("GET", "/api/v1/businesses/{business_id}/withdrawals"),
        ("POST", "/api/v1/businesses/{business_id}/withdrawals"),
        # Report-compromise freezes payouts and signs the owner out everywhere. A stolen limited
        # session must not be able to do that, so it is step-up gated (see the route's comment).
        ("POST", "/api/v1/businesses/{business_id}/payout-account/report-compromise"),
    }
    # Deliberately open (reviewed): the public bank list (read-only reference data); the step-up
    # request, which is how a limited session is lifted (it sends a code only to the verified phone,
    # with a cooldown and window limit); and cancel-pending (owner-only, drops a pending change and
    # moves no money).
    open_payout = {
        ("POST", "/api/v1/businesses/{business_id}/payout-account/step-up"),
        ("POST", "/api/v1/businesses/{business_id}/payout-account/cancel-pending"),
    }
    remaining = set(gated_payout)
    seen_admin = 0
    seen_open = set()
    for route in app.routes:
        if not hasattr(route, "dependant") or not hasattr(route, "methods"):
            continue
        names = {getattr(d.dependency, "__name__", "") for d in route.dependencies}
        has_gate = "require_trusted_session" in names
        has_payout_gate = "require_payout_step_up" in names
        if route.path.startswith("/api/v1/admin/"):
            seen_admin += 1
            assert has_gate, f"admin route without the trusted-session gate: {route.path}"
        for method in route.methods:
            key = (method, route.path)
            if key in gated_payout:
                assert has_payout_gate, f"payout route without the payout step-up gate: {method} {route.path}"
                remaining.discard(key)
            if key in open_payout:
                assert not (has_gate or has_payout_gate), f"reviewed-open payout route is gated: {method} {route.path}"
                seen_open.add(key)
    assert seen_admin > 10
    assert not remaining, f"payout routes not found: {remaining}"
    assert seen_open == open_payout, f"open payout routes not found: {open_payout - seen_open}"


# --- step-up -----------------------------------------------------------------------------

async def test_step_up_sends_an_sms_and_lifts_the_limit_once_the_code_is_right(client, session_factory):
    user = await _admin_with_session(client, session_factory, phone="08031240020",
                                     email="stepup@example.ng", tier="accessible")
    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    with patch("app.modules.auth.session_stepup.send_sms", fake_sms):
        requested = await client.post("/api/v1/auth/session/step-up/request", headers=headers(user["access_token"]))
    assert requested.status_code == 200, requested.text
    code = re.search(r"code (\d{6})", sent[0]).group(1)

    wrong = "000000" if code != "000000" else "111111"
    bad = await client.post("/api/v1/auth/session/step-up/verify", headers=headers(user["access_token"]),
                            json={"code": wrong})
    assert bad.status_code == 403 and bad.json()["detail"]["code"] == "wrong_code"

    ok = await client.post("/api/v1/auth/session/step-up/verify", headers=headers(user["access_token"]),
                           json={"code": code})
    assert ok.status_code == 200, ok.text
    assert await _session_trust(session_factory, user["session_id"]) == "stepped_up"
    assert (await client.get("/api/v1/admin/dashboard", headers=headers(user["access_token"]))).status_code == 200


async def test_step_up_code_is_burned_after_the_attempt_cap(client, session_factory, monkeypatch):
    monkeypatch.setattr(get_settings(), "OTP_MAX_ATTEMPTS", 3)
    user = await _admin_with_session(client, session_factory, phone="08031240021",
                                     email="burn@example.ng", tier="accessible")
    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    with patch("app.modules.auth.session_stepup.send_sms", fake_sms):
        await client.post("/api/v1/auth/session/step-up/request", headers=headers(user["access_token"]))
    code = re.search(r"code (\d{6})", sent[0]).group(1)
    for _ in range(3):
        await client.post("/api/v1/auth/session/step-up/verify", headers=headers(user["access_token"]),
                          json={"code": "999999" if code != "999999" else "888888"})
    final = await client.post("/api/v1/auth/session/step-up/verify", headers=headers(user["access_token"]),
                              json={"code": code})
    assert final.status_code == 403
    assert await _session_trust(session_factory, user["session_id"]) == "accessible"


async def test_step_up_failure_codes_distinguish_wrong_from_expired(client, session_factory):
    user = await _admin_with_session(client, session_factory, phone="08031240030",
                                     email="codes@example.ng", tier="accessible")
    h = headers(user["access_token"])
    # No code requested yet: the client is told to request one.
    none = await client.post("/api/v1/auth/session/step-up/verify", headers=h, json={"code": "123456"})
    assert none.status_code == 403 and none.json()["detail"]["code"] == "no_code"

    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    with patch("app.modules.auth.session_stepup.send_sms", fake_sms):
        await client.post("/api/v1/auth/session/step-up/request", headers=h)
    code = re.search(r"code (\d{6})", sent[0]).group(1)
    wrong = "000000" if code != "000000" else "111111"
    bad = await client.post("/api/v1/auth/session/step-up/verify", headers=h, json={"code": wrong})
    assert bad.json()["detail"]["code"] == "wrong_code"

    # Expire the pending code: the client must be told to request a new one, not "try again".
    from datetime import timedelta
    from app.core.time import utc_now
    async with session_factory() as db:
        row = await db.scalar(select(UserSession).where(UserSession.id == user["session_id"]))
        row.stepup_expires_at = utc_now() - timedelta(seconds=1)
        await db.commit()
    expired = await client.post("/api/v1/auth/session/step-up/verify", headers=h, json={"code": code})
    assert expired.status_code == 403 and expired.json()["detail"]["code"] == "expired"


async def test_step_up_is_available_to_a_visual_session(client, session_factory):
    """Payouts need the step-up on every tier, so a visual session can request and complete it."""
    user = await _admin_with_session(client, session_factory, phone="08031240022",
                                     email="novis@example.ng", tier="visual")
    sent: list[str] = []

    async def fake_sms(phone, message):
        sent.append(message)

    with patch("app.modules.auth.session_stepup.send_sms", fake_sms):
        resp = await client.post("/api/v1/auth/session/step-up/request", headers=headers(user["access_token"]))
    assert resp.status_code == 200, resp.text
    code = re.search(r"code (\d{6})", sent[0]).group(1)
    ok = await client.post("/api/v1/auth/session/step-up/verify", headers=headers(user["access_token"]),
                           json={"code": code})
    assert ok.status_code == 200, ok.text
    assert await _session_trust(session_factory, user["session_id"]) == "stepped_up"


async def test_step_up_needs_a_verified_phone(client, session_factory):
    await _register(client, phone="08031240023", email="nophone@example.com", verified=False)
    token, fid = await _accessible_token(client, device(43))
    login = (await client.post("/api/v1/auth/login", json={
        "phone_or_email": "nophone@example.com", "password": PASSWORD,
        "challenge_token": token, "fingerprint_id": fid})).json()
    resp = await client.post("/api/v1/auth/session/step-up/request",
                             headers=headers(login["access_token"]))
    assert resp.status_code == 403
    assert "Add and verify a phone number" in resp.text


# --- the accessible rate limit is its own budget -----------------------------------------

async def test_exhausting_the_accessible_budget_leaves_the_visual_path_open(client, monkeypatch):
    from tests.test_hardening_v2 import _pow
    monkeypatch.setattr(get_settings(), "ACCESSIBLE_FP_LIMIT_PER_MINUTE", 2)
    fp = device(44)
    for _ in range(2):
        assert (await _accessible_issue(client, fp))[0].status_code == 200
    assert (await _accessible_issue(client, fp))[0].status_code == 429
    # The visual challenge for the same device is still issued.
    body = (await _pow(client, fp)).json()
    issued = await client.post("/api/v1/auth/challenge", json={
        "seed": body["seed"], "nonce": _nonce_for(body["seed"], body["bits"]), "fingerprint": fp})
    assert issued.status_code == 200, issued.text


# --- accessible passes are logged and recorded, never counted toward a block -----------

async def test_accessible_pass_is_recorded_under_its_own_reason(client, session_factory):
    from app.modules.auth.challenge_router import ACCESSIBLE_PASS_REASON
    assert ACCESSIBLE_PASS_REASON not in maze.TRIP_REASONS
    await _accessible_token(client, device(45))
    async with session_factory() as db:
        passes = await db.scalar(select(func.count()).select_from(SecurityEvent)
                                 .where(SecurityEvent.reason == ACCESSIBLE_PASS_REASON))
        assert passes == 1
        assert await maze._ip_trip_count(db, "127.0.0.1") == 0
