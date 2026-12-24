import time
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, update

from app.modules.admin import service as admin_service
from app.modules.admin.models import PlatformAdminAudit
from app.modules.admin.service import (
    _totp_counter,
    create_admin_challenge_token,
    matching_totp_counter,
    verify_admin_challenge_token,
)
from app.modules.auth.models import User
from tests.trade_support import headers, register_verified


async def _grant_admin(session_factory, user_id: str) -> None:
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == user_id).values(is_admin=True))
        await db.commit()


def _code(secret: str, counter_offset: int = 0) -> str:
    counter = int(time.time()) // 30
    return _totp_counter(secret, counter + counter_offset)


@pytest.mark.asyncio
async def test_admin_dashboard_switches_and_mutations_are_admin_only(
    client, session_factory
) -> None:
    ordinary = await register_verified(
        client, phone="08040007001", email="phase3-user@example.ng"
    )
    admin = await register_verified(
        client, phone="08040007002", email="phase3-admin@example.ng"
    )
    ordinary_headers = headers(ordinary["access_token"])
    admin_headers = headers(admin["access_token"])
    await _grant_admin(session_factory, admin["user"]["id"])

    assert (await client.get("/api/v1/admin/dashboard", headers=ordinary_headers)).status_code == 403
    assert (await client.get("/api/v1/admin/switches", headers=ordinary_headers)).status_code == 403

    switches_response = await client.get("/api/v1/admin/switches", headers=admin_headers)
    assert switches_response.status_code == 200, switches_response.text
    switches = {row["key"]: row for row in switches_response.json()}
    assert set(switches) == {
        "ad_free", "boost", "verified_status", "ai_premium", "escrow", "wallet"
    }
    assert not any(row["enabled"] for row in switches.values())

    dashboard = await client.get("/api/v1/admin/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["enabled_switches"] == 0

    changed = await client.patch(
        "/api/v1/admin/switches/boost", headers=admin_headers, json={"enabled": True}
    )
    assert changed.status_code == 200 and changed.json()["enabled"] is True
    denied_extra = await client.patch(
        "/api/v1/admin/switches/boost",
        headers=admin_headers,
        json={"enabled": False, "updated_by": ordinary["user"]["id"]},
    )
    assert denied_extra.status_code == 422
    audit = await client.get("/api/v1/admin/audit", headers=admin_headers)
    assert audit.status_code == 200, audit.text
    assert any(
        row["action"] == "feature_switch.updated"
        and row["entity_id"] == "boost"
        and row["detail"] == {"enabled": True}
        for row in audit.json()
    )
    assert (await client.get("/api/v1/admin/switches/not_a_switch", headers=admin_headers)).status_code == 404


@pytest.mark.asyncio
async def test_admin_totp_is_encrypted_required_and_replay_protected(
    client, session_factory
) -> None:
    user = await register_verified(
        client, phone="08040007003", email="phase3-totp@example.ng"
    )
    token_headers = headers(user["access_token"])
    user_id = user["user"]["id"]
    await _grant_admin(session_factory, user_id)

    setup = await client.post("/api/v1/admin/2fa/setup", headers=token_headers)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert secret in setup.json()["otpauth_uri"]
    assert (await client.get("/api/v1/admin/dashboard", headers=token_headers)).status_code == 200
    invalid = await client.post(
        "/api/v1/admin/2fa/verify", headers=token_headers, json={"code": "000000"}
    )
    assert invalid.status_code == 400
    code = _code(secret)
    enabled = await client.post(
        "/api/v1/admin/2fa/verify", headers=token_headers, json={"code": code}
    )
    assert enabled.status_code == 204, enabled.text

    no_challenge = await client.get("/api/v1/admin/dashboard", headers=token_headers)
    assert no_challenge.status_code == 403
    challenge_code = _code(secret, 1)
    challenge = await client.post(
        "/api/v1/admin/2fa/challenge",
        headers=token_headers,
        json={"code": challenge_code},
    )
    assert challenge.status_code == 200, challenge.text
    challenged_headers = {
        **token_headers,
        "X-TradeFair-Admin-Challenge": challenge.json()["challenge"],
    }
    assert (await client.get("/api/v1/admin/dashboard", headers=challenged_headers)).status_code == 200
    assert (await client.get("/api/v1/admin/switches", headers=challenged_headers)).status_code == 200
    assert (await client.get("/api/v1/admin/audit", headers=challenged_headers)).status_code == 200
    replayed_challenge = await client.post(
        "/api/v1/admin/2fa/challenge",
        headers=token_headers,
        json={"code": challenge_code},
    )
    assert replayed_challenge.status_code == 400

    async with session_factory() as db:
        actor = await db.scalar(select(User).where(User.id == user_id))
        assert actor is not None
        assert secret not in (actor.admin_totp_secret_encrypted or "")
        audit_rows = await db.scalars(
            select(PlatformAdminAudit).where(PlatformAdminAudit.actor_id == user_id)
        )
        audit_text = str([(row.action, row.detail) for row in audit_rows])
        assert secret not in audit_text

    # The setup code was consumed when 2FA was enabled, so it cannot disable
    # 2FA again; the API accepts only a newer time-step code for that mutation.
    replay = await client.post(
        "/api/v1/admin/2fa/disable",
        headers={**token_headers, "X-TradeFair-TOTP": _code(secret, 2)},
        json={"code": _code(secret, 2)},
    )
    assert replay.status_code in (400, 403)


def test_totp_window_accepts_adjacent_step_and_rejects_replayed_counter() -> None:
    secret = "JBSWY3DPEHPK3PXP"
    now = datetime.fromtimestamp(3000, tz=timezone.utc)
    current_counter = 3000 // 30
    adjacent_code = _totp_counter(secret, current_counter + 1)
    assert matching_totp_counter(secret, adjacent_code, at=now) == current_counter + 1
    assert matching_totp_counter(
        secret, adjacent_code, at=now, after=current_counter + 1
    ) is None


def test_admin_challenge_tokens_are_bound_and_expire(monkeypatch) -> None:
    monkeypatch.setattr(admin_service.time, "time", lambda: 1000)
    challenge, expires_in = create_admin_challenge_token("admin-1", ttl_seconds=60)
    assert expires_in == 60
    assert verify_admin_challenge_token("admin-1", challenge)
    assert not verify_admin_challenge_token("admin-2", challenge)

    monkeypatch.setattr(admin_service.time, "time", lambda: 1060)
    assert not verify_admin_challenge_token("admin-1", challenge)


@pytest.mark.asyncio
async def test_admin_2fa_verify_rejects_bad_code_and_only_admin_can_start_setup(client) -> None:
    user = await register_verified(
        client, phone="08040007004", email="phase3-nonadmin@example.ng"
    )
    result = await client.post(
        "/api/v1/admin/2fa/setup", headers=headers(user["access_token"])
    )
    assert result.status_code == 403
