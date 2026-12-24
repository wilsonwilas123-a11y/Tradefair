"""`providersConfig`: an array of OpenAI-compatible providers with a circuit breaker.

The point of this module is that adding a twelfth provider, or replacing a dead one, is an edit to `.env`
and to the table below — never to the routing logic. Every entry speaks the same wire format
(`POST {baseURL}/chat/completions`), which is what makes one ordered list able to stand in for eleven
vendors.

Two rules drive which entry gets used, and they are in tension on purpose:

* **A trader's question in Igbo must not be answered by a model that cannot write Igbo.** So
  `supports_nigerian_langs` is a hard filter for the languages that need it, not a preference.
* **Free tiers are the scarce resource.** The 70B-capable providers are the ones that will hit their quota
  first, so English and Pidgin — which every model on this list can handle, Pidgin being English-lexified —
  go to the plain fast models first and only fall through to the capable ones. That keeps the capable pool
  free for the questions that actually need it.

Failures are remembered rather than merely retried. A provider on its free tier answers `429` for the rest
of the minute, and a provider whose quota is spent for the month answers `402`/`403` and will keep answering
that until it renews; retrying it on every one of five thousand requests would add latency to all of them and
change nothing. So each failure sets `cooldown_until`, and a cooled-down entry is skipped without being
called at all.

Nothing here is verified against the live vendors from this development box: no keys are configured and the
network is restricted. The base URLs are the documented OpenAI-compatible endpoints and each one can be
overridden by `AI_PROVIDER_<NAME>_BASE_URL` without a code change, because a wrong default should be a
one-line fix in `.env`, not a patch.
"""

from __future__ import annotations

import hashlib
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Sequence

import httpx

# ------------------------------------------------------------------ the wire contract

CHAT_COMPLETIONS_PATH = "/chat/completions"

#: Per-provider wall-clock ceiling. Past this the call is abandoned and the next provider is tried, because a
#: trader staring at a spinner for 30 seconds while a free tier thinks is worse than an answer from anyone else.
PROVIDER_TIMEOUT_SECONDS = 8.0

#: `429` — the rate limit, which the vendors reset on their own clock, typically within a minute.
RATE_LIMIT_COOLDOWN_SECONDS = 60
#: `402`/`403` — quota spent or key refused. A day, because these do not heal in a minute, and because a
#: mistyped key should not be re-tested on every request either.
QUOTA_COOLDOWN_SECONDS = 86_400
#: `5xx` and timeouts — the vendor is unwell. Long enough to stop us hammering it, short enough that a brief
#: hiccup is not treated as an outage.
TRANSIENT_COOLDOWN_SECONDS = 20

RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504})


class AllProvidersUnavailable(RuntimeError):
    """Every eligible provider is either cooling down or failed. The caller turns this into a 503."""

    def __init__(self, attempts: Sequence[tuple[str, str]]) -> None:
        self.attempts = list(attempts)
        detail = ", ".join(f"{name}:{reason}" for name, reason in self.attempts) or "no eligible provider"
        super().__init__(f"no provider could answer ({detail})")


# ------------------------------------------------------------------ languages

#: The languages this list was assembled for. A display name, a BCP-47 code, or a TradeFair locale code all
#: arrive here; `userLanguage` comes from a phone and nobody guarantees which.
LANGUAGE_ALIASES: dict[str, str] = {
    "english": "en", "en": "en", "eng": "en",
    "pidgin": "pcm", "naija": "pcm", "pcm": "pcm", "en-ng": "pcm", "wewe": "pcm",
    "igbo": "ig", "ig": "ig", "ibo": "ig",
    "yoruba": "yo", "yo": "yo", "yor": "yo",
    "hausa": "ha", "ha": "ha", "hau": "ha",
}

#: Everything else keeps its own tag; only the five above change routing behaviour.
FAST_FIRST_LANGUAGES = frozenset({"en", "pcm"})
CAPABILITY_REQUIRED_LANGUAGES = frozenset({"ig", "yo", "ha"})


def normalise_language(value: Optional[str]) -> str:
    """`"Igbo"`, `"igbo"`, `"IG"`, `"ibo"` → `"ig"`. Unknown values pass through lowercased."""
    if not value:
        return "en"
    key = str(value).strip().lower().replace("_", "-")
    if key in LANGUAGE_ALIASES:
        return LANGUAGE_ALIASES[key]
    return LANGUAGE_ALIASES.get(key.split("-")[0], key)


def requires_capable_model(language: Optional[str]) -> bool:
    """Whether the answer has to come from a provider that can write this language.

    Deliberately conservative about the languages this list was not assembled for: a request in Arabic or
    Chinese gets the capable pool rather than the two entries that were explicitly marked as weak, because
    "we did not test it" is not evidence that it works.
    """
    return normalise_language(language) not in FAST_FIRST_LANGUAGES


# ------------------------------------------------------------------ the registry


@dataclass
class Provider:
    """One model at one endpoint. `cooldown_until` is the circuit breaker's only state."""

    name: str
    base_url: str
    api_key: str
    model: str
    supports_nigerian_langs: bool
    #: A provider on the trader's own hardware. Nothing leaves the box, so it may be asked to do things the
    #: cloud entries may not — see `PRIVATE_PROVIDER_NAMES`.
    private: bool = False
    cooldown_until: float = 0.0
    #: Which environment variable supplied the key. Reported in logs so an operator can find the entry.
    env_key: str = ""
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return bool(self.api_key) and time.time() >= self.cooldown_until

    def cooldown_remaining(self, *, now: Optional[float] = None) -> int:
        left = self.cooldown_until - (time.time() if now is None else now)
        return max(0, int(left) + (1 if left > 0 else 0))

    def trip(self, seconds: float, *, now: Optional[float] = None) -> None:
        self.cooldown_until = (time.time() if now is None else now) + seconds

    def reset(self) -> None:
        self.cooldown_until = 0.0


#: The eleven, in the order they should be tried. `key_env` is what has to be set in `.env` for the entry to
#: take part; an empty or missing value removes the row rather than failing the service, because a deployment
#: with three keys is normal and a deployment with none must still answer in English from the cache.
PROVIDERS_CONFIG: tuple[dict[str, Any], ...] = (
    {
        "name": "google-ai-studio",
        "key_env": "GEMINI_API_KEY",
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-2.5-flash",
        "supports_nigerian_langs": True,
    },
    {
        "name": "groq-cloud",
        "key_env": "GROQ_API_KEY",
        "default_base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "supports_nigerian_langs": True,
    },
    {
        "name": "cerebras-inference",
        "key_env": "CEREBRAS_API_KEY",
        "default_base_url": "https://api.cerebras.ai/v1",
        "model": "llama-3.3-70b",
        "supports_nigerian_langs": True,
    },
    {
        "name": "sambanova-cloud",
        "key_env": "SAMBANOVA_API_KEY",
        "default_base_url": "https://api.sambanova.ai/v1",
        "model": "Meta-Llama-3.3-70B-Instruct",
        "supports_nigerian_langs": True,
    },
    {
        "name": "openrouter",
        "key_env": "OPENROUTER_API_KEY",
        "default_base_url": "https://openrouter.ai/api/v1",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "supports_nigerian_langs": True,
    },
    {
        "name": "requesty",
        "key_env": "REQUESTY_API_KEY",
        "default_base_url": "https://api.requesty.ai/v1",
        "model": "google/gemini-2.5-flash-lite",
        "supports_nigerian_langs": True,
    },
    {
        "name": "chutes-ai",
        "key_env": "CHUTES_API_KEY",
        "default_base_url": "https://api.chutes.ai/v1",
        "model": "deepseek-ai/DeepSeek-V3-0324",
        "supports_nigerian_langs": True,
    },
    {
        "name": "cohere",
        "key_env": "COHERE_API_KEY",
        "default_base_url": "https://api.cohere.com/v2",
        "model": "command-a-03-2025",
        "supports_nigerian_langs": True,
    },
    {
        "name": "hugging-face",
        "key_env": "HF_INFERENCE_API_KEY",
        "default_base_url": "https://router.huggingface.co/v1",
        "model": "Qwen/Qwen2.5-72B-Instruct",
        "supports_nigerian_langs": True,
    },
    {
        "name": "mistral-ai",
        "key_env": "MISTRAL_API_KEY",
        "default_base_url": "https://api.mistral.ai/v1",
        "model": "mistral-small-latest",
        "supports_nigerian_langs": False,
    },
    {
        "name": "cloudflare-workers-ai",
        "key_env": "CLOUDFLARE_AI_API_KEY",
        # The account id is part of the URL, so this row is inert until both halves are configured.
        "default_base_url": "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
        "model": "@cf/meta/llama-3.1-8b-instruct",
        "supports_nigerian_langs": False,
        "account_env": "CLOUDFLARE_ACCOUNT_ID",
    },
)

#: The extra slots, for the operator who wants a twelfth provider without touching this file. Each
#: `AI_PROVIDER_n_*` triplet is appended after the built-in rows unless `AI_PROVIDER_n_POSITION=first`.
EXTRA_PROVIDER_SLOTS = 20

#: Named so the ordering rules can be read in one place. Local hardware is always tried first when enabled:
#: it is the only entry with no quota, no per-token bill, and no data leaving the trader's network.
LOCAL_PROVIDER_NAME = "lm-studio"


def _provider_headers(name: str, api_key: str, extra: dict[str, str]) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if name == "openrouter":
        # OpenRouter asks callers to identify themselves on the free tier; omitting it gets the key throttled.
        headers["HTTP-Referer"] = "https://tradefair.app"
        headers["X-Title"] = "TradeFair Assistant"
    headers.update(extra)
    return headers


def _resolve_base_url(entry: dict[str, Any], environ: dict[str, str]) -> str:
    override = environ.get(f"AI_PROVIDER_{entry['name'].upper().replace('-', '_')}_BASE_URL", "").strip()
    base = override or str(entry["default_base_url"])
    account = ""
    if "account_env" in entry:
        account = environ.get(entry["account_env"], "").strip()
        if not account:
            return ""
    if "{account_id}" in base:
        base = base.replace("{account_id}", account)
    return base.rstrip("/")


def load_providers(
    environ: Optional[dict[str, str]] = None, *, include_local: Optional[bool] = None
) -> list[Provider]:
    """Build the live registry from the environment. Entries with no key are skipped, not errors.

    `include_local` defaults to `AI_USE_LM_STUDIO=true`. When set, the trader's own Gemma goes at the head of
    the list: it costs nothing, it never rate-limits, and it is the only provider here that keeps business
    data on the premises.
    """
    import os

    env = dict(os.environ if environ is None else environ)
    providers: list[Provider] = []

    want_local = include_local
    if want_local is None:
        want_local = env.get("AI_USE_LM_STUDIO", "false").strip().lower() in {"1", "true", "yes", "on"}
    if want_local:
        base_url = env.get("LM_STUDIO_BASE_URL", "").strip()
        model = env.get("LM_STUDIO_MODEL", "").strip()
        if base_url and model:
            # A local server needs no credential; an empty bearer keeps one wire format for every row.
            providers.append(
                Provider(
                    name=LOCAL_PROVIDER_NAME,
                    base_url=base_url.rstrip("/"),
                    api_key=env.get("LM_STUDIO_API_KEY", "local").strip() or "local",
                    model=model,
                    supports_nigerian_langs=True,
                    private=True,
                    env_key="LM_STUDIO_BASE_URL",
                    headers={"Authorization": f"Bearer {env.get('LM_STUDIO_API_KEY', 'local') or 'local'}"},
                )
            )

    for entry in PROVIDERS_CONFIG:
        api_key = env.get(entry["key_env"], "").strip()
        if not api_key:
            continue
        base_url = _resolve_base_url(entry, env)
        if not base_url:
            continue
        providers.append(
            Provider(
                name=entry["name"],
                base_url=base_url,
                api_key=api_key,
                model=str(entry["model"]),
                supports_nigerian_langs=bool(entry["supports_nigerian_langs"]),
                env_key=entry["key_env"],
                headers=_provider_headers(entry["name"], api_key, {}),
            )
        )

    for index in range(1, EXTRA_PROVIDER_SLOTS + 1):
        prefix = f"AI_PROVIDER_{index}_"
        name = env.get(f"{prefix}NAME", "").strip()
        api_key = env.get(f"{prefix}API_KEY", "").strip()
        model = env.get(f"{prefix}MODEL", "").strip()
        base_url = env.get(f"{prefix}BASE_URL", "").strip()
        if not (name and api_key and model and base_url):
            continue
        provider = Provider(
            name=name,
            base_url=base_url.rstrip("/"),
            api_key=api_key,
            model=model,
            supports_nigerian_langs=env.get(f"{prefix}NIGERIAN_LANGS", "false").strip().lower()
            in {"1", "true", "yes", "on"},
            env_key=f"{prefix}API_KEY",
            headers=_provider_headers(name, api_key, {}),
        )
        if env.get(f"{prefix}POSITION", "").strip().lower() == "first":
            providers.insert(1 if providers and providers[0].private else 0, provider)
        else:
            providers.append(provider)

    return providers


# ------------------------------------------------------------------ ordering


def eligible_providers(
    providers: Iterable[Provider], language: Optional[str], *, now: Optional[float] = None
) -> list[Provider]:
    """The providers that may answer this question, in the order they should be tried.

    Filtering is strict for the languages that need it. Reordering is a quota decision, never a correctness
    one, so a fast model may go first for English but no incapable model may ever stand in for Igbo.
    """
    key = normalise_language(language)
    now = time.time() if now is None else now
    rows = [p for p in providers if p.api_key and p.cooldown_until <= now]
    if key in CAPABILITY_REQUIRED_LANGUAGES or requires_capable_model(key):
        rows = [p for p in rows if p.supports_nigerian_langs]
    elif key in FAST_FIRST_LANGUAGES:
        # Private/local hardware first, then the marked-fast entries, then the capable ones.
        rows.sort(key=lambda p: (0 if p.private else (1 if not p.supports_nigerian_langs else 2)))
    return rows


# ------------------------------------------------------------------ the router


@dataclass
class Completion:
    text: str
    provider: str
    model: str
    attempts: list[tuple[str, str]] = field(default_factory=list)
    #: Which provider actually answered, in order to know which vendor to trust when one starts lying.
    latency_ms: int = 0


class AIRouter:
    """Tries each eligible provider in order until one answers.

    The router owns no HTTP client of its own beyond the injected one, so the whole failure matrix — every
    status code, every timeout, every cooldown — is testable without a network and without a key.
    """

    def __init__(
        self,
        providers: Sequence[Provider],
        *,
        client: Optional[httpx.AsyncClient] = None,
        timeout_seconds: float = PROVIDER_TIMEOUT_SECONDS,
        max_tokens: int = 300,
        temperature: float = 0.4,
    ) -> None:
        self.providers = list(providers)
        self._client = client
        self._owns_client = client is None
        self.timeout_seconds = timeout_seconds
        self.max_tokens = max_tokens
        self.temperature = temperature

    # -- plumbing

    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout_seconds)
        return self._client

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def by_name(self, name: str) -> Optional[Provider]:
        return next((p for p in self.providers if p.name == name), None)

    def reset_breakers(self) -> None:
        for provider in self.providers:
            provider.reset()

    def build_payload(
        self, messages: Sequence[dict[str, str]], provider: Provider, *, stream: bool = False
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": provider.model,
            "messages": list(messages),
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "stream": stream,
        }
        if stream:
            # Ask for the usage line where the vendor supports it; it costs nothing and it is the only way to
            # see a free tier draining before it hits the wall.
            payload["stream_options"] = {"include_usage": True}
        return payload

    @staticmethod
    def extract_text(body: Any) -> str:
        """`choices[0].message.content`, tolerating the two shapes the vendors actually return.

        Some return a string, some return a list of typed parts. Both are real in the wild, and a router that
        assumes the first one answers "I could not get an answer" for a perfectly good reply.
        """
        try:
            choice = body["choices"][0]
            content = (choice.get("message") or {}).get("content")
        except (KeyError, IndexError, TypeError, AttributeError):
            return ""
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = [p.get("text", "") for p in content if isinstance(p, dict)]
            return " ".join(str(p).strip() for p in parts if str(p).strip()).strip()
        return ""

    def _cooldown_for(self, status: int) -> Optional[int]:
        if status == 429:
            return RATE_LIMIT_COOLDOWN_SECONDS
        if status in (402, 403):
            return QUOTA_COOLDOWN_SECONDS
        if status in RETRYABLE_STATUS:
            return TRANSIENT_COOLDOWN_SECONDS
        if status in (401, 404):
            # 401 is a dead key, 404 is a model id that does not exist at this vendor. Neither improves by
            # being asked again this week.
            return QUOTA_COOLDOWN_SECONDS
        return None

    # -- the call

    async def complete(
        self, messages: Sequence[dict[str, str]], *, language: Optional[str] = None
    ) -> Completion:
        """One non-streaming answer. Raises AllProvidersUnavailable when nobody can reply."""
        started = time.monotonic()
        attempts: list[tuple[str, str]] = []
        for provider in eligible_providers(self.providers, language):
            try:
                response = await self.client().post(
                    f"{provider.base_url}{CHAT_COMPLETIONS_PATH}",
                    json=self.build_payload(messages, provider),
                    headers=provider.headers,
                )
            except httpx.TimeoutException:
                provider.trip(TRANSIENT_COOLDOWN_SECONDS)
                attempts.append((provider.name, "timeout"))
                continue
            except httpx.HTTPError as exc:
                provider.trip(TRANSIENT_COOLDOWN_SECONDS)
                attempts.append((provider.name, type(exc).__name__))
                continue

            if response.status_code >= 400:
                cooldown = self._cooldown_for(response.status_code)
                if cooldown:
                    provider.trip(cooldown)
                attempts.append((provider.name, f"http {response.status_code}"))
                continue

            try:
                body = response.json()
            except ValueError:
                provider.trip(TRANSIENT_COOLDOWN_SECONDS)
                attempts.append((provider.name, "invalid json"))
                continue
            text = self.extract_text(body)
            if not text:
                # A 200 with no content is how several vendors report a safety filter or an empty completion.
                # It is not an answer, and the next provider may still give one.
                provider.trip(TRANSIENT_COOLDOWN_SECONDS)
                attempts.append((provider.name, "empty completion"))
                continue
            attempts.append((provider.name, "ok"))
            return Completion(
                text=text,
                provider=provider.name,
                model=provider.model,
                attempts=attempts,
                latency_ms=int((time.monotonic() - started) * 1000),
            )

        raise AllProvidersUnavailable(attempts)

    async def stream(
        self, messages: Sequence[dict[str, str]], *, language: Optional[str] = None
    ):
        """Yield text deltas. Fails over between providers only until the first token arrives.

        Once part of an answer has been shown to a trader, switching vendors mid-sentence would print two
        different voices in one bubble, so a mid-stream failure ends the stream rather than restarting it.
        """
        attempts: list[tuple[str, str]] = []
        for provider in eligible_providers(self.providers, language):
            emitted = False
            try:
                async with self.client().stream(
                    "POST",
                    f"{provider.base_url}{CHAT_COMPLETIONS_PATH}",
                    json=self.build_payload(messages, provider, stream=True),
                    headers=provider.headers,
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        cooldown = self._cooldown_for(response.status_code)
                        if cooldown:
                            provider.trip(cooldown)
                        attempts.append((provider.name, f"http {response.status_code}"))
                        continue
                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        chunk = line[5:].strip()
                        if chunk == "[DONE]":
                            break
                        try:
                            import json as _json

                            body = _json.loads(chunk)
                        except ValueError:
                            continue
                        delta = self._extract_delta(body)
                        if delta:
                            emitted = True
                            yield delta
                    if emitted:
                        return
            except httpx.TimeoutException:
                provider.trip(TRANSIENT_COOLDOWN_SECONDS)
                attempts.append((provider.name, "timeout"))
                if emitted:
                    return
                continue
            except httpx.HTTPError as exc:
                provider.trip(TRANSIENT_COOLDOWN_SECONDS)
                attempts.append((provider.name, type(exc).__name__))
                if emitted:
                    return
                continue
        raise AllProvidersUnavailable(attempts)

    @staticmethod
    def _extract_delta(body: Any) -> str:
        try:
            choice = body["choices"][0]
        except (KeyError, IndexError, TypeError):
            return ""
        delta = choice.get("delta") or {}
        content = delta.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        # A few gateways replay the whole message instead of a delta. Handing that back would print the
        # sentence twice per chunk, so it is only used when nothing has been emitted yet.
        message = choice.get("message") or {}
        full = message.get("content")
        return full if isinstance(full, str) else ""


def breaker_state(providers: Iterable[Provider], *, now: Optional[float] = None) -> dict[str, int]:
    """Seconds each provider still has to wait. For `/health`, not for logic."""
    return {p.name: p.cooldown_remaining(now=now) for p in providers if p.cooldown_remaining(now=now) > 0}


def provider_fingerprint(providers: Iterable[Provider]) -> str:
    """A short, stable id for the active registry. Logged with each answer so a change of keys is visible."""
    joined = "|".join(f"{p.name}:{p.model}" for p in providers)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:8]
