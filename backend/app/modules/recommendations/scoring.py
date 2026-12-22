"""The scoring maths, with no database in sight.

Split from `service.py` for one reason: these are the functions whose wrongness is invisible. A query that
returns the wrong rows fails loudly on the screen; a decay curve with the wrong base looks exactly like a
decay curve, and a restock rule that fires after three days instead of fourteen looks like a working
feature until a trader acts on it and orders stock they did not need. So each one is pure, takes its
thresholds as arguments, and is asserted over its boundaries in `tests/test_recommendations.py`.

Every function here is total: given anything at all — an empty list, a negative age, a nonsense weight —
it returns something a screen can render. A recommendation that raises takes the whole dashboard down with
it, and a recommendation that returns nothing shows an empty state. Only the first is an outage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence


def decay(days_ago: float, half_life_days: float) -> float:
    """`0.5 ** (days / half_life)`: worth half as much every half-life.

    Chosen over a linear cut-off because a trader's interest does not switch off on day seven, and over a
    slower curve because a market's stock turns over: rice bought three weeks ago says little about what
    will move this week. Values are clamped into [0, 1] and a non-positive half-life returns 0.0 rather
    than dividing by it — a misconfigured threshold must not make old events score higher than new ones.

    A negative `days_ago` (a clock ahead of the server, which this app's offline queue can produce) is
    read as "just now", not as a bonus: it scores 1.0.
    """
    if half_life_days <= 0:
        return 0.0
    if days_ago <= 0:
        return 1.0
    return 0.5 ** (days_ago / half_life_days)


@dataclass(frozen=True)
class WeightedEvent:
    """One signal, already joined to the product it belongs to."""

    product_id: str
    kind: str
    days_ago: float
    weight: int
    quantity: float = 1.0


def event_score(event: WeightedEvent, half_life_days: float) -> float:
    """One event's contribution: its kind's weight, faded by age."""
    if event.weight <= 0:
        return 0.0
    return event.weight * decay(event.days_ago, half_life_days)


def score_products(events: Iterable[WeightedEvent], half_life_days: float) -> dict[str, float]:
    """Sum contributions per product. Products with no positive contribution are absent, not zero."""
    totals: dict[str, float] = {}
    for event in events:
        contribution = event_score(event, half_life_days)
        if contribution <= 0:
            continue
        totals[event.product_id] = totals.get(event.product_id, 0.0) + contribution
    return totals


def rank(totals: Mapping[str, float], limit: int, *, tiebreak: Mapping[str, str] | None = None) -> list[str]:
    """Product ids, best first. Equal scores are ordered by id so two runs agree.

    Without the tiebreak, `sorted` on a dict iteration order would make the list shuffle between requests
    for a trader who cannot see why — the kind of thing that reads as a bug in the data.
    """
    keys = sorted(
        totals.items(),
        key=lambda item: (-item[1], (tiebreak or {}).get(item[0], item[0])),
    )
    return [product_id for product_id, _ in keys[: max(limit, 0)]]


def has_enough_signal(count: int, minimum: int) -> bool:
    """The gate in front of every scorer. One event is an anecdote, not a trend."""
    return count >= max(minimum, 1)


@dataclass(frozen=True)
class RestockVerdict:
    """Why a product is or is not being flagged. The reason is shown to the trader."""

    product_id: str
    should_restock: bool
    reason: str
    days_observed: float
    units_per_day: float
    on_hand: float | None
    reorder_level: float | None


def restock_verdict(
    *,
    product_id: str,
    first_sale_days_ago: float,
    units_sold: float,
    on_hand: float | None,
    reorder_level: float | None,
    min_history_days: int,
) -> RestockVerdict:
    """Decide one product, given its sales history and current stock.

    The fourteen-day floor is the whole point of this function. Without it, a shop that sells nothing for
    twelve days and then moves twenty bags reads as a stampede, and the warning tells the trader to buy
    stock they do not need. Until there is enough history the answer is a *stated* refusal, not silence —
    `reason` says how much longer is needed, so the screen can explain itself instead of showing a gap.

    Stock is the ledger's own derived figure. If the shop does not track this product (`on_hand is None`),
    there is no run-out to predict, and saying so is better than inventing a rate against a zero.
    """
    if first_sale_days_ago < min_history_days:
        shortfall = round(min_history_days - first_sale_days_ago, 1)
        return RestockVerdict(
            product_id=product_id,
            should_restock=False,
            reason=(
                f"Needs about {shortfall:g} more day{'s' if shortfall != 1 else ''} of sales history "
                "before a restock warning would be trustworthy."
            ),
            days_observed=first_sale_days_ago,
            units_per_day=0.0,
            on_hand=on_hand,
            reorder_level=reorder_level,
        )

    if on_hand is None or reorder_level is None:
        return RestockVerdict(
            product_id=product_id,
            should_restock=False,
            reason="This product has no reorder level set, so there is nothing to warn about yet.",
            days_observed=first_sale_days_ago,
            units_per_day=round(units_sold / first_sale_days_ago, 3) if first_sale_days_ago else 0.0,
            on_hand=on_hand,
            reorder_level=reorder_level,
        )

    rate = (units_sold / first_sale_days_ago) if first_sale_days_ago > 0 else 0.0
    days_left = (on_hand / rate) if rate > 0 else None
    below_level = on_hand <= reorder_level
    should = bool(below_level or (days_left is not None and days_left <= 7))

    if not should:
        reason = (
            f"{on_hand:g} in stock, selling {rate:.2f}/day — about {days_left:.0f} days left."
            if days_left is not None
            else f"{on_hand:g} in stock and nothing sold in the window."
        )
    elif below_level:
        reason = f"{on_hand:g} left, which is at or under the reorder level of {reorder_level:g}."
    else:
        reason = f"Selling {rate:.2f}/day — about {days_left:.0f} days of stock left."

    return RestockVerdict(
        product_id=product_id,
        should_restock=should,
        reason=reason,
        days_observed=first_sale_days_ago,
        units_per_day=round(rate, 3),
        on_hand=on_hand,
        reorder_level=reorder_level,
    )


def proximity_band(buyer: Mapping[str, str | None] | None, seller: Mapping[str, str | None]) -> float:
    """A multiplier for how near the seller is, from the place fields the app actually stores.

    Honest about its limits: the app collects a state and an LGA/area for every business, and nothing for a
    buyer who has never set up a shop. So distance is a *band*, not kilometres — `km_between` in
    `app/modules/markets/service.py` is there for when a real coordinate exists, and this function's
    docstring should be replaced by a call to it at that point, not kept alongside it.

    A buyer with no known place gets 1.0 (neutral), not a penalty. Treating "I do not know where you are"
    as "far away" would bury the entire feed for every new buyer, which is a worse failure than showing
    them something slightly further away.
    """
    if not buyer:
        return 1.0
    buyer_state = (buyer.get("state") or "").strip().lower()
    buyer_city = (buyer.get("city") or "").strip().lower()
    seller_state = (seller.get("state") or "").strip().lower()
    seller_city = (seller.get("city") or "").strip().lower()

    if not buyer_state:
        return 1.0
    if buyer_state != seller_state:
        return 0.70
    if buyer_city and seller_city and buyer_city == seller_city:
        return 1.30
    return 1.10


def apply_proximity(totals: Mapping[str, float], bands: Mapping[str, float]) -> dict[str, float]:
    """Scale each product's score by its seller's band. Missing band means neutral (1.0)."""
    return {product_id: score * bands.get(product_id, 1.0) for product_id, score in totals.items()}


@dataclass(frozen=True)
class Gate:
    """Whether collaborative filtering may run, and the numbers behind that answer."""

    allowed: bool
    reasons: tuple[str, ...]


def collaborative_gate(
    *,
    enabled: bool,
    monthly_active_buyers: int,
    orders_last_90_days: int,
    min_monthly_active_buyers: int,
    min_orders_last_90_days: int,
) -> Gate:
    """Two population gates, both required.

    Collaborative filtering is the one recommendation that cannot be explained to a trader in one sentence,
    so it should only run when there is enough traffic that its output is more than a mirror of one
    person's own history. Below the thresholds the honest product is "popular and nearby", which is
    explainable and is what the fallback returns.

    `enabled` is a separate kill switch from the thresholds on purpose: an operator needs to be able to
    turn the feature off while the numbers still qualify (during an incident, or while the model is being
    retuned) without pretending the platform has shrunk.
    """
    reasons: list[str] = []
    if not enabled:
        reasons.append("disabled by configuration")
    if monthly_active_buyers < min_monthly_active_buyers:
        reasons.append(
            f"{monthly_active_buyers} monthly active buyers, needs {min_monthly_active_buyers}"
        )
    if orders_last_90_days < min_orders_last_90_days:
        reasons.append(
            f"{orders_last_90_days} orders in the last 90 days, needs {min_orders_last_90_days}"
        )
    return Gate(allowed=not reasons, reasons=tuple(reasons) or ("thresholds met",))


def dedupe_preserving_order(ids: Sequence[str], already: set[str]) -> list[str]:
    """Drop ids already shown, keeping the first occurrence of anything new."""
    out: list[str] = []
    seen = set(already)
    for product_id in ids:
        if product_id in seen:
            continue
        seen.add(product_id)
        out.append(product_id)
    return out
