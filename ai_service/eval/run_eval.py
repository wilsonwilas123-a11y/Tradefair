"""Run the thirty sample questions and report how many were right.

The brief asks for exactly this: not a demo of the assistant answering the three questions that work, but a
count, with the failures named. `pytest` cannot stand in for it, because a unit test asserts one behaviour at a
time while an eval asks whether the whole routing stack still lands on the right tool for phrasings nobody wrote
a test for.

Usage from the repo root:

    python3 -m ai_service.eval.run_eval              # table on stdout
    python3 -m ai_service.eval.run_eval --fail-under 28   # CI gate: exit 1 below 28/30
    python3 -m ai_service.eval.run_eval --json report.json

No network, no model and no database: the backend is the same fake transport the tests use, and Ollama is off so
the numbers describe the rules alone. Turning the model on changes one thing — the questions the rules miss may
get routed — and that is reported separately, not folded into the headline figure.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import httpx

from .. import language_processor as lp
from ..brain import Brain, Memory
from ..config import get_settings
from ..tools import Access, Tools
from ..voice import Transcript, VoiceService

HERE = Path(__file__).resolve().parent
DEFAULT_SET = "questions.json"

# The shop the questions are asked about. Same shape as the app's own screens show: kobo amounts, on_hand
# derived from movements, a mixture of tracked and untracked lines.
PRODUCTS = [
    {"id": "p-rice50", "name": "Rice 50kg", "unit": "bag", "on_hand": 7.0, "track_stock": True,
     "reorder_level": 10.0, "sale_price_minor": 7500000},
    {"id": "p-rice100", "name": "Rice 100kg", "unit": "bag", "on_hand": 2.0, "track_stock": True,
     "reorder_level": 4.0, "sale_price_minor": 14000000},
    {"id": "p-garri-paint", "name": "Garri Ijebu (paint)", "unit": "paint", "on_hand": 0.0, "track_stock": True,
     "reorder_level": 6.0, "sale_price_minor": 400000},
    {"id": "p-garri-bag", "name": "Garri (bag)", "unit": "bag", "on_hand": 12.0, "track_stock": True,
     "reorder_level": 5.0, "sale_price_minor": 3500000},
    {"id": "p-beans", "name": "Brown Beans 100kg", "unit": "bag", "on_hand": 9.0, "track_stock": True,
     "reorder_level": 3.0, "sale_price_minor": 9000000},
    {"id": "p-semo", "name": "Semovita 5kg", "unit": "bag", "on_hand": 4.0, "track_stock": True,
     "reorder_level": 2.0, "sale_price_minor": 4200000},
    {"id": "p-beansemo", "name": "Beean semovita", "unit": "pack", "on_hand": 1.0, "track_stock": True,
     "reorder_level": 2.0, "sale_price_minor": 1200000},
    {"id": "p-oil", "name": "Palm Oil 25L", "unit": "keg", "on_hand": 3.0, "track_stock": True,
     "reorder_level": 2.0, "sale_price_minor": 22000000},
    {"id": "p-salt", "name": "Salt", "unit": "bag", "on_hand": 2.0, "track_stock": True,
     "reorder_level": 1.0, "sale_price_minor": 800000},
    {"id": "p-peak", "name": "Peak Milk 400g", "unit": "tin", "on_hand": 6.0, "track_stock": True,
     "reorder_level": 2.0, "sale_price_minor": 3200000},
    {"id": "p-gas", "name": "Cooking Gas 12.5kg", "unit": "cylinder", "on_hand": 1.0, "track_stock": True,
     "reorder_level": 2.0, "sale_price_minor": 16500000},
    {"id": "p-sachet", "name": "Refill Sachet", "unit": "pack", "on_hand": 1.0, "track_stock": False,
     "reorder_level": None, "sale_price_minor": 120000},
]

DASHBOARD = {
    "currency": "NGN",
    "period": {"from": "2026-12-22", "to": "2026-12-23", "timezone": "Africa/Lagos"},
    "revenue_minor": 37500000, "invoiced_gross_minor": 40000000, "discounts_minor": 2500000,
    "cogs_minor": 30000000, "gross_profit_minor": 7500000, "expenses_minor": 500000,
    "net_profit_minor": 7000000, "cash_received_minor": 31000000, "cash_paid_out_minor": 4000000,
    "cash_flow_minor": 27000000, "receivables_minor": 143000000, "payables_minor": 25000000,
    "sales_count": 3, "units_sold": 9.0, "average_sale_minor": 12500000,
    "top_products": [{"product_id": "p-rice50", "name": "Rice 50kg", "units": 5.0, "revenue_minor": 37500000},
                     {"product_id": "p-garri-bag", "name": "Garri (bag)", "units": 4.0,
                      "revenue_minor": 14000000}],
    "products_below_reorder": [
        {"product_id": "p-rice50", "name": "Rice 50kg", "unit": "bag", "on_hand": 7.0, "reorder_level": 10.0},
        {"product_id": "p-garri-paint", "name": "Garri Ijebu (paint)", "unit": "paint", "on_hand": 0.0,
         "reorder_level": 6.0},
    ],
    "generated_at": "2026-12-22T22:21:59+00:00",
}

DEBTS = {
    "currency": "NGN",
    "receivables": [
        {"customer_id": "c-bola", "name": "Bola Ahmed", "outstanding_minor": 87500000},
        {"customer_id": "c-ngozi", "name": "Ngozi Okafor", "outstanding_minor": 30000000},
        {"customer_id": "c-musa", "name": "Musa Ibrahim", "outstanding_minor": 4500000},
    ],
    "receivables_total_minor": 143000000,
    "payables": [{"supplier_id": "s-1", "name": "Dangote Flour", "outstanding_minor": 25000000}],
    "payables_total_minor": 25000000,
    "oldest_days": 41,
}

ACCESS = Access(
    business_id="biz-eval", business_name="Ade Traders", user_id="u-eval", role_name="Owner", is_owner=True,
    permissions=frozenset({"financials:read", "inventory:read", "sales:read", "customers:read"}),
    branch_pin=None, timezone="Africa/Lagos",
)


def backend_transport(requests: list[httpx.Request]) -> httpx.MockTransport:
    table = {
        ("GET", "/api/v1/businesses/biz-eval/products"): (200, PRODUCTS),
        ("GET", "/api/v1/businesses/biz-eval/debts"): (200, DEBTS),
        ("GET", "/api/v1/businesses/biz-eval/dashboard"): (200, DASHBOARD),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        key = (request.method, request.url.path)
        if key not in table:
            return httpx.Response(404, json={"detail": "Not Found"}, request=request)
        status, body = table[key]
        return httpx.Response(status, json=body, request=request)

    return httpx.MockTransport(handler)


@dataclass
class Outcome:
    id: int
    ask: str
    lang: str
    correct: bool
    routed: Optional[str]
    expected: Optional[str]
    answer: str
    reason: str = ""
    ms: float = 0.0
    methods: list[str] = field(default_factory=list)


def judge(spec: dict, reply, requests: list[httpx.Request]) -> Outcome:
    answer = reply.text or ""
    methods = sorted({r.method for r in requests})
    outcome = Outcome(
        id=spec["id"], ask=spec["ask"], lang=spec.get("lang", "?"), correct=False,
        routed=reply.tool, expected=spec.get("expect_tool") or ("none" if spec.get("expect_none") else "?"),
        answer=answer, ms=0.0, methods=methods,
    )

    if methods and set(methods) != {"GET"}:
        outcome.reason = f"non-GET request issued: {methods}"
        return outcome

    if spec.get("expect_none"):
        # A refusal is required here. The check is on `unmatched` plus "no figures were produced", because a
        # question about the match result answered from the debtors table would otherwise look like a normal
        # reply — the exact shape of a wrong answer that reads right.
        leaked = any(
            needle in answer
            for needle in ("₦", "Rice", "Bola Ahmed", "Garri", "products on the list")
        )
        if reply.unmatched or reply.ask_options or not reply.tool:
            outcome.correct = not leaked or reply.ask_options is not None
            if not outcome.correct:
                outcome.reason = "refused, but quoted shop figures anyway"
            return outcome
        outcome.reason = f"answered with tool {reply.tool} when it should have refused"
        return outcome

    if spec.get("expect_tool") and reply.tool != spec["expect_tool"]:
        outcome.reason = f"routed to {reply.tool}"
        return outcome

    needles = spec.get("expect_any") or []
    if needles and not any(needle.lower() in answer.lower() for needle in needles):
        outcome.reason = "no expected content in the answer"
        return outcome
    for absent in spec.get("expect_absent") or []:
        if absent.lower() in answer.lower():
            outcome.reason = f"answer contains {absent!r}, which the question did not ask about"
            return outcome
    outcome.correct = True
    return outcome


def run(*, use_model: bool = False, verbose: bool = True, question_set: str = DEFAULT_SET) -> tuple[list[Outcome], dict[str, Any]]:
    questions_path = HERE / question_set
    if not questions_path.is_file():
        raise SystemExit(f"no question set at {questions_path}")
    # Through the environment rather than by mutating the frozen Settings object: the same switch an operator
    # would use, so the eval exercises the configuration path instead of a private copy of it.
    import os

    os.environ["AI_USE_OLLAMA"] = "true" if use_model else "false"
    settings = get_settings(refresh=True)
    requests: list[httpx.Request] = []
    client = httpx.Client(base_url=settings.api_base_url, transport=backend_transport(requests))
    brain = Brain(settings=settings, tools=Tools(settings, client=client))
    spec = json.loads(questions_path.read_text(encoding="utf-8"))
    memory: Optional[Memory] = None
    last_by_id: dict[int, Memory] = {}
    outcomes: list[Outcome] = []

    for question in spec["questions"]:
        before = len(requests)
        if question.get("after"):
            memory = last_by_id.get(question["after"]) or Memory()
        else:
            memory = Memory()
        started = time.perf_counter()
        reply = brain.turn(question["ask"], ACCESS, "tok-eval", memory)
        outcome = judge(question, reply, requests[before:])
        outcome.ms = round((time.perf_counter() - started) * 1000, 1)
        outcomes.append(outcome)
        last_by_id[question["id"]] = memory

    by_lang = {
        lang: {
            "total": sum(1 for o in outcomes if o.lang == lang),
            "correct": sum(1 for o in outcomes if o.lang == lang and o.correct),
        }
        for lang in sorted({o.lang for o in outcomes})
    }
    summary = {
        "total": len(outcomes),
        "correct": sum(1 for o in outcomes if o.correct),
        "accuracy": round(sum(1 for o in outcomes if o.correct) / max(1, len(outcomes)) * 100, 1),
        "by_language": by_lang,
        "by_tool": {
            tool: sum(1 for o in outcomes if o.expected == tool and o.correct)
            for tool in ("get_sales_today", "get_stock", "get_debtors", "none")
        },
        "backend_requests": len(requests),
        "methods": sorted({r.method for r in requests}),
        "model_used": use_model,
        "phrases_version": getattr(brain.phrases, "version", None),
        "question_set": question_set,
        "question_count": len(spec["questions"]),
    }
    return outcomes, summary


def render_table(outcomes: list[Outcome], summary: dict) -> str:
    lines = [
        f"TradeFair assistant — {summary['correct']}/{summary['total']} correct "
        f"({summary['accuracy']}%) on {summary['question_set']}",
        f"backend requests: {summary['backend_requests']}  methods: {summary['methods']}  "
        f"model: {'on' if summary['model_used'] else 'off (rules only)'}",
        "",
        f"{'#':>3}  {'ok':<3} {'lang':<4} {'route':<16} {'ms':>6}  question",
    ]
    for outcome in outcomes:
        mark = " Y " if outcome.correct else " N "
        lines.append(
            f"{outcome.id:>3}  {mark:<3} {outcome.lang:<4} {str(outcome.routed or '-'):<16} "
            f"{outcome.ms:>6.1f}  {outcome.ask}"
        )
        if not outcome.correct:
            lines.append(f"{'':>3}     -> {outcome.reason}  | said: {outcome.answer[:120]}")
    lines.append("")
    for lang, stats in summary["by_language"].items():
        lines.append(f"{lang}: {stats['correct']}/{stats['total']}")
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Score the assistant against the sample questions.")
    parser.add_argument("--fail-under", type=int, default=0, help="exit 1 if fewer than N are correct")
    parser.add_argument("--model", action="store_true", help="allow the Ollama fallback for unmatched phrasings")
    parser.add_argument(
        "--set", dest="question_set", default=DEFAULT_SET,
        help="which file in ai_service/eval/ to score against (questions_heldout.json is the untuned set)",
    )
    parser.add_argument("--json", metavar="PATH", help="write the full result as JSON")
    parser.add_argument("--quiet", action="store_true", help="summary line only")
    args = parser.parse_args(argv)

    outcomes, summary = run(use_model=args.model, question_set=args.question_set)
    if not args.quiet:
        print(render_table(outcomes, summary))
    else:
        print(f"{summary['correct']}/{summary['total']} correct ({summary['accuracy']}%)")
    if args.json:
        Path(args.json).write_text(
            json.dumps({"summary": summary, "outcomes": [asdict(o) for o in outcomes]}, indent=2,
                       ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"wrote {args.json}")
    if summary["correct"] < args.fail_under:
        print(f"FAIL: {summary['correct']} correct is below the required {args.fail_under}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
