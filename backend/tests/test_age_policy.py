from datetime import date, timedelta

from sqlalchemy import delete, select

from app.modules.auth.models import User
from app.modules.perks.models import UserConsent
from tests.trade_support import headers


def _policy(date_of_birth: str = "1990-01-01", **changes) -> dict:
    return {
        "date_of_birth": date_of_birth,
        "terms_accepted": True,
        "privacy_accepted": True,
        **changes,
    }


async def test_register_records_age_and_policy_consents(client, session_factory) -> None:
    teen = await client.post(
        "/api/v1/auth/register",
        json={
            **_policy("2010-01-01"),
            "phone": "08091112221",
            "email": "teen@example.com",
            "full_name": "Teen User",
            "password": "StrongPassword123",
        },
    )
    assert teen.status_code == 201, teen.text
    teen_user = teen.json()["user"]
    assert teen_user["is_under_18"] is True
    assert "date_of_birth" not in teen_user

    async with session_factory() as db:
        saved = await db.get(User, teen_user["id"])
        assert saved is not None and saved.date_of_birth == date(2010, 1, 1)
        consents = list(
            (
                await db.scalars(
                    select(UserConsent).where(UserConsent.user_id == teen_user["id"])
                )
            ).all()
        )
        assert {(item.kind, item.granted) for item in consents} == {
            ("terms_of_service", True),
            ("privacy_policy", True),
        }

    adult = await client.post(
        "/api/v1/auth/register",
        json={
            **_policy(),
            "phone": "08091112222",
            "email": "adult@example.com",
            "full_name": "Adult User",
            "password": "StrongPassword123",
        },
    )
    assert adult.status_code == 201, adult.text
    assert adult.json()["user"]["is_under_18"] is False
    async with session_factory() as db:
        kinds = set(
            await db.scalars(
                select(UserConsent.kind).where(
                    UserConsent.user_id == adult.json()["user"]["id"]
                )
            )
        )
        assert kinds == {"terms_of_service", "privacy_policy"}


async def test_registration_rejects_invalid_age_and_client_derived_fields(client) -> None:
    base = {
        "phone": "08091112223",
        "email": "invalid-age@example.com",
        "full_name": "Invalid Age",
        "password": "StrongPassword123",
    }
    for policy in (
        _policy("not-a-date"),
        _policy("2026-02-30"),
        _policy((date.today() + timedelta(days=1)).isoformat()),
        _policy("2015-01-01"),
        _policy("2010-01-01", parental_consent="true"),
        _policy(is_under_18=True),
        _policy(kyc_document_url="https://example.invalid/id.jpg"),
    ):
        response = await client.post("/api/v1/auth/register", json={**base, **policy})
        assert response.status_code == 422, response.text


async def test_existing_user_can_complete_missing_age_policy(client, session_factory) -> None:
    # A registered account can have its date removed to model a pre-migration user.
    registration = await client.post(
        "/api/v1/auth/register",
        json={
            **_policy(),
            "phone": "08091112224",
            "email": "old-policy@example.com",
            "full_name": "Old Policy",
            "password": "StrongPassword123",
        },
    )
    assert registration.status_code == 201, registration.text
    token = registration.json()["access_token"]
    async with session_factory() as db:
        old_user = await db.get(User, registration.json()["user"]["id"])
        assert old_user is not None
        old_user.date_of_birth = None
        await db.commit()

    status_response = await client.get(
        "/api/v1/auth/me/age-policy/status", headers=headers(token)
    )
    status_body = status_response.json()
    assert status_body["complete"] is False
    assert status_body["is_under_18"] is True
    # Extended per-country assessment rides along (additive contract).
    assert status_body["age"] is None
    assert status_body["parental_consent_status"] is None
    completed = await client.post(
        "/api/v1/auth/me/age-policy",
        headers=headers(token),
        json=_policy("2010-01-01"),
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["is_under_18"] is True
    async with session_factory() as db:
        kinds = set(
            await db.scalars(
                select(UserConsent.kind).where(
                    UserConsent.user_id == registration.json()["user"]["id"]
                )
            )
        )
        assert kinds == {"terms_of_service", "privacy_policy"}


async def test_oauth_new_account_requires_and_records_age_policy(
    client, session_factory, monkeypatch
) -> None:
    from app.core.config import get_settings
    from app.modules.auth import service

    async def verify(_token):
        return {
            "provider_id": "age-g-1",
            "email": "oauth-age@example.com",
            "full_name": "OAuth Age",
            "avatar_url": None,
            "email_verified": True,
        }

    monkeypatch.setattr(get_settings(), "GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setattr(service, "_verify_google_token", verify)
    response = await client.post(
        "/api/v1/auth/oauth/login",
        json={
            "provider": "google",
            "id_token": "x" * 40,
            **_policy("2010-01-01"),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["is_under_18"] is True
    async with session_factory() as db:
        user = await db.scalar(select(User).where(User.email == "oauth-age@example.com"))
        assert user is not None and user.date_of_birth == date(2010, 1, 1)
        records = await db.scalars(select(UserConsent).where(UserConsent.user_id == user.id))
        assert {record.kind for record in records} == {
            "terms_of_service",
            "privacy_policy",
        }


async def test_existing_oauth_user_without_dob_records_no_consents(
    client, session_factory, monkeypatch
) -> None:
    from app.core.config import get_settings
    from app.modules.auth import service

    registration = await client.post(
        "/api/v1/auth/register",
        json={
            **_policy(),
            "phone": "08091112225",
            "email": "legacy-oauth@example.com",
            "full_name": "Legacy OAuth",
            "password": "StrongPassword123",
        },
    )
    assert registration.status_code == 201, registration.text

    async with session_factory() as db:
        user = await db.scalar(
            select(User).where(User.email == "legacy-oauth@example.com")
        )
        assert user is not None
        user.date_of_birth = None
        user.is_email_verified = True
        await db.execute(
            delete(UserConsent).where(UserConsent.user_id == registration.json()["user"]["id"])
        )
        await db.commit()

    async def verify(_token):
        return {
            "provider_id": "age-g-legacy",
            "email": "legacy-oauth@example.com",
            "full_name": "Legacy OAuth",
            "avatar_url": None,
            "email_verified": True,
        }

    monkeypatch.setattr(get_settings(), "GOOGLE_CLIENT_ID", "test-client")
    monkeypatch.setattr(service, "_verify_google_token", verify)
    response = await client.post(
        "/api/v1/auth/oauth/login",
        json={"provider": "google", "id_token": "x" * 40},
    )
    assert response.status_code == 200, response.text

    async with session_factory() as db:
        consents = await db.scalars(
            select(UserConsent).where(
                UserConsent.user_id == registration.json()["user"]["id"]
            )
        )
        assert list(consents) == []


async def test_age_assurance_status_is_country_specific(client) -> None:
    strict = await client.get("/api/v1/auth/age-assurance/status?country_code=GB")
    assert strict.status_code == 200
    body = strict.json()
    assert body["required"] is True
    assert body["provider"] == "Yoti"
    # Honest mode: with no Yoti keys issued the status must say so, and the
    # methods/consent-age facts ride along for the signup notice.
    assert body["mode"] == (
        "provider_ready" if body["provider_configured"] else "provider_not_configured"
    )
    assert body["consent_age"] == 13
    assert body["enforced"] is True
    assert [m["key"] for m in body["methods"]] == [
        "facial_age_estimation",
        "photo_id",
        "parent_id",
    ]
    assert "CitizenCard (13-15 / 16-17 PASS card)" in body["methods"][1]["documents"]

    relaxed = await client.get("/api/v1/auth/age-assurance/status?country_code=NG")
    assert relaxed.status_code == 200
    assert relaxed.json()["required"] is False
    assert relaxed.json()["provider"] is None
    assert relaxed.json()["mode"] == "not_required"
    assert relaxed.json()["enforced"] is False
