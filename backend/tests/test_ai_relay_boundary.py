"""AI Stage 5 fixes F1+F2: the relay trust boundary.

F1 - /ai/ask and /ai/voice-ask used to forward the caller's live session
JWT to the external AI service. They now forward a 2-minute
audience-locked relay token that our own API rejects everywhere.
F2 - a caller-claimed business_id on the relays is entitlement-checked
server-side before anything is forwarded (unknown business and
non-member are indistinguishable).
"""

import uuid

import httpx
import pytest

from app.core.config import get_settings
from tests.trade_support import headers, new_business, register_verified

pytestmark = pytest.mark.asyncio


class _FakeUpstream:
    def __init__(self):
        self.calls: list[dict] = []

    def install(self, monkeypatch):
        outer = self

        class Client:
            def __init__(self, *, base_url=None, timeout=None):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return None

            async def post(self, path, *, json=None, headers=None, files=None, data=None):
                outer.calls.append({"path": path, "json": json,
                                    "headers": dict(headers or {}),
                                    "files": files, "data": data})
                return httpx.Response(200, json={"answer": "ok"},
                                      request=httpx.Request("POST", f"http://ai{path}"))

        monkeypatch.setattr("app.modules.ai.router.httpx.AsyncClient", Client)


def _enable_service(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "AI_SERVICE_URL", "http://127.0.0.1:8100")
    monkeypatch.setattr(settings, "AI_SERVICE_SHARED_SECRET", "relay-boundary-secret")


async def _ready_user(client, phone: str, email: str) -> dict:
    auth = await register_verified(client, phone=phone, email=email)
    h = headers(auth["access_token"])
    assert (await client.put("/api/v1/me/consents/ai_assistant", headers=h,
                             json={"granted": True, "version": "ai_v1"})).status_code == 200
    assert (await client.put("/api/v1/ai/settings", headers=h,
                             json={"assistant_name": "Ayo", "language": "en"})).status_code == 200
    return auth


async def test_relay_token_cannot_authenticate_to_our_api(client, monkeypatch) -> None:
    _enable_service(monkeypatch)
    fake = _FakeUpstream()
    fake.install(monkeypatch)
    auth = await _ready_user(client, "08038092001", "relay-token@e.ng")
    h = headers(auth["access_token"])

    resp = await client.post("/api/v1/ai/ask", headers=h, json={"question": "How are sales?"})
    assert resp.status_code == 200, resp.text
    relay_auth = fake.calls[0]["headers"]["Authorization"]
    assert relay_auth != f"Bearer {auth['access_token']}"

    # The forwarded credential is worthless against our own API.
    me = await client.get("/api/v1/auth/me",
                          headers={"Authorization": relay_auth})
    assert me.status_code == 401, me.text


async def test_ask_business_id_requires_membership(client, monkeypatch) -> None:
    _enable_service(monkeypatch)
    fake = _FakeUpstream()
    fake.install(monkeypatch)
    auth = await _ready_user(client, "08038092002", "relay-biz@e.ng")
    h = headers(auth["access_token"])

    # Someone else's (or a nonexistent) business: refused before forwarding.
    refused = await client.post(
        "/api/v1/ai/ask", headers=h,
        json={"question": "How are sales?", "business_id": str(uuid.uuid4())})
    assert refused.status_code == 403, refused.text
    assert refused.json()["detail"]["code"] == "ai_business_forbidden"
    assert fake.calls == []

    # The caller's own business: entitled, forwarded as before.
    biz = await new_business(client, auth["access_token"], "Relay Biz")
    ok = await client.post(
        "/api/v1/ai/ask", headers=h,
        json={"question": "How are sales?", "business_id": biz["id"]})
    assert ok.status_code == 200, ok.text
    assert fake.calls[0]["json"]["business_id"] == biz["id"]


async def test_voice_business_id_requires_membership(client, monkeypatch) -> None:
    _enable_service(monkeypatch)
    fake = _FakeUpstream()
    fake.install(monkeypatch)
    auth = await _ready_user(client, "08038092003", "relay-voice-biz@e.ng")
    h = headers(auth["access_token"])
    upload = {"audio": ("q.m4a", b"fake-m4a-bytes", "audio/mp4")}

    refused = await client.post(
        "/api/v1/ai/voice-ask", headers=h, files=upload,
        data={"business_id": str(uuid.uuid4())})
    assert refused.status_code == 403, refused.text
    assert refused.json()["detail"]["code"] == "ai_business_forbidden"
    assert fake.calls == []  # audio never left the building

    biz = await new_business(client, auth["access_token"], "Voice Biz")
    ok = await client.post(
        "/api/v1/ai/voice-ask", headers=h, files=upload,
        data={"business_id": biz["id"]})
    assert ok.status_code == 200, ok.text
    assert fake.calls[0]["data"]["business_id"] == biz["id"]
    # And the voice leg forwards the relay token, not the session JWT.
    assert fake.calls[0]["headers"]["Authorization"] != f"Bearer {auth['access_token']}"
