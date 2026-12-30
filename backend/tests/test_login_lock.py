"""Password sign-in: tries-left messages, the account lock, and the maze shown only to automated requests.

Rules under test:
* A person (ordinary browser or app user agent) never sees the maze, and gets "N tries left" after a wrong password.
* The LOGIN_MAX_FAILED_ATTEMPTS-th wrong password locks the real account. Only a completed password reset unlocks it.
* A script (tool user agent, or none) without a solved maze is refused with challenge_required, and that refusal
  is not counted as a password failure.
"""

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.rate_limit import login_attempt_limiter
from app.modules.auth.models import User
from tests.trade_support import PASSWORD, register_verified

HUMAN_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/120.0 Safari/537.36"}
SCRIPT_UA = {"User-Agent": "python-requests/2.31.0"}
WRONG = "WrongPassword999"


@pytest.fixture(autouse=True)
def no_background_pow(monkeypatch):
    """Depth 3+ asks sign-in for a background proof-of-work. The app solves that silently, and its own
    suites test it. Stub it here so these tests exercise the lock, not the proof-of-work."""
    from app.modules.auth import router as auth_router

    async def _no_pow(*args, **kwargs):
        return None

    monkeypatch.setattr(auth_router, "enforce_pow", _no_pow)


@pytest.fixture(autouse=True)
def maze_required(monkeypatch):
    # The maze gate is ON for these tests, so the "no maze for people" rule is really exercised.
    monkeypatch.setattr(get_settings(), "MAZE_PUZZLE_REQUIRED", True)
    monkeypatch.setattr(get_settings(), "LOGIN_MAX_FAILED_ATTEMPTS", 5)


async def _login(client, identifier: str, password: str, headers=HUMAN_UA, identifier_type="email"):
    return await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": identifier, "password": password, "identifier_type": identifier_type},
        headers=headers,
    )


async def _failed_count(session_factory, email: str) -> tuple[int, object]:
    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.email == email))
        return user.failed_login_count, user.login_locked_at


async def test_person_gets_tries_left_and_never_sees_the_maze(client, session_factory) -> None:
    await login_attempt_limiter.reset_all()
    await register_verified(client, phone="08070000001", email="person@e.ng")

    first = await _login(client, "person@e.ng", WRONG)
    assert first.status_code == 401, first.text
    assert first.json()["detail"] == {"code": "invalid_password", "message": "Incorrect password. 4 tries left."}
    assert "challenge" not in first.text, "a person must never be asked for the maze"
    assert await _failed_count(session_factory, "person@e.ng") == (1, None)


async def test_fifth_wrong_password_locks_the_account(client, session_factory) -> None:
    await login_attempt_limiter.reset_all()
    await register_verified(client, phone="08070000002", email="locked@e.ng")

    lefts = []
    for _ in range(4):
        resp = await _login(client, "locked@e.ng", WRONG)
        assert resp.status_code == 401, resp.text
        lefts.append(resp.json()["detail"]["message"])
    assert lefts == [
        "Incorrect password. 4 tries left.",
        "Incorrect password. 3 tries left.",
        "Incorrect password. 2 tries left.",
        "Incorrect password. 1 try left.",
    ]

    fifth = await _login(client, "locked@e.ng", WRONG)
    assert fifth.status_code == 423, fifth.text
    assert fifth.json()["detail"]["code"] == "account_locked"
    assert "Forgot password" in fifth.json()["detail"]["message"]

    # Locked: even the right password is refused. Only a password reset unlocks it.
    right = await _login(client, "locked@e.ng", PASSWORD)
    assert right.status_code == 423, right.text
    assert (await _failed_count(session_factory, "locked@e.ng"))[1] is not None


async def test_a_successful_sign_in_resets_the_count(client, session_factory) -> None:
    await login_attempt_limiter.reset_all()
    await register_verified(client, phone="08070000003", email="reset-count@e.ng")
    for _ in range(3):
        assert (await _login(client, "reset-count@e.ng", WRONG)).status_code == 401
    ok = await _login(client, "reset-count@e.ng", PASSWORD)
    assert ok.status_code == 200, ok.text
    assert await _failed_count(session_factory, "reset-count@e.ng") == (0, None)


async def test_script_without_a_maze_is_refused_and_not_counted(client, session_factory) -> None:
    await login_attempt_limiter.reset_all()
    await register_verified(client, phone="08070000004", email="script@e.ng")

    resp = await _login(client, "script@e.ng", WRONG, headers=SCRIPT_UA)
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"]["code"] == "challenge_required"
    # The refusal happens before any password is checked, so it must not burn a try.
    assert await _failed_count(session_factory, "script@e.ng") == (0, None)


async def test_locked_account_is_unlocked_only_by_password_reset(client, session_factory) -> None:
    await login_attempt_limiter.reset_all()
    await register_verified(client, phone="08070000005", email="unlock@e.ng")
    for _ in range(5):
        await _login(client, "unlock@e.ng", WRONG)
    assert (await _login(client, "unlock@e.ng", PASSWORD)).status_code == 423

    # Forgot password stays available to a locked account.
    requested = await client.post(
        "/api/v1/auth/password/reset",
        json={"identifier": "unlock@e.ng", "identifier_type": "email"},
    )
    assert requested.status_code == 202, requested.text
    confirmed = await client.post(
        "/api/v1/auth/password/reset/confirm",
        json={"identifier": "unlock@e.ng", "identifier_type": "email",
              "token": requested.json()["reset_token"], "new_password": "NewStock2026"},
    )
    assert confirmed.status_code == 200, confirmed.text

    assert await _failed_count(session_factory, "unlock@e.ng") == (0, None)
    back_in = await _login(client, "unlock@e.ng", "NewStock2026")
    assert back_in.status_code == 200, back_in.text



async def test_lock_applies_to_every_form_of_the_same_phone(client) -> None:
    """A phone typed locally must not bypass the lock that the +234 form triggered."""
    await login_attempt_limiter.reset_all()
    await register_verified(client, phone="08070000009", email="formlock@e.ng")
    for _ in range(5):
        await _login(client, "+2348070000009", WRONG, identifier_type="phone")
    local = await _login(client, "08070000009", PASSWORD, identifier_type="phone")
    assert local.status_code == 423, local.text
    assert local.json()["detail"]["code"] == "account_locked"
