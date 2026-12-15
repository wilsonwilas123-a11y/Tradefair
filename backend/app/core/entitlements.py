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

* full access follows a **verified** phone whose country calling code is in
  `FULL_ACCESS_PHONE_PREFIXES` — verification means the OTP challenge was
  completed, never that a number was typed at signup;
* a selected country (`country_code`) is localization only and can never grant
  anything;
* everything else is decided by an operator-defined plan subscription with a
  server-written period end, or an explicit administrative override;
* the answer is recomputed per request from the database. A token's `scope`
  claim is kept for display compatibility and is **never** consulted here.

No prices or plans are invented in code: the free feature set comes from the
default `Plan` row if an operator created one, otherwise it is empty.

"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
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

# Shortest national significant number we will treat as a real subscriber number
# (Nigerian numbers are 10 digits after +234). Guards prefix matching against
# "country code + someone else's local number" collisions.
MIN_NATIONAL_DIGITS = 8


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


def matches_full_access(phone_e164: str | None) -> bool:
    """True when ``phone_e164`` belongs to a full-access region.

    Matching runs on the digits after ``+``, against every configured prefix, and
    the longest match wins. Why not ``startswith("+234")``: a client that sends a
    foreign local number while claiming ``country_code=NG`` can be normalized to
    something like ``+2340244123456`` (a Ghanaian number with a leading trunk
    digit). The naive check would hand that account free full access. Requiring an
    exact prefix match, or a match that is immediately followed by a plausible
    national digit, refuses it — and the OTP step is what makes a mistyped number
    harmless in the first place, since the code has to be received.
    """
    if not phone_e164 or not phone_e164.startswith("+"):
        return False
    digits = phone_e164[1:]
    # Prefixes are configured as "+234"; compare on digits so the "+" never matters.
    prefixes = sorted(
        (p.lstrip("+") for p in full_access_prefixes() if p.lstrip("+").isdigit()),
        key=len,
        reverse=True,
    )
    for prefix in prefixes:
        tail = digits[len(prefix):] if digits.startswith(prefix) else None
        if tail is None:
            continue
        if len(tail) >= MIN_NATIONAL_DIGITS and not tail.startswith("0"):
            return True
    return False


def full_access_prefixes() -> tuple[str, ...]:
    raw = get_settings().FULL_ACCESS_PHONE_PREFIXES or ""
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _as_aware(value: datetime | None) -> datetime | None:
    # SQLite returns naive datetimes for timezone-aware columns.
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=utc_now().tzinfo)


@dataclass
class _LoadedState:
    overrides: list[EntitlementOverride] = field(default_factory=list)
    subscription: Subscription | None = None
    plan: Plan | None = None
    plan_features: set[str] = field(default_factory=set)
    default_features: set[str] = field(default_factory=set)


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

    sub = await db.scalar(
        select(Subscription)
        .where(Subscription.user_id == user.id)
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    if sub is not None:
        state.subscription = sub
        state.plan = await db.scalar(select(Plan).where(Plan.id == sub.plan_id))
        if state.plan is not None:
            features = await db.scalars(
                select(PlanFeature.feature_key).where(PlanFeature.plan_id == state.plan.id)
            )
            state.plan_features = set(features)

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
            plan_key=state.plan.key if state.plan else None,
        )

    grant = next((o for o in state.overrides if o.effect == "grant_full"), None)
    if grant is not None:
        features = frozenset(state.default_features | state.plan_features | {FULL_ACCESS_FEATURE})
        return EntitlementDecision(
            tier=FULL, features=features, source="override",
            reasons=("override_grant_full", f"override_id:{grant.id}"),
            plan_key=state.plan.key if state.plan else None,
            period_end=_as_aware(grant.expires_at),
        )

    # Verified +234 (or any configured full-access code) — the phone must have
    # completed the OTP challenge. `user.is_phone_verified` is only ever set by
    # verify-otp success or a number change that was verified the same way.
    phone = (user.phone or "").strip()
    if user.is_phone_verified and phone and matches_full_access(phone):
        return EntitlementDecision(
            tier=FULL,
            features=frozenset(state.default_features | state.plan_features | {FULL_ACCESS_FEATURE}),
            source="phone_policy",
            reasons=("phone_verified",),
            plan_key=state.plan.key if state.plan else None,
            period_end=_as_aware(state.subscription.current_period_end)
            if state.subscription
            else None,
        )

    reasons = ["phone_not_verified" if not user.is_phone_verified else "phone_prefix_not_eligible"]

    sub = state.subscription
    subscription_live = False
    if sub is not None:
        period_end = _as_aware(sub.current_period_end)
        subscription_live = (
            sub.status in ("active", "trialing")
            and state.plan is not None
            and state.plan.status == "active"
            and (period_end is None or period_end > now)
        )
        if not subscription_live:
            reasons.append(f"subscription_{sub.status}")

    features = set(state.default_features)
    if subscription_live and state.plan is not None:
        features |= state.plan_features

    tier = FULL if FULL_ACCESS_FEATURE in features else LIMITED
    return EntitlementDecision(
        tier=tier,
        features=frozenset(features),
        source="subscription" if subscription_live else "free_plan",
        reasons=tuple(reasons),
        plan_key=state.plan.key if (subscription_live and state.plan) else None,
        period_end=_as_aware(sub.current_period_end) if sub else None,
    )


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
