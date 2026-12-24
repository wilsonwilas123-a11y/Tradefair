"""A social sign-in must never attach itself to an account whose email was not proven."""
import pytest

from app.core.config import get_settings
from app.modules.auth import service
from app.modules.auth.models import User


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(get_settings(), "GOOGLE_CLIENT_ID", "test-client")

    async def fake(_token):
        return {"provider_id": "g-1", "email": "Ada@example.com", "full_name": "Ada",
                "avatar_url": None, "email_verified": True}

    monkeypatch.setattr(service, "_verify_google_token", fake)


def _sign_in(client):
    return client.post(
        "/api/v1/auth/oauth/login",
        json={
            "provider": "google",
            "id_token": "x" * 40,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )


async def test_unverified_account_is_not_linked(client, session_factory, google):
    async with session_factory() as db:
        db.add(User(email="ada@example.com", full_name="Someone", is_email_verified=False))
        await db.commit()
    assert (await _sign_in(client)).status_code == 409


async def test_new_person_can_sign_in_twice(client, google):
    assert (await _sign_in(client)).status_code == 200
    assert (await _sign_in(client)).status_code == 200
