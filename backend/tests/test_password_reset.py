"""Password reset: the flow that used to crash for every existing account.

Before this work, `request_password_reset` read `settings.JWT_SECRET_KEY` — a
field that does not exist — so any *existing* identifier raised AttributeError
(500), while unknown identifiers returned 202 and hid it. There was also no
confirm endpoint and nothing was stored, i.e. the feature was a stub.

These tests drive the whole flow through the API: request, confirm, old
password dead, new password live, sessions revoked, token single-use,
attempts bounded, and the reset token unusable as an access token.
"""

from httpx import AsyncClient
import pytest

REGISTER = {
    "email": "bisi@shop.ng",
    "phone": "+2348031234567",
    "full_name": "Bisi Adeleke",
    "password": "Trading2026",
    "date_of_birth": "1990-01-01",
    "terms_accepted": True,
    "privacy_accepted": True,
}


async def _register(client: AsyncClient) -> dict:
    res = await client.post("/api/v1/auth/register", json=REGISTER)
    assert res.status_code == 201, res.text
    return res.json()


async def _request_reset(client: AsyncClient, identifier: str, kind: str = "email") -> dict:
    res = await client.post(
        "/api/v1/auth/password/reset",
        json={"identifier": identifier, "identifier_type": kind},
    )
    assert res.status_code == 202, res.text
    return res.json()


async def test_reset_request_for_existing_user_no_longer_crashes(client: AsyncClient) -> None:
    await _register(client)
    body = await _request_reset(client, REGISTER["email"])
    assert body["message"] == "If an account with this identifier exists, a reset link has been sent."
    assert body["expires_in_minutes"] == 30
    # Non-production only, so the mobile app can be built against the flow.
    assert body["reset_token"]


async def test_reset_request_for_unknown_user_is_identical(client: AsyncClient) -> None:
    await _register(client)
    known = await _request_reset(client, REGISTER["email"])
    unknown = await _request_reset(client, "ghost@shop.ng")
    assert known["message"] == unknown["message"], "reset request leaks account existence"
    assert unknown.get("reset_token") is None


async def test_full_reset_flow_revokes_sessions(client: AsyncClient) -> None:
    tokens = await _register(client)
    body = await _request_reset(client, REGISTER["email"])
    res = await client.post(
        "/api/v1/auth/password/reset/confirm",
        json={
            "identifier": REGISTER["email"],
            "identifier_type": "email",
            "token": body["reset_token"],
            "new_password": "NewStock2026",
        },
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["sessions_revoked"] >= 1

    # The old access token is dead immediately.
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    assert me.status_code == 401

    # Old password no longer works; the new one does.
    old = await client.post(
        "/api/v1/auth/login", json={"phone_or_email": REGISTER["email"], "password": REGISTER["password"]}
    )
    assert old.status_code == 401
    new = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": REGISTER["email"], "password": "NewStock2026"},
    )
    assert new.status_code == 200, new.text


async def test_reset_token_is_single_use(client: AsyncClient) -> None:
    await _register(client)
    body = await _request_reset(client, REGISTER["email"])
    payload = {
        "identifier": REGISTER["email"],
        "identifier_type": "email",
        "token": body["reset_token"],
        "new_password": "Another2026",
    }
    assert (await client.post("/api/v1/auth/password/reset/confirm", json=payload)).status_code == 200
    replay = await client.post("/api/v1/auth/password/reset/confirm", json=payload)
    assert replay.status_code == 400
    assert replay.json()["detail"] == "This reset link is not valid or has expired."


async def test_wrong_token_and_guess_limit(client: AsyncClient) -> None:
    await _register(client)
    body = await _request_reset(client, REGISTER["email"])
    base = {
        "identifier": REGISTER["email"],
        "identifier_type": "email",
        "new_password": "Guessing2026",
    }

    bad = await client.post(
        "/api/v1/auth/password/reset/confirm",
        json={**base, "token": "a" * 60},
    )
    assert bad.status_code == 400

    # Five wrong guesses then the issued token is burned as well.
    for _ in range(5):
        res = await client.post(
            "/api/v1/auth/password/reset/confirm", json={**base, "token": "AAAA-BBBB-CCCC"}
        )
        assert res.status_code == 400
    exhausted = await client.post(
        "/api/v1/auth/password/reset/confirm", json={**base, "token": body["reset_token"]}
    )
    assert exhausted.status_code == 400


async def test_weak_new_password_is_rejected(client: AsyncClient) -> None:
    await _register(client)
    body = await _request_reset(client, REGISTER["email"])
    res = await client.post(
        "/api/v1/auth/password/reset/confirm",
        json={
            "identifier": REGISTER["email"],
            "identifier_type": "email",
            "token": body["reset_token"],
            "new_password": "password",
        },
    )
    assert res.status_code == 422
    assert "common" in res.json()["detail"].lower() or "at least" in res.json()["detail"].lower()


async def test_reset_token_cannot_authenticate_api_calls(client: AsyncClient) -> None:
    await _register(client)
    body = await _request_reset(client, REGISTER["email"])
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {body['reset_token']}"}
    )
    assert me.status_code == 401


async def test_reset_by_phone_is_issued_and_stored(client: AsyncClient) -> None:
    await _register(client)
    body = await _request_reset(client, "08031234567", kind="phone")
    assert body["reset_token"]
    res = await client.post(
        "/api/v1/auth/password/reset/confirm",
        json={
            "identifier": "+2348031234567",
            "identifier_type": "phone",
            "token": body["reset_token"],
            "new_password": "PhoneReset2026",
        },
    )
    assert res.status_code == 200


async def test_reset_token_is_stored_hashed_not_in_clear(
    client: AsyncClient, session_factory
) -> None:
    from sqlalchemy import select

    from app.modules.auth.models import User

    await _register(client)
    body = await _request_reset(client, REGISTER["email"])
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == REGISTER["email"]))
        assert user.password_reset_hash is not None
        assert user.password_reset_hash != body["reset_token"], "reset token stored in the clear"
        assert user.password_reset_hash.startswith("$argon2"), "reset token not hashed at rest"
