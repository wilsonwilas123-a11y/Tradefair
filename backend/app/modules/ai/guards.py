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

import time
from collections import OrderedDict
from hashlib import sha256
from typing import Any, Optional

from app.core.rate_limit import SlidingWindowLimiter, build_sliding_window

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
