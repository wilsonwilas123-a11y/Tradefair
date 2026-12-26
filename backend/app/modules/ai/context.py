"""`tradefairContextBuilder`: the facts a model is allowed to repeat.

This module decides what the assistant knows. It is the most load-bearing file in the feature, and not
because of the SQL: a chat assistant backed by third-party models will happily say whatever it is handed, so
the boundary of *this* function is the boundary of what a trader's customers can learn about a trader's shop.

Three rules hold that boundary:

* **Only what the app already publishes.** Marketplace rows come from the public tool functions in
  `app.modules.ai.tools` (`search_public_listings` / `search_public_sellers`), the same queries the public
  browse endpoints use. They return `in_stock` as a boolean and never a stock count, because a listing's own
  docstring says cost and stock "never leave the seller's side".
* **Private numbers only for the person entitled to them.** Order history and shop performance come from the
  caller-scoped tools (`get_my_orders`, `get_my_shop_summary`), whose `user_id` is injected server-side from
  the authenticated session. The block is marked `includes_private: true` so the answer is never written to
  the shared cache.
* **This module performs no database access of its own.** Every fact is fetched through the closed tool
  registry in `app.modules.ai.tools` — a test enforces that there is no query construction here. The context
  is trimmed to roughly 800 tokens before it is sent, because the cost of an over-long prompt is paid by
  whichever free tier is on duty, and because whole long contexts are whole leaks.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ai.tools import (
    MAX_BUSINESS_BLOCKS,
    MAX_LISTINGS,
    MAX_RECENT_ORDERS,
    MAX_SELLERS,
    PULSE_TTL_SECONDS,
    _business_performance,
    _caller_businesses,
    get_marketplace_pulse,
    get_my_orders,
    get_my_shop_summary,
    naira,
    reset_pulse_cache,
    search_public_listings,
    search_public_sellers,
)

# Backwards-compatible names (existing callers/tests import these from here).
marketplace_pulse = get_marketplace_pulse
find_listings = search_public_listings
find_sellers = search_public_sellers
caller_orders = get_my_orders
caller_businesses = _caller_businesses
business_performance = _business_performance

__all__ = [
    "CONTEXT_CHAR_BUDGET",
    "MAX_BUSINESS_BLOCKS",
    "MAX_LISTINGS",
    "MAX_RECENT_ORDERS",
    "MAX_SELLERS",
    "PULSE_TTL_SECONDS",
    "build_live_context",
    "business_performance",
    "caller_businesses",
    "caller_orders",
    "extract_keywords",
    "find_listings",
    "find_sellers",
    "marketplace_pulse",
    "naira",
    "reset_pulse_cache",
    "trim_context",
]

#: Roughly 800 tokens at the ~4 characters per token these models average. It is a ceiling on the *serialised*
#: block, which is what the provider actually bills and what a small model can attend to.
CONTEXT_CHAR_BUDGET = 3200

#: UUIDs, hex blobs, phone-shaped digit strings and TF- order/seller
#: codes: identifiers, not keywords (see extract_keywords).
_IDENTIFIER_LIKE = re.compile(
    r"^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|[0-9a-f]{16,}"
    r"|(?:234|0)(?:7\d|8\d|9[01])\d{8}"
    r"|\d{11,}"
    r"|tf-[0-9a-z][0-9a-z-]{2,})$"
)

#: Words that describe a question rather than a product. Left in, "cheap rice near me" searches for "near",
#: and the modifiers are the problem twice over: they are not in any product name, and they break the useful
#: bigram ("cheap red" instead of "red oil"). So they are dropped before phrases are formed.
STOPWORDS = frozenset("""
a an and are as at be been but by can could did do does for from get give has have he help her him his how i
im in into is it its just me my need no not of on or our please s she so t that the their them then there these
they this to u us want was we were what when where which who will with would you your
cheap cheapest price prices costly expensive affordable discount discounted offer deals deal promo bulk
best good nice fresh dry pure original organic nearby near here today now today any some many much lots lot
selling sells sell sale buy buys available availability left remaining stock
""".split())


def extract_keywords(message: str, *, limit: int = 4) -> list[str]:
    """The nouns a marketplace search can actually use.

    Deliberately dumb: no model, no dictionary, no network. Bigrams are kept because "red oil" and "palm oil"
    are different shops' stock, and a unigram search would drop one of them. The character whitelist also
    means crafted text (quotes, operators, SQL fragments) degrades to plain search words — it can never
    become query syntax, because keywords only ever reach parameterized tool queries.
    """
    text = re.sub(r"[^a-zA-Z0-9\s-]", " ", message or "").lower()
    words = [w for w in text.split() if len(w) > 2 and w not in STOPWORDS]
    # Identifiers are not search terms: an attacker pasting a victim's UUID
    # (or a hex token) into the message must not have it echoed into the
    # context forwarded to the AI provider via matched_keywords.
    words = [w for w in words if not _IDENTIFIER_LIKE.match(w)]
    phrases = [f"{a} {b}" for a, b in zip(words, words[1:]) if a not in STOPWORDS and b not in STOPWORDS]
    seen: list[str] = []
    for candidate in [*phrases, *words]:
        if candidate not in seen:
            seen.append(candidate)
        if len(seen) >= limit:
            break
    return seen


# ------------------------------------------------------------------ assembly


async def build_live_context(
    db: AsyncSession,
    *,
    message: str,
    user_id: Optional[str] = None,
    region: str = "",
    include_private: bool = True,
) -> dict[str, Any]:
    """The compact JSON the model is allowed to quote from.

    Every fact comes from the closed tool registry (`app.modules.ai.tools`);
    this module assembles and trims, it does not query. `include_private`
    is switched off by the caller when the answer is about to be written
    into the shared cache: a cached reply must only ever have been built
    from public rows, or the cache becomes a way to read somebody else's
    takings. `user_id` comes from the authenticated session — never from
    the message — and is injected into the tools server-side.
    """
    keywords = extract_keywords(message)
    context: dict[str, Any] = {
        "pulse": await get_marketplace_pulse(db, region=region),
    }
    if keywords:
        context["listings"] = await search_public_listings(db, keywords=keywords, region=region)
        context["sellers"] = await search_public_sellers(db, keywords=keywords)
    context["matched_keywords"] = keywords

    private: dict[str, Any] = {}
    if user_id and include_private:
        orders = await get_my_orders(db, user_id=user_id)
        if orders:
            private["my_recent_orders"] = orders
        shops = await get_my_shop_summary(db, user_id=user_id)
        if shops:
            private["my_shops"] = shops

    context["includes_private"] = bool(private)
    if private:
        context["me"] = private

    return trim_context(context)


def trim_context(context: dict[str, Any], budget: int = CONTEXT_CHAR_BUDGET) -> dict[str, Any]:
    """Fit the block under the budget by removing whole rows, never by abbreviating a number.

    Truncating the serialised string would be four lines of code and is unacceptable here: it cuts values, so
    `"price": "₦450,000.00"` can arrive at the model as `"₦450,00` — a wrong price the assistant then
    quotes with total confidence. Every step below removes a *row* or a *section*, so whatever survives is
    still a fact the database said.

    The order is a judgement about what the assistant needs most: the marketplace pulse is small, public and
    always relevant; listing rows are the answer to most shopping questions; the caller's own figures are the
    first thing to go, because a question about them is a minority of traffic and can afford a second round.
    """
    import json

    def size(candidate: dict[str, Any]) -> int:
        # Measured with the widest separators, not the compact ones: this number is a promise that the block
        # fits, and the caller may serialise it either way. Pessimistic is the only useful direction here.
        return len(json.dumps(candidate, ensure_ascii=False, default=str))

    if size(context) <= budget:
        return context

    for key in ("sellers", "me", "listings"):
        if size(context) <= budget:
            break
        context.pop(key, None)

    while size(context) > budget:
        target = _longest_list(context)
        if target is None:
            break
        container, key, rows = target
        if len(rows) > 1:
            rows.pop()
        else:
            container[key] = []

    if size(context) > budget:
        # Still over: keep only the counters. This branch is a floor, not a plan — reaching it means a caller
        # handed in something far larger than the section caps above allow.
        pulse = context.get("pulse")
        scalars = (
            {k: v for k, v in pulse.items() if not isinstance(v, (list, dict))}
            if isinstance(pulse, dict)
            else {}
        )
        context = {
            "pulse": scalars,
            "includes_private": False,
            "truncated": True,
        }
    return context


def _longest_list(node: Any, _path: tuple = ()) -> Optional[tuple[Any, str, list]]:
    """The list holding the most rows anywhere in the structure, with its owner so it can be shortened."""
    best: Optional[tuple[Any, str, list]] = None
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, list):
                if best is None or len(value) > len(best[2]):
                    best = (node, key, value)
            else:
                nested = _longest_list(value)
                if nested and (best is None or len(nested[2]) > len(best[2])):
                    best = nested
    return best
