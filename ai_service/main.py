"""The HTTP surface: POST /ask, POST /voice-ask, GET /health (liveness only), GET /health/details (service key).

Two invariants hold this file together.

**The token is borrowed, never used here.** Every backend call carries the trader's own bearer token, so the
main API decides which business and which role. This service holds no database connection, no user table and no
way to grant itself a permission. If it is compromised, it can ask the same questions the caller could already
ask, and nothing more.

**An answer is HTTP 200, even when the answer is bad news.** "Only an owner can see debtors" and "I did not
understand that" are replies, and the app should show them as text. Non-200 codes are reserved for the cases
where the app must *do* something else: 401 re-authenticate, 404/409 choose a business, 413 trim the recording,
429 back off, 503 fall back to the offline screens. Returning 200 for an outage would hide exactly the failure
the brief says the app has to survive.

Nothing here is a secret and nothing here is a customer record: rate limits key on a hash of the token, cache
keys are ids the backend already issued, and `logs.py` keeps free text out of the log unless the trader opted in.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal, Optional

import httpx
from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, model_validator

from . import language_processor as lp
from . import logs
from .brain import Brain, Memory
from .config import Settings, get_settings
from .tools import (
    Access,
    AmbiguousBusiness,
    AuthExpired,
    BackendUnavailable,
    BusinessNotFound,
    PermissionDenied,
    ToolError,
    Tools,
)
from .chat import answer_with_router, build_messages, cache_key as chat_cache_key
from .providers import (
    AIRouter,
    AllProvidersUnavailable,
    breaker_state,
    eligible_providers,
    load_providers,
    normalise_language,
    provider_fingerprint,
)
from .ui_translation import UITranslationError, translate_ui_strings
from .voice import (
    AudioTooLarge,
    AudioTooLong,
    AudioUnusable,
    ModelNotAvailable,
    SUPPORTED_SUFFIXES,
    VoiceBusy,
    VoiceError,
    VoiceService,
)

SERVICE_NAME = "tradefair-ai-service"

# The brain catches a tool failure and hands back a sentence plus its code. This turns that code into the HTTP
# status the app acts on. Codes missing from the table stay 200: a refusal the brain worded for the trader is an
# answer, and inventing an error code for it would hide the sentence behind the app's generic failure message.
#: The context builder trims to roughly this size already; the cap is a hard refusal for a caller that ignored
#: it, because an unbounded context is an unbounded bill and an unbounded prompt-injection surface.
LIVE_CONTEXT_MAX_CHARS = 6000

ERROR_STATUS: dict[str, tuple[int, dict]] = {
    AuthExpired.code: (401, {"code": "auth_expired"}),
    BusinessNotFound.code: (404, {"code": "business_not_found"}),
    BackendUnavailable.code: (503, {"code": "backend_unavailable", "retryable": True}),
    # A role refusal is NOT listed, on purpose. "Only an owner can see debtors" is the assistant answering the
    # question, and the app should print it. A 403 would push it into the app's error branch, where the trader
    # sees "something went wrong" instead of the rule that applies to them. The screens already gate themselves
    # on the same permission, so there is nothing for the client to *do* differently.
    PermissionDenied.code: (200, {"code": "permission_denied"}),
}

# ------------------------------------------------------------------ request shapes


class AskIn(BaseModel):
    """`question` is the only required field. `business_id` is optional because most traders have one shop."""

    question: str = Field(min_length=1, max_length=4000)
    business_id: Optional[str] = Field(default=None, max_length=64)
    language: Optional[Literal[
        "en", "pcm", "ha", "yo", "ig", "fr", "zh-Hans", "zh-Hant", "ar", "sw", "es", "pt", "hi"
    ]] = None
    # The app's own id for the bubble, so a retry can be matched up. Unused here, and never logged.
    client_reference: Optional[str] = Field(default=None, max_length=64)


class UITranslationIn(BaseModel):
    """A bounded batch of trusted interface strings; never use for customer content."""

    target_locale: Literal[
        "pcm", "ha", "yo", "ig", "fr", "zh-Hans", "zh-Hant", "ar", "sw", "es", "pt", "hi"
    ]
    texts: dict[str, str] = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def validate_batch_size(self) -> "UITranslationIn":
        if any(not key or len(key) > 100 or len(value) > 800 for key, value in self.texts.items()):
            raise ValueError("Translation keys or values exceed their allowed length.")
        if sum(len(value) for value in self.texts.values()) > 8000:
            raise ValueError("Translation batch exceeds the allowed total length.")
        return self


class ChatIn(BaseModel):
    """A marketplace question plus the context the backend built for it.

    `live_context` arrives as structured data rather than prose on purpose: the backend assembled it from its
    own database under the caller's permissions, and keeping it structured means this service can refuse an
    oversized payload instead of pasting a table into a prompt.
    """

    question: str = Field(min_length=1, max_length=4000)
    user_language: Optional[str] = Field(default=None, max_length=16)
    live_context: Optional[dict[str, Any]] = None
    # The app's own id for the bubble, so a retry can be matched up. Never logged.
    client_reference: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def bound_context_size(self) -> "ChatIn":
        if self.live_context is None:
            return self
        import json

        size = len(json.dumps(self.live_context, default=str))
        if size > LIVE_CONTEXT_MAX_CHARS:
            raise ValueError(f"live_context is {size} characters; the cap is {LIVE_CONTEXT_MAX_CHARS}.")
        return self


class HealthOut(BaseModel):
    """Liveness only: the one thing the unauthenticated /health route returns."""

    status: str


class HealthDetailsOut(BaseModel):
    """Operator detail: provider cooldowns and key counts. Served only at /health/details, behind the service key."""

    status: str
    service: str
    version: str
    backend_configured: bool
    ollama_enabled: bool
    ollama_model: str
    voice: dict[str, Any]
    #: What the router can actually do right now: how many providers have keys, and which are in cooldown.
    chat: dict[str, Any]
    uptime_seconds: float


class AuthError(Exception):
    """No usable bearer token on the request."""

    code = "missing_token"
    trader_message = "Send your TradeFair sign-in token so I can see your shop."


# ------------------------------------------------------------------ small, bounded state


class RateLimited(Exception):
    """The caller has used up their accepted requests in the current rolling window.

    Raised rather than returned because the check sits inside the pipeline (after the caller's identity is
    known, before anything expensive happens) and both routes have to produce the same 429.
    """

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"rate limited: retry after {retry_after}s")
        self.retry_after = max(1, retry_after)


class RateLimiter:
    """A rolling window of **accepted** requests per authenticated user.

    The rule this enforces: ten requests per user in any rolling sixty seconds, shared by text and voice, with
    no daily quota and no calendar or timezone arithmetic anywhere in it.

    Two properties were chosen deliberately, and both were wrong in the earlier fixed-window version:

    * **Rolling, not fixed.** A fixed window resets on a wall-clock boundary, so a script can spend its ten at
      t=59.9s and its next ten at t=60.1s — twenty requests two seconds apart, which is not "ten in any sixty
      seconds". The timestamps are kept and aged out individually instead.
    * **Keyed by user, not by token.** A bearer token is not a person. `/auth/refresh` issues a new one, and a
      trader signed in on two phones holds two, so a token-keyed limit hands out a fresh budget to anyone who
      re-authenticates. The id comes from the backend's `/access` response, never from the request body.

    The stored key is a hash of the user id, so a crash dump or a log line cannot carry a usable identifier.
    Rejected requests are not counted: a 429 must not push the window further away.
    """

    def __init__(
        self, requests: int, window_seconds: int, *, max_keys: int = 5_000, clock=time.monotonic
    ) -> None:
        self.requests = max(1, requests)
        self.window = max(1, window_seconds)
        self.max_keys = max(1, max_keys)
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()
        # Injectable so the rolling behaviour can be tested at exact instants instead of sleeping.
        self._clock = clock

    @staticmethod
    def _key(user_id: str) -> str:
        return hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()[:24]

    def remaining(self, user_id: str) -> int:
        """How many accepted requests this user has left right now. For the response header, not for logic."""
        with self._lock:
            return max(0, self.requests - len(self._fresh(self._key(user_id), self._clock())))

    def check(self, user_id: str) -> tuple[bool, int]:
        """Would this request be accepted, and how long to wait if not? Records nothing."""
        with self._lock:
            now = self._clock()
            hits = self._fresh(self._key(user_id), now)
            if len(hits) >= self.requests:
                return False, max(1, int(hits[0] + self.window - now) + 1)
            return True, 0

    def admit(self, user_id: str) -> int:
        """Charge one accepted request to this user. Raises RateLimited when the window is full.

        Returns the number of requests the user has left after this one, so the caller can report it.
        """
        with self._lock:
            key = self._key(user_id)
            now = self._clock()
            hits = self._fresh(key, now)
            if len(hits) >= self.requests:
                raise RateLimited(max(1, int(hits[0] + self.window - now) + 1))
            hits.append(now)
            self._hits[key] = hits
            self._hits.move_to_end(key)
            while len(self._hits) > self.max_keys:  # a flood of distinct ids must not grow this without bound
                self._hits.popitem(last=False)
            return self.requests - len(hits)

    def _fresh(self, key: str, now: float) -> deque[float]:
        """The user's requests that are still inside the window, oldest first. Caller holds the lock."""
        hits = self._hits.get(key)
        if not hits:
            return deque()
        cutoff = now - self.window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        return hits

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class TTLCache:
    """Answers that were computed seconds ago, reused for seconds — never minutes.

    Keyed by (user, business, role, branch, normalised question). The role is in the key because it changes the
    answer, not just the wording: a cashier's "who dey owe me" is a refusal and an owner's is a number. A cache
    that ignored role would be a permission bug with a nice hit rate.
    """

    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        self.ttl = ttl_seconds
        self.max_entries = max(1, max_entries)
        self._items: OrderedDict[tuple, tuple[float, dict]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(
        user_id: str,
        business_id: str,
        role: str,
        branch: Optional[str],
        question: str,
        language: str = "en",
        requested_language: Optional[str] = None,
    ) -> tuple:
        return (
            user_id,
            business_id,
            role,
            branch or "",
            lp.normalize(question)[:400],
            language,
            requested_language or "auto",
        )

    def get(self, key: tuple) -> Optional[dict]:
        found = self._items.get(key)
        if not found:
            self.misses += 1
            return None
        expires, value = found
        if expires < time.monotonic():
            self._items.pop(key, None)
            self.misses += 1
            return None
        self.hits += 1
        return dict(value)

    def put(self, key: tuple, value: dict) -> None:
        if self.ttl <= 0:
            return
        self._items[key] = (time.monotonic() + self.ttl, value)
        self._items.move_to_end(key)
        while len(self._items) > self.max_entries:
            self._items.popitem(last=False)

    def clear(self) -> None:
        self._items.clear()


class MemoryStore:
    """Short-term "what we were just talking about", one per user and business.

    Bounded and expiring on purpose. A conversation that outlives the process would answer "and beans?" with
    yesterday's intent, and an unbounded dict keyed by user id is a slow leak with a privacy story attached.
    """

    def __init__(self, max_users: int = 500) -> None:
        self.max_users = max(1, max_users)
        self._items: OrderedDict[tuple, Memory] = OrderedDict()

    def get(self, user_id: str, business_id: str) -> Memory:
        key = (user_id, business_id)
        memory = self._items.get(key) or Memory()
        self._items[key] = memory
        self._items.move_to_end(key)
        while len(self._items) > self.max_users:
            self._items.popitem(last=False)
        return memory

    def forget(self, user_id: str, business_id: str) -> None:
        self._items.pop((user_id, business_id), None)

    def __len__(self) -> int:
        return len(self._items)


@dataclass
class Services:
    """Everything a request needs, built once per process and held on app.state."""

    settings: Settings
    brain: Brain
    voice: VoiceService
    limiter: RateLimiter
    cache: TTLCache
    memories: MemoryStore
    started_at: float
    #: The multi-provider fallback router. None means no keys are configured and /chat cannot answer.
    ai_router: Optional[AIRouter] = None


# ------------------------------------------------------------------ wiring


def create_app(
    settings: Optional[Settings] = None,
    brain: Optional[Brain] = None,
    voice: Optional[VoiceService] = None,
    tools: Optional[Tools] = None,
    ai_router: Optional[AIRouter] = None,
) -> FastAPI:
    settings = settings or get_settings()
    logs.setup_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        services: Services = app.state.services
        services.brain.close()
        services.voice.shutdown()

    app = FastAPI(
        title=SERVICE_NAME, version=settings.version, lifespan=lifespan, docs_url=None, redoc_url=None
    )
    if ai_router is None:
        # An empty registry is a legitimate state, not a startup error: a box with no keys still serves the
        # rule-based sales/stock/debtors answers, and `/chat` reports why it cannot help.
        configured = load_providers(include_local=settings.lm_studio_enabled)
        ai_router = (
            AIRouter(configured, timeout_seconds=settings.provider_timeout_seconds) if configured else None
        )

    services = Services(
        settings=settings,
        brain=brain or Brain(settings=settings, tools=tools or Tools(settings)),
        voice=voice or VoiceService(settings=settings),
        limiter=RateLimiter(settings.rate_limit_requests, settings.rate_limit_window_seconds),
        cache=TTLCache(settings.cache_ttl_seconds, settings.cache_max_entries),
        memories=MemoryStore(),
        started_at=time.time(),
        ai_router=ai_router,
    )
    app.state.services = services
    localized_static_cache: OrderedDict[tuple[str, str], str] = OrderedDict()
    logs.log_startup(settings)

    # -------------------------------------------------------------- helpers

    def bearer(request: Request) -> str:
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise AuthError(AuthError.trader_message)
        return token.strip()

    def require_service_key(request: Request) -> None:
        supplied = request.headers.get("x-tradefair-service-key", "")
        if not hmac.compare_digest(supplied, settings.shared_secret):
            raise AuthError("This service accepts requests from TradeFair's backend only.")

    def payload_for(
        reply,
        access,
        timing: logs.Timer,
        *,
        cached: bool,
        language: str,
        requested_language: Optional[str],
        detected_language: Optional[str],
    ) -> dict:
        return {
            "answer": reply.text,
            "tool": reply.tool,
            "source": reply.source,
            "confidence": round(reply.confidence, 2),
            "ask_options": reply.ask_options,
            "unmatched": reply.unmatched,
            "cached": cached,
            "language": language,
            "requested_language": requested_language,
            "detected_language": detected_language,
            "language_fallback": False,
            "business": {
                "id": access.business_id,
                "name": access.business_name,
                "role": access.role_name,
            },
            "timing": timing.marks,
            "trace": reply.trace,
        }

    def localize_body(
        body: dict[str, Any],
        language: str,
        state: Services,
        preserve_terms: Optional[list[str]] = None,
        cache_static: bool = False,
        requested_language: Optional[str] = None,
        detected_language: Optional[str] = None,
    ) -> dict[str, Any]:
        """Translate user-facing response text and report the language actually returned."""
        body["requested_language"] = requested_language
        body["detected_language"] = detected_language
        if language in ("en", "pcm"):
            body["language"] = language
            body["language_fallback"] = False
            return body
        answer = body.get("answer")
        cache_key = (language, answer) if cache_static and isinstance(answer, str) else None
        if cache_key is not None and cache_key in localized_static_cache:
            body["answer"] = localized_static_cache[cache_key]
            body["language"] = language
            body["language_fallback"] = False
            localized_static_cache.move_to_end(cache_key)
            return body
        translated = (
            state.brain.translate_text(
                answer, language, preserve_terms=preserve_terms, field_name="answer"
            )
            if isinstance(answer, str)
            else None
        )
        if translated is None:
            body["language"] = "en"
            body["language_fallback"] = True
            return body
        body["answer"] = translated
        if cache_key is not None:
            localized_static_cache[cache_key] = translated
            localized_static_cache.move_to_end(cache_key)
            while len(localized_static_cache) > 64:
                localized_static_cache.popitem(last=False)
        # Clarification choices are catalog/customer names, not translatable prose. They are
        # returned byte-for-byte; the translated clarification sentence explains what to do.
        body["language"] = language
        body["language_fallback"] = False
        return body

    @app.exception_handler(RequestValidationError)
    async def validation_failure(request: Request, _exc: RequestValidationError) -> JSONResponse:
        # FastAPI rejects malformed payloads before route code runs. Apply the same user-facing
        # language contract, but only after verifying the server-to-server credential.
        supplied = request.headers.get("x-tradefair-service-key", "")
        if not hmac.compare_digest(supplied, settings.shared_secret):
            return JSONResponse(status_code=403, content={"code": "service_auth_required"})
        requested_language = request.headers.get("accept-language") or None
        body: dict[str, Any] = {}
        try:
            parsed_body = await request.json()
            body = parsed_body if isinstance(parsed_body, dict) else {}
        except Exception:  # noqa: BLE001
            # Not JSON, or the stream was already consumed by the multipart parser — a voice note missing its
            # `audio` part lands here. Reading the body is a nicety for choosing a language; it must never be
            # the reason a 422 turns into a 500 with no trader-facing sentence.
            body = {}
        if requested_language is None:
            requested_language = body.get("language")
        raw_question = body.get("question")
        detected_language = (
            lp.detect_language(raw_question, request.app.state.services.brain.phrases)
            if isinstance(raw_question, str)
            else None
        )
        language = requested_language or detected_language or "en"
        message = "I could not understand that request. Check the question and language, then try again."
        content = localize_body(
            {"answer": message, "code": "invalid_request"},
            language,
            request.app.state.services,
            cache_static=True,
            requested_language=requested_language,
            detected_language=detected_language,
        )
        return JSONResponse(status_code=422, content=content)

    def run_question(
        question: str,
        token: str,
        requested_language: Optional[str],
        state: Services,
        timing: logs.Timer,
        access: Access,
    ) -> tuple[dict, int]:
        """Answer a question whose caller has already been identified and charged.

        `access` is a parameter rather than a lookup here because the routes need the caller's identity *before*
        they spend anything: the per-user limit cannot be enforced without it, and a voice note must not be
        transcribed for someone who has no requests left.
        """
        detected_language = lp.detect_language(question, state.brain.phrases)
        language = requested_language or detected_language
        cache_key = TTLCache.key(
            access.user_id,
            access.business_id,
            access.role_name,
            access.branch_pin,
            question,
            language,
            requested_language,
        )
        cached = state.cache.get(cache_key)
        if cached is not None:
            timing.mark("cache")
            logs.log_turn(
                user_id=access.user_id, business_id=access.business_id, role=access.role_name,
                tool=cached.get("tool"), status="cache_hit", ms=timing.total_ms, language=language,
                source=cached.get("source", "ai_service"), cached=True,
            )
            cached["cached"] = True
            cached["requested_language"] = requested_language
            cached["detected_language"] = detected_language
            cached["timing"] = timing.marks
            return cached, 200

        memory = state.memories.get(access.user_id, access.business_id)
        translated_question = (
            state.brain.translate_input(question, language)
            if language not in ("en", "pcm")
            else None
        )
        reply = state.brain.turn(
            question,
            access,
            token,
            memory,
            translated_question=translated_question,
        )
        timing.mark("answer")
        status, extra, kind = status_for_error(reply)
        body = payload_for(
            reply,
            access,
            timing,
            cached=False,
            language=language,
            requested_language=requested_language,
            detected_language=detected_language,
        )
        if extra:
            body.update(extra)
        body["input_language_fallback"] = (
            language not in ("en", "pcm") and translated_question is None
        )
        body = localize_body(
            body,
            language,
            state,
            preserve_terms=[
                *reply.preserve_terms,
                *reply.ask_options,
                access.business_name,
            ],
            requested_language=requested_language,
            detected_language=detected_language,
        )

        # Only a real backend answer is cached. Caching a refusal is how a permission change stops being
        # visible; caching an outage is how five seconds of downtime lasts a minute.
        if reply.tool and reply.source != "ai_service" and not reply.unmatched and not reply.ask_options:
            state.cache.put(cache_key, dict(body))

        logs.log_turn(
            user_id=access.user_id, business_id=access.business_id, role=access.role_name, tool=reply.tool,
            status="unmatched" if reply.unmatched else "answered", ms=timing.total_ms, language=language,
            source=reply.source, unmatched_question=question if reply.unmatched else None,
            consent=state.settings.log_unmatched_questions,
            error=reply.error or reply.trace.get("error"),
        )
        return body, status

    def status_for_error(reply) -> tuple[int, dict, str]:
        """A refusal the brain produced, expressed as the code the app should act on.

        Kept next to `error_payload` so the two ways a failure reaches the surface — raised, or turned into a
        reply — cannot drift into two different meanings for the same situation.
        """
        if not reply.error:
            return 200, {}, ""
        mapped = ERROR_STATUS.get(reply.error)
        if mapped is None:
            return 200, {}, reply.error
        status, extra = mapped
        return status, extra, reply.error

    def error_payload(exc: BaseException) -> tuple[int, dict, str]:
        """Map a failure to the status the app can act on."""
        if isinstance(exc, AuthExpired):
            return 401, {"code": "auth_expired"}, "auth_expired"
        if isinstance(exc, PermissionDenied):
            return 403, {"code": "permission_denied"}, "permission_denied"
        if isinstance(exc, AmbiguousBusiness):
            return 409, {"code": "business_ambiguous", "businesses": exc.names}, "business_ambiguous"
        if isinstance(exc, BusinessNotFound):
            return 404, {"code": "business_not_found"}, "business_not_found"
        if isinstance(exc, BackendUnavailable):
            return 503, {"code": "backend_unavailable", "retryable": True}, "backend_unavailable"
        if isinstance(exc, AuthError):
            return 401, {"code": "missing_token"}, "missing_token"
        if isinstance(exc, AudioTooLarge):
            return 413, {"code": "audio_too_large"}, "audio_too_large"
        if isinstance(exc, AudioTooLong):
            return 422, {"code": "audio_too_long"}, "audio_too_long"
        if isinstance(exc, AudioUnusable):
            return 422, {"code": "audio_unusable"}, "audio_unusable"
        if isinstance(exc, (ModelNotAvailable, VoiceBusy)):
            return 503, {"code": exc.code, "retryable": True}, exc.code
        if isinstance(exc, ToolError):
            return 503, {"code": exc.code}, exc.code
        if isinstance(exc, VoiceError):
            return 503, {"code": exc.code}, exc.code
        return 500, {"code": "internal_error"}, "internal_error"

    def failure(
        exc: BaseException,
        timing: logs.Timer,
        context: str,
        state: Services,
        language: str,
        requested_language: Optional[str] = None,
        detected_language: Optional[str] = None,
    ) -> JSONResponse:
        status, extra, kind = error_payload(exc)
        logs.log_error(context, exc)
        message = getattr(exc, "trader_message", "Something went wrong on my side. Try again in a moment.")
        timing.mark("total")
        preserve_terms = getattr(exc, "names", [])
        body = localize_body(
            {"answer": message, **extra, "timing": timing.marks, "trace": {"error": kind}},
            language,
            state,
            preserve_terms=preserve_terms,
            requested_language=requested_language,
            detected_language=detected_language,
        )
        return JSONResponse(
            status_code=status,
            content=body,
        )

    def rate_limit_response(
        state: Services,
        retry_after: int,
        language: str,
        requested_language: Optional[str] = None,
        detected_language: Optional[str] = None,
    ) -> JSONResponse:
        body = localize_body(
            {
                "answer": "You are asking me faster than I can check. Give me a minute, then ask again.",
                "code": "rate_limited",
                "retry_after_seconds": retry_after,
            },
            language,
            state,
            cache_static=True,
            requested_language=requested_language,
            detected_language=detected_language,
        )
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after or state.settings.rate_limit_window_seconds)},
            content=body,
        )

    def resolve_and_admit(token: str, business_id: Optional[str], state: Services) -> Access:
        """Ask the backend who this is, then charge one accepted request to that user's rolling window.

        Ordered this way for two reasons. The limit is per authenticated *user*, and the only trustworthy source
        of a user id is the backend's `/access` — never a field in the request. And it is charged before any
        expensive step (transcription, the model, the data calls), so a request that will be refused has cost
        the box nothing beyond one internal GET.
        """
        access = state.brain.tools.resolve_access(token, business_id)
        state.limiter.admit(access.user_id)
        return access

    # -------------------------------------------------------------- routes
    @app.post("/chat")
    async def chat(payload: ChatIn, request: Request) -> JSONResponse:
        """A marketplace question answered from the context the backend supplied.

        Called only by TradeFair's own backend, with the service key, and deliberately **without** the trader's
        bearer token: the backend has already decided what that user may see and put exactly that into
        `live_context`. This service holds no database connection and no session, so a bug here cannot widen
        anybody's access — it can only repeat what it was handed. That is also why the per-user request limits
        live in the backend, where the user id is authenticated, rather than here.
        """
        state: Services = request.app.state.services
        try:
            require_service_key(request)
        except AuthError:
            return JSONResponse(status_code=403, content={"code": "service_auth_required"})
        router = state.ai_router
        if router is None or not router.providers:
            return JSONResponse(
                status_code=503,
                content={
                    "code": "no_providers_configured",
                    "answer": "The assistant is not configured on this server yet.",
                },
            )
        try:
            completion = await answer_with_router(
                router, payload.question, payload.user_language, payload.live_context
            )
        except AllProvidersUnavailable as exc:
            logs.log_error("chat_providers", exc)
            return JSONResponse(
                status_code=503,
                content={
                    "code": "providers_unavailable",
                    "answer": "I could not reach any assistant provider just now. Try again in a minute.",
                    "attempts": [{"provider": n, "reason": r} for n, r in exc.attempts],
                    "breakers": breaker_state(router.providers),
                },
            )
        except Exception as exc:  # noqa: BLE001
            return JSONResponse(
                status_code=503,
                content={"code": "chat_failed", "answer": "Something went wrong. Please try again."},
            )
        return JSONResponse(
            content={
                "answer": completion.text,
                "provider": completion.provider,
                "model": completion.model,
                "language": normalise_language(payload.user_language),
                "requested_language": payload.user_language,
                "latency_ms": completion.latency_ms,
                "attempts": [{"provider": n, "reason": r} for n, r in completion.attempts],
            }
        )

    @app.post("/chat/stream")
    async def chat_stream(payload: ChatIn, request: Request):
        """The same answer as server-sent events, for a chat screen that types as it arrives.

        Headers are set before the first byte, so a provider failure that only shows up mid-stream arrives as a
        truncated stream rather than a failed request — which is what the app expects from a typing indicator.
        """
        state: Services = request.app.state.services
        try:
            require_service_key(request)
        except AuthError:
            return JSONResponse(status_code=403, content={"code": "service_auth_required"})
        router = state.ai_router
        if router is None or not router.providers:
            return JSONResponse(
                status_code=503, content={"code": "no_providers_configured", "answer": "Not configured."}
            )

        from .chat import build_messages as _build

        async def events():
            try:
                async for delta in router.stream(
                    _build(payload.question, payload.user_language, payload.live_context),
                    language=payload.user_language,
                ):
                    yield f"data: {json.dumps({'text': delta}, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"
            except AllProvidersUnavailable as exc:
                yield "data: " + json.dumps(
                    {"error": "providers_unavailable", "attempts": [[n, r] for n, r in exc.attempts]},
                    ensure_ascii=False,
                ) + "\n\n"
            except Exception as exc:  # noqa: BLE001
                logs.log_error("chat_stream", exc)
                yield "data: " + json.dumps({"error": "chat_failed"}) + "\n\n"

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/translate-ui")
    async def translate_ui(payload: UITranslationIn, request: Request) -> JSONResponse:
        """Translate app-owned catalog strings; only the backend may call this route."""
        try:
            require_service_key(request)
        except AuthError:
            return JSONResponse(status_code=403, content={"code": "service_auth_required"})
        try:
            translations = await translate_ui_strings(
                base_url=settings.lm_studio_base_url,
                model=settings.lm_studio_model,
                target_locale=payload.target_locale,
                texts=payload.texts,
            )
        except httpx.TimeoutException:
            return JSONResponse(status_code=503, content={"code": "translation_model_timeout"})
        except httpx.HTTPError as exc:
            logs.log_error("ui_translation_upstream", exc)
            return JSONResponse(status_code=503, content={"code": "translation_model_unavailable"})
        except UITranslationError as exc:
            logs.log_error("ui_translation_response", exc)
            return JSONResponse(status_code=502, content={"code": "translation_model_invalid_response"})
        return JSONResponse(content={"translations": translations})

    @app.get("/health", response_model=HealthOut)
    def health() -> HealthOut:
        """Liveness for systemd and Docker. Unauthenticated, and returns nothing but `status`.

        It does not call the backend. A health check that depends on another service turns a backend hiccup
        into a restart loop, and a service that restarts and then re-downloads a whisper model is a worse outage
        than the one it started from. Provider state is detail, not liveness, so it lives at /health/details.
        """
        return HealthOut(status="ok")

    @app.get("/health/details", response_model=HealthDetailsOut)
    def health_details(request: Request) -> Any:
        """Provider cooldowns, key counts and voice stats. Requires the backend's service key.

        Without the key this returns 403 and no state. It uses the same check as every other backend-only route,
        so a caller on the private network that is not the backend cannot see which providers are cooling down.
        """
        try:
            require_service_key(request)
        except AuthError:
            return JSONResponse(status_code=403, content={"code": "service_auth_required"})
        return HealthDetailsOut(
            status="ok",
            service=SERVICE_NAME,
            version=settings.version,
            backend_configured=bool(settings.api_base_url),
            ollama_enabled=settings.ollama_enabled,
            ollama_model=settings.ollama_model,
            voice=services.voice.stats,
            chat={
                "providers": len(services.ai_router.providers) if services.ai_router else 0,
                "enabled": services.ai_router is not None,
                "fingerprint": provider_fingerprint(services.ai_router.providers)
                if services.ai_router
                else "",
                "cooling_down": breaker_state(services.ai_router.providers) if services.ai_router else {},
            },
            uptime_seconds=round(time.time() - services.started_at, 1),
        )

    @app.post("/ask")
    async def ask(payload: AskIn, request: Request) -> JSONResponse:
        state: Services = request.app.state.services
        timing = logs.Timer()
        detected_language = lp.detect_language(payload.question, state.brain.phrases)
        language = payload.language or detected_language
        try:
            require_service_key(request)
        except AuthError:
            return JSONResponse(status_code=403, content={"code": "service_auth_required"})
        try:
            token = bearer(request)
        except AuthError as exc:
            return failure(
                exc, timing, "ask", state, language,
                requested_language=payload.language, detected_language=detected_language,
            )
        question = payload.question.strip()[: state.settings.max_question_chars]
        try:
            access = resolve_and_admit(token, payload.business_id, state)
            timing.mark("access")
            body, status = run_question(question, token, payload.language, state, timing, access)
        except RateLimited as exc:
            return rate_limit_response(
                state,
                exc.retry_after,
                language,
                requested_language=payload.language,
                detected_language=detected_language,
            )
        except Exception as exc:  # noqa: BLE001 - every failure needs a trader sentence, not a stack trace
            return failure(
                exc, timing, "ask", state, language,
                requested_language=payload.language, detected_language=detected_language,
            )
        timing.mark("total")
        return JSONResponse(status_code=status, content=body)

    @app.post("/voice-ask")
    async def voice_ask(
        request: Request,
        audio: UploadFile,
        business_id: Optional[str] = Form(default=None, max_length=64),
        language: Optional[str] = Form(default=None, pattern=r"^(en|pcm|ha|yo|ig|fr|zh-Hans|zh-Hant|ar|sw|es|pt|hi)$"),
    ) -> JSONResponse:
        """Recording → text → the same pipeline as /ask. The audio exists only inside this call.

        Bytes are read with a running cap rather than `await audio.read()`, so an 800 MB upload is refused
        without ever being held in memory. The ceiling is the point: this box also answers the questions.
        """
        state: Services = request.app.state.services
        timing = logs.Timer()
        try:
            require_service_key(request)
        except AuthError:
            return JSONResponse(status_code=403, content={"code": "service_auth_required"})
        try:
            token = bearer(request)
        except AuthError as exc:
            return failure(
                exc, timing, "voice", state, language or "en",
                requested_language=language,
            )
        # Charged before a single audio byte is read: transcription is the most expensive thing this service
        # does, and an over-limit caller should not be able to buy it at all. Text and voice share one window.
        try:
            access = resolve_and_admit(token, business_id, state)
            timing.mark("access")
        except RateLimited as exc:
            return rate_limit_response(
                state, exc.retry_after, language or "en", requested_language=language
            )
        except Exception as exc:  # noqa: BLE001
            return failure(
                exc, timing, "voice", state, language or "en",
                requested_language=language,
            )

        limit = state.settings.max_audio_bytes
        chunks: list[bytes] = []
        size = 0
        while True:
            chunk = await audio.read(65_536)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                body = localize_body(
                    {
                        "answer": f"That recording is bigger than {max(1, limit // 1000)} kB I can take. "
                                  "Try a shorter one, or type the question.",
                        "code": "audio_too_large",
                    },
                    language or "en",
                    state,
                    requested_language=language,
                )
                return JSONResponse(
                    status_code=413,
                    content=body,
                )
            chunks.append(chunk)
        timing.mark("upload")

        try:
            transcript = state.voice.transcribe_bytes(b"".join(chunks), suffix=_guess_suffix(audio.filename))
            timing.mark("transcribe")
        except Exception as exc:  # noqa: BLE001
            # The filename is not logged: recordings get names that mean nothing here and could mean
            # something to a person.
            return failure(
                exc, timing, "voice", state, language or "en",
                requested_language=language,
            )

        try:
            body, status = run_question(transcript.text, token, language, state, timing, access)
        except Exception as exc:  # noqa: BLE001
            return failure(
                exc, timing, "ask", state, language or "en",
                requested_language=language,
                detected_language=lp.detect_language(transcript.text, state.brain.phrases),
            )
        body["transcript"] = transcript.text
        body["voice"] = {
            "seconds": transcript.seconds,
            "duration": transcript.duration,
            "detected_language": transcript.language,
            "model": transcript.model,
        }
        timing.mark("total")
        return JSONResponse(status_code=status, content=body)

    return app


def _guess_suffix(filename: Optional[str]) -> str:
    from pathlib import Path

    suffix = Path(filename or "").suffix.lower()
    return suffix if suffix in SUPPORTED_SUFFIXES else ".wav"


def _env_ready() -> bool:
    return bool(os.environ.get("TRADEFAIR_API_BASE_URL") and os.environ.get("OLLAMA_BASE_URL"))


_APP: Optional[FastAPI] = None


def __getattr__(name: str) -> Any:
    """`uvicorn ai_service.main:app` without making import fail when the env is not set yet.

    The config layer refuses to guess endpoints, which is right for a server but would make a bare `import`
    raise. Resolving `app` lazily keeps both true: importing for tests works, and starting without a
    configured backend fails loudly at the point the ASGI server asks for the application.
    """
    global _APP
    if name != "app":
        raise AttributeError(name)
    if _APP is None:
        _APP = create_app()
    return _APP
