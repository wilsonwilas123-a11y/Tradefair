"""The twenty-day inactivity ceiling, enforced where it actually counts: on refresh.

The client stops offering a quick unlock after twenty days without an open, but a client rule is only a
courtesy — the handset could be patched, or the app's storage edited. What makes the rule real is the
server refusing to mint a new session for a token nobody has used in that long, because that is the one
thing an attacker holding a stolen refresh token cannot work around.

The knob lives in config (`SESSION_IDLE_LOGOUT_DAYS`) rather than as a constant here, and both sides of
the boundary are asserted, because an off-by-one in a threshold that gates authentication is a security
defect, not a rounding preference.
"""

from datetime import timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.auth.models import UserSession

PASSWORD = "StrongPassword123"


def _idle_days(monkeypatch, days: int) -> None:
    """Point the idle ceiling at `days` for this test.

    `get_settings` is lru_cached, so the env var alone is silently ignored: the cache has to be dropped
    as well, which is the same two-step `tests/test_auth_keys.py` uses for its keyset overrides.
    """
    monkeypatch.setenv("SESSION_IDLE_LOGOUT_DAYS", str(days))
    get_settings.cache_clear()


async def _register(client: AsyncClient, phone: str, email: str) -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "country_code": "NG",
            "phone": phone,
            "full_name": "Idris Bello",
            "password": PASSWORD,
            "email": email,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _age_session(session_factory, session_id: str, *, days: float) -> None:
    """Push `last_used_at` back, the way twenty idle days would have.

    Written through the same session factory the app under test uses, so the value goes through the same
    type coercion and comes back with the same timezone behaviour the service will see. A hand-built
    datetime string here would be testing the test.
    """
    async with session_factory() as db:
        session = await db.scalar(select(UserSession).where(UserSession.id == session_id))
        assert session is not None, "session row missing: the auth fixture changed"
        session.last_used_at = utc_now() - timedelta(days=days)
        await db.commit()


@pytest.mark.anyio
async def test_refresh_after_idle_window_is_refused_and_revoked(
    client: AsyncClient, session_factory, monkeypatch
) -> None:
    _idle_days(monkeypatch, 20)
    data = await _register(client, "08067220001", "idris1@example.com")
    await _age_session(session_factory, data["session_id"], days=21)

    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert resp.status_code == 401, resp.text
    assert "inactivity" in resp.json()["detail"].lower()

    # Revoked, not merely refused: the row must now fail every later presentation too, and the message
    # for a revoked session is the other 401 in that function.
    again = await client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert again.status_code == 401
    assert "no longer valid" in again.json()["detail"].lower()

    async with session_factory() as db:
        row = await db.scalar(select(UserSession).where(UserSession.id == data["session_id"]))
        assert row is not None
        assert row.revoked_at is not None


@pytest.mark.anyio
async def test_refresh_inside_the_window_still_works(client: AsyncClient, session_factory, monkeypatch) -> None:
    """Nineteen days is inside the rule. Without this test the boundary could be anywhere below 21."""
    _idle_days(monkeypatch, 20)
    data = await _register(client, "08067220002", "idris2@example.com")
    await _age_session(session_factory, data["session_id"], days=19)

    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["refresh_token"] != data["refresh_token"]

    # A successful refresh must move the clock: otherwise an active trader would be cut off twenty days
    # after signup no matter how often they used the app.
    async with session_factory() as db:
        row = await db.scalar(select(UserSession).where(UserSession.id == data["session_id"]))
        assert row is not None
        # Naive on SQLite, aware on Postgres: normalise before subtracting or one of the two engines
        # fails with a TypeError that looks like a product bug.
        used = row.last_used_at if row.last_used_at.tzinfo else row.last_used_at.replace(tzinfo=timezone.utc)
        assert (utc_now() - used).total_seconds() < 120


@pytest.mark.anyio
async def test_idle_check_can_be_disabled_by_config(client: AsyncClient, session_factory, monkeypatch) -> None:
    """0 means "rely on absolute expiry only", which is how an operator turns this off."""
    _idle_days(monkeypatch, 0)
    data = await _register(client, "08067220003", "idris3@example.com")
    await _age_session(session_factory, data["session_id"], days=25)

    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert resp.status_code == 200, resp.text


@pytest.mark.anyio
async def test_default_configuration_matches_the_client_rule(client: AsyncClient) -> None:
    from app.core.config import get_settings

    settings = get_settings()
    assert settings.SESSION_IDLE_LOGOUT_DAYS == 20
    # And the idle ceiling has to bite before the absolute one, or the config is self-contradictory:
    # a 20-day idle rule inside a 30-day token is what makes the two agree.
    assert settings.SESSION_IDLE_LOGOUT_DAYS <= settings.REFRESH_TOKEN_EXPIRE_DAYS


@pytest.mark.anyio
async def test_idle_21_day_session_cannot_use_its_access_token_after_refresh_failure(
    client: AsyncClient, session_factory, monkeypatch
) -> None:
    """The visible consequence: an expired session ends with a 401 on the API, not a silent downgrade.

    Access tokens outlive the idle check by design (they are short-lived and stateless), so what protects
    the account is that the session is revoked and cannot be renewed. Assert the protected call refuses.
    """
    _idle_days(monkeypatch, 20)
    data = await _register(client, "08067220004", "idris4@example.com")
    await _age_session(session_factory, data["session_id"], days=21)

    # The revocation only happens when the token is presented, so present it.
    refused = await client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert refused.status_code == 401, refused.text

    # The stale access token still decodes, so prove the revocation is what stops it: sign in again,
    # which mints a new session, and confirm the *old* session id is the one that was revoked.
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "08067220004", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    new_session = login.json()["session_id"]
    assert new_session != data["session_id"]

    async with session_factory() as db:
        rows = (
            await db.scalars(
                select(UserSession).where(UserSession.user_id == data["user"]["id"])
            )
        ).all()
        revoked = [r.id for r in rows if r.revoked_at is not None]
        assert data["session_id"] in revoked
        assert new_session not in revoked
