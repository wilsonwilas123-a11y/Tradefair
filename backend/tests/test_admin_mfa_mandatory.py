"""Mandatory admin MFA by role (owner decision: superadmin+finance).

Holders of a mandatory role (users.admin_role) get a 403 enrollment gate on
every admin route until TOTP is enrolled; the gate precedes the challenge
shortcut, enrollment endpoints stay reachable for the unenrolled, enrolled
admins still prove their second factor to reach setup/verify, and disabling
MFA is refused for mandatory roles.
"""

from sqlalchemy import update

from app.modules.auth.models import User
from tests.test_admin_phase3 import _code
from tests.trade_support import headers, register_verified


async def _make_admin(client, session_factory, *, phone: str, email: str, role: str | None):
    user = await register_verified(client, phone=phone, email=email, full_name="Role Admin")
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == user["user"]["id"])
                         .values(is_admin=True, admin_role=role))
        await db.commit()
    return user


async def test_finance_admin_blocked_until_enrolled_then_full_flow(client, session_factory) -> None:
    user = await _make_admin(client, session_factory, phone="08070001101",
                             email="fin@example.ng", role="finance")
    th = headers(user["access_token"])
    blocked = await client.get("/api/v1/admin/dashboard", headers=th)
    assert blocked.status_code == 403, blocked.text
    assert "enrollment is required" in blocked.text
    # Enrollment itself remains reachable for the unenrolled mandatory admin:
    setup = await client.post("/api/v1/admin/2fa/setup", headers=th)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    # Still blocked until the enrollment is confirmed:
    assert (await client.get("/api/v1/admin/dashboard", headers=th)).status_code == 403
    enabled = await client.post("/api/v1/admin/2fa/verify", headers=th, json={"code": _code(secret)})
    assert enabled.status_code == 204, enabled.text
    # Enrolled: a bare session is no longer enough, a valid TOTP code is:
    assert (await client.get("/api/v1/admin/dashboard", headers=th)).status_code == 403
    ok = await client.get("/api/v1/admin/dashboard",
                          headers={**th, "X-TradeFair-TOTP": _code(secret, 1)})
    assert ok.status_code == 200, ok.text


async def test_plain_admin_without_role_is_unchanged(client, session_factory) -> None:
    user = await _make_admin(client, session_factory, phone="08070001102",
                             email="plain-admin@example.ng", role=None)
    th = headers(user["access_token"])
    assert (await client.get("/api/v1/admin/dashboard", headers=th)).status_code == 200


async def test_challenge_header_cannot_bypass_the_enrollment_gate(client, session_factory) -> None:
    user = await _make_admin(client, session_factory, phone="08070001103",
                             email="super@example.ng", role="superadmin")
    th = headers(user["access_token"])
    resp = await client.get("/api/v1/admin/dashboard",
                            headers={**th, "X-TradeFair-Admin-Challenge": "anything"})
    assert resp.status_code == 403, resp.text
    assert "enrollment is required" in resp.text


async def test_enrolled_admin_cannot_reset_totp_with_bare_session(client, session_factory) -> None:
    user = await _make_admin(client, session_factory, phone="08070001104",
                             email="fin2@example.ng", role="finance")
    th = headers(user["access_token"])
    setup = await client.post("/api/v1/admin/2fa/setup", headers=th)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert (await client.post("/api/v1/admin/2fa/verify", headers=th,
                              json={"code": _code(secret)})).status_code == 204
    # A stolen, bare session must not reach setup/verify again:
    assert (await client.post("/api/v1/admin/2fa/setup", headers=th)).status_code == 403
    assert (await client.post("/api/v1/admin/2fa/verify", headers=th,
                              json={"code": _code(secret, 3)})).status_code == 403


async def test_mandatory_role_cannot_disable_totp(client, session_factory) -> None:
    user = await _make_admin(client, session_factory, phone="08070001105",
                             email="fin3@example.ng", role="finance")
    th = headers(user["access_token"])
    setup = await client.post("/api/v1/admin/2fa/setup", headers=th)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert (await client.post("/api/v1/admin/2fa/verify", headers=th,
                              json={"code": _code(secret)})).status_code == 204
    # Fresh adjacent-step code passes require_admin; the mandatory guard in the
    # disable endpoint is what stops the mutation:
    stop = await client.post("/api/v1/admin/2fa/disable",
                             headers={**th, "X-TradeFair-TOTP": _code(secret, 1)},
                             json={"code": _code(secret, 1)})
    assert stop.status_code == 403, stop.text
    assert "mandatory" in stop.text
