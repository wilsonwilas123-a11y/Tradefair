import httpx
from fastapi.testclient import TestClient

from ai_service import main as m
from ai_service.tests.test_main import AUTH, build_client


def test_ui_translation_uses_configured_lm_studio_and_user_message_only(monkeypatch) -> None:
    observed = {}
    translated = {"save": "Enregistrer"}

    class FakeAsyncClient:
        def __init__(self, *, base_url, timeout):
            observed["base_url"] = base_url

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, path, *, json):
            observed.update(path=path, request=json)
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"save":"Enregistrer"}'}}]},
                request=httpx.Request("POST", f"http://lm-studio{path}"),
            )

    monkeypatch.setattr("ai_service.ui_translation.httpx.AsyncClient", FakeAsyncClient)
    client = build_client()
    response = client.post(
        "/translate-ui",
        json={"target_locale": "fr", "texts": {"save": "Save"}},
        headers=AUTH,
    )

    assert response.status_code == 200
    assert response.json() == {"translations": translated}
    assert observed["base_url"] == "http://127.0.0.1:1234/v1"
    assert observed["path"] == "/chat/completions"
    assert observed["request"]["model"] == "gemma-2-2b-it"
    assert observed["request"]["messages"][0]["role"] == "user"
    assert len(observed["request"]["messages"]) == 1


def test_ui_translation_requires_private_service_key() -> None:
    client = build_client()
    response = client.post(
        "/translate-ui",
        json={"target_locale": "fr", "texts": {"save": "Save"}},
        headers={"X-TradeFair-Service-Key": "not-the-service-key"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "service_auth_required"


def test_ui_translation_rejects_bad_model_output(monkeypatch) -> None:
    class FakeAsyncClient:
        def __init__(self, *, base_url, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, path, *, json):
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"other":"Wrong key"}'}}]},
                request=httpx.Request("POST", f"http://lm-studio{path}"),
            )

    monkeypatch.setattr("ai_service.ui_translation.httpx.AsyncClient", FakeAsyncClient)
    response = build_client().post(
        "/translate-ui",
        json={"target_locale": "fr", "texts": {"save": "Save"}},
        headers=AUTH,
    )

    assert response.status_code == 502
    assert response.json()["code"] == "translation_model_invalid_response"
