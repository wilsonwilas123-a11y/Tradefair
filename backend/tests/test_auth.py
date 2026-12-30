from httpx import AsyncClient

PASSWORD = "StrongPassword123"


async def _register(
    client: AsyncClient,
    *,
    phone: str,
    email: str,
    full_name: str = "Adaeze Okafor",
    country_code: str = "NG",
    password: str = PASSWORD,
    verified: bool = True,
) -> dict:
    """Register, then (by default) complete phone verification.

    ``verified=True`` is the honest way to obtain a full-access session now that
    a +234 number no longer grants one at registration: entitlement comes from a
    verified number, so tests that need to create a business must prove control
    of the phone first. Pass ``verified=False`` to assert on the restricted
    session registration itself returns.
    """
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "country_code": country_code,
            "phone": phone,
            "full_name": full_name,
            "password": password,
            "email": email,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    if not verified:
        return data
    from tests.conftest import complete_phone_verification

    return await complete_phone_verification(
        client, data["access_token"], phone, country_code=country_code
    )


async def _consent(client: AsyncClient, token: str) -> dict:
    resp = await client.post(
        "/api/v1/auth/me/tracking-consent",
        headers={"Authorization": f"Bearer {token}"},
        json={"granted": True},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _create_business(client: AsyncClient, token: str, name: str) -> dict:
    resp = await client.post(
        "/api/v1/businesses",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": name,
            "category": "frozen_food",
            "operating_type": "both",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_health_check(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["currency"] == "NGN"
    assert data["timezone"] == "Africa/Lagos"


async def test_signup_requires_both_phone_and_email(client: AsyncClient) -> None:
    missing_email = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": "08031234567",
            "full_name": "Adaeze Okafor",
            "password": PASSWORD,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert missing_email.status_code == 422

    missing_phone = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "adaeze@example.com",
            "full_name": "Adaeze Okafor",
            "password": PASSWORD,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert missing_phone.status_code == 422


async def test_register_login_refresh_and_remote_logout(client: AsyncClient) -> None:
    reg_data = await _register(
        client,
        phone="08031234567",
        email="adaeze@example.com",
        full_name="Adaeze Okafor",
    )
    assert reg_data["user"]["phone"] == "+2348031234567"
    assert reg_data["user"]["email"] == "adaeze@example.com"
    # Full access follows tracking consent, not the OTP step: a verified
    # number alone is still limited (the +234 phone rule is gone).
    assert reg_data["user"]["access_tier"] == "limited"
    assert reg_data["access_scope"] == "limited"
    assert reg_data["user"]["is_phone_verified"] is True
    assert reg_data["user"]["has_pin"] is False
    access_token = reg_data["access_token"]
    refresh_token = reg_data["refresh_token"]
    session_id = reg_data["session_id"]

    # Consenting to tracking is what unlocks full access.
    _consent_result = await _consent(client, access_token)
    assert _consent_result["entitlements"]["access_tier"] == "full"

    # Me endpoint
    me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me.status_code == 200
    assert me.json()["full_name"] == "Adaeze Okafor"
    assert me.json()["access_tier"] == "full"

    # Refresh token rotation
    refreshed = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["refresh_token"]
    assert new_refresh != refresh_token

    # Old refresh token must be rejected after rotation
    reused = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert reused.status_code == 401

    # Reuse is treated as token theft: the session family is revoked
    # (see test_adversarial_stage1_auth), so continue with a fresh login.
    relogin = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "adaeze@example.com", "password": PASSWORD},
    )
    assert relogin.status_code == 200, relogin.text
    access_token = relogin.json()["access_token"]
    session_id = relogin.json()["session_id"]

    # Set & verify PIN
    pin_set = await client.post(
        "/api/v1/auth/pin",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"pin": "2468", "current_password": PASSWORD},
    )
    assert pin_set.status_code == 204

    pin_ok = await client.post(
        "/api/v1/auth/pin/verify",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"pin": "2468"},
    )
    assert pin_ok.status_code == 200
    assert pin_ok.json()["verified"] is True

    pin_bad = await client.post(
        "/api/v1/auth/pin/verify",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"pin": "0000"},
    )
    assert pin_bad.status_code == 200
    assert pin_bad.json()["verified"] is False

    # Remote logout revokes session immediately
    rev = await client.delete(
        f"/api/v1/auth/sessions/{session_id}",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert rev.status_code == 204

    me_after = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_after.status_code == 401


async def test_login_by_email_resolves_phone_and_tier(client: AsyncClient) -> None:
    await _register(client, phone="08031234567", email="adaeze@example.com")

    login = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "adaeze@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["phone"] == "+2348031234567"
    # Verified by OTP at registration, but full access waits for tracking consent.
    assert login.json()["user"]["access_tier"] == "limited"

    await _consent(client, login.json()["access_token"])
    again = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "adaeze@example.com", "password": PASSWORD},
    )
    assert again.json()["user"]["access_tier"] == "full"


async def test_non_nigerian_number_is_limited(client: AsyncClient) -> None:
    reg = await _register(
        client,
        country_code="GH",
        phone="0244123456",
        email="kofi@example.com",
        full_name="Kofi Mensah",
    )
    assert reg["user"]["phone"] == "+233244123456"
    assert reg["user"]["access_tier"] == "limited"
    # Verified, not just typed: a non-+234 number stays limited even after the
    # OTP proves control of it.
    assert reg["user"]["is_phone_verified"] is True

    login = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "kofi@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["access_tier"] == "limited"


async def test_password_is_case_sensitive(client: AsyncClient) -> None:
    await _register(
        client,
        phone="08031234567",
        email="adaeze@example.com",
        password="StrongPassword123",
    )

    wrong_case = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "08031234567", "password": "strongpassword123"},
    )
    assert wrong_case.status_code == 401
    # A real account reports tries left (the login lock); the password itself is still judged case-sensitively.
    assert wrong_case.json()["detail"] == {
        "code": "invalid_password",
        "message": "Incorrect password. 4 tries left.",
    }

    right_case = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "08031234567", "password": "StrongPassword123"},
    )
    assert right_case.status_code == 200, right_case.text


async def test_login_by_business_name(client: AsyncClient) -> None:
    reg = await _register(client, phone="08031234567", email="adaeze@example.com")
    await _consent(client, reg["access_token"])
    await _create_business(client, reg["access_token"], "Adaeze Cold Room")

    # Explicit identifier type
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "phone_or_email": "Adaeze Cold Room",
            "password": PASSWORD,
            "identifier_type": "business_name",
        },
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["email"] == "adaeze@example.com"

    # Auto-detected business name must match the saved case exactly
    exact = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "Adaeze Cold Room", "password": PASSWORD},
    )
    assert exact.status_code == 200, exact.text

    # Wrong casing is a different business name and must not match
    lower = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "adaeze cold room", "password": PASSWORD},
    )
    assert lower.status_code == 401
    assert lower.json()["detail"] == "Invalid credentials."

    # Wrong password
    wrong = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "Adaeze Cold Room", "password": "WrongPass123"},
    )
    assert wrong.status_code == 401


async def test_business_name_collision_uses_password(client: AsyncClient) -> None:
    alpha = await _register(
        client,
        phone="08011110001",
        email="alpha@example.com",
        full_name="Alpha Owner",
        password="AlphaPass123",
    )
    beta = await _register(
        client,
        phone="08022220002",
        email="beta@example.com",
        full_name="Beta Owner",
        password="BetaPass123",
    )
    await _consent(client, alpha["access_token"])
    await _consent(client, beta["access_token"])
    await _create_business(client, alpha["access_token"], "Same Name Store")
    await _create_business(client, beta["access_token"], "Same Name Store")

    login_alpha = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "Same Name Store", "password": "AlphaPass123"},
    )
    assert login_alpha.status_code == 200, login_alpha.text
    assert login_alpha.json()["user"]["email"] == "alpha@example.com"

    login_beta = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "Same Name Store", "password": "BetaPass123"},
    )
    assert login_beta.status_code == 200, login_beta.text
    assert login_beta.json()["user"]["email"] == "beta@example.com"


async def test_business_name_collision_with_same_password_is_rejected(
    client: AsyncClient,
) -> None:
    first = await _register(
        client,
        phone="08033330003",
        email="first@example.com",
        password="SharedPass123",
    )
    second = await _register(
        client,
        phone="08044440004",
        email="second@example.com",
        password="SharedPass123",
    )
    await _consent(client, first["access_token"])
    await _consent(client, second["access_token"])
    await _create_business(client, first["access_token"], "Twin Stores")
    await _create_business(client, second["access_token"], "Twin Stores")

    ambiguous = await client.post(
        "/api/v1/auth/login",
        json={"phone_or_email": "Twin Stores", "password": "SharedPass123"},
    )
    assert ambiguous.status_code == 401
    assert ambiguous.json()["detail"] == "Invalid credentials."
