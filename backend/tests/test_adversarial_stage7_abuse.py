"""Adversarial suite, Stage 7: rate limiting & abuse.

Brute-force economics, measured exactly:
- login locks the identifier at the 5th failure (429 from the 6th,
  correct password included), unlocks after the window, and a success
  restarts the counter;
- ten failures from one IP across *different* identifiers blocks the IP
  itself (1h), so rotating accounts does not help;
- OTP verification allows exactly five guesses — the fifth wrong code
  burns it, and the correct code afterwards is refused;
- OTP *requests* are throttled twice: a 60s resend cooldown and a
  3-per-15-min window.

The valid-credential scraping scenario (every request legitimate, the
*pattern* abusive) is detected by app/core/behavioral.py: distinct-404
enumeration past a threshold lands in the risk feed as a
`behavioral_scraping` signal (weight 50, one flag = step-up).
"""

import asyncio
import uuid
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.admin.models import SecurityEvent
from tests.trade_support import PASSWORD, headers, register_verified

pytestmark = pytest.mark.asyncio

LOGIN = "/api/v1/auth/login"
OTP_REQUEST = "/api/v1/auth/phone/request-otp"
OTP_VERIFY = "/api/v1/auth/phone/verify-otp"
LOCKOUT_DETAIL = "Too many failed attempts. Please try again later."

def _no_background_pow(monkeypatch) -> None:
    """Depth 3+ asks sign-in for a background proof-of-work. The app solves it silently. These tests are about
    the account lock, so the proof-of-work check is stubbed for them."""
    from app.modules.auth import router as auth_router

    async def _none(*args, **kwargs):
        return None

    monkeypatch.setattr(auth_router, "enforce_pow", _none)



def _phone(n: int) -> str:
    return f"0803907{n:04d}"


async def _login(client, identifier: str, password: str):
    return await client.post(LOGIN, json={"phone_or_email": identifier, "password": password})


async def _raw_register(client, phone: str, email: str) -> dict:
    resp = await client.post("/api/v1/auth/register", json={
        "phone": phone, "email": email, "full_name": "Stage Seven",
        "password": PASSWORD, "country_code": "NG", "date_of_birth": "1990-01-01",
        "terms_accepted": True, "privacy_accepted": True,
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _request_otp(client, token: str, phone: str):
    with patch("app.modules.auth.service.secrets.randbelow", lambda _: 123456):
        return await client.post(OTP_REQUEST, headers=headers(token),
                                 json={"phone": phone, "country_code": "NG"})


async def _verify_otp(client, token: str, phone: str, code: str):
    return await client.post(OTP_VERIFY, headers=headers(token),
                             json={"phone": phone, "country_code": "NG", "otp": code})


# ------------------------------------------------------------------- login ----


async def test_login_locks_at_exactly_five_failures_and_refuses_correct_password(client, monkeypatch) -> None:
    _no_background_pow(monkeypatch)
    user = await register_verified(client, phone=_phone(1), email="s7-lock@e.ng")
    identifier = "s7-lock@e.ng"

    for attempt in range(1, 5):
        resp = await _login(client, identifier, "WrongPassword999")
        assert resp.status_code == 401, f"attempt {attempt} -> {resp.status_code} {resp.text}"
        assert resp.json()["detail"]["code"] == "invalid_password"

    # The fifth wrong password locks the account until a password reset.
    fifth = await _login(client, identifier, "WrongPassword999")
    assert fifth.status_code == 423, fifth.text
    assert fifth.json()["detail"]["code"] == "account_locked"

    # Locked means locked: the genuine password is not even checked.
    correct = await _login(client, identifier, PASSWORD)
    assert correct.status_code == 423, correct.text


async def test_account_lock_does_not_expire_with_time(client, monkeypatch) -> None:
    """A real account's lock is not a timer. Waiting does not unlock it; only a password reset does."""
    _no_background_pow(monkeypatch)
    monkeypatch.setattr(get_settings(), "LOGIN_LOCKOUT_SECONDS", 3)
    user = await register_verified(client, phone=_phone(2), email="s7-unlock@e.ng")
    identifier = "s7-unlock@e.ng"

    for _ in range(4):
        assert (await _login(client, identifier, "WrongPassword999")).status_code == 401
    assert (await _login(client, identifier, "WrongPassword999")).status_code == 423
    assert (await _login(client, identifier, PASSWORD)).status_code == 423

    await asyncio.sleep(3.4)  # longer than the old lockout window
    after = await _login(client, identifier, PASSWORD)
    assert after.status_code == 423, after.text


async def test_ip_blocked_after_ten_failures_across_identifiers(client) -> None:
    user = await register_verified(client, phone=_phone(3), email="s7-ip@e.ng")

    for i in range(10):
        resp = await _login(client, _phone(100 + i), "WrongPassword999")
        assert resp.status_code == 401, (i, resp.text)

    # A brand-new, never-failed account is refused from this IP anyway.
    resp = await _login(client, "s7-ip@e.ng", PASSWORD)
    assert resp.status_code == 429, resp.text
    assert resp.json()["detail"] == LOCKOUT_DETAIL


# --------------------------------------------------------------------- OTP ----


async def test_otp_verify_burns_the_code_after_five_guesses(client) -> None:
    phone = _phone(4)
    data = await _raw_register(client, phone, "s7-otp@e.ng")
    tok = data["access_token"]
    assert (await _request_otp(client, tok, phone)).status_code == 202

    for guess in range(1, 6):
        resp = await _verify_otp(client, tok, phone, f"00000{guess}")
        assert resp.status_code == 400, (guess, resp.text)

    # The sixth attempt — even with the correct code — is refused and
    # the code is burned, not merely throttled.
    resp = await _verify_otp(client, tok, phone, "123456")
    assert resp.status_code == 429, resp.text
    assert resp.json()["detail"] == "Too many attempts. Request a new code."


async def test_otp_correct_on_the_fifth_guess_still_works(client) -> None:
    phone = _phone(5)
    data = await _raw_register(client, phone, "s7-otp5@e.ng")
    tok = data["access_token"]
    assert (await _request_otp(client, tok, phone)).status_code == 202

    for guess in range(1, 5):
        assert (await _verify_otp(client, tok, phone, f"00000{guess}")).status_code == 400
    resp = await _verify_otp(client, tok, phone, "123456")
    assert resp.status_code == 200, resp.text


async def test_otp_requests_cooldown_then_window_limit(client, monkeypatch) -> None:
    phone = _phone(6)
    data = await _raw_register(client, phone, "s7-otpreq@e.ng")
    tok = data["access_token"]

    assert (await _request_otp(client, tok, phone)).status_code == 202

    # Immediate resend: 60s cooldown, refused before any new code exists.
    resp = await _request_otp(client, tok, phone)
    assert resp.status_code == 429, resp.text
    assert "Please wait" in resp.json()["detail"]
    assert int(resp.headers.get("retry-after", "0")) > 0

    # With the cooldown neutralised the window still caps at 3 per 15 min:
    # requests #2 and #3 pass, #4 is refused.
    monkeypatch.setattr(get_settings(), "OTP_RESEND_SECONDS", 0)
    assert (await _request_otp(client, tok, phone)).status_code == 202
    assert (await _request_otp(client, tok, phone)).status_code == 202
    resp = await _request_otp(client, tok, phone)
    assert resp.status_code == 429, resp.text
    assert resp.json()["detail"] == "Too many verification requests. Please try again later."


# --------------------------------------------------- behavioral scraping ----


async def test_valid_credential_scraping_is_flagged(client, session_factory) -> None:
    user = await register_verified(client, phone=_phone(7), email="s7-scrape@e.ng")
    tok = headers(user["access_token"])
    scraper_id = user["user"]["id"]

    # Scripted sequential probing with fully valid credentials: every
    # request individually legitimate (404s for other people's orders),
    # the pattern unmistakably a scrape. Detection is flag-only -
    # every response still arrives as the same 404.
    for _ in range(40):
        resp = await client.get(f"/api/v1/marketplace/orders/{uuid.uuid4()}", headers=tok)
        assert resp.status_code == 404

    async with session_factory() as db:
        rows = (await db.scalars(select(SecurityEvent).where(
            SecurityEvent.user_id == scraper_id,
            SecurityEvent.reason == "behavioral_scraping"))).all()
    # Exactly one signal for the episode (cooldown), attributed to the
    # scraper - the detector firing is the assertion.
    assert len(rows) == 1
