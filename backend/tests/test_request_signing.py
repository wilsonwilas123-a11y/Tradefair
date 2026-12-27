"""Request signing ("the lock"): the checker on every app -> server message.

Covers key issuance at register/login, acceptance of a correctly signed
request, and rejection — with the generic flag response — of a bad
signature, a tampered body, a stale timestamp and a replayed nonce. The
required-mode test proves unsigned authenticated/mutating traffic is
refused while bootstrap auth, guest reads and provider webhooks stay open.
"""

import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.core.log_retention import purge_expired_admin_logs
from app.core.request_signing import compute_signature, derive_user_signing_key
from app.modules.admin.models import PlatformAdminAudit, SecurityEvent
from app.modules.auth.models import User
from tests.trade_support import PASSWORD, headers, register_verified

HEADER_TS = "X-TF-Timestamp"
HEADER_NONCE = "X-TF-Nonce"
HEADER_SIG = "X-TF-Signature"


def _signed(token: str, key: str, method: str, path: str, body: bytes = b"", **overrides) -> dict:
    timestamp = overrides.get("timestamp", int(time.time()))
    nonce = overrides.get("nonce", uuid.uuid4().hex)
    signature = overrides.get(
        "signature", compute_signature(key, method, path, timestamp, nonce, body)
    )
    return {
        "Authorization": f"Bearer {token}",
        HEADER_TS: str(timestamp),
        HEADER_NONCE: nonce,
        HEADER_SIG: signature,
    }
ME = "/api/v1/auth/me"
CONSENT = "/api/v1/auth/me/tracking-consent"


async def test_register_issues_the_derived_signing_key(client) -> None:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": "08067000001",
            "email": "signing-key@example.com",
            "full_name": "Sign Ing",
            "password": PASSWORD,
            "country_code": "NG",
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    # The key the device receives is exactly the one the checker recomputes
    # from the master secret — nothing per-user is stored server-side.
    assert data["signing_key"] == derive_user_signing_key(data["user"]["id"])
    assert len(data["signing_key"]) == 64


async def test_signed_request_is_accepted(client) -> None:
    owner = await register_verified(client, phone="08067000002", email="signed-ok@example.com")
    resp = await client.get(ME, headers=_signed(owner["access_token"], owner["signing_key"], "GET", ME))
    assert resp.status_code == 200, resp.text


async def test_bad_signature_is_flagged_401(client) -> None:
    owner = await register_verified(client, phone="08067000003", email="signed-bad@example.com")
    forged = _signed(owner["access_token"], owner["signing_key"], "GET", ME, signature="00" * 32)
    resp = await client.get(ME, headers=forged)
    assert resp.status_code == 401, resp.text
    assert resp.json()["code"] == "request_signature_invalid"
    # The reason taxonomy stays server-side: the body must not say which
    # check failed.
    assert "bad_signature" not in resp.text


async def test_replayed_nonce_is_rejected(client) -> None:
    owner = await register_verified(client, phone="08067000004", email="signed-replay@example.com")
    signed = _signed(owner["access_token"], owner["signing_key"], "GET", ME)
    first = await client.get(ME, headers=signed)
    assert first.status_code == 200, first.text
    second = await client.get(ME, headers=signed)
    assert second.status_code == 401, second.text
    assert second.json()["code"] == "request_signature_invalid"


async def test_stale_timestamp_is_rejected(client) -> None:
    owner = await register_verified(client, phone="08067000005", email="signed-stale@example.com")
    stale = _signed(
        owner["access_token"], owner["signing_key"], "GET", ME, timestamp=int(time.time()) - 3600
    )
    resp = await client.get(ME, headers=stale)
    assert resp.status_code == 401, resp.text


async def test_tampered_body_is_rejected(client) -> None:
    owner = await register_verified(client, phone="08067000006", email="signed-tamper@example.com")
    body_a = b'{"granted":true}'
    signed = _signed(owner["access_token"], owner["signing_key"], "POST", CONSENT, body_a)
    signed["Content-Type"] = "application/json"
    resp = await client.post(CONSENT, headers=signed, content=b'{"granted":false}')
    assert resp.status_code == 401, resp.text


async def test_correctly_signed_body_reaches_the_handler(client) -> None:
    owner = await register_verified(client, phone="08067000007", email="signed-body@example.com")
    body = b'{"granted":true}'
    signed = _signed(owner["access_token"], owner["signing_key"], "POST", CONSENT, body)
    signed["Content-Type"] = "application/json"
    resp = await client.post(CONSENT, headers=signed, content=body)
    assert resp.status_code == 200, resp.text


async def test_unsigned_passes_until_required_mode(client) -> None:
    owner = await register_verified(client, phone="08067000008", email="signed-optional@example.com")
    resp = await client.get(ME, headers=headers(owner["access_token"]))
    assert resp.status_code == 200, resp.text


async def test_required_mode_locks_everything_except_bootstrap_guest_and_webhooks(
    client, monkeypatch
) -> None:
    owner = await register_verified(client, phone="08067000009", email="signed-required@example.com")
    # Required from here on: a real device holds its signing key from the
    # register response, so even the OTP step that follows would be signed.
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)

    # Authenticated but unsigned: refused by the checker, not by auth.
    unsigned = await client.get(ME, headers=headers(owner["access_token"]))
    assert unsigned.status_code == 401, unsigned.text
    assert unsigned.json()["code"] == "request_signature_invalid"

    # Signed: through.
    signed = await client.get(
        ME, headers=_signed(owner["access_token"], owner["signing_key"], "GET", ME)
    )
    assert signed.status_code == 200, signed.text

    # Bootstrap: login needs no key yet (that is how the key is issued).
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "08067000009", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text

    # Guest read: unsigned GET with no Authorization stays open.
    guest = await client.get("/api/v1/ads/feed")
    assert guest.status_code == 200, guest.text

    # Provider webhook: unsigned reaches the billing handler (which rejects
    # the payload in its own way) instead of dying at the checker.
    webhook = await client.post(
        "/api/v1/billing/webhooks/paystack", content=b"{}", headers={"Content-Type": "application/json"}
    )
    assert webhook.status_code != 401 or webhook.json().get("code") != "request_signature_invalid"


async def _bad_signature(client, phone: str, email: str) -> dict:
    owner = await register_verified(client, phone=phone, email=email)
    forged = _signed(owner["access_token"], owner["signing_key"], "GET", ME, signature="00" * 32)
    resp = await client.get(ME, headers=forged)
    assert resp.status_code == 401, resp.text
    return owner


async def test_rejection_is_recorded_in_the_admin_security_log(client, session_factory) -> None:
    owner = await _bad_signature(client, "08067000010", "signed-flag@example.com")
    async with session_factory() as db:
        rows = list(await db.scalars(select(SecurityEvent)))
    flagged = [r for r in rows if r.reason == "bad_signature"]
    assert len(flagged) == 1
    assert flagged[0].user_id == owner["user"]["id"]
    assert flagged[0].path == ME


async def test_admin_security_events_endpoint_is_admin_only(client, session_factory) -> None:
    owner = await _bad_signature(client, "08067000011", "signed-adminlog@example.com")

    denied = await client.get(
        "/api/v1/admin/security-events", headers=headers(owner["access_token"])
    )
    assert denied.status_code == 403, denied.text

    async with session_factory() as db:
        user = await db.get(User, owner["user"]["id"])
        user.is_admin = True
        await db.commit()

    listed = await client.get(
        "/api/v1/admin/security-events", headers=headers(owner["access_token"])
    )
    assert listed.status_code == 200, listed.text
    assert any(row["reason"] == "bad_signature" for row in listed.json())


async def test_retention_sweep_clears_admin_logs_older_than_24h(client, session_factory) -> None:
    owner = await register_verified(client, phone="08067000012", email="signed-retention@example.com")
    naive_now = datetime.now(timezone.utc).replace(tzinfo=None)
    old = naive_now - timedelta(hours=25)
    fresh = naive_now - timedelta(hours=1)
    uid = owner["user"]["id"]
    async with session_factory() as db:
        db.add_all([
            SecurityEvent(reason="bad_signature", method="GET", path="/old-flag",
                          user_id=uid, ip_address="127.0.0.1", created_at=old),
            SecurityEvent(reason="bad_signature", method="GET", path="/fresh-flag",
                          user_id=uid, ip_address="127.0.0.1", created_at=fresh),
            PlatformAdminAudit(id=str(uuid.uuid4()), actor_id=uid, action="old.action",
                               entity_type="thing", entity_id=None, detail={}, created_at=old),
            PlatformAdminAudit(id=str(uuid.uuid4()), actor_id=uid, action="fresh.action",
                               entity_type="thing", entity_id=None, detail={}, created_at=fresh),
        ])
        await db.commit()

    swept = await purge_expired_admin_logs(session_factory)
    assert swept == 2

    async with session_factory() as db:
        flags = {r.path for r in await db.scalars(select(SecurityEvent))}
        audits = {r.action for r in await db.scalars(select(PlatformAdminAudit))}
    # Scoped to the rows this test created: unrelated signals recorded by
    # other layers (e.g. pow_absent from the setup registration) live in
    # the same table and are not this test's business.
    assert "/fresh-flag" in flags
    assert "/stale-flag" not in flags
    assert audits == {"fresh.action"}


async def test_retention_disabled_when_hours_are_zero(client, session_factory, monkeypatch) -> None:
    owner = await register_verified(client, phone="08067000013", email="signed-keep@example.com")
    naive_now = datetime.now(timezone.utc).replace(tzinfo=None)
    async with session_factory() as db:
        db.add(SecurityEvent(reason="bad_signature", method="GET", path="/keep-me",
                             user_id=owner["user"]["id"], ip_address="127.0.0.1",
                             created_at=naive_now - timedelta(hours=72)))
        await db.commit()

    monkeypatch.setattr(get_settings(), "ADMIN_LOG_RETENTION_HOURS", 0)
    assert await purge_expired_admin_logs(session_factory) == 0

    async with session_factory() as db:
        rows = list(await db.scalars(select(SecurityEvent)))
    paths = [r.path for r in rows]
    assert "/keep-me" in paths  # retention off: nothing purged


def test_signing_is_required_by_default(monkeypatch) -> None:
    """The lock ships on: with no env override, unsigned authenticated traffic
    is refused. (The suite pins REQUEST_SIGNING_REQUIRED=false for its plain
    bearer-token calls; production and local runs get the code default.)"""
    monkeypatch.delenv("REQUEST_SIGNING_REQUIRED", raising=False)
    get_settings.cache_clear()
    assert get_settings().REQUEST_SIGNING_REQUIRED is True
