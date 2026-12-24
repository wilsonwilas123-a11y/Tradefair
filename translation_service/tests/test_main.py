"""Tests for translation_service endpoints, caching, and per-user rate limiting."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as ts_main  # noqa: E402


@pytest.fixture(autouse=True)
def reset_engine_and_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide deterministic mock translator/tokenizer and clean cache/limiter per test."""
    with ts_main._cache_lock:
        ts_main._translation_cache.clear()
    ts_main.limiter.reset()

    mock_tokenizer = MagicMock()
    mock_tokenizer.encode.return_value = [101, 102]
    mock_tokenizer.convert_ids_to_tokens.return_value = ["▁Hello", "</s>"]
    mock_tokenizer.convert_tokens_to_ids.return_value = [201, 202]
    mock_tokenizer.decode.return_value = "Translated output"

    mock_translator = MagicMock()
    mock_translator.translate_batch.return_value = [
        SimpleNamespace(hypotheses=[["pcm_Latn", "▁How", "▁far"]])
    ]

    monkeypatch.setattr(ts_main.engine, "translator", mock_translator)
    monkeypatch.setattr(ts_main.engine, "tokenizer", mock_tokenizer)


def test_health_reports_loaded_and_all_13_locales() -> None:
    client = TestClient(ts_main.app, raise_server_exceptions=True)
    # Bypass lifespan model download by calling route directly without context manager
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["model_loaded"] is True
    assert len(body["supported_languages"]) == 13
    assert "pcm_Latn" in body["supported_languages"]
    assert "zho_Hant" in body["supported_languages"]


def test_translate_same_language_short_circuits() -> None:
    client = TestClient(ts_main.app)
    resp = client.post(
        "/translate",
        json={
            "text": "Good morning",
            "source_lang": "eng_Latn",
            "target_lang": "eng_Latn",
            "user_id": "u_same",
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "translated_text": "Good morning",
        "source_lang": "eng_Latn",
        "target_lang": "eng_Latn",
        "cached": False,
    }
    ts_main.engine.translator.translate_batch.assert_not_called()


def test_translate_caches_subsequent_identical_requests() -> None:
    client = TestClient(ts_main.app)
    payload = {
        "text": "How are you?",
        "source_lang": "eng_Latn",
        "target_lang": "pcm_Latn",
        "user_id": "u_cache",
    }
    first = client.post("/translate", json=payload)
    second = client.post("/translate", json=payload)

    assert first.status_code == 200
    assert first.json()["cached"] is False
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert ts_main.engine.translator.translate_batch.call_count == 1


def test_translate_batch_translates_all_keys() -> None:
    client = TestClient(ts_main.app)
    resp = client.post(
        "/translate-batch",
        json={
            "texts": {"hello": "Hello", "bye": "Goodbye"},
            "source_lang": "eng_Latn",
            "target_lang": "yor_Latn",
            "user_id": "u_batch",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert set(data["translations"].keys()) == {"hello", "bye"}


def test_chat_pipeline_returns_reply() -> None:
    client = TestClient(ts_main.app)
    resp = client.post(
        "/chat-pipeline",
        json={
            "user_message": "Abeg check my sales",
            "user_lang": "pcm_Latn",
            "ai_name": "TradeFair AI",
            "user_id": "u_chat",
        },
    )
    assert resp.status_code == 200
    assert "reply" in resp.json()


def test_rate_limit_enforces_10_requests_per_minute_per_user() -> None:
    client = TestClient(ts_main.app)
    payload = {
        "text": "Hello",
        "source_lang": "eng_Latn",
        "target_lang": "eng_Latn",
        "user_id": "u_limited",
    }
    for _ in range(10):
        ok_resp = client.post("/translate", json=payload)
        assert ok_resp.status_code == 200

    limited_resp = client.post("/translate", json=payload)
    assert limited_resp.status_code == 429
    assert limited_resp.json()["error"] == "rate_limit_exceeded"
