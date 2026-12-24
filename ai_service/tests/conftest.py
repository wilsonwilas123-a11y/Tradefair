"""Environment the service needs, set once for the whole test package.

The service refuses to start without explicit endpoints, so the tests supply loopback ones here rather than
each case re-stating them. Nothing in these tests ever contacts a network: every HTTP client is a mock
transport, and the Ollama calls are faked the same way.
"""

import logging
import os
import sys
from pathlib import Path

import pytest

from ai_service import config as cfg

ENV = {
    "TRADEFAIR_API_BASE_URL": "http://localhost:8000/api/v1",
    "AI_SERVICE_SHARED_SECRET": "test-only-shared-secret",
    "LM_STUDIO_BASE_URL": "http://127.0.0.1:1234/v1",
    "LM_STUDIO_MODEL": "gemma-2-2b-it",
    "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
    "AI_BACKEND_TIMEOUT_SECONDS": "3",
    "AI_MAX_AUDIO_BYTES": "65536",
    "AI_MAX_AUDIO_SECONDS": "20",
    "AI_MAX_CONCURRENT_TRANSCRIPTIONS": "2",
    "AI_TRANSCRIPTION_QUEUE_LIMIT": "2",
    "AI_CACHE_TTL_SECONDS": "20",
    "AI_MODEL_TIMEOUT_SECONDS": "5",
    "AI_USE_OLLAMA": "false",
    "AI_LOG_UNMATCHED_QUESTIONS": "false",
}


BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if BACKEND_DIR.is_dir() and str(BACKEND_DIR) not in sys.path:
    # So the tests can read the backend's real permission registry. The AI service ships without the backend
    # tree, hence the is_dir() guard: in that deployment the one test that needs it skips rather than fails.
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture(autouse=True)
def _environment(monkeypatch):
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    for key in ("AI_ALLOW_INSECURE_HTTP", "AI_CACHE_TTL_SECONDS", "AI_RATE_LIMIT_REQUESTS"):
        monkeypatch.delenv(key, raising=False)
    cfg.reset_settings_cache()
    yield
    cfg.reset_settings_cache()


@pytest.fixture
def ai_logs():
    """Collected lines from the service's own logger.

    `logs.setup_logging` sets propagate=False so a line is not written twice through the root logger, which also
    means pytest's caplog — attached to the root — cannot see them. The fixture attaches its own handler instead.
    A test that "verified" logging through caplog would have been verifying nothing at all.
    """
    records: list[str] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:  # pragma: no cover - signature is the parent's
            records.append(record.getMessage())

    logger = logging.getLogger("tradefair.ai")
    handler = Collect()
    logger.addHandler(handler)
    try:
        yield records
    finally:
        logger.removeHandler(handler)


@pytest.fixture
def settings():
    return cfg.get_settings()
