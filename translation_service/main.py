"""
Production-ready multilingual translation microservice powered by NLLB-200 (CTranslate2 INT8).

Designed for CPU / ARM64 servers (e.g., Oracle Cloud Always Free):
- Loads `entai2965/nllb-200-distilled-600M-ctranslate2` and its tokenizer once at startup.
- Caches translations in-memory via TTLCache keyed by (text, source_lang, target_lang).
- Enforces per-user rate limiting (10 requests/minute) via slowapi, returning HTTP 429 JSON.
"""

import json
import logging
import os
from contextlib import asynccontextmanager
from threading import Lock
from typing import Any, AsyncIterator

import ctranslate2
from cachetools import TTLCache
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from huggingface_hub import snapshot_download
from pydantic import BaseModel, Field, field_validator
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from transformers import AutoTokenizer

logger = logging.getLogger("translation_service")
logging.basicConfig(level=logging.INFO)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

MODEL_REPO_ID = os.getenv(
    "NLLB_MODEL_ID",
    "entai2965/nllb-200-distilled-600M-ctranslate2",
)
# Optional local directory; if unset, snapshot_download fetches & caches MODEL_REPO_ID.
LOCAL_MODEL_DIR = os.getenv("NLLB_MODEL_DIR", "")

# CPU / ARM64 tuning: intra_threads=0 lets CTranslate2 auto-detect physical cores.
INTRA_THREADS = int(os.getenv("CT2_INTRA_THREADS", "0"))
INTER_THREADS = int(os.getenv("CT2_INTER_THREADS", "1"))
MAX_BATCH_TOKENS = int(os.getenv("MAX_DECODING_LENGTH", "256"))

CACHE_MAX_SIZE = int(os.getenv("TRANSLATION_CACHE_SIZE", "4096"))
CACHE_TTL_SECONDS = int(os.getenv("TRANSLATION_CACHE_TTL", "3600"))

# Supported NLLB-200 FLORES-200 language codes (covers all 13 TradeFair locales)
SUPPORTED_LANGUAGES: dict[str, str] = {
    "pcm_Latn": "Nigerian Pidgin",
    "ibo_Latn": "Igbo",
    "yor_Latn": "Yoruba",
    "hau_Latn": "Hausa",
    "eng_Latn": "English",
    "fra_Latn": "French",
    "zho_Hans": "Chinese (Simplified)",
    "zho_Hant": "Chinese (Traditional)",
    "arb_Arab": "Arabic",
    "swh_Latn": "Swahili",
    "spa_Latn": "Spanish",
    "por_Latn": "Portuguese",
    "hin_Deva": "Hindi",
}

# ---------------------------------------------------------------------------
# In-memory Thread-Safe Translation Cache
# ---------------------------------------------------------------------------

_translation_cache: TTLCache[tuple[str, str, str], str] = TTLCache(
    maxsize=CACHE_MAX_SIZE,
    ttl=CACHE_TTL_SECONDS,
)
_cache_lock = Lock()


# ---------------------------------------------------------------------------
# Rate Limiter Key Extraction (per user_id, fallback to client IP)
# ---------------------------------------------------------------------------


def _rate_limit_key(request: Request) -> str:
    """Return user_id extracted by middleware, or fallback to client IP."""
    user_id = getattr(request.state, "rate_limit_user_id", None)
    if isinstance(user_id, str) and user_id.strip():
        return f"user:{user_id.strip()}"
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(key_func=_rate_limit_key)


# ---------------------------------------------------------------------------
# Model State & Lifespan
# ---------------------------------------------------------------------------


class EngineState:
    translator: ctranslate2.Translator | None = None
    tokenizer: Any = None


engine = EngineState()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Load the CTranslate2 INT8 model and HuggingFace tokenizer once at startup."""
    model_path = LOCAL_MODEL_DIR.strip() or snapshot_download(repo_id=MODEL_REPO_ID)
    logger.info("Loading NLLB-200 CTranslate2 model from %s", model_path)

    engine.translator = ctranslate2.Translator(
        model_path,
        device="cpu",
        compute_type="int8",
        intra_threads=INTRA_THREADS,
        inter_threads=INTER_THREADS,
    )
    engine.tokenizer = AutoTokenizer.from_pretrained(MODEL_REPO_ID)
    logger.info("Translation engine ready.")

    try:
        yield
    finally:
        engine.translator = None
        engine.tokenizer = None
        logger.info("Translation engine shut down.")


app = FastAPI(
    title="TradeFair Multilingual Translation Microservice",
    version="1.0.0",
    lifespan=lifespan,
)
app.state.limiter = limiter


class UserIdRateLimitMiddleware:
    """
    Pure ASGI middleware that peeks POST JSON bodies so slowapi can rate-limit
    by `user_id` without interfering with FastAPI's downstream body parsing.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.request":
                chunks.append(message.get("body", b""))
                more_body = message.get("more_body", False)
            else:
                more_body = False

        body = b"".join(chunks)
        if body:
            try:
                payload = json.loads(body)
                if isinstance(payload, dict) and isinstance(payload.get("user_id"), str):
                    scope.setdefault("state", {})["rate_limit_user_id"] = payload["user_id"]
            except ValueError:
                pass

        sent = False

        async def replay_receive() -> dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)


app.add_middleware(UserIdRateLimitMiddleware)


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(_request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Return clean JSON HTTP 429 when a user exceeds 10 requests/minute."""
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={
            "error": "rate_limit_exceeded",
            "detail": f"Rate limit exceeded ({exc.detail}). Maximum 10 requests per minute per user.",
        },
    )


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


def _validate_lang(code: str) -> str:
    cleaned = code.strip()
    if cleaned not in SUPPORTED_LANGUAGES:
        supported = ", ".join(sorted(SUPPORTED_LANGUAGES))
        raise ValueError(f"Unsupported language code '{cleaned}'. Supported: {supported}")
    return cleaned


class TranslateRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    source_lang: str = Field(..., min_length=4, max_length=16)
    target_lang: str = Field(..., min_length=4, max_length=16)
    user_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("source_lang", "target_lang")
    @classmethod
    def check_lang(cls, value: str) -> str:
        return _validate_lang(value)


class TranslateResponse(BaseModel):
    translated_text: str
    source_lang: str
    target_lang: str
    cached: bool


class ChatPipelineRequest(BaseModel):
    user_message: str = Field(..., min_length=1, max_length=4000)
    user_lang: str = Field(..., min_length=4, max_length=16)
    ai_name: str = Field(..., min_length=1, max_length=128)
    user_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("user_lang")
    @classmethod
    def check_lang(cls, value: str) -> str:
        return _validate_lang(value)


class ChatPipelineResponse(BaseModel):
    reply: str


class BatchTranslateRequest(BaseModel):
    texts: dict[str, str] = Field(..., min_length=1, max_length=250)
    source_lang: str = Field(..., min_length=4, max_length=16)
    target_lang: str = Field(..., min_length=4, max_length=16)
    user_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("source_lang", "target_lang")
    @classmethod
    def check_lang(cls, value: str) -> str:
        return _validate_lang(value)


class BatchTranslateResponse(BaseModel):
    translations: dict[str, str]
    source_lang: str
    target_lang: str


# ---------------------------------------------------------------------------
# Translation Helper
# ---------------------------------------------------------------------------


def translate_text(text: str, source_lang: str, target_lang: str) -> tuple[str, bool]:
    """
    Translate `text` from `source_lang` to `target_lang`.
    Returns `(translated_text, cache_hit)`.
    """
    # Short-circuit immediately when source and target languages match.
    if source_lang == target_lang:
        return text, False

    cache_key = (text, source_lang, target_lang)
    with _cache_lock:
        cached_value = _translation_cache.get(cache_key)
    if cached_value is not None:
        return cached_value, True

    if engine.translator is None or engine.tokenizer is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Translation model is still loading.",
        )

    # Set source language on NLLB tokenizer and encode to token strings for CTranslate2.
    engine.tokenizer.src_lang = source_lang
    encoded_ids = engine.tokenizer.encode(text, truncation=True, max_length=MAX_BATCH_TOKENS)
    source_tokens = engine.tokenizer.convert_ids_to_tokens(encoded_ids)

    results = engine.translator.translate_batch(
        [source_tokens],
        target_prefix=[[target_lang]],
        max_decoding_length=MAX_BATCH_TOKENS,
        beam_size=1,  # Greedy decoding keeps CPU/ARM latency low.
    )

    output_tokens = results[0].hypotheses[0]
    # Drop the leading target language token if CTranslate2 includes it in the hypothesis.
    if output_tokens and output_tokens[0] == target_lang:
        output_tokens = output_tokens[1:]

    output_ids = engine.tokenizer.convert_tokens_to_ids(output_tokens)
    translated = engine.tokenizer.decode(output_ids, skip_special_tokens=True).strip()

    with _cache_lock:
        _translation_cache[cache_key] = translated

    return translated, False


def query_my_database_ai(english_text: str, ai_name: str) -> str:
    """
    Placeholder for TradeFair's English-language database AI.
    Replace this body with an HTTP call or direct import to `ai_service.brain`.
    """
    return f"[{ai_name}] Received your request: {english_text}"


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "model_loaded": engine.translator is not None and engine.tokenizer is not None,
        "supported_languages": list(SUPPORTED_LANGUAGES.keys()),
    }


@app.post("/translate", response_model=TranslateResponse)
@limiter.limit("10/minute")
async def translate_endpoint(request: Request, payload: TranslateRequest) -> TranslateResponse:
    translated, cache_hit = translate_text(
        text=payload.text,
        source_lang=payload.source_lang,
        target_lang=payload.target_lang,
    )
    return TranslateResponse(
        translated_text=translated,
        source_lang=payload.source_lang,
        target_lang=payload.target_lang,
        cached=cache_hit,
    )


@app.post("/chat-pipeline", response_model=ChatPipelineResponse)
@limiter.limit("10/minute")
async def chat_pipeline_endpoint(
    request: Request,
    payload: ChatPipelineRequest,
) -> ChatPipelineResponse:
    # Step 1: Translate incoming message to English (skipped if already eng_Latn).
    english_query, _ = translate_text(
        text=payload.user_message,
        source_lang=payload.user_lang,
        target_lang="eng_Latn",
    )

    # Step 2: Query the English-only database AI.
    english_reply = query_my_database_ai(english_query, payload.ai_name)

    # Step 3: Translate AI reply back into the user's language (skipped if eng_Latn).
    localized_reply, _ = translate_text(
        text=english_reply,
        source_lang="eng_Latn",
        target_lang=payload.user_lang,
    )
    return ChatPipelineResponse(reply=localized_reply)


@app.post("/translate-batch", response_model=BatchTranslateResponse)
@limiter.limit("10/minute")
async def translate_batch_endpoint(
    request: Request,
    payload: BatchTranslateRequest,
) -> BatchTranslateResponse:
    """Translate a keyed dictionary of UI strings in one request."""
    translations: dict[str, str] = {}
    for key, text in payload.texts.items():
        if not text:
            translations[key] = text
            continue
        translated, _ = translate_text(
            text=text,
            source_lang=payload.source_lang,
            target_lang=payload.target_lang,
        )
        translations[key] = translated
    return BatchTranslateResponse(
        translations=translations,
        source_lang=payload.source_lang,
        target_lang=payload.target_lang,
    )
