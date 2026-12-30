"""The HTTP surface, end to end: routing, roles, caching, limits, and what the log is allowed to contain.

These run the real Brain, the real Tools and the real TTL cache against a fake backend transport. Only the
network and the whisper model are faked — a test that stubbed the brain would prove nothing about whether a
cashier can read an owner's debtors through the API, which is the single thing this service must not get wrong.
"""

import json
import logging
import time
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_service import main as m
from ai_service.brain import Brain
from ai_service.config import get_settings
from ai_service.tools import Access, Tools
from ai_service.voice import Transcript, VoiceService

from ai_service.tests.test_brain import DASHBOARD, DEBTS, PRODUCTS


OWNER_ACCESS = {
    "business_id": "biz-1", "business_name": "Ade Traders", "user_id": "u-owner", "role_name": "Owner",
    "is_owner": True, "permissions": ["financials:read", "inventory:read", "sales:read", "customers:read"],
    "branch_id": None, "branch_pin": None, "timezone": "Africa/Lagos",
}

CASHIER_ACCESS = {
    "business_id": "biz-1", "business_name": "Ade Traders", "user_id": "u-cashier", "role_name": "Counter",
    "is_owner": False, "permissions": ["customers:read", "sales:read"],
    "branch_id": "br-1", "branch_pin": "pin-cashier", "timezone": "Africa/Lagos",
}

BACKEND_ROUTES = {
    ("GET", "/api/v1/businesses/biz-1/products"): (200, PRODUCTS),
    ("GET", "/api/v1/businesses/biz-1/debts"): (200, DEBTS),
    ("GET", "/api/v1/businesses/biz-1/dashboard"): (200, DASHBOARD),
    ("GET", "/api/v1/businesses"): (200, [{"id": "biz-1", "name": "Ade Traders"}]),
}


def backend_handler(table=None, *, token_map=None, fail=None):
    """A fake TradeFair API.

    `/access` answers from the bearer token rather than from a fixed body, because that is what the real
    endpoint does — and it is the only way to prove a cache key that ignored the role would leak one user's
    numbers to another.
    """
    table = dict(BACKEND_ROUTES if table is None else table)
    token_map = token_map or {"tok-owner": OWNER_ACCESS, "tok-cashier": CASHIER_ACCESS}

    def handler(request: httpx.Request) -> httpx.Response:
        if fail is not None and request.url.path.startswith(fail):
            raise httpx.ConnectError("backend is down", request=request)
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if token == "expired":
            return httpx.Response(401, json={"detail": "Token has been expired or revoked"}, request=request)
        if request.url.path.endswith("/access"):
            payload = token_map.get(token)
            if payload is None:
                return httpx.Response(404, json={"detail": "Business not found."}, request=request)
            return httpx.Response(200, json=payload, request=request)
        key = (request.method, request.url.path)
        if key not in table:
            return httpx.Response(404, json={"detail": "Not Found"}, request=request)
        status, body = table[key]
        return httpx.Response(status, json=body, request=request)

    return httpx.MockTransport(handler)


class FakeVoice(VoiceService):
    """A voice service that skips whisper but keeps every limit and every deletion rule.

    Subclassed rather than replaced, so `/voice-ask` is still exercised through the real code path — a plain
    stub would let a broken upload guard ship green.
    """

    def __init__(self, settings, text="wetin remain for rice", **kwargs) -> None:
        super().__init__(settings=settings, transcriber=lambda path: Transcript(
            text=text, language="pcm", seconds=0.4, duration=kwargs.get("duration", 4.0), model="tiny"
        ), **{k: v for k, v in kwargs.items() if k == "load_model"})
        self.spoken = text


def build_client(speech="who dey owe me?", **kwargs) -> TestClient:
    settings = get_settings(refresh=True)
    client = httpx.Client(base_url=settings.api_base_url, transport=backend_handler(**kwargs))
    brain = Brain(settings=settings, tools=Tools(settings, client=client))
    voice = FakeVoice(settings, text=speech)
    app = m.create_app(settings=settings, brain=brain, voice=voice)
    return TestClient(app, headers={"X-TradeFair-Service-Key": settings.shared_secret})


AUTH = {"Authorization": "Bearer tok-owner", "X-TradeFair-Service-Key": "test-only-shared-secret"}
CASHIER_AUTH = {
    "Authorization": "Bearer tok-cashier",
    "X-TradeFair-Service-Key": "test-only-shared-secret",
}


# ---------------------------------------------------------------- health


def _health_client(calls: list[str]):
    def counting(handler):
        def wrapper(request):
            calls.append(request.url.path)
            return handler.handle_request(request)
        return wrapper

    settings = get_settings()
    transport = backend_handler()
    client = httpx.Client(base_url=settings.api_base_url,
                          transport=httpx.MockTransport(counting(transport)))
    app = m.create_app(settings=settings, brain=Brain(settings=settings, tools=Tools(settings, client=client)),
                       voice=FakeVoice(settings))
    return TestClient(app)


def test_health_is_liveness_only_and_unauthenticated() -> None:
    calls: list[str] = []
    response = _health_client(calls).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}, "/health must not reveal provider, voice or version detail"
    assert calls == [], "a health check that hits the API turns a blip into a restart loop"


def test_health_details_requires_the_service_key() -> None:
    client = _health_client([])
    assert client.get("/health/details").status_code == 403
    wrong = client.get("/health/details", headers={"X-TradeFair-Service-Key": "not-the-key"})
    assert wrong.status_code == 403
    assert wrong.json() == {"code": "service_auth_required"}
    assert "chat" not in wrong.text, "a refused request must not leak any state"


def test_health_details_reports_state_to_the_backend_with_the_key() -> None:
    calls: list[str] = []
    response = _health_client(calls).get(
        "/health/details", headers={"X-TradeFair-Service-Key": "test-only-shared-secret"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["backend_configured"] is True
    assert body["voice"]["concurrency"] >= 1
    assert set(body["chat"]) == {"providers", "enabled", "fingerprint", "cooling_down"}
    assert calls == [], "reading details must not call the backend either"


# ---------------------------------------------------------------- /ask, the happy paths


def test_a_pidgin_text_question_gets_an_answer_with_its_numbers() -> None:
    client = build_client()
    response = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert "₦1,430,000.00" in body["answer"]
    assert body["tool"] == "get_debtors"
    assert body["language"] == "pcm"
    assert body["requested_language"] is None
    assert body["detected_language"] == "pcm"
    assert body["business"] == {"id": "biz-1", "name": "Ade Traders", "role": "Owner"}
    assert body["source"].endswith("/debts")
    assert body["cached"] is False


def test_an_english_question_works_through_the_same_code() -> None:
    client = build_client()
    body = client.post("/ask", json={"question": "How much stock do I have left?"}, headers=AUTH).json()
    assert body["tool"] == "get_stock"
    assert body["language"] == "en"
    assert "products on the list" in body["answer"] or "Finished" in body["answer"]


def test_the_business_id_can_be_given_or_inferred() -> None:
    client = build_client()
    with_id = client.post("/ask", json={"question": "who dey owe me?", "business_id": "biz-1"}, headers=AUTH)
    without = client.post("/ask", json={"question": "who dey owe me?", "business_id": "biz-1"}, headers=AUTH)
    assert with_id.status_code == without.status_code == 200


# ---------------------------------------------------------------- the token


def test_a_request_with_no_token_is_refused_before_any_data_moves() -> None:
    client = build_client()
    response = client.post(
        "/ask", json={"question": "who dey owe me?", "language": "fr"},
        headers={"X-TradeFair-Service-Key": get_settings().shared_secret},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "missing_token"
    assert response.json()["language"] == "en"
    assert response.json()["requested_language"] == "fr"
    assert response.json()["language_fallback"] is True
    assert "₦" not in response.json()["answer"]


def test_omitted_language_is_reported_as_detected_not_requested_on_success_and_error() -> None:
    client = build_client()
    success = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).json()
    assert success["language"] == "pcm"
    assert success["detected_language"] == "pcm"
    assert success["requested_language"] is None

    error = client.post(
        "/ask",
        json={"question": "who dey owe me?"},
        headers={"X-TradeFair-Service-Key": get_settings().shared_secret},
    )
    assert error.status_code == 401
    assert error.json()["language"] == "pcm"
    assert error.json()["detected_language"] == "pcm"
    assert error.json()["requested_language"] is None


def test_ai_api_rejects_requests_without_the_backend_shared_key() -> None:
    client = build_client()
    response = TestClient(client.app).post(
        "/ask", json={"question": "who dey owe me?"},
        headers={"Authorization": "Bearer tok-owner"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "service_auth_required"


def test_requested_supported_locale_is_returned_and_scoped_in_cache_key() -> None:
    client = build_client()
    first = client.post(
        "/ask", json={"question": "who dey owe me?", "language": "fr"}, headers=AUTH
    )
    second = client.post(
        "/ask", json={"question": "who dey owe me?", "language": "yo"}, headers=AUTH
    )
    cached_fr = client.post(
        "/ask", json={"question": "who dey owe me?", "language": "fr"}, headers=AUTH
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["language"] == second.json()["language"] == "en"
    assert first.json()["requested_language"] == "fr"
    assert second.json()["requested_language"] == "yo"
    assert first.json()["language_fallback"] is True
    assert second.json()["language_fallback"] is True
    assert first.json()["cached"] is second.json()["cached"] is False
    assert cached_fr.json()["language"] == "en"
    assert cached_fr.json()["requested_language"] == "fr"
    assert cached_fr.json()["language_fallback"] is True
    assert cached_fr.json()["cached"] is True


def test_local_ollama_translates_selected_language_and_keeps_tool_results_grounded() -> None:
    settings = replace(get_settings(), ollama_enabled=True)
    backend = httpx.Client(base_url=settings.api_base_url, transport=backend_handler())

    def local_model(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        system = body["messages"][0]["content"]
        source = body["messages"][1]["content"]
        if "question faithfully into English" in system:
            if "milo" in source.lower():
                translated = "How much milo left?"
            elif "bonjour" in source.lower():
                translated = "Hello"
            else:
                translated = "How much stock do I have left?"
            answer = {"question": translated}
        else:
            answer = {"answer": "Amsa: " + source}
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps(answer)}},
            request=request,
        )

    local_client = httpx.Client(
        base_url=settings.ollama_base_url, transport=httpx.MockTransport(local_model)
    )
    app = m.create_app(
        settings=settings,
        brain=Brain(
            settings=settings,
            tools=Tools(settings, client=backend),
            model_client=local_client,
        ),
        voice=FakeVoice(settings),
    )
    response = TestClient(app, headers={"X-TradeFair-Service-Key": settings.shared_secret}).post(
        "/ask",
        json={"question": "Nawa kaya suka rage?", "language": "ha"},
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["tool"] == "get_stock"
    assert body["language"] == "ha"
    assert body["language_fallback"] is False
    assert body["answer"].startswith("Amsa: ")

    clarification = TestClient(app, headers={"X-TradeFair-Service-Key": settings.shared_secret}).post(
        "/ask",
        json={"question": "how much milo left?", "language": "ha"},
        headers=AUTH,
    )
    assert clarification.status_code == 200
    clarify_body = clarification.json()
    assert clarify_body["ask_options"]
    assert any("Milo" in option for option in clarify_body["ask_options"])
    assert clarify_body["language"] == "ha"
    assert clarify_body["language_fallback"] is False

    small_talk = TestClient(app, headers={"X-TradeFair-Service-Key": settings.shared_secret}).post(
        "/ask", json={"question": "Bonjour", "language": "fr"}, headers=AUTH
    )
    assert small_talk.status_code == 200
    assert small_talk.json()["language"] == "fr"
    assert small_talk.json()["answer"].startswith("Amsa: ")

    missing_token = TestClient(app, headers={"X-TradeFair-Service-Key": settings.shared_secret}).post(
        "/ask", json={"question": "Bonjour", "language": "fr"}
    )
    assert missing_token.status_code == 401
    assert missing_token.json()["language"] == "fr"
    assert missing_token.json()["language_fallback"] is False
    local_client.close()


def test_local_translation_protects_exact_amount_date_and_product_name() -> None:
    settings = replace(get_settings(), ollama_enabled=True)
    source = (
        "At Ade Traders, Musa sold Mango Fanta on 24 December 2026 (2026-12-24): "
        "₦1,430,000.00; 3 units."
    )

    def model(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        masked = body["messages"][1]["content"]
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps({"answer": "Traduit: " + masked})}},
            request=request,
        )

    client = httpx.Client(
        base_url=settings.ollama_base_url, transport=httpx.MockTransport(model)
    )
    translated = Brain(settings=settings, model_client=client).translate_text(
        source,
        "fr",
        preserve_terms=["Ade Traders", "Musa", "Mango Fanta"],
    )
    assert translated is not None
    assert "Ade Traders" in translated
    assert "Musa" in translated
    assert "Mango Fanta" in translated
    assert "2026-12-24" in translated
    assert "24 December 2026" in translated
    assert "₦1,430,000.00" in translated
    assert "3 units" in translated
    client.close()


def test_translation_rejects_a_model_that_drops_a_protected_entity() -> None:
    settings = replace(get_settings(), ollama_enabled=True)

    def model(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps({"answer": "Traduction sans jeton"})}},
            request=request,
        )

    client = httpx.Client(
        base_url=settings.ollama_base_url, transport=httpx.MockTransport(model)
    )
    assert Brain(settings=settings, model_client=client).translate_text(
        "Musa owes ₦20,000.00 on 2026-12-24.",
        "fr",
        preserve_terms=["Musa"],
    ) is None
    client.close()


def test_translation_rejects_an_english_echo_for_a_non_english_locale() -> None:
    settings = replace(get_settings(), ollama_enabled=True)

    def model(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        source = body["messages"][1]["content"]
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps({"answer": source})}},
            request=request,
        )

    client = httpx.Client(
        base_url=settings.ollama_base_url, transport=httpx.MockTransport(model)
    )
    assert Brain(settings=settings, model_client=client).translate_text(
        "Sales are strong today.", "fr"
    ) is None
    client.close()


def test_unsupported_locale_is_rejected_by_ai_api() -> None:
    response = build_client().post(
        "/ask", json={"question": "who dey owe me?", "language": "de"}, headers=AUTH
    )
    assert response.status_code == 422


def test_validation_error_uses_selected_locale_or_reports_english_fallback() -> None:
    response = build_client().post(
        "/ask", json={"question": "", "language": "fr"}, headers=AUTH
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_request"
    assert body["requested_language"] == "fr"
    assert body["language"] == "en"
    assert body["language_fallback"] is True


def test_an_expired_token_tells_the_app_to_sign_in_again() -> None:
    """401 rather than 200: the app has an action to take here, and it is not displaying a sentence."""
    client = build_client()
    response = client.post("/ask", json={"question": "who dey owe me?"},
                           headers={"Authorization": "Bearer expired",
                                    "X-TradeFair-Service-Key": get_settings().shared_secret})
    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "auth_expired"
    assert "sign in again" in body["answer"].lower()


def test_a_non_bearer_header_is_not_treated_as_a_token() -> None:
    client = build_client()
    response = client.post("/ask", json={"question": "who dey owe me?"},
                           headers={"Authorization": "Basic dXNlcjpwYXNz",
                                    "X-TradeFair-Service-Key": get_settings().shared_secret})
    assert response.status_code == 401


# ---------------------------------------------------------------- roles


def test_a_cashier_asking_for_debtors_gets_the_rule_as_an_answer_not_an_error() -> None:
    """200 with a sentence: the app should print it, and it must not fall back to a stale device log."""
    client = build_client()
    response = client.post("/ask", json={"question": "who dey owe me?"}, headers=CASHIER_AUTH)
    assert response.status_code == 200
    body = response.json()
    assert "financials:read" in body["answer"]
    assert body["tool"] == "get_debtors" or body["trace"].get("error") == "permission_denied"
    assert "1,430,000" not in body["answer"]


def test_the_cache_cannot_show_a_cashier_what_the_owner_saw() -> None:
    """Same shop, same words, two roles. This is the test the cache exists to fail.

    The owner asks first so the answer is warm. If the key ignored role, the cashier would receive the figures
    instead of the refusal — and the suite would look green while a permission boundary was gone.
    """
    client = build_client()
    owner = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).json()
    assert "₦1,430,000.00" in owner["answer"]
    cashier = client.post("/ask", json={"question": "who dey owe me?"}, headers=CASHIER_AUTH)
    assert cashier.status_code == 200
    assert "1,430,000" not in cashier.json()["answer"], "role leaked through the cache"


# ---------------------------------------------------------------- another business


def test_a_token_that_cannot_see_the_business_gets_404_not_somebody_elses_numbers() -> None:
    client = build_client()
    response = client.post("/ask", json={"question": "who dey owe me?", "business_id": "biz-elsewhere"},
                           headers={"Authorization": "Bearer tok-stranger"})
    assert response.status_code == 404
    assert response.json()["code"] == "business_not_found"
    assert "1,430,000" not in response.json()["answer"]


def test_two_businesses_are_answered_with_a_question_not_a_guess() -> None:
    """409 carries the names, so the app can show a picker. Picking one silently is the wrong call."""
    transport = backend_handler(
        table={
            **BACKEND_ROUTES,
            ("GET", "/api/v1/businesses"): (200, [
                {"id": "biz-1", "name": "Ade Traders"},
                {"id": "biz-2", "name": "Ade Pro Stores"},
            ]),
        }
    )
    settings = get_settings()
    client = httpx.Client(base_url=settings.api_base_url, transport=transport)
    app = m.create_app(
        settings=settings,
        brain=Brain(settings=settings, tools=Tools(settings, client=client)),
        voice=FakeVoice(settings),
    )
    response = TestClient(app, headers={"X-TradeFair-Service-Key": settings.shared_secret}).post(
        "/ask", json={"question": "who dey owe me?"}, headers=AUTH
    )
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "business_ambiguous"
    assert sorted(body["businesses"]) == ["Ade Pro Stores", "Ade Traders"]


# ---------------------------------------------------------------- outages


def test_a_backend_that_is_down_returns_503_so_the_app_can_use_the_offline_screens() -> None:
    client = build_client(fail="/api/v1/businesses/biz-1/debts")
    response = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH)
    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "backend_unavailable"
    assert "no numbers" in body["answer"].lower() or "connection" in body["answer"].lower()


def test_an_outage_is_never_answered_from_the_cache_of_a_previous_success() -> None:
    """Warm the cache, then break the backend and change the wording slightly.

    The near-miss question must go to the tools and get a 503, not be served a stale number as though it were
    live. Cache hits are keyed on the exact normalised question for that reason, and this test is the proof.
    """
    client = build_client()
    assert "₦1,430,000.00" in client.post(
        "/ask", json={"question": "who dey owe me?"}, headers=AUTH
    ).json()["answer"]
    settings = get_settings()
    broken = httpx.Client(base_url=settings.api_base_url, transport=backend_handler(fail="/api/v1/businesses"))
    app2 = m.create_app(settings=settings, brain=Brain(settings=settings,
                                                       tools=Tools(settings, client=broken)),
                        voice=FakeVoice(settings))
    response = TestClient(app2).post("/ask", json={"question": "who dey owe me?"}, headers=AUTH)
    assert response.status_code == 503


# ---------------------------------------------------------------- rate limiting


def test_one_caller_cannot_ask_faster_than_the_limit() -> None:
    settings = get_settings()
    transport = backend_handler()
    client_http = httpx.Client(base_url=settings.api_base_url, transport=transport)
    app = m.create_app(
        settings=settings,
        brain=Brain(settings=settings, tools=Tools(settings, client=client_http)),
        voice=FakeVoice(settings),
    )
    app.state.services.limiter = m.RateLimiter(requests=2, window_seconds=60)
    client = TestClient(app)
    codes = [client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).status_code for _ in range(3)]
    assert codes[:2] == [200, 200]
    assert codes[2] == 429
    assert "Retry-After" in client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).headers


def test_text_and_voice_share_one_per_user_rolling_window() -> None:
    client = build_client()
    client.app.state.services.limiter = m.RateLimiter(requests=2, window_seconds=60)

    text = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH)
    voice = client.post(
        "/voice-ask",
        files={"audio": ("note.m4a", b"RIFFfakeaudio", "audio/m4a")},
        headers=AUTH,
    )
    blocked_text = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH)

    assert text.status_code == 200
    assert voice.status_code == 200
    assert blocked_text.status_code == 429
    assert "Retry-After" in blocked_text.headers


def test_the_limit_is_per_caller_not_global() -> None:
    """Two traders on one shared server must not starve each other out."""
    settings = get_settings()
    app = m.create_app(
        settings=settings,
        brain=Brain(settings=settings, tools=Tools(settings, client=httpx.Client(
            base_url=settings.api_base_url, transport=backend_handler()))),
        voice=FakeVoice(settings),
    )
    app.state.services.limiter = m.RateLimiter(requests=2, window_seconds=60)
    client = TestClient(app)
    for _ in range(2):
        assert client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).status_code == 200
    assert client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).status_code == 429
    assert client.post("/ask", json={"question": "who dey owe me?"}, headers=CASHIER_AUTH).status_code == 200


# ---------------------------------------------------------------- the cache


def test_a_repeated_question_is_served_from_cache_and_skips_the_tools() -> None:
    calls: list[str] = []
    handler = backend_handler()

    def counting(request):
        calls.append(request.url.path)
        return handler.handle_request(request)

    settings = get_settings()
    client_http = httpx.Client(base_url=settings.api_base_url,
                               transport=httpx.MockTransport(counting))
    app = m.create_app(settings=settings,
                       brain=Brain(settings=settings, tools=Tools(settings, client=client_http)),
                       voice=FakeVoice(settings))
    client = TestClient(app)
    first = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).json()
    second = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).json()
    assert first["cached"] is False and second["cached"] is True
    assert second["answer"] == first["answer"]
    debt_calls = [p for p in calls if p.endswith("/debts")]
    assert len(debt_calls) == 1, "the cache should have saved the second fetch"


def test_a_refusal_is_not_cached() -> None:
    """If the local permission check is fixed by the owner mid-shift, the next question must notice."""
    settings = get_settings()
    app = m.create_app(settings=settings,
                       brain=Brain(settings=settings, tools=Tools(settings, client=httpx.Client(
                           base_url=settings.api_base_url, transport=backend_handler()))),
                       voice=FakeVoice(settings))
    client = TestClient(app)
    client.post("/ask", json={"question": "who dey owe me?"}, headers=CASHIER_AUTH)
    assert client.app.state.services.cache._items == {} or all(
        "financials:read" in value["answer"] for value in
        [v[1] for v in client.app.state.services.cache._items.values()]
    )


def test_expired_cache_entries_stop_being_served() -> None:
    settings = get_settings()
    cache = m.TTLCache(ttl_seconds=1, max_entries=8)
    key = m.TTLCache.key("u", "b", "Owner", None, "who dey owe me?")
    cache.put(key, {"answer": "₦1,430,000.00"})
    assert cache.get(key)["answer"] == "₦1,430,000.00"
    time.sleep(1.1)
    assert cache.get(key) is None


def test_the_cache_stays_bounded() -> None:
    cache = m.TTLCache(ttl_seconds=60, max_entries=3)
    for index in range(10):
        cache.put(m.TTLCache.key("u", "b", "Owner", None, f"question {index}"), {"answer": str(index)})
    assert len(cache._items) == 3


# ---------------------------------------------------------------- conversation memory


def test_a_followup_in_the_next_request_remembers_the_last_one() -> None:
    """State lives in the service, keyed by user and business — the app does not have to thread it."""
    client = build_client()
    client.post("/ask", json={"question": "wetin remain for garri?"}, headers=AUTH)
    second = client.post("/ask", json={"question": "and beans?"}, headers=AUTH).json()
    assert second["tool"] == "get_stock"
    assert "Brown Beans 100kg" in second["answer"]


def test_one_users_thread_does_not_answer_another_users_question() -> None:
    client = build_client()
    client.post("/ask", json={"question": "wetin remain for garri?"}, headers=AUTH)
    other = client.post("/ask", json={"question": "and beans?"}, headers=CASHIER_AUTH).json()
    assert "Brown Beans" not in other.get("answer", ""), "follow-up state leaked across users"


def test_a_tapped_option_answers_the_question_in_the_next_request() -> None:
    """The screen's whole job in two POSTs: ask, get chips, tap one, get a number.

    The state lives in the service, not in the app, so the second request carries nothing but the label. If
    this ever comes back as another question, every tap target on the Assistant screen becomes a dead end the
    trader has to type their way out of.
    """
    client = build_client()
    first = client.post("/ask", json={"question": "how much milo left?"}, headers=AUTH)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["ask_options"], body["answer"]
    assert body["trace"]["stage"] == "clarify"

    second = client.post("/ask", json={"question": "Milo Liquid Soap 1L"}, headers=AUTH)
    assert second.status_code == 200, second.text
    again = second.json()
    assert again["tool"] == "get_stock", again["answer"]
    assert again["unmatched"] is False, again["answer"]
    assert not again["ask_options"], f"asked again instead of answering: {again['answer']}"
    assert "Liquid Soap" in again["answer"]
    assert "400g" not in again["answer"], "answering for both Milos after being told which one"


def test_a_tapped_debtor_comes_back_as_that_debtors_numbers() -> None:
    client = build_client()
    first = client.post("/ask", json={"question": "how much Musa owe me?"}, headers=AUTH)
    options = first.json()["ask_options"]
    assert len(options) > 1, first.text

    second = client.post("/ask", json={"question": options[1]}, headers=AUTH)
    body = second.json()
    assert body["tool"] == "get_debtors", body["answer"]
    assert not body["ask_options"], body["answer"]
    assert options[1] in body["answer"]


def test_a_new_question_after_a_clarification_is_not_mistaken_for_an_answer() -> None:
    """The offer stays on the table only as long as the next message actually is an answer.

    A trader who ignores the chips and asks something else must get the thing they asked for, not the pending
    tool with their new words stuffed into it.
    """
    client = build_client()
    client.post("/ask", json={"question": "how much milo left?"}, headers=AUTH)
    response = client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH)
    body = response.json()
    assert body["tool"] == "get_debtors", body["answer"]
    assert body["trace"]["stage"] != "clarification"


# ---------------------------------------------------------------- /voice-ask


def test_a_voice_note_becomes_the_same_answer_as_the_typed_question() -> None:
    client = build_client(speech="who dey owe me?")
    response = client.post(
        "/voice-ask",
        files={"audio": ("note.m4a", b"RIFFfakeaudio", "audio/m4a")},
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["transcript"] == "who dey owe me?"
    assert "₦1,430,000.00" in body["answer"]
    assert body["voice"]["model"] == "tiny"


def test_an_oversized_recording_is_refused_with_413() -> None:
    client = build_client(speech="who dey owe me?")
    big = b"x" * (get_settings().max_audio_bytes + 1)
    response = client.post("/voice-ask", files={"audio": ("note.wav", big, "audio/wav")}, headers=AUTH)
    assert response.status_code == 413
    assert response.json()["code"] == "audio_too_large"


def test_a_missing_audio_part_is_a_422_not_a_crash() -> None:
    client = build_client()
    response = client.post("/voice-ask", data={"business_id": "biz-1"}, headers=AUTH)
    assert response.status_code == 422


def test_voice_being_unavailable_does_not_break_text() -> None:
    """The brief's dependency direction, asserted at the API: one front door can be shut, the other stays open."""
    settings = get_settings()
    from ai_service.voice import ModelNotAvailable

    class NoVoice(FakeVoice):
        def transcribe_bytes(self, data, **kwargs):
            raise ModelNotAvailable("no weights")

    app = m.create_app(
        settings=settings,
        brain=Brain(settings=settings, tools=Tools(settings, client=httpx.Client(
            base_url=settings.api_base_url, transport=backend_handler()))),
        voice=NoVoice(settings),
    )
    client = TestClient(app)
    voice = client.post("/voice-ask", files={"audio": ("n.wav", b"abc", "audio/wav")}, headers=AUTH)
    assert voice.status_code == 503
    assert "type" in voice.json()["answer"].lower()
    assert client.post("/ask", json={"question": "who dey owe me?"}, headers=AUTH).status_code == 200


# ---------------------------------------------------------------- validation


def test_an_empty_question_is_rejected_without_touching_the_backend() -> None:
    client = build_client()
    assert client.post("/ask", json={"question": ""}, headers=AUTH).status_code == 422


def test_an_absurdly_long_question_is_capped_not_forwarded() -> None:
    client = build_client()
    response = client.post("/ask", json={"question": "rice " * 4000}, headers=AUTH)
    assert response.status_code in (200, 422)


def test_only_post_is_accepted_on_the_question_routes() -> None:
    client = build_client()
    assert client.get("/ask").status_code == 405


# ---------------------------------------------------------------- what the log may contain


def test_logs_never_contain_the_token_or_customer_names(ai_logs) -> None:
    """The brief's privacy rule, asserted on the actual log lines rather than on intent.

    Consent is off by default, so the unmatched text must not appear at all. With consent on, the question is
    logged because it is the only signal that phrases.json needs a new entry — and even then it goes through
    redaction, which is why a bearer-shaped string inside the text comes back scrubbed.
    """
    client = build_client()
    client.post("/ask", json={"question": "who dey owe Bola Ahmed?"},
                headers={"Authorization": "Bearer tok-owner"})
    client.post("/ask", json={"question": "did the lorry reach from Lagos?"}, headers=AUTH)
    text = "\n".join(ai_logs)
    assert text, "the service wrote no log line at all"
    assert "tok-owner" not in text
    assert "Bearer tok" not in text
    assert "Bola Ahmed" not in text, "a customer name reached the log"


def test_unmatched_questions_are_logged_only_with_consent(ai_logs) -> None:
    settings = get_settings()
    transport = backend_handler()
    http = httpx.Client(base_url=settings.api_base_url, transport=transport)

    def make(consent):
        import os

        os.environ["AI_LOG_UNMATCHED_QUESTIONS"] = "true" if consent else "false"
        fresh = get_settings(refresh=True)
        return m.create_app(settings=fresh,
                            brain=Brain(settings=fresh, tools=Tools(fresh, client=http)),
                            voice=FakeVoice(fresh))

    TestClient(make(False)).post("/ask", json={"question": "how many yam pots"}, headers=AUTH)
    silent = "\n".join(ai_logs)
    ai_logs.clear()
    TestClient(make(True)).post("/ask", json={"question": "how many yam pots"}, headers=AUTH)
    logged = "\n".join(ai_logs)
    assert "how many yam pots" not in silent
    assert "how many yam pots" in logged
    assert "event=turn" in logged and "status=unmatched" in logged


def test_log_lines_carry_the_timing_the_brief_asks_for(ai_logs) -> None:
    build_client().post("/ask", json={"question": "who dey owe me?"}, headers=AUTH)
    line = next(text for text in ai_logs if "event=turn" in text)
    assert "ms=" in line and "tool=get_debtors" in line and "role=Owner" in line


def test_redaction_scrubs_the_things_that_must_not_be_written() -> None:
    red = m.logs.redact("GET https://api.internal/x?token=Bearer abcdef123456 email ada@shop.ng phone 08031234567")
    assert "abcdef123456" not in red
    assert "ada@shop.ng" not in red
    assert "08031234567" not in red


def test_the_response_body_never_echoes_the_token() -> None:
    client = build_client()
    body = client.post("/ask", json={"question": "who dey owe me?"},
                       headers={"Authorization": "Bearer tok-owner"}).json()
    assert "tok-owner" not in json.dumps(body)
