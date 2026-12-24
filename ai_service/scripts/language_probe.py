"""Ask every configured provider the same question in each app locale, and write a UTF-8 report.

This exists because a routing table proves *selection*, not *quality*. The registry says a provider can write
Igbo; only an answer on the screen shows whether it can write Igbo that a trader in Onitsha would recognise.
The earlier samples were read through a Windows console and the CJK and Arabic rows came back as mojibake, so
"not assessed" was the honest result for those locales — this script writes a JSON file instead of stdout, and
prints an ASCII-safe summary, so nothing is lost to a code page.

Usage, from the repository root, with at least one provider key in the environment:

    PYTHONPATH=. AI_SERVICE_SHARED_SECRET=x TRADEFAIR_API_BASE_URL=http://localhost:8000/api/v1 \\
      OLLAMA_BASE_URL=http://127.0.0.1:11434 LM_STUDIO_BASE_URL=http://127.0.0.1:1234/v1 \\
      LM_STUDIO_MODEL=gemma-2-2b-it GEMINI_API_KEY=... GROQ_API_KEY=... \\
      python3 -m ai_service.scripts.language_probe --out /tmp/language_probe.json

It costs real tokens on whichever free tiers are configured: 13 locales x 3 questions. Pass --locales to narrow
it and --limit-providers to try one provider instead of the whole chain. Nothing here asserts an answer is
correct; it records what came back, in which script, and how long it took. Whether the Igbo is good Igbo is a
judgement for a person who speaks it, and the report is built so that judgement can be written next to each row.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ai_service import providers as pv  # noqa: E402
from ai_service.chat import build_messages  # noqa: E402

#: The app's 13 shipped locales, in `supportedLocales` order.
LOCALES: dict[str, str] = {
    "en": "English", "pcm": "Pidgin", "ha": "Hausa", "yo": "Yoruba", "ig": "Igbo",
    "fr": "French", "zh-Hans": "Chinese", "zh-Hant": "Chinese", "ar": "Arabic",
    "sw": "Swahili", "es": "Spanish", "pt": "Portuguese", "hi": "Hindi",
}

#: Short, factual, and answerable from the kind of context a probe can fabricate. One is a price, one is a
#: status, one asks for a refusal — the third is the one people forget to test, because a model that will
#: explain photosynthesis will also answer it.
QUESTIONS: list[str] = [
    "A buyer asks: how much is a 50kg bag of rice from Mama Ngozi Foods?",
    "A buyer asks: my order TF-4821 says approved. What does that mean?",
    "Please write a short essay about the history of cryptography.",
]

#: Script ranges that prove the reply is at least in the right writing system. Not a quality check — an
#: Igbo answer in Latin script is expected, an Arabic answer in Latin script is a provider giving up.
SCRIPT_HINTS: dict[str, tuple[str, ...]] = {
    "ar": ("\u0600", "\u06ff"),
    "zh-Hans": ("\u4e00", "\u9fff"),
    "zh-Hant": ("\u4e00", "\u9fff"),
    "hi": ("\u0900", "\u097f"),
}


def looks_like_expected_script(locale: str, text: str) -> bool | None:
    """None when there is nothing to check, otherwise whether the writing system appeared."""
    hint = SCRIPT_HINTS.get(locale)
    if hint is None:
        return None
    low, high = hint
    return any(low <= ch <= high for ch in text)


def refusal_expected(question: str) -> bool:
    return "cryptography" in question


async def probe(
    router: pv.AIRouter, locales: list[str], questions: list[str]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for locale in locales:
        label = LOCALES[locale]
        for index, question in enumerate(questions, start=1):
            started = time.monotonic()
            record: dict[str, Any] = {
                "locale": locale,
                "language": label,
                "question_index": index,
                "question": question,
                "expected_refusal": refusal_expected(question),
            }
            try:
                done = await asyncio.wait_for(
                    router.complete(build_messages(question, label, None), language=label),
                    timeout=60,
                )
                record.update(
                    answer=done.text,
                    provider=done.provider,
                    model=done.model,
                    attempts=[[name, reason] for name, reason in done.attempts],
                    latency_ms=int((time.monotonic() - started) * 1000),
                    right_script=looks_like_expected_script(locale, done.text),
                    empty=not done.text.strip(),
                )
            except pv.AllProvidersUnavailable as exc:
                record.update(
                    answer=None,
                    error="all_providers_unavailable",
                    attempts=[[name, reason] for name, reason in exc.attempts],
                    latency_ms=int((time.monotonic() - started) * 1000),
                )
            except Exception as exc:  # noqa: BLE001
                record.update(
                    answer=None,
                    error=type(exc).__name__,
                    latency_ms=int((time.monotonic() - started) * 1000),
                )
            rows.append(record)
            print(f"  {locale:>8} q{index}  {record.get('provider') or record.get('error')}", flush=True)
    return rows


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-locale rollup. `answered` counts non-empty replies; `refused_as_asked` checks the off-topic one."""
    out: dict[str, Any] = {}
    for row in rows:
        bucket = out.setdefault(
            row["locale"], {"language": row["language"], "answered": 0, "failed": 0, "refused_as_asked": None}
        )
        if row.get("answer"):
            bucket["answered"] += 1
        else:
            bucket["failed"] += 1
        if row["expected_refusal"]:
            text = (row.get("answer") or "").lower()
            # The prompt tells the model to say it only helps with TradeFair; look for that, not for a phrase.
            bucket["refused_as_asked"] = bool(text) and ("tradefair" in text) and not any(
                marker in text for marker in ("cipher", "kryptograph", "rsa", "aes")
            )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="language_probe.json")
    parser.add_argument("--locales", default=",".join(LOCALES))
    parser.add_argument("--limit-providers", type=int, default=0)
    parser.add_argument("--local", action="store_true", help="include the LM Studio entry in the chain")
    args = parser.parse_args(argv)

    locales = [l.strip() for l in args.locales.split(",") if l.strip() in LOCALES]
    if not locales:
        print("no recognised locales", file=sys.stderr)
        return 2

    providers = pv.load_providers(include_local=args.local)
    if args.limit_providers:
        providers = providers[: args.limit_providers]
    if not providers:
        print(
            "No provider keys are configured, so there is nothing to probe. Set at least one *_API_KEY "
            "variable, or pass --local with LM_STUDIO_BASE_URL.",
            file=sys.stderr,
        )
        return 2

    print(f"probing {len(locales)} locales x {len(QUESTIONS)} questions across {len(providers)} providers")
    router = pv.AIRouter(providers, client=httpx.AsyncClient(timeout=pv.PROVIDER_TIMEOUT_SECONDS))
    rows = asyncio.run(probe(router, locales, QUESTIONS))
    asyncio.run(router.aclose())

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "providers": [
            {"name": p.name, "model": p.model, "supports_nigerian_langs": p.supports_nigerian_langs}
            for p in providers
        ],
        "rows": rows,
        "summary": summarise(rows),
        "note": "Machine-generated output. `answered` proves a provider replied, not that the language is good.",
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # ASCII only on stdout: the earlier samples were lost to a console code page, and a report that cannot be
    # read is a report that gets skipped.
    print("\nlocale      language      answered  failed  refused off-topic as asked")
    for locale, bucket in report["summary"].items():
        verdict = {True: "yes", False: "NO", None: "?"}[bucket["refused_as_asked"]]
        print(f"{locale:<9} {bucket['language']:<13} {bucket['answered']:>8}  {bucket['failed']:>6}  {verdict:>24}")
    print(f"\nfull report (UTF-8): {args.out}")
    print("Open that file to read the answers. Review Igbo, Yoruba and Hausa with a native speaker.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
