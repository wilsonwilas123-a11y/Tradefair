"""Accessible challenge: short text questions for keyboard and screen-reader users.

The visual maze needs a pointer, so it excludes people who cannot use one. This module
generates the alternative: a few questions, each with a server-side answer. The answers
never leave the server; the client only sees prompts.

Anti-automation properties shared with the maze path (enforced in challenge_router):
  * PoW-gated issuance (same seed/nonce flow as the maze, single-use seed),
  * server-authoritative state (questions and answers live in KV, keyed by a random id),
  * single-use: a success or the last allowed wrong attempt spends the challenge,
  * expiry (CHALLENGE_TTL_SECONDS), and per-fingerprint / per-IP issuance limits.

Known gap, stated plainly: text questions can be answered by software, and the maze's
visual parsing cost does not carry over. The PoW cost, single use, and rate limits are
what bound a bot here. See docs/ACCESSIBILITY_CHALLENGE.md.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

WORDS = (
    "harbour", "lantern", "meadow", "compass", "pepper", "silver",
    "bridge", "market", "garden", "rocket", "window", "anchor",
)

_RNG = secrets.SystemRandom()


@dataclass(frozen=True)
class Question:
    prompt: str
    answer: str  # normalized, server-side only


def _arithmetic() -> Question:
    a, b = _RNG.randint(12, 49), _RNG.randint(12, 49)
    return Question(f"What is {a} plus {b}? Type the number.", str(a + b))


def _letter_count() -> Question:
    word = _RNG.choice(WORDS)
    return Question(f"How many letters are in the word '{word}'? Type the number.", str(len(word)))


def _reverse() -> Question:
    word = _RNG.choice(WORDS)
    return Question(f"Type the word '{word}' spelled backwards, in lower case.", word[::-1])


_KINDS = (_arithmetic, _letter_count, _reverse)


def make_questions(count: int) -> list[Question]:
    """``count`` questions, each of a different kind where possible, in random order."""
    kinds = list(_KINDS)
    _RNG.shuffle(kinds)
    out: list[Question] = []
    for i in range(count):
        out.append(kinds[i % len(kinds)]())
    return out


def normalize(answer: object) -> str:
    text = str(answer if answer is not None else "").strip().lower()
    # Numeric answers compare by value ("048" == "48"); words compare as typed.
    if text.isdigit():
        return str(int(text))
    return text


def check(questions: list[dict], answers: list[object]) -> bool:
    """True only when every answer matches, in order. A missing answer is wrong."""
    if len(answers) != len(questions):
        return False
    return all(normalize(given) == q["answer"] for q, given in zip(questions, answers))
