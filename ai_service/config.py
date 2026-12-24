"""Every URL, secret and limit the assistant uses, from the environment.

Nothing here has a production value baked in, and nothing here is optional enough to be guessed at: the
service refuses to start if a URL is missing or if a non-local URL is plain HTTP. Both choices are deliberate.

The scheme rule is the one that looks fussy and is not. This service forwards the trader's own bearer token
to the backend. Over HTTP outside a development machine, that token is readable by anyone on the path — the
same consequence as leaking a password, for the whole life of the session. A developer pointing at
`localhost:8000` is fine; a deployment pointing at `http://api.internal` is a mistake worth failing loudly on
at boot rather than discovering in a log a month later.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})


class ConfigError(RuntimeError):
    """The service will not start. Raised with the fix in the message, not a stack trace to decode."""


def _required(name: str) -> str:
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise ConfigError(
            f"{name} is not set. Copy ai_service/.env.example to .env and fill it in; "
            "this service has no default endpoints on purpose."
        )
    return value


def _checked_url(name: str, *, allow_http: bool = True) -> str:
    """Absolute URL, and HTTPS unless it is a loopback host."""
    raw = _required(name)
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigError(f"{name} must be a full URL including scheme, got {raw!r}.")
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and host not in LOCAL_HOSTS:
        raise ConfigError(
            f"{name} uses plain http for host {host!r}. This service forwards the trader's bearer token, "
            "so http is only allowed for localhost development. Use https:// — or set "
            "AI_ALLOW_INSECURE_HTTP=true if you are certain you are on a trusted private network."
        )
    if parsed.scheme == "http" and not allow_http:
        raise ConfigError(f"{name} must use https.")
    return raw.rstrip("/")


def _int(name: str, default: int, *, minimum: int = 1, maximum: int = 10_000) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}.") from exc
    if not minimum <= value <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}, got {value}.")
    return value


def _bool(name: str, default: bool = False) -> bool:
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be true or false, got {raw!r}.")


@dataclass(frozen=True)
class Settings:
    api_base_url: str
    shared_secret: str
    lm_studio_base_url: str
    lm_studio_model: str
    #: Whether the local model is one of the chat providers. Off by default: the cloud registry is the
    #: deployment now, and a box that has LM Studio configured but does not want it in the rotation should not
    #: have to unset a URL to take it out.
    lm_studio_enabled: bool
    ollama_base_url: str
    ollama_model: str
    whisper_model: str
    whisper_model_dir: str
    request_timeout_seconds: float
    backend_timeout_seconds: float
    model_timeout_seconds: float
    max_question_chars: int
    max_audio_bytes: int
    max_audio_seconds: float
    whisper_compute_type: str
    max_concurrent_transcriptions: int
    transcription_queue_limit: int
    provider_timeout_seconds: float
    rate_limit_requests: int
    rate_limit_window_seconds: int
    cache_ttl_seconds: int
    cache_max_entries: int
    allow_insecure_http: bool
    log_unmatched_questions: bool
    ollama_enabled: bool
    version: str = field(default="0.1.0")

    @classmethod
    def load(cls) -> "Settings":
        allow_http = _bool("AI_ALLOW_INSECURE_HTTP", False)
        return cls(
            # The backend is the only source of numbers. There is no database URL here by design:
            # this service has no business opening a connection to the traders' data.
            api_base_url=_checked_url("TRADEFAIR_API_BASE_URL"),
            shared_secret=_required("AI_SERVICE_SHARED_SECRET"),
            # UI catalog translation runs through the private AI service, then to the LM Studio
            # OpenAI-compatible endpoint. These settings belong to this service, not mobile clients.
            lm_studio_base_url=_checked_url("LM_STUDIO_BASE_URL"),
            lm_studio_model=_required("LM_STUDIO_MODEL"),
            lm_studio_enabled=_bool("AI_USE_LM_STUDIO", False),
            # Ollama is expected to be private. A public URL is allowed (self-hosting on a LAN box is a
            # normal ARM64 setup) but it must be https, or http with the explicit insecure flag.
            ollama_base_url=_checked_url("OLLAMA_BASE_URL"),
            ollama_model=os.environ.get("OLLAMA_MODEL", "llama3.2:3b").strip(),
            whisper_model=os.environ.get("WHISPER_MODEL", "tiny").strip(),
            # Where setup.sh put the downloaded weights. Loading from a directory instead of a hub name is what
            # makes the difference between "the first voice note takes two minutes" and a cold start that cannot
            # reach huggingface.co at all — a shop server behind a firewall is the normal case here.
            whisper_model_dir=os.environ.get("WHISPER_MODEL_DIR", "").strip(),
            request_timeout_seconds=float(_int("AI_REQUEST_TIMEOUT_SECONDS", 20, minimum=1, maximum=120)),
            backend_timeout_seconds=float(_int("AI_BACKEND_TIMEOUT_SECONDS", 8, minimum=1, maximum=60)),
            model_timeout_seconds=float(_int("AI_MODEL_TIMEOUT_SECONDS", 15, minimum=1, maximum=120)),
            max_question_chars=_int("AI_MAX_QUESTION_CHARS", 400, minimum=10, maximum=4000),
            max_audio_bytes=_int("AI_MAX_AUDIO_BYTES", 4_000_000, minimum=1024, maximum=100_000_000),
            max_audio_seconds=float(_int("AI_MAX_AUDIO_SECONDS", 25, minimum=1, maximum=300)),
            whisper_compute_type=os.environ.get("WHISPER_COMPUTE_TYPE", "int8").strip() or "int8",
            max_concurrent_transcriptions=_int("AI_MAX_CONCURRENT_TRANSCRIPTIONS", 1, minimum=1, maximum=8),
            transcription_queue_limit=_int("AI_TRANSCRIPTION_QUEUE_LIMIT", 4, minimum=1, maximum=64),
            # One provider's own ceiling. The whole request can still take this × the number of providers in the
            # worst case, which is why the backend's own timeout is the bigger number.
            provider_timeout_seconds=float(_int("AI_PROVIDER_TIMEOUT_SECONDS", 8, minimum=1, maximum=60)),
            rate_limit_requests=_int("AI_RATE_LIMIT_REQUESTS", 10, minimum=1, maximum=10_000),
            rate_limit_window_seconds=_int("AI_RATE_LIMIT_WINDOW_SECONDS", 60, minimum=1, maximum=3600),
            cache_ttl_seconds=_int("AI_CACHE_TTL_SECONDS", 20, minimum=0, maximum=3600),
            cache_max_entries=_int("AI_CACHE_MAX_ENTRIES", 256, minimum=1, maximum=100_000),
            allow_insecure_http=allow_http,
            # Consent gates the *text*, not the fact that a question was unanswerable. Without it the
            # service logs "one question did not match", never the words a trader typed about their shop.
            log_unmatched_questions=_bool("AI_LOG_UNMATCHED_QUESTIONS", False),
            ollama_enabled=_bool("AI_USE_OLLAMA", True),
        )


_SETTINGS: Settings | None = None


def get_settings(*, refresh: bool = False) -> Settings:
    global _SETTINGS
    if _SETTINGS is None or refresh:
        _SETTINGS = Settings.load()
    return _SETTINGS


def reset_settings_cache() -> None:
    """Tests set environment variables between cases; the cached object must not outlive them."""
    global _SETTINGS
    _SETTINGS = None
