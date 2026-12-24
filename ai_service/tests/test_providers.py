"""The provider registry, the language rules, and the circuit breaker.

None of this can be exercised against the real vendors from a development box: there are no keys, and the
network is restricted. So every test here drives the router through a mocked transport and asserts on what it
sent and which entry it retired. That is the right level to test anyway — the thing that must not break is the
decision logic, not Google's uptime.

The breaker rules are worth reading as tests rather than prose, because they are the difference between
"one free tier ran out" and "the assistant is down for everybody".
"""

import asyncio
import json
import time

import httpx
import pytest

from ai_service import providers as pv


ALL_KEYS = {
    "GEMINI_API_KEY": "k-google",
    "GROQ_API_KEY": "k-groq",
    "CEREBRAS_API_KEY": "k-cerebras",
    "SAMBANOVA_API_KEY": "k-samba",
    "OPENROUTER_API_KEY": "k-openrouter",
    "REQUESTY_API_KEY": "k-requesty",
    "CHUTES_API_KEY": "k-chutes",
    "COHERE_API_KEY": "k-cohere",
    "HF_INFERENCE_API_KEY": "k-hf",
    "MISTRAL_API_KEY": "k-mistral",
    "CLOUDFLARE_AI_API_KEY": "k-cf",
    "CLOUDFLARE_ACCOUNT_ID": "acct-1",
}


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ the registry


def test_the_eleven_providers_are_wired_one_model_each() -> None:
    rows = {p["name"]: p for p in pv.PROVIDERS_CONFIG}
    assert len(rows) == 11, sorted(rows)
    assert len({p["model"] for p in pv.PROVIDERS_CONFIG}) == 11, "one model per provider"
    assert rows["google-ai-studio"]["model"] == "gemini-2.5-flash"
    assert rows["groq-cloud"]["model"] == "llama-3.3-70b-versatile"
    assert rows["cerebras-inference"]["model"] == "llama-3.3-70b"
    assert rows["sambanova-cloud"]["model"] == "Meta-Llama-3.3-70B-Instruct"
    assert rows["openrouter"]["model"] == "meta-llama/llama-3.3-70b-instruct:free"
    assert rows["requesty"]["model"] == "google/gemini-2.5-flash-lite"
    assert rows["chutes-ai"]["model"] == "deepseek-ai/DeepSeek-V3-0324"
    assert rows["cohere"]["model"] == "command-a-03-2025"
    assert rows["hugging-face"]["model"] == "Qwen/Qwen2.5-72B-Instruct"
    assert rows["mistral-ai"]["model"] == "mistral-small-latest"
    assert rows["cloudflare-workers-ai"]["model"] == "@cf/meta/llama-3.1-8b-instruct"
    capable = {n for n, r in rows.items() if r["supports_nigerian_langs"]}
    assert capable == {
        "google-ai-studio", "groq-cloud", "cerebras-inference", "sambanova-cloud", "openrouter",
        "requesty", "chutes-ai", "cohere", "hugging-face",
    }


def test_an_entry_without_a_key_is_skipped_rather_than_fatal() -> None:
    """A deployment with three keys is normal. Three rows must load, not eight failures."""
    loaded = pv.load_providers({"GROQ_API_KEY": "k", "MISTRAL_API_KEY": "k"}, include_local=False)
    assert [p.name for p in loaded] == ["groq-cloud", "mistral-ai"]


def test_every_configured_key_produces_a_live_row() -> None:
    loaded = pv.load_providers(dict(ALL_KEYS), include_local=False)
    assert len(loaded) == 11
    assert all(p.api_key and p.base_url.startswith("https://") for p in loaded)


def test_cloudflare_is_inert_until_the_account_id_exists() -> None:
    """Its URL contains the account id, so half a configuration would produce a request to `/accounts//ai`."""
    without = dict(ALL_KEYS)
    without.pop("CLOUDFLARE_ACCOUNT_ID")
    assert "cloudflare-workers-ai" not in [p.name for p in pv.load_providers(without, include_local=False)]
    assert "cloudflare-workers-ai" in [p.name for p in pv.load_providers(ALL_KEYS, include_local=False)]
    account_url = next(
        p.base_url for p in pv.load_providers(ALL_KEYS, include_local=False)
        if p.name == "cloudflare-workers-ai"
    )
    assert account_url.endswith("/accounts/acct-1/ai/v1")


def test_a_base_url_override_needs_no_code_change() -> None:
    """Several of these endpoints have moved in the past. A wrong default must be fixable from `.env`."""
    env = dict(ALL_KEYS)
    env["AI_PROVIDER_GROQ_CLOUD_BASE_URL"] = "https://groq.internal.example/v1"
    row = next(p for p in pv.load_providers(env, include_local=False) if p.name == "groq-cloud")
    assert row.base_url == "https://groq.internal.example/v1"


def test_extra_slots_extend_the_list_to_twenty_without_touching_the_table() -> None:
    env = {"GROQ_API_KEY": "k"}
    env.update({
        "AI_PROVIDER_1_NAME": "my-proxy",
        "AI_PROVIDER_1_API_KEY": "k-proxy",
        "AI_PROVIDER_1_MODEL": "some-70b",
        "AI_PROVIDER_1_BASE_URL": "https://proxy.example/v1",
        "AI_PROVIDER_1_NIGERIAN_LANGS": "true",
        "AI_PROVIDER_2_NAME": "half-configured",
        "AI_PROVIDER_2_MODEL": "x",
    })
    loaded = pv.load_providers(env, include_local=False)
    assert [p.name for p in loaded] == ["groq-cloud", "my-proxy"]
    assert pv.load_providers(env, include_local=False)[1].supports_nigerian_langs is True
    assert pv.EXTRA_PROVIDER_SLOTS == 20


def test_local_model_leads_the_list_only_when_asked_for() -> None:
    env = dict(ALL_KEYS, LM_STUDIO_BASE_URL="http://127.0.0.1:1234/v1", LM_STUDIO_MODEL="gemma-2-2b-it")
    assert pv.load_providers(env, include_local=False)[0].name == "google-ai-studio"
    first = pv.load_providers(env, include_local=True)[0]
    assert first.name == pv.LOCAL_PROVIDER_NAME and first.private is True


# ------------------------------------------------------------------ language routing


def test_nigerian_languages_never_reach_an_incapable_provider() -> None:
    rows = pv.load_providers(ALL_KEYS, include_local=False)
    for language in ("Igbo", "yoruba", "ha", "IG"):
        eligible = pv.eligible_providers(rows, language)
        assert all(p.supports_nigerian_langs for p in eligible), language
        assert {p.name for p in eligible} == {
            "google-ai-studio", "groq-cloud", "cerebras-inference", "sambanova-cloud", "openrouter",
            "requesty", "chutes-ai", "cohere", "hugging-face",
        }, language


def test_english_and_pidgin_try_the_fast_models_first_to_save_quota() -> None:
    rows = pv.load_providers(ALL_KEYS, include_local=False)
    names = [p.name for p in pv.eligible_providers(rows, "pidgin")]
    assert names[:2] == ["mistral-ai", "cloudflare-workers-ai"]
    assert names[-1] == "hugging-face"


def test_a_local_model_beats_every_cloud_entry_for_ordering() -> None:
    """It is free, it is fast on a LAN, and it is the only one that keeps the data at home."""
    env = dict(ALL_KEYS, LM_STUDIO_BASE_URL="http://127.0.0.1:1234/v1", LM_STUDIO_MODEL="gemma-2-2b-it")
    rows = pv.load_providers(env, include_local=True)
    assert pv.eligible_providers(rows, "English")[0].name == pv.LOCAL_PROVIDER_NAME


def test_a_cooled_down_provider_is_not_selected_at_all() -> None:
    rows = pv.load_providers(ALL_KEYS, include_local=False)
    rows[0].trip(60)
    assert rows[0].name not in [p.name for p in pv.eligible_providers(rows, "English")]
    assert rows[0].cooldown_remaining() > 0


def test_an_unknown_language_gets_the_capable_pool_not_the_weak_one() -> None:
    """"We did not test French on the 8B models" is not the same as "it works"."""
    rows = pv.load_providers(ALL_KEYS, include_local=False)
    assert all(p.supports_nigerian_langs for p in pv.eligible_providers(rows, "fr"))


# ------------------------------------------------------------------ the breaker


def make_router(responses, **kwargs):
    """A router whose providers all point at one mocked transport, so status codes can be scripted."""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        outcome = responses[len(calls) - 1] if len(calls) <= len(responses) else responses[-1]
        if isinstance(outcome, Exception):
            raise outcome
        status, body = outcome
        return httpx.Response(status, json=body, request=request)

    rows = pv.load_providers(ALL_KEYS, include_local=False)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    router = pv.AIRouter(rows, client=client, **kwargs)
    return router, calls


def good(text="Answer."):
    return 200, {"choices": [{"message": {"role": "assistant", "content": text}}]}


def test_the_first_answered_request_stops_the_fallback_chain() -> None:
    router, calls = make_router([good("Hello from Google")])
    done = run(router.complete([{"role": "user", "content": "hi"}], language="ig"))
    assert done.text == "Hello from Google"
    assert done.provider == "google-ai-studio"
    assert len(calls) == 1


def test_the_request_body_is_the_openai_chat_completions_contract() -> None:
    router, calls = make_router([good()])
    run(router.complete([{"role": "system", "content": "s"}, {"role": "user", "content": "q"}], language="ig"))
    request = calls[0]
    assert request.url.path.endswith("/chat/completions")
    assert request.headers["authorization"] == "Bearer k-google"
    body = json.loads(request.content)
    assert body["max_tokens"] == 300, "spec: keep replies under 200 words"
    assert body["temperature"] == 0.4, "spec: low temperature stops invented prices"
    assert body["stream"] is False
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


def test_a_429_costs_sixty_seconds_and_the_next_provider_answers() -> None:
    router, calls = make_router([(429, {"error": "rate limited"}), good("From Groq")])
    done = run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert done.provider == "groq-cloud"
    assert [n for n, _ in done.attempts] == ["google-ai-studio", "groq-cloud"]
    assert done.attempts[0][1] == "http 429"
    google = router.by_name("google-ai-studio")
    assert 55 <= google.cooldown_remaining() <= 60, google.cooldown_remaining()


def test_a_429_provider_is_skipped_without_being_called_again() -> None:
    router, calls = make_router([(429, {}), good()])
    run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert len(calls) == 2
    run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert len(calls) == 3, "the cooled-down provider must not be re-tried inside its cooldown"
    assert calls[2].headers["authorization"] == "Bearer k-groq"


@pytest.mark.parametrize("status", [402, 403])
def test_quota_exhausted_costs_a_day(status: int) -> None:
    """A spent monthly quota does not heal in a minute; asking again just burns the timeout."""
    router, _calls = make_router([(status, {}), good()])
    run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    cooled = router.by_name("google-ai-studio").cooldown_remaining()
    assert 86_395 <= cooled <= 86_400, cooled


@pytest.mark.parametrize("status", [500, 502, 503])
def test_server_errors_fail_over(status: int) -> None:
    router, calls = make_router([(status, {}), (status, {}), good("Third time")])
    done = run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert done.provider == "cerebras-inference"
    assert len(calls) == 3
    assert router.by_name("google-ai-studio").cooldown_remaining() <= pv.TRANSIENT_COOLDOWN_SECONDS


def test_a_timeout_fails_over_and_is_not_allowed_to_stack_up() -> None:
    router, calls = make_router([httpx.ConnectTimeout("slow"), good("Fast enough")])
    done = run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert done.provider == "groq-cloud"
    assert len(calls) == 2
    assert router.by_name("google-ai-studio").cooldown_remaining() > 0


def test_the_per_provider_ceiling_is_the_eight_seconds_the_spec_asks_for() -> None:
    assert pv.PROVIDER_TIMEOUT_SECONDS == 8.0


def test_a_200_with_no_content_is_not_an_answer() -> None:
    router, _calls = make_router([(200, {"choices": [{"message": {"content": ""}}]}), good("Real")])
    done = run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert done.provider == "groq-cloud"
    assert done.attempts[0][1] == "empty completion"


def test_every_provider_failing_raises_one_error_naming_what_was_tried() -> None:
    router, _calls = make_router([(503, {})], )
    router.providers = router.providers[:2]
    with pytest.raises(pv.AllProvidersUnavailable) as caught:
        run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert {name for name, _ in caught.value.attempts} == {"google-ai-studio", "groq-cloud"}


def test_a_language_no_capable_provider_can_serve_fails_locally_not_over_the_wire() -> None:
    rows = [pv.Provider("weak", "https://weak.example/v1", "k", "m", supports_nigerian_langs=False)]
    router = pv.AIRouter(rows, client=httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: pytest.fail("a provider that cannot write Igbo must not be called"))))
    with pytest.raises(pv.AllProvidersUnavailable):
        run(router.complete([{"role": "user", "content": "q"}], language="igbo"))


def test_a_key_error_is_quarantined_for_a_day_rather_than_retried_forever() -> None:
    router, _calls = make_router([(401, {}), good()])
    run(router.complete([{"role": "user", "content": "q"}], language="ig"))
    assert router.by_name("google-ai-studio").cooldown_remaining() > 80_000


# ------------------------------------------------------------------ responses and streaming


def test_content_survives_both_shapes_the_vendors_actually_return() -> None:
    assert pv.AIRouter.extract_text({"choices": [{"message": {"content": " x "}}]}) == "x"
    assert pv.AIRouter.extract_text(
        {"choices": [{"message": {"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}}]}
    ) == "a b"
    assert pv.AIRouter.extract_text({"choices": []}) == ""
    assert pv.AIRouter.extract_text({}) == ""


def test_streaming_yields_deltas_and_stops_at_done() -> None:
    sse = (
        b'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"there"}}]}\n\n'
        b"data: [DONE]\n\n"
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    rows = pv.load_providers(ALL_KEYS, include_local=False)
    router = pv.AIRouter(rows, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def collect():
        return [chunk async for chunk in router.stream([{"role": "user", "content": "q"}], language="ig")]

    assert "".join(run(collect())) == "Hello there"


def test_streaming_falls_over_before_the_first_token_only() -> None:
    bodies = [
        httpx.Response(503, json={"error": "down"}),
        httpx.Response(
            200,
            content=b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n',
            headers={"content-type": "text/event-stream"},
        ),
    ]
    index = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        response = bodies[min(index["n"], len(bodies) - 1)]
        index["n"] += 1
        return response

    rows = pv.load_providers(ALL_KEYS, include_local=False)
    router = pv.AIRouter(rows, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def collect():
        return [chunk async for chunk in router.stream([{"role": "user", "content": "q"}], language="ig")]

    assert "".join(run(collect())) == "partial"
    assert index["n"] == 2, "the broken provider was skipped, then the working one answered"


def test_breaker_state_exposes_only_names_and_wait_times() -> None:
    rows = pv.load_providers(ALL_KEYS, include_local=False)
    rows[0].trip(60)
    state = pv.breaker_state(rows)
    assert list(state) == ["google-ai-studio"]
    text = json.dumps(state)
    assert "k-google" not in text and "api.groq.com" not in text


def test_reset_breakers_is_for_tests_and_for_an_operator_who_fixed_a_key() -> None:
    rows = pv.load_providers(ALL_KEYS, include_local=False)
    rows[0].trip(pv.QUOTA_COOLDOWN_SECONDS)
    assert rows[0].available is False
    pv.AIRouter(rows).reset_breakers()
    assert rows[0].available is True and rows[0].cooldown_until == pytest.approx(0.0)


def test_the_registry_fingerprint_is_short_and_never_contains_a_key() -> None:
    fingerprint = pv.provider_fingerprint(pv.load_providers(ALL_KEYS, include_local=False))
    assert len(fingerprint) == 8
    assert "k-google" not in fingerprint and "k-groq" not in fingerprint


def test_the_client_is_built_with_the_configured_per_provider_timeout() -> None:
    """`AI_PROVIDER_TIMEOUT_SECONDS` is a real knob, so this checks the router honours it.

    The point of the eight seconds is that a stalled free tier cannot hold a trader's request open; a router
    that ignored its own setting would quietly turn the cap into a suggestion.
    """
    rows = pv.load_providers({"GROQ_API_KEY": "k"}, include_local=False)
    router = pv.AIRouter(rows, timeout_seconds=2.5)
    assert router.client().timeout.connect <= 2.5 + 1e-6
    assert router.timeout_seconds == 2.5
    assert pv.PROVIDER_TIMEOUT_SECONDS == 8.0
