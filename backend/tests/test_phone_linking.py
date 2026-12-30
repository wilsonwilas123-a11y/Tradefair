from datetime import timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import utc_now
from tests.conftest import complete_phone_verification
from app.modules.auth.models import User

PASSWORD = "StrongPassword123"
SessionFactory = async_sessionmaker[AsyncSession]

def _no_background_pow(monkeypatch) -> None:
    """Depth 3+ asks sign-in for a background proof-of-work. The app solves it silently. These tests are about
    the account lock, so the proof-of-work check is stubbed for them."""
    from app.modules.auth import router as auth_router

    async def _none(*args, **kwargs):
        return None

    monkeypatch.setattr(auth_router, "enforce_pow", _none)



async def _register(
    client: AsyncClient,
    *,
    phone: str,
    email: str,
    full_name: str = "Adaeze Okafor",
) -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "email": email,
            "full_name": full_name,
            "password": PASSWORD,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _make_phone_less(session_factory: SessionFactory, email: str) -> None:
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.phone = None
        user.is_phone_verified = False
        await session.commit()


async def _restricted_login(client: AsyncClient, email: str) -> dict:
    """Sign in as an account that holds no entitlement.

    The restricted scope is now called ``limited``: an account is restricted
    until it accepts tracking consent (a verified phone alone no longer
    unlocks features). A phone-less account is restricted for both reasons.
    """
    resp = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": email, "password": PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["access_scope"] == "limited"
    assert body["user"]["access_tier"] == "limited"
    assert body["user"]["phone"] is None
    return body


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_phone_link_flow_then_consent_issues_full_access(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="adaeze@example.com")
    await _make_phone_less(session_factory, "adaeze@example.com")

    login = await _restricted_login(client, "adaeze@example.com")
    restricted_headers = _headers(login["access_token"])

    # A restricted session can read itself and link a phone, but not touch business data.
    assert (await client.get("/api/v1/auth/me", headers=restricted_headers)).status_code == 200
    assert (await client.get("/api/v1/businesses", headers=restricted_headers)).status_code == 403

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 123456
    )

    requested = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=restricted_headers,
        json={"phone": "08055556666"},
    )
    assert requested.status_code == 202, requested.text
    assert "123456" not in requested.text

    verified = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=restricted_headers,
        json={"phone": "08055556666", "otp": "123456"},
    )
    assert verified.status_code == 200, verified.text
    linked = verified.json()
    assert linked["user"]["phone"] == "+2348055556666"
    assert linked["user"]["is_phone_verified"] is True
    # Linking the number is no longer enough on its own: still limited until consent.
    assert linked["access_scope"] == "limited"
    assert linked["user"]["access_tier"] == "limited"

    # The old restricted session is revoked.
    assert (await client.get("/api/v1/auth/me", headers=restricted_headers)).status_code == 401

    consented = await client.post(
        "/api/v1/auth/me/tracking-consent",
        headers=_headers(linked["access_token"]),
        json={"granted": True},
    )
    assert consented.status_code == 200, consented.text
    assert consented.json()["entitlements"]["access_tier"] == "full"

    # The same token now reaches business routes.
    full_headers = _headers(linked["access_token"])
    assert (await client.get("/api/v1/businesses", headers=full_headers)).status_code == 200

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "adaeze@example.com"))
        assert user is not None
        assert user.phone_verified_at is not None


async def test_cannot_link_phone_owned_by_another_account(
    client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    await _register(client, phone="08011112222", email="owner@example.com")
    await _register(client, phone="08033334444", email="other@example.com")
    await _make_phone_less(session_factory, "other@example.com")

    login = await _restricted_login(client, "other@example.com")

    resp = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=_headers(login["access_token"]),
        json={"phone": "08011112222"},
    )
    assert resp.status_code == 409
    assert "already linked" in resp.json()["detail"]


async def test_wrong_otp_and_attempt_limit(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="attempts@example.com")
    await _make_phone_less(session_factory, "attempts@example.com")
    login = await _restricted_login(client, "attempts@example.com")
    headers = _headers(login["access_token"])

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 654321
    )
    requested = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08077778888"},
    )
    assert requested.status_code == 202, requested.text

    for _ in range(5):
        wrong = await client.post(
            "/api/v1/auth/phone/verify-otp",
            headers=headers,
            json={"phone": "08077778888", "otp": "000000"},
        )
        assert wrong.status_code == 400, wrong.text
        assert wrong.json()["detail"] == "Invalid verification code."

    exhausted = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=headers,
        json={"phone": "08077778888", "otp": "000000"},
    )
    assert exhausted.status_code == 429
    assert exhausted.json()["detail"] == "Too many attempts. Request a new code."

    # The OTP was invalidated, so even the correct code needs a fresh request.
    after = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=headers,
        json={"phone": "08077778888", "otp": "654321"},
    )
    assert after.status_code == 400
    assert after.json()["detail"] == "Request a new verification code."


async def test_expired_otp_is_rejected(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="expired@example.com")
    await _make_phone_less(session_factory, "expired@example.com")
    login = await _restricted_login(client, "expired@example.com")
    headers = _headers(login["access_token"])

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 112233
    )
    requested = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08088889999"},
    )
    assert requested.status_code == 202, requested.text

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == "expired@example.com"))
        assert user is not None
        user.phone_otp_expires_at = utc_now() - timedelta(minutes=1)
        await session.commit()

    expired = await client.post(
        "/api/v1/auth/phone/verify-otp",
        headers=headers,
        json={"phone": "08088889999", "otp": "112233"},
    )
    assert expired.status_code == 400
    assert expired.json()["detail"] == "This code has expired. Request a new one."


async def test_otp_resend_cooldown(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch,
) -> None:
    await _register(client, phone="08031234567", email="cooldown@example.com")
    await _make_phone_less(session_factory, "cooldown@example.com")
    login = await _restricted_login(client, "cooldown@example.com")
    headers = _headers(login["access_token"])

    monkeypatch.setattr(
        "app.modules.auth.service.secrets.randbelow", lambda _: 445566
    )
    first = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08099990000"},
    )
    assert first.status_code == 202, first.text

    second = await client.post(
        "/api/v1/auth/phone/request-otp",
        headers=headers,
        json={"phone": "08099990000"},
    )
    assert second.status_code == 429
    assert "wait" in second.json()["detail"].lower()


async def test_phone_endpoints_require_authentication(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/auth/phone/request-otp",
        json={"phone": "08031234567"},
    )
    assert resp.status_code == 401


async def test_login_identifier_lockout_survives_identifier_change(
    client: AsyncClient, monkeypatch,
) -> None:
    _no_background_pow(monkeypatch)
    await _register(client, phone="08012340000", email="locked@example.com")

    for _ in range(4):
        failed = await client.post(
            "/api/v1/auth/login",
            json={"phone_or_email": "locked@example.com", "password": "WrongPass123"},
        )
        assert failed.status_code == 401
    fifth = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "locked@example.com", "password": "WrongPass123"},
    )
    assert fifth.status_code == 423, fifth.text

    locked = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "locked@example.com", "password": PASSWORD},
    )
    # A real account locks at the 5th wrong password until a password reset (423, not a timed 429).
    assert locked.status_code == 423, locked.text
    assert locked.json()["detail"]["code"] == "account_locked"

    # The lock belongs to the account, not to the identifier: the phone number is refused too.
    by_phone = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "08012340000", "password": PASSWORD},
    )
    assert by_phone.status_code == 423, by_phone.text


async def test_business_name_errors_do_not_reveal_existence(
    client: AsyncClient,
) -> None:
    reg = await _register(client, phone="08012341111", email="business@example.com")
    # Full access needs verification plus tracking consent before creating
    # the business this test logs in against.
    reg = await complete_phone_verification(client, reg["access_token"], "08012341111")
    consented = await client.post(
        "/api/v1/auth/me/tracking-consent",
        headers=_headers(reg["access_token"]),
        json={"granted": True},
    )
    assert consented.status_code == 200, consented.text
    created = await client.post(
        "/api/v1/businesses",
        headers=_headers(reg["access_token"]),
        json={
            "name": "Adaeze Cold Room",
            "category": "frozen_food",
            "operating_type": "both",
        },
    )
    assert created.status_code == 201, created.text

    existing = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "Adaeze Cold Room", "password": "WrongPass123"},
    )
    missing = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "No Such Business", "password": "WrongPass123"},
    )

    assert existing.status_code == 401
    assert missing.status_code == 401
    assert existing.json() == missing.json() == {"detail": "Invalid credentials."}
