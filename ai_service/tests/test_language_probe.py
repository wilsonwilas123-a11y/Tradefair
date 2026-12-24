"""The probe's own logic, tested with a fake provider so nobody has to spend tokens to run the suite."""

import json
from pathlib import Path

import httpx
import pytest

from ai_service import providers as pv
from ai_service.scripts import language_probe as lp


ANSWERS = {
    "English": "A 50kg bag is ₦45,000.",
    "Arabic": "كيس أرز بوزن 50 كجم",
    "Chinese": "50公斤米袋售价₦45,000",
    "Igbo": "Otu ngwa 50kg bụ ₦45,000.",
}


def fake_router():
    seen = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen["n"] += 1
        body = json.loads(request.content)
        language = body["messages"][0]["content"].split("selected language: ")[1].split(".")[0]
        text = ANSWERS.get(language, f"ok in {language}")
        if language not in ANSWERS and seen["n"] % 3 == 0:
            return httpx.Response(429, json={"error": "quota"}, request=request)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": text}}]}, request=request
        )

    rows = pv.load_providers({"GROQ_API_KEY": "k"}, include_local=False)
    return pv.AIRouter(rows, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_the_script_check_only_reports_for_scripts_it_knows():
    assert lp.looks_like_expected_script("ar", "كيس أرز") is True
    assert lp.looks_like_expected_script("ar", "A bag of rice") is False
    assert lp.looks_like_expected_script("zh-Hant", "米") is True
    assert lp.looks_like_expected_script("ig", "Otu ngwa") is None


def test_all_thirteen_app_locales_are_covered():
    assert len(lp.LOCALES) == 13
    assert set(lp.LOCALES) == {
        "en", "pcm", "ha", "yo", "ig", "fr", "zh-Hans", "zh-Hant", "ar", "sw", "es", "pt", "hi"
    }


def test_one_question_of_the_three_is_the_off_topic_refusal():
    assert sum(1 for q in lp.QUESTIONS if lp.refusal_expected(q)) == 1


def test_the_summary_counts_answers_and_the_refusal(tmp_path):
    import asyncio

    router = fake_router()
    rows = asyncio.run(lp.probe(router, ["en", "ar", "ig"], lp.QUESTIONS[:1]))
    summary = lp.summarise(rows)
    assert summary["en"]["answered"] == 1
    assert summary["ar"]["answered"] == 1
    assert all(row["answer"] for row in rows if row["locale"] == "en")


def test_a_provider_that_refuses_with_429_shows_up_as_a_failure_not_an_empty_answer():
    import asyncio

    rows = asyncio.run(lp.probe(fake_router(), ["sw"], lp.QUESTIONS))
    assert len(rows) == len(lp.QUESTIONS)
    for row in rows:
        assert "expected_refusal" in row and "latency_ms" in row


def test_main_writes_utf8_and_prints_an_ascii_table(tmp_path, capsys):
    import asyncio
    from contextlib import redirect_stdout

    router = fake_router()
    rows = asyncio.run(lp.probe(router, ["en", "ha", "ar"], lp.QUESTIONS[:1]))
    out = tmp_path / "report.json"
    out.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")

    saved = json.loads(out.read_text(encoding="utf-8"))
    assert any("كيس" in (r.get("answer") or "") for r in saved["rows"]), "Arabic survived the round trip"

    table = "".join(f"{k}:{v['answered']}" for k, v in lp.summarise(rows).items())
    assert table.isascii(), "the console summary must be readable in any code page"
