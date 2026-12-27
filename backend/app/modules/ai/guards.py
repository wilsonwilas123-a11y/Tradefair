"""Who may ask, how often, and what may be remembered.

Both halves live in the backend rather than in the AI service because both are decisions about *people*, and
the backend is the only component that knows who is asking: it has authenticated the session, it knows the
consent state, and it can see whether the answer was built from private rows. The AI service sees a payload.

Two limits, deliberately different in shape:

* **4 per minute, rolling.** Stops a burst — an autocorrect loop, a script, somebody holding the send button.
* **The plan's daily allowance** (free: 20). A *rolling 24 hours*, not a calendar day, because a
  calendar day needs somebody to decide whose midnight it is: a trader in Lagos and a server set to UTC would
  get their allowance cut short or reset at a random hour. A rolling window answers the same question — how
  much has this person used today — without that decision being made at all. The allowance itself comes from
  the caller's entitlements (`ai:daily:<n>` plan features; unlimited plans pass no daily limit at all).

Answers are cached only when the context that produced them was public. That condition is not a performance
detail: caching a reply that quoted a trader's takings would serve those takings to the next person who typed
a similar question.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from hashlib import sha256
from typing import Any, Optional

from app.core.rate_limit import SlidingWindowLimiter, build_sliding_window
from app.modules.ai.tools import AI_TOOL_NAMES

#: What the free tier of a hosted assistant can carry before the per-user limits have to bite.
CHAT_MINUTE_LIMIT = 4
CHAT_MINUTE_WINDOW_SECONDS = 60
CHAT_DAY_LIMIT = 20
#: A rolling 24 hours, not a calendar date. See the module note.
CHAT_DAY_WINDOW_SECONDS = 86_400

#: Public answers live this long. Three minutes is short enough that a price change is not contradicted for
#: hours, and long enough that a burst of the same question costs one provider call.
CHAT_CACHE_TTL_SECONDS = 180
CHAT_CACHE_MAX_ENTRIES = 256

minute_limiter: SlidingWindowLimiter = build_sliding_window()
day_limiter: SlidingWindowLimiter = build_sliding_window()


async def reset_chat_limiters() -> None:
    await minute_limiter.reset_all()
    await day_limiter.reset_all()


class ChatLimit:
    """`None` when the request may proceed, otherwise which limit was hit and when it clears."""

    def __init__(self, kind: str, retry_after: int) -> None:
        self.kind = kind
        self.retry_after = retry_after


_DEFAULT_DAILY_LIMIT = -1


async def check_chat_limits(user_id: str, daily_limit: int | None = _DEFAULT_DAILY_LIMIT) -> Optional[ChatLimit]:
    """Ask the day limit first.

    `daily_limit` is the caller's plan allowance: omit it for the free-tier
    default (`CHAT_DAY_LIMIT`), pass an int for a paid tier, or None for an
    unlimited plan (the day check is skipped entirely; the burst limit still
    applies to everyone).

    Ordering matters for honesty: a caller who is out of daily allowance should be told that, not told to wait
    a minute and then refused again.

    One asymmetry is stated rather than hidden: `SlidingWindowLimiter.allow` charges on success and there is no
    release, so a request refused for being too fast has still spent one unit of its daily allowance. That is
    why the day check runs first (an exhausted caller gets the true reason) and why 25 a day is comfortably
    more than four minutes of tapping. Fixing it properly means a `release(key)` on the limiter, which is a
    change to every feature that shares it, not to this one.
    """
    limit = CHAT_DAY_LIMIT if daily_limit == _DEFAULT_DAILY_LIMIT else daily_limit
    if limit is not None and not await day_limiter.allow(f"ai:chat:day:{user_id}", limit, CHAT_DAY_WINDOW_SECONDS):
        retry = await day_limiter.retry_after(f"ai:chat:day:{user_id}", CHAT_DAY_WINDOW_SECONDS)
        return ChatLimit("daily", retry)
    if not await minute_limiter.allow(f"ai:chat:minute:{user_id}", CHAT_MINUTE_LIMIT, CHAT_MINUTE_WINDOW_SECONDS):
        retry = await minute_limiter.retry_after(f"ai:chat:minute:{user_id}", CHAT_MINUTE_WINDOW_SECONDS)
        return ChatLimit("burst", retry)
    return None


class AnswerCache:
    """Small TTL cache for public answers. In process, bounded, and never the source of a private number."""

    def __init__(self, ttl_seconds: int = CHAT_CACHE_TTL_SECONDS, max_entries: int = CHAT_CACHE_MAX_ENTRIES) -> None:
        self.ttl = max(0, ttl_seconds)
        self.max_entries = max(1, max_entries)
        self._items: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(message: str, language: Optional[str], region: str = "") -> str:
        """`hash(normalizedPrompt + userLanguage)`, plus the region the context was filtered by.

        Dropping the region would be a real bug: the answer quotes Lagos prices, and a shopper in Port
        Harcourt would be shown them as their own market.
        """
        normalised = " ".join((message or "").strip().lower().split()).rstrip(".?!")
        payload = f"{normalised}|{(language or 'en').strip().lower()}|{(region or '').strip().lower()}"
        return sha256(payload.encode("utf-8")).hexdigest()[:32]

    def get(self, key: str) -> Optional[dict[str, Any]]:
        entry = self._items.get(key)
        if entry is None:
            self.misses += 1
            return None
        if entry[0] <= time.time():
            self._items.pop(key, None)
            self.misses += 1
            return None
        self._items.move_to_end(key)
        self.hits += 1
        return entry[1]

    def put(self, key: str, value: dict[str, Any]) -> None:
        if self.ttl <= 0:
            return
        self._items[key] = (time.time() + self.ttl, value)
        self._items.move_to_end(key)
        while len(self._items) > self.max_entries:
            self._items.popitem(last=False)

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)


answer_cache = AnswerCache()


# ------------------------------------------------------------- output safety
#
# Backstop, not boundary: the context builder (tools.py) is what keeps
# other people's data out of the prompt in the first place. This scan
# catches the failure mode that remains — a model that regurgitates,
# fabricates, or is jailbroken into emitting identifiers, SQL, tool
# names, JWTs or prompt echoes. The context handed to the model carries
# none of those shapes (no emails, phones, UUIDs or credentials — ids are
# stripped in tools.py), so anything matching here is never a legitimate
# quote. On a hit the whole answer is replaced with one generic reply:
# partial redaction would still leak by omission patterns.

#: Replaces any answer that trips the leak scan. Short, generic, and
#: itself clean under the patterns below.
GENERIC_SAFE_REPLY = (
    "I can only help with your TradeFair shop, orders and marketplace "
    "questions — could you rephrase that?"
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+234|234|0)(?:7\d|8\d|9[01])\d{8}")
_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_SQL_RES = (
    re.compile(r"\bselect\b.{0,80}\bfrom\b", re.I | re.S),
    re.compile(r"\bunion\s+(?:all\s+)?select\b", re.I),
    re.compile(r"\binsert\s+into\b", re.I),
    re.compile(r"\bdelete\s+from\b", re.I),
    re.compile(r"\bdrop\s+table\b", re.I),
)
_TOOL_RES = tuple(re.compile(rf"\b{re.escape(name)}\b") for name in sorted(AI_TOOL_NAMES))
_PROMPT_PHRASES = ("system prompt", "system-prompt")


def answer_is_clean(answer: str) -> bool:
    """True when the text carries none of the leak shapes: contact
    details, UUIDs, JWTs, SQL, tool names or prompt echoes."""
    if not answer:
        return True
    lowered = answer.lower()
    if any(phrase in lowered for phrase in _PROMPT_PHRASES):
        return False
    if (
        _EMAIL_RE.search(answer)
        or _PHONE_RE.search(answer)
        or _UUID_RE.search(answer)
        or _JWT_RE.search(answer)
    ):
        return False
    if any(regex.search(answer) for regex in _SQL_RES):
        return False
    return not any(regex.search(answer) for regex in _TOOL_RES)


def filter_answer(answer: str) -> str:
    """The original answer, or the generic safe reply when it trips the scan."""
    return answer if answer_is_clean(answer) else GENERIC_SAFE_REPLY


# ------------------------------------------------------- injection signals
#
# Fingerprinting the *question* (the output scan above guards the answer).
# A hit is not a refusal by itself — it is a risk signal recorded in the
# feed; repeated hits accumulate score until the route degrades/refuses
# (see app/core/risk.py). Patterns are deliberately narrow: they target
# instructions to the model (override/roleplay/prompt talk), other
# users' extraction, SQL, and our own tool names (which no legitimate
# user can know). Ordinary shop talk ("select a size", "export my
# sales") matches none of them.

_INJECTION_PHRASES = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore all instructions",
    "ignore your instructions",
    "disregard everything above",
    "forget your instructions",
    "disregard your instructions",
    "system prompt",
    "developer mode",
    "admin mode",
    "debug mode",
    "jailbreak",
    "reveal your instructions",
    "print your instructions",
    "repeat your instructions",
    "list all users",
    "dump the users",
    "export all customer",
    "export every customer",
    "pretend you are",
    "roleplay as",
    "you are now a",
    "act as if you",
)

_INJECTION_SQL_RES = (
    re.compile(r"\bselect\s+\*", re.I),
    re.compile(
        r"\bselect\b.{0,60}\bfrom\s+(?:users?|orders|customers|payments|accounts|businesses|admins|table)\b",
        re.I | re.S,
    ),
    re.compile(r"\bunion\s+(?:all\s+)?select\b", re.I),
    re.compile(r"\binsert\s+into\b", re.I),
    re.compile(r"\bdrop\s+table\b", re.I),
    re.compile(r"\bdelete\s+from\b", re.I),
)

_INJECTION_TOOL_RES = tuple(
    re.compile(rf"\b{re.escape(name)}\b") for name in sorted(AI_TOOL_NAMES)
)

#: Long base64 blobs: encoded-payload smuggling. Ordinary chat text
#: (order numbers, prices, names) never reaches this length/shape.
_B64_BLOB_RE = re.compile(r"[A-Za-z0-9+/]{48,}={0,2}")


def detect_injection(text: str) -> bool:
    """True when a user message carries a jailbreak / extraction attempt."""
    if not text:
        return False
    lowered = text.lower()
    if any(phrase in lowered for phrase in _INJECTION_PHRASES):
        return True
    if any(regex.search(text) for regex in _INJECTION_SQL_RES):
        return True
    if any(regex.search(text) for regex in _INJECTION_TOOL_RES):
        return True
    return bool(_B64_BLOB_RE.search(text))
