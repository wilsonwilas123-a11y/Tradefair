"""The marketplace chat endpoint: limits, cache, and the context the model is allowed to see.

These tests are written against a faked AI service rather than a live model, which is the only honest way to
check the parts that matter for safety: what gets sent, how often, and what may be remembered. Whether Gemma
or Llama writes a pleasing sentence in Igbo is a different question, answered by the eval script and not here.
"""

import json
import time

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.ai import context as ctx
from app.modules.ai import guards
from tests.trade_support import headers, new_business, receive, register_verified, seed_product

pytestmark = pytest.mark.asyncio


BASE = "/api/v1/businesses"  # the seller-side routes, same ones test_marketplace uses


@pytest.fixture(autouse=True)
async def _clean_state():
    await guards.reset_chat_limiters()
    guards.answer_cache.clear()
    ctx.reset_pulse_cache()
    yield
    await guards.reset_chat_limiters()
    guards.answer_cache.clear()
    ctx.reset_pulse_cache()


class FakeAI:
    """Stands where `AI_SERVICE_URL` would be, recording every request the backend made."""

    def __init__(self, *, answer="Rice is ₦50,000 at Mile 12.", status=200, body=None):
        self.calls = []
        self.answer = answer
        self.status = status
        self.body = body

    def install(self, monkeypatch):
        outer = self

        class Client:
            def __init__(self, *, base_url, timeout):
                outer.base_url = str(base_url)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return None

            async def post(self, path, *, json, headers):
                outer.calls.append({"path": path, "json": json, "headers": dict(headers)})
                payload = outer.body or {"answer": outer.answer, "provider": "google-ai-studio",
                                         "model": "gemini-2.5-flash", "latency_ms": 120}
                return httpx.Response(
                    outer.status, json=payload, request=httpx.Request("POST", f"http://ai{path}")
                )

        monkeypatch.setattr("app.modules.ai.router.httpx.AsyncClient", Client)
        monkeypatch.setattr(
            "app.core.config.get_settings",
            lambda: get_settings(),
        )
        settings = get_settings()
        settings.AI_SERVICE_URL = "http://127.0.0.1:8199"
        settings.AI_SERVICE_SHARED_SECRET = "chat-test-service-key"


async def _consent(client, auth):
    return await client.put(
        "/api/v1/me/consents/ai_assistant",
        headers=headers(auth["access_token"]),
        json={"granted": True, "version": "ai_v1"},
    )


async def _shop(client, phone, name, *, product="Rice 50kg", price=5000000, category="Grains"):
    owner = await register_verified(client, phone=phone, email=f"{phone}@e.ng", full_name=name)
    tok = owner["access_token"]
    biz = await new_business(client, tok, name)
    base = f"{BASE}/{biz['id']}"
    item = await seed_product(
        client, tok, biz["id"], name=product, price=price, cost=int(price * 0.8), category=category
    )
    await receive(client, tok, biz["id"],
                  [{"product_id": item["id"], "quantity": 20, "unit_price_minor": int(price * 0.8)}])
    await client.put(
        f"{base}/listings/{item['id']}",
        headers=headers(tok),
        json={"description": "Long grain parboiled", "min_order_quantity": 2,
              "price_tiers": [{"min_quantity": 10, "unit_price_minor": int(price * 0.9)}]},
    )
    public = await client.patch(f"{base}/storefront", headers=headers(tok), json={"is_discoverable": True})
    assert public.status_code == 200, public.text
    return owner, biz, item


# ------------------------------------------------------------------ consent and shape


async def test_chat_never_reaches_a_provider_without_consent(client, monkeypatch):
    ai = FakeAI()
    ai.install(monkeypatch)
    auth = await register_verified(
        client, phone="08038110001", email="chat-noconsent@e.ng", full_name="Not Yet"
    )
    response = await client.post(
        "/api/v1/ai/chat",
        headers=headers(auth["access_token"]),
        json={"message": "any rice deals?", "user_language": "Pidgin"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "ai_consent_required"
    assert ai.calls == [], "a trader who did not opt in must not generate a provider call"


async def test_chat_sends_the_question_the_service_language_and_a_bounded_context(client, monkeypatch):
    ai = FakeAI()
    ai.install(monkeypatch)
    auth = await register_verified(client, phone="08038110002", email="chat-happy@e.ng", full_name="Buyer")
    await _consent(client, auth)
    await _shop(client, "08038110003", "Aunty Rice Shop")

    response = await client.post(
        "/api/v1/ai/chat",
        headers=headers(auth["access_token"]),
        json={"message": "how much for rice?", "user_language": "ig"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"].startswith("Rice is")
    assert body["provider"] == "google-ai-studio"
    assert body["cached"] is False

    sent = ai.calls[0]
    assert sent["path"] == "/chat"
    assert sent["headers"]["X-TradeFair-Service-Key"] == "chat-test-service-key"
    assert sent["json"]["question"] == "how much for rice?"
    # The service receives a display name, not a bare code, because the prompt interpolates it.
    assert sent["json"]["user_language"] == "Igbo"
    assert set(sent["json"]["live_context"]) >= {"pulse", "matched_keywords", "includes_private"}
    assert "chat-test-service-key" not in response.text


async def test_chat_refuses_a_language_the_app_does_not_offer(client, monkeypatch):
    FakeAI().install(monkeypatch)
    auth = await register_verified(client, phone="08038110004", email="chat-lang@e.ng", full_name="Lang")
    await _consent(client, auth)
    response = await client.post(
        "/api/v1/ai/chat", headers=headers(auth["access_token"]),
        json={"message": "hello", "user_language": "Klingon"},
    )
    assert response.status_code == 422


# ------------------------------------------------------------------ the per-user limits


async def test_chat_allows_four_a_minute_and_then_returns_the_rate_limit_shape(client, monkeypatch):
    ai = FakeAI()
    ai.install(monkeypatch)
    auth = await register_verified(client, phone="08038110005", email="chat-limit@e.ng", full_name="Spam")
    await _consent(client, auth)
    h = headers(auth["access_token"])

    for index in range(guards.CHAT_MINUTE_LIMIT):
        # Distinct questions, so the cache cannot be the reason the first four succeed.
        ok = await client.post("/api/v1/ai/chat", headers=h, json={"message": f"who sells item {index}?"})
        assert ok.status_code == 200, ok.text

    blocked = await client.post(
        "/api/v1/ai/chat", headers=h, json={"message": "who sells item 99?"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"] == "RATE_LIMIT"
    assert blocked.json()["message"]
    assert int(blocked.headers["retry-after"]) <= guards.CHAT_MINUTE_WINDOW_SECONDS
    assert len(ai.calls) == guards.CHAT_MINUTE_LIMIT, "a refused request must not reach the provider"


async def test_the_chat_limit_is_per_user_not_global(client, monkeypatch):
    ai = FakeAI()
    ai.install(monkeypatch)
    first = await register_verified(client, phone="08038110006", email="chat-u1@e.ng", full_name="One")
    second = await register_verified(client, phone="08038110007", email="chat-u2@e.ng", full_name="Two")
    await _consent(client, first)
    await _consent(client, second)

    for index in range(guards.CHAT_MINUTE_LIMIT):
        await client.post("/api/v1/ai/chat", headers=headers(first["access_token"]),
                          json={"message": f"listing {index}?"})
    exhausted = await client.post("/api/v1/ai/chat", headers=headers(first["access_token"]),
                                  json={"message": "listing 9?"})
    assert exhausted.status_code == 429
    neighbour = await client.post("/api/v1/ai/chat", headers=headers(second["access_token"]),
                                  json={"message": "listing 9?"})
    assert neighbour.status_code == 200


async def test_the_daily_allowance_is_a_rolling_window_not_a_calendar_date(
    client, monkeypatch
):
    """The plan allowance per rolling 24 hours: no midnight, no timezone, no reset an attacker can schedule."""
    FakeAI().install(monkeypatch)
    auth = await register_verified(client, phone="08038110008", email="chat-day@e.ng", full_name="Daily")
    await _consent(client, auth)
    h = headers(auth["access_token"])

    monkeypatch.setattr(guards, "CHAT_MINUTE_LIMIT", 10_000)
    monkeypatch.setattr("app.modules.ai.router.ai_daily_limit", lambda features: 3)
    assert guards.CHAT_DAY_WINDOW_SECONDS == 86_400

    for index in range(3):
        ok = await client.post("/api/v1/ai/chat", headers=h, json={"message": f"q{index}?"})
        assert ok.status_code == 200, ok.text
    blocked = await client.post("/api/v1/ai/chat", headers=h, json={"message": "q4?"})
    assert blocked.status_code == 429
    assert blocked.json()["error"] == "RATE_LIMIT"
    assert "today" in blocked.json()["message"].lower()
    # The daily refusal arrives even though the burst budget is nowhere near full.
    assert int(blocked.headers["retry-after"]) > guards.CHAT_MINUTE_WINDOW_SECONDS


# ------------------------------------------------------------------ the cache


async def test_a_public_answer_is_cached_for_three_minutes_and_skips_the_provider(
    client, monkeypatch
):
    ai = FakeAI()
    ai.install(monkeypatch)
    auth = await register_verified(client, phone="08038110009", email="chat-cache@e.ng", full_name="Cache")
    await _consent(client, auth)
    h = headers(auth["access_token"])

    first = await client.post("/api/v1/ai/chat", headers=h, json={"message": "who sells rice?"})
    second = await client.post("/api/v1/ai/chat", headers=h, json={"message": "  Who sells Rice?  "})
    assert first.status_code == 200 and second.status_code == 200
    assert second.json()["cached"] is True
    assert len(ai.calls) == 1, "the same public question must cost one provider call, not two"
    assert guards.CHAT_CACHE_TTL_SECONDS == 180


async def test_a_cached_answer_is_not_shown_to_a_caller_who_asked_in_another_language(
    client, monkeypatch
):
    FakeAI().install(monkeypatch)
    auth = await register_verified(client, phone="08038110010", email="chat-cache2@e.ng", full_name="Two")
    await _consent(client, auth)
    h = headers(auth["access_token"])
    await client.post("/api/v1/ai/chat", headers=h, json={"message": "who sells rice?", "user_language": "en"})
    other = await client.post(
        "/api/v1/ai/chat", headers=h, json={"message": "who sells rice?", "user_language": "yo"}
    )
    assert other.status_code == 200
    assert other.json()["cached"] is False


async def test_cache_entries_expire(client, monkeypatch):
    cache = guards.AnswerCache(ttl_seconds=1)
    cache.put("k", {"answer": "x", "language": "English"})
    assert cache.get("k") is not None
    time.sleep(1.1)
    assert cache.get("k") is None


async def test_an_answer_built_on_private_rows_is_never_cached(client, monkeypatch):
    """The rule that decides whether this feature is a cache or a leak.

    A trader asks about their own takings; the reply contains their revenue. If that were stored under the
    question's hash, the next person to type the same words would be told somebody else's figures.
    """
    ai = FakeAI()
    ai.install(monkeypatch)
    owner, biz, item = await _shop(client, "08038110011", "My Own Shop")
    await _consent(client, owner)
    h = headers(owner["access_token"])

    first = await client.post("/api/v1/ai/chat", headers=h, json={"message": "how is my shop doing today?"})
    assert first.status_code == 200
    assert first.json()["cached"] is False

    sent = ai.calls[-1]["json"]["live_context"]
    assert sent["includes_private"] is True
    assert "me" in sent and sent["me"].get("my_shops")

    second = await client.post("/api/v1/ai/chat", headers=h, json={"message": "how is my shop doing today?"})
    assert second.json()["cached"] is False, "a private answer came out of the shared cache"
    assert len(ai.calls) == 2


async def test_the_cache_holds_no_more_than_it_is_allowed(monkeypatch):
    cache = guards.AnswerCache(ttl_seconds=60, max_entries=3)
    for index in range(10):
        cache.put(f"k{index}", {"answer": str(index), "language": "English"})
    assert len(cache) == 3
    assert cache.get("k0") is None and cache.get("k9") is not None


# ------------------------------------------------------------------ a provider that cannot answer


async def test_upstream_failure_becomes_a_trader_sentence_not_a_leak(client, monkeypatch):
    ai = FakeAI(status=503, body={"code": "providers_unavailable", "attempts": [{"provider": "groq", "reason": "http 429"}]})
    ai.install(monkeypatch)
    auth = await register_verified(client, phone="08038110012", email="chat-down@e.ng", full_name="Down")
    await _consent(client, auth)
    response = await client.post(
        "/api/v1/ai/chat", headers=headers(auth["access_token"]), json={"message": "who sells garri?"}
    )
    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"].lower()
    assert "chat-test-service-key" not in response.text


async def test_an_empty_answer_is_not_cached_or_pretended_to_be_fine(client, monkeypatch):
    ai = FakeAI(body={"answer": "   ", "provider": "mistral-ai"})
    ai.install(monkeypatch)
    auth = await register_verified(client, phone="08038110013", email="chat-empty@e.ng", full_name="Empty")
    await _consent(client, auth)
    response = await client.post(
        "/api/v1/ai/chat", headers=headers(auth["access_token"]), json={"message": "anything?"}
    )
    assert response.status_code == 503
    assert len(guards.answer_cache) == 0


# ------------------------------------------------------------------ the context builder


async def test_pulse_counts_are_cached_for_two_minutes(client, monkeypatch, session_factory):
    await _shop(client, "08038110014", "Pulse Shop")
    async with session_factory() as db:
        first = await ctx.marketplace_pulse(db, now=1_000.0)
        # A second call at the same instant must be served from the cache, so the answer is the same object.
        cached = await ctx.marketplace_pulse(db, now=1_001.0)
        assert cached is first or cached == first
        later = await ctx.marketplace_pulse(db, now=1_000.0 + ctx.PULSE_TTL_SECONDS + 1)
        assert later["active_listings"] == first["active_listings"]
        # The test catalogue has one shop — below the F5 small-cell floor, so
        # the count is suppressed to None rather than reported as 1.
        assert first["active_listings"] is None
        assert ctx.PULSE_TTL_SECONDS == 120


async def test_context_lists_live_products_without_exposing_stock_counts(
    client, session_factory
):
    owner, biz, item = await _shop(client, "08038110015", "Yam House", product="Yam Tubers", price=1200000)
    async with session_factory() as db:
        context = await ctx.build_live_context(db, message="who sells cheap yam tubers?", user_id=None)
    rows = context["listings"]
    assert 1 <= len(rows) <= ctx.MAX_LISTINGS
    yam = next(r for r in rows if "Yam" in r["item"])
    assert yam["price"] == "\u20a612,000.00"
    assert yam["bulk_price"] == "\u20a610,800.00", "the wholesale tier is the platform's actual promo"
    assert yam["in_stock"] in (True, False)
    assert yam["seller"] == "Yam House"
    dumped = json.dumps(context)
    # `on_hand` and cost are the two fields the listing model says never leave the seller's side.
    assert "on_hand" not in dumped and "cost" not in dumped
    assert context["includes_private"] is False


async def test_personal_context_names_the_caller_and_only_the_caller(
    client, session_factory
):
    owner, biz, item = await _shop(client, "08038110016", "Private Plantain", product="Plantain", price=900000)
    stranger = await register_verified(
        client, phone="08038110017", email="stranger@e.ng", full_name="A Total Stranger"
    )
    async with session_factory() as db:
        mine = await ctx.build_live_context(db, message="how much did I sell today?", user_id=owner["user"]["id"])
        theirs = await ctx.build_live_context(
            db, message="how much did I sell today?", user_id=stranger["user"]["id"]
        )
    assert mine["includes_private"] is True
    assert mine["me"]["my_shops"][0]["shop"] == "Private Plantain"
    assert "revenue" in mine["me"]["my_shops"][0]
    assert theirs["includes_private"] is False
    assert "me" not in theirs, "a stranger's context must not carry anybody's shop"
    assert "Private Plantain" not in json.dumps(theirs.get("me", {}))


async def test_include_private_false_keeps_the_context_cacheable(client, session_factory):
    owner, biz, item = await _shop(client, "08038110018", "Gari Gari", product="Gari", price=700000)
    async with session_factory() as db:
        public = await ctx.build_live_context(
            db, message="how is my shop doing?", user_id=owner["user"]["id"], include_private=False
        )
    assert public["includes_private"] is False
    assert "me" not in public


async def test_context_is_trimmed_to_its_budget_rather_than_truncated_mid_number(
    session_factory,
):
    """The failure this guards against is a number cut in half: `₦450` rendered as `₦4…`."""
    fat = {
        "pulse": {"active_listings": 10, "trending_today": [
            {"item": f"Product {i} with a long description", "orders": i, "units": i * 2.0} for i in range(60)
        ]},
        "listings": [
            {"item": f"Rice {i}kg", "price": f"\u20a6{1000 + i},000.00", "seller": f"Shop {i}"}
            for i in range(80)
        ],
        "me": {"my_shops": [{"shop": f"Shop {i}", "revenue": "\u20a61,000.00"} for i in range(20)]},
        "includes_private": True,
    }
    trimmed = ctx.trim_context(fat)
    assert len(json.dumps(trimmed, ensure_ascii=False)) <= ctx.CONTEXT_CHAR_BUDGET
    if "listings" in trimmed:
        for row in trimmed["listings"]:
            assert not row["price"].endswith("…")
            assert "\u20a6" in row["price"]


async def test_keyword_extraction_drops_the_words_that_are_not_products():
    assert ctx.extract_keywords("do you have cheap red oil near me?")[:1] == ["red oil"]
    assert ctx.extract_keywords("") == []
    assert all(k not in ctx.extract_keywords("what is the price of rice") for k in ("price", "what", "the"))


async def test_naira_formats_minor_units_with_the_currency_attached():
    assert ctx.naira(0) == "\u20a60.00"
    assert ctx.naira(4500000) == "\u20a645,000.00"
    assert ctx.naira(None) == "\u20a60.00"
