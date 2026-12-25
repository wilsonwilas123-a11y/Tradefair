"""One authoritative, server-side answer to: what may this account do right now?

Why this module exists
----------------------
Eligibility used to be computed twice, inline and inconsistently:
`to_user_out()` derived `access_tier` from `user.phone.startswith("+234")` alone,
while `_issue_session_tokens()` derived a `scope` claim from
`user.is_phone_verified`. Neither consulted a subscription or an administrative
override, and the phone-prefix rule granted full access to a number that was
never proven to belong to anyone.

The product rule this implements:

* full access follows the account's **tracking consent** (`tracking_consent_at`
  set) — features are unlocked by pressing "I consent" to tracking (ads and
  analytics), never by where a phone number is from. (An earlier revision
  granted full access to verified numbers in configured prefixes; that rule is
  gone: a prefix proves nothing about consent, and it handed out a paid-tier
  benefit for free to one country's users.);
* premium capabilities are decided by **live plan subscriptions**: every active
  subscription contributes its features, unioned, so additive purchases (an AI
  tier here, chat persistence there, remove-ads elsewhere) stack;
* an explicit administrative override still wins in both directions;
* the answer is recomputed per request from the database. A token's `scope`
  claim is kept for display compatibility and is **never** consulted here.

No prices or plans are invented in code: the free feature set comes from the
default `Plan` row if an operator created one, otherwise it is empty.

"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.billing.models import (
    EligibilityAuditLog,
    EntitlementOverride,
    Plan,
    PlanFeature,
    Subscription,
)

FULL = "full"
LIMITED = "limited"

# A plan feature with this key upgrades a subscriber from "limited" to "full".
# It exists so an operator can sell full access without a code change.
FULL_ACCESS_FEATURE = "platform:full_access"

# Additive-purchase feature keys (see billing.service.CATALOG). Centralised here
# because marketplace/chat read paths check them too.
CHAT_PERSIST_FEATURE = "chat:persist"
ADS_NONE_FEATURE = "ads:none"
SELLER_VERIFIED_FEATURE = "seller:verified"

# What an account with no AI plan may ask per rolling day. Paid plans raise it
# via `ai:daily:<n>` / `ai:daily:unlimited` features; see `ai_daily_limit`.
FREE_AI_DAILY_LIMIT = 20


@dataclass(frozen=True)
class EntitlementDecision:
    tier: str
    features: frozenset[str]
    source: str
    reasons: tuple[str, ...]
    plan_key: str | None = None
    period_end: datetime | None = None

    @property
    def is_full(self) -> bool:
        return self.tier == FULL

    def allows(self, feature: str | None) -> bool:
        if feature is None:
            return True
        return self.is_full or feature in self.features

    def as_public_dict(self) -> dict[str, Any]:
        """What the mobile app may be told. Deliberately omits nothing the client
        is allowed to know and reveals nothing it is not: reasons are codes, and
        there is no way to influence them from a request."""
        return {
            "access_tier": self.tier,
            "features": sorted(self.features),
            "source": self.source,
            "reasons": list(self.reasons),
            "plan": self.plan_key,
            "period_end": self.period_end.isoformat() if self.period_end else None,
        }


def _as_aware(value: datetime | None) -> datetime | None:
    # SQLite returns naive datetimes for timezone-aware columns.
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=utc_now().tzinfo)


@dataclass
class _LiveSub:
    subscription: Subscription
    plan: Plan
    features: set[str]


@dataclass
class _LoadedState:
    overrides: list[EntitlementOverride] = field(default_factory=list)
    # Every live subscription, newest first. Purchases are additive (an AI tier
    # plus chat persistence plus remove-ads), so features union across all of
    # them instead of whichever single plan was bought last.
    live_subs: list[_LiveSub] = field(default_factory=list)
    has_any_subscription: bool = False
    default_features: set[str] = field(default_factory=set)

    @property
    def plan_features(self) -> set[str]:
        out: set[str] = set()
        for live in self.live_subs:
            out |= live.features
        return out

    @property
    def primary_plan(self) -> Plan | None:
        return self.live_subs[0].plan if self.live_subs else None

    @property
    def period_end(self) -> datetime | None:
        """Latest live period end; None when any live subscription is perpetual."""
        ends = [_as_aware(live.subscription.current_period_end) for live in self.live_subs]
        if any(end is None for end in ends):
            return None
        return max(ends) if ends else None


async def _load_state(db: AsyncSession, user: User, now: datetime) -> _LoadedState:
    state = _LoadedState()

    overrides = await db.scalars(
        select(EntitlementOverride).where(
            EntitlementOverride.user_id == user.id,
            EntitlementOverride.is_active.is_(True),
        )
    )
    state.overrides = [
        row
        for row in overrides
        if _as_aware(row.expires_at) is None or _as_aware(row.expires_at) > now
    ]

    subs = list(await db.scalars(
        select(Subscription)
        .where(Subscription.user_id == user.id)
        .order_by(Subscription.created_at.desc())
    ))
    state.has_any_subscription = bool(subs)
    for sub in subs:
        period_end = _as_aware(sub.current_period_end)
        if sub.status not in ("active", "trialing"):
            continue
        if period_end is not None and period_end <= now:
            continue
        plan = await db.scalar(select(Plan).where(Plan.id == sub.plan_id))
        if plan is None or plan.status != "active":
            continue
        features = await db.scalars(
            select(PlanFeature.feature_key).where(PlanFeature.plan_id == plan.id)
        )
        state.live_subs.append(_LiveSub(subscription=sub, plan=plan, features=set(features)))

    default_plan = await db.scalar(
        select(Plan).where(Plan.is_default.is_(True), Plan.status == "active").limit(1)
    )
    if default_plan is not None:
        features = await db.scalars(
            select(PlanFeature.feature_key).where(PlanFeature.plan_id == default_plan.id)
        )
        state.default_features = set(features)
    return state


async def evaluate(
    db: AsyncSession,
    user: User,
    *,
    now: datetime | None = None,
) -> EntitlementDecision:
    """Compute the decision from database state. Never from request input."""
    settings = get_settings()
    now = now or utc_now()

    if not user.is_active:
        return EntitlementDecision(
            tier=LIMITED, features=frozenset(), source="account",
            reasons=("account_inactive",),
        )

    if not settings.ENTITLEMENTS_ENABLED:
        # Escape hatch for an incident: treat everyone as full rather than
        # bricking the product while entitlement data is being repaired.
        return EntitlementDecision(
            tier=FULL, features=frozenset(), source="disabled",
            reasons=("entitlements_disabled",),
        )

    state = await _load_state(db, user, now)

    deny = next((o for o in state.overrides if o.effect == "deny_all"), None)
    if deny is not None:
        return EntitlementDecision(
            tier=LIMITED, features=frozenset(), source="override",
            reasons=("override_deny_all", f"override_id:{deny.id}"),
            plan_key=state.primary_plan.key if state.primary_plan else None,
        )

    grant = next((o for o in state.overrides if o.effect == "grant_full"), None)
    if grant is not None:
        features = frozenset(state.default_features | state.plan_features | {FULL_ACCESS_FEATURE})
        return EntitlementDecision(
            tier=FULL, features=features, source="override",
            reasons=("override_grant_full", f"override_id:{grant.id}"),
            plan_key=state.primary_plan.key if state.primary_plan else None,
            period_end=_as_aware(grant.expires_at),
        )

    features = frozenset(state.default_features | state.plan_features)
    primary = state.primary_plan

    # Tracking consent is the key to full access: pressing "I consent" to
    # tracking (ads/analytics) is what unlocks TradeFair features. Withdrawn
    # or never given, the account stays limited no matter its phone number.
    if user.tracking_consent_at is not None:
        return EntitlementDecision(
            tier=FULL,
            features=features,
            source="tracking_consent",
            reasons=("tracking_consent_granted",),
            plan_key=primary.key if primary else None,
            period_end=state.period_end,
        )

    reasons = ["tracking_consent_missing"]
    if state.has_any_subscription and not state.live_subs:
        reasons.append("subscription_expired_or_inactive")

    tier = FULL if FULL_ACCESS_FEATURE in features else LIMITED
    return EntitlementDecision(
        tier=tier,
        features=features,
        source="subscription" if state.live_subs else "free_plan",
        reasons=tuple(reasons),
        plan_key=primary.key if primary else None,
        period_end=state.period_end,
    )


def ai_daily_limit(features: Any) -> int | None:
    """The rolling-day AI allowance for a feature set. None means unlimited.

    Paid plans carry `ai:daily:<n>` (or `ai:daily:unlimited`); the highest
    wins, and the free floor applies when no plan does. Features-union means a
    user holding any AI tier automatically gets that tier's allowance.
    """
    best = FREE_AI_DAILY_LIMIT
    for feature in features:
        if feature == "ai:daily:unlimited":
            return None
        if feature.startswith("ai:daily:"):
            try:
                best = max(best, int(feature.split(":", 2)[2]))
            except ValueError:
                continue
    return best


async def verified_owner_ids(
    db: AsyncSession, owner_ids: Any, *, now: datetime | None = None
) -> set[str]:
    """Which of these account ids currently hold a live verified-seller plan.

    One query for a whole page of listings: the marketplace annotates seller
    badges and sorts verified sellers first from this set, without evaluating
    full entitlements per row.
    """
    ids = {oid for oid in owner_ids if oid}
    if not ids:
        return set()
    now = now or utc_now()
    rows = await db.scalars(
        select(Subscription.user_id)
        .join(Plan, Plan.id == Subscription.plan_id)
        .join(PlanFeature, PlanFeature.plan_id == Plan.id)
        .where(
            Subscription.user_id.in_(ids),
            PlanFeature.feature_key == SELLER_VERIFIED_FEATURE,
            Plan.status == "active",
            Subscription.status.in_(("active", "trialing")),
            or_(
                Subscription.current_period_end.is_(None),
                Subscription.current_period_end > now,
            ),
        )
    )
    return set(rows)


async def audit(
    db: AsyncSession,
    user_id: str,
    event: str,
    decision: EntitlementDecision,
    *,
    actor_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Record an access-changing decision. Caller commits."""
    detail: dict[str, Any] = {"reasons": list(decision.reasons), "source": decision.source}
    if decision.plan_key:
        detail["plan"] = decision.plan_key
    if extra:
        detail.update(extra)
    db.add(
        EligibilityAuditLog(
            user_id=user_id,
            event=event,
            tier=decision.tier,
            detail=detail,
            actor_id=actor_id,
            created_at=utc_now(),
        )
    )
