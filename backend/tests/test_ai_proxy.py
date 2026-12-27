import httpx
import jwt
import pytest

from app.core.config import get_settings
from tests.trade_support import headers, register_verified


async def _grant_ai_consent(client, auth):
    return await client.put(
        "/api/v1/me/consents/ai_assistant",
        headers=headers(auth["access_token"]),
        json={"granted": True, "version": "ai_v1"},
    )


async def _set_ai_preferences(client, auth, *, name="Ayo", language="fr"):
    return await client.put(
        "/api/v1/ai/settings",
        headers=headers(auth["access_token"]),
        json={"assistant_name": name, "language": language},
    )


@pytest.mark.asyncio
async def test_ai_proxy_relays_auth_language_and_private_key_without_returning_key(client, monkeypatch):
    settings = get_settings()
    settings.AI_SERVICE_URL = "http://127.0.0.1:8100"
    settings.AI_SERVICE_SHARED_SECRET = "backend-only-test-secret"
    observed = {}

    class FakeAsyncClient:
        def __init__(self, *, base_url, timeout):
            observed["base_url"] = str(base_url)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, path, *, json, headers):
            observed.update(path=path, json=json, headers=headers)
            return httpx.Response(
                200,
                json={"answer": "Bonjour", "language": "fr"},
                request=httpx.Request("POST", "http://127.0.0.1:8100/ask"),
            )

    monkeypatch.setattr("app.modules.ai.router.httpx.AsyncClient", FakeAsyncClient)
    auth = await register_verified(
        client, phone="08038009901", email="ai-proxy@example.com", full_name="AI Proxy"
    )
    assert (await _grant_ai_consent(client, auth)).status_code == 200
    assert (await _set_ai_preferences(client, auth)).status_code == 200
    response = await client.post(
        "/api/v1/ai/ask",
        headers=headers(auth["access_token"]),
        json={"question": "Combien de ventes?", "language": "fr"},
    )

    assert response.status_code == 200
    assert response.json() == {"answer": "Bonjour", "language": "fr"}
    assert observed["base_url"] == "http://127.0.0.1:8100"
    assert observed["path"] == "/ask"
    assert observed["json"]["language"] == "fr"
    assert observed["headers"]["Accept-Language"] == "fr"
    relay = observed["headers"]["Authorization"]
    assert relay != f"Bearer {auth['access_token']}"  # F1: never the session JWT
    claims = jwt.decode(relay[7:], options={"verify_signature": False})
    assert claims["type"] == "ai_relay" and claims["aud"] == "tradefair-ai"
    assert claims["sub"] == auth["user"]["id"] and claims["sid"] == auth["session_id"]
    assert claims["exp"] - claims["iat"] == 120
    assert observed["headers"]["X-TradeFair-Service-Key"] == "backend-only-test-secret"
    assert "backend-only-test-secret" not in response.text


@pytest.mark.asyncio
async def test_ai_ask_is_blocked_until_consent_and_setup_then_uses_saved_language(client, monkeypatch):
    settings = get_settings()
    settings.AI_SERVICE_URL = "http://127.0.0.1:8100"
    settings.AI_SERVICE_SHARED_SECRET = "backend-only-test-secret"
    calls = []

    class FakeAsyncClient:
        def __init__(self, *, base_url, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, path, *, json, headers):
            calls.append((json, headers))
            return httpx.Response(200, json={"answer": "Ẹ káàbọ̀"}, request=httpx.Request("POST", "http://ai/ask"))

    monkeypatch.setattr("app.modules.ai.router.httpx.AsyncClient", FakeAsyncClient)
    auth = await register_verified(
        client, phone="08038009903", email="ai-opt-in@example.com", full_name="Opt In"
    )
    auth_headers = headers(auth["access_token"])
    no_consent = await client.post(
        "/api/v1/ai/ask", headers=auth_headers, json={"question": "How are sales?", "language": "en"}
    )
    assert no_consent.status_code == 403
    assert no_consent.json()["detail"]["code"] == "ai_consent_required"
    assert calls == []

    granted = await _grant_ai_consent(client, auth)
    assert granted.status_code == 200
    needs_setup = await client.post(
        "/api/v1/ai/ask", headers=auth_headers, json={"question": "How are sales?", "language": "en"}
    )
    assert needs_setup.status_code == 409
    assert needs_setup.json()["detail"]["code"] == "ai_setup_required"
    assert calls == []

    saved = await _set_ai_preferences(client, auth, name="  Ayo  ", language="yo")
    assert saved.status_code == 200
    assert saved.json()["assistant_name"] == "Ayo"
    assert saved.json()["enabled"] is True
    answered = await client.post(
        "/api/v1/ai/ask", headers=auth_headers, json={"question": "How are sales?", "language": "en"}
    )
    assert answered.status_code == 200
    assert calls[0][0]["language"] == "yo"
    assert calls[0][1]["Accept-Language"] == "yo"
    assert "assistant_name" not in calls[0][0]
    assert "X-TradeFair-Service-Key" not in answered.text

    revoked = await client.put(
        "/api/v1/me/consents/ai_assistant",
        headers=auth_headers,
        json={"granted": False, "version": "ai_v1"},
    )
    assert revoked.status_code == 200
    blocked_after_revoke = await client.post(
        "/api/v1/ai/ask", headers=auth_headers, json={"question": "How are sales?"}
    )
    assert blocked_after_revoke.status_code == 403
    assert blocked_after_revoke.json()["detail"]["code"] == "ai_consent_required"
    assert len(calls) == 1
    current = (await client.get("/api/v1/ai/settings", headers=auth_headers)).json()
    assert current["enabled"] is False
    assert current["consent"]["granted"] is False


@pytest.mark.asyncio
async def test_ai_settings_require_consent_and_validate_trimmed_name(client):
    auth = await register_verified(
        client, phone="08038009904", email="ai-settings@example.com", full_name="Settings"
    )
    h = headers(auth["access_token"])
    before_consent = await client.put(
        "/api/v1/ai/settings", headers=h, json={"assistant_name": "Ayo", "language": "en"}
    )
    assert before_consent.status_code == 403
    assert before_consent.json()["detail"]["code"] == "ai_consent_required"
    await _grant_ai_consent(client, auth)
    assert (await client.put(
        "/api/v1/ai/settings", headers=h, json={"assistant_name": "   ", "language": "en"}
    )).status_code == 422
    assert (await client.put(
        "/api/v1/ai/settings", headers=h, json={"assistant_name": "A" * 33, "language": "en"}
    )).status_code == 422
    initial = (await client.get("/api/v1/ai/settings", headers=h)).json()
    assert initial == {
        "enabled": False,
        "assistant_name": None,
        "language": None,
        "setup_complete": False,
        "consent": {
            "granted": True,
            "version": "ai_v1",
            "decided_at": initial["consent"]["decided_at"],
        },
    }


@pytest.mark.asyncio
async def test_ai_proxy_rejects_unsupported_language(client):
    auth = await register_verified(
        client, phone="08038009902", email="ai-proxy-invalid-locale@example.com", full_name="Locale User"
    )
    response = await client.post(
        "/api/v1/ai/ask",
        headers=headers(auth["access_token"]),
        json={"question": "How are sales?", "language": "de"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_ui_translation_proxy_requires_a_session(client, monkeypatch):
    """An anonymous door into a model is a paid-for door into a model.

    The route existed without a `get_current_user` dependency, so nothing in the suite could notice it losing
    that gate — this test is the notice.
    """
    settings = get_settings()
    settings.AI_SERVICE_URL = "http://127.0.0.1:8100"
    settings.AI_SERVICE_SHARED_SECRET = "backend-only-test-secret"
    calls = []

    class FakeAsyncClient:
        def __init__(self, *, base_url, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, path, *, json, headers=None):
            calls.append(path)
            return httpx.Response(200, json={"translations": {}}, request=httpx.Request("POST", "http://ai/x"))

    monkeypatch.setattr("app.modules.ai.router.httpx.AsyncClient", FakeAsyncClient)

    anonymous = await client.post("/api/v1/ai/ui-translations", json={
        "target_locale": "fr", "texts": {"save": "Save"},
    })
    assert anonymous.status_code == 401, anonymous.text
    assert calls == [], "the provider was called on behalf of an anonymous caller"

    auth = await register_verified(
        client, phone="08038009911", email="ai-ui-auth@e.ng", full_name="Catalog Editor"
    )
    ok = await client.post(
        "/api/v1/ai/ui-translations",
        headers=headers(auth["access_token"]),
        json={"target_locale": "fr", "texts": {"save": "Save"}},
    )
    assert ok.status_code == 200, ok.text
    assert calls == ["/translate-ui"]


@pytest.mark.asyncio
async def test_ai_voice_ask_relays_recording_behind_same_gates(client, monkeypatch):
    """Voice is a question with a louder voice: same consent/setup gate, same private-key relay.

    The recording itself is never stored by this app — the fake upstream just proves the bytes, the
    saved language and both keys crossed the proxy, and that nothing reached it before consent+setup.
    """
    settings = get_settings()
    settings.AI_SERVICE_URL = "http://127.0.0.1:8100"
    settings.AI_SERVICE_SHARED_SECRET = "backend-only-test-secret"
    observed = {}

    class FakeAsyncClient:
        def __init__(self, *, base_url, timeout):
            observed["base_url"] = str(base_url)
            observed["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, path, *, files, data, headers):
            observed.update(path=path, files=files, data=data, headers=headers)
            return httpx.Response(
                200,
                json={"answer": "Ẹ káàbọ̀", "transcript": "who dey owe me?", "language": "yo"},
                request=httpx.Request("POST", "http://127.0.0.1:8100/voice-ask"),
            )

    monkeypatch.setattr("app.modules.ai.router.httpx.AsyncClient", FakeAsyncClient)
    auth = await register_verified(
        client, phone="08038009912", email="ai-voice@example.com", full_name="Voice Trader"
    )
    auth_headers = headers(auth["access_token"])
    upload = {"audio": ("question.m4a", b"fake-m4a-bytes", "audio/mp4")}

    blocked = await client.post("/api/v1/ai/voice-ask", headers=auth_headers, files=upload)
    assert blocked.status_code == 403, blocked.text
    assert observed == {}, "audio reached the AI service before consent was granted"

    assert (await _grant_ai_consent(client, auth)).status_code == 200
    needs_setup = await client.post("/api/v1/ai/voice-ask", headers=auth_headers, files=upload)
    assert needs_setup.status_code == 409, needs_setup.text
    assert observed == {}, "audio reached the AI service before setup was completed"

    assert (await _set_ai_preferences(client, auth, name="Ayo", language="yo")).status_code == 200
    response = await client.post(
        "/api/v1/ai/voice-ask",
        headers=auth_headers,
        files=upload,
    )
    assert response.status_code == 200, response.text
    assert response.json()["transcript"] == "who dey owe me?"
    assert observed["path"] == "/voice-ask"
    assert observed["data"] == {"language": "yo"}
    filename, body, content_type = observed["files"]["audio"]
    assert filename == "question.m4a"
    assert body == b"fake-m4a-bytes"
    assert content_type == "audio/mp4"
    relay = observed["headers"]["Authorization"]
    assert relay != f"Bearer {auth['access_token']}"  # F1: never the session JWT
    claims = jwt.decode(relay[7:], options={"verify_signature": False})
    assert claims["type"] == "ai_relay" and claims["sub"] == auth["user"]["id"]
    assert observed["headers"]["X-TradeFair-Service-Key"] == "backend-only-test-secret"
    assert "backend-only-test-secret" not in response.text
