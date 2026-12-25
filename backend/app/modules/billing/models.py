"""Billing and entitlement persistence.

These tables exist so that feature access is decided by **server state**, never
by anything the app claims. The whole point of `app/core/entitlements.py` is
that a request re-evaluates against these rows on every protected call.

Nothing here invents prices or plan definitions: a `Plan` row is created by an
operator, and its paid features come from `PlanFeature` rows. The system only
needs one thing to exist in code — the *default* (free) plan is looked up by
`is_default` and, if no plan is configured, the free feature set is empty.

Target schema once Phase A moves tables: `biz` (platform billing lives with the
business service). Kept in `public` for now, like every existing table.
"""

from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    Index,
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PlanStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class BillingInterval(str, Enum):
    MONTH = "month"
    YEAR = "year"
    NONE = "none"  # free / perpetual grant


class SubscriptionStatus(str, Enum):
    TRIALING = "trialing"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"
    EXPIRED = "expired"


class OverrideEffect(str, Enum):
    GRANT_FULL = "grant_full"
    DENY_ALL = "deny_all"


class Plan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "plans"
    # Declared to match the DDL revision 20261215_04 actually created, so that
    # `alembic --autogenerate` reports no drift instead of proposing to drop and
    # recreate these indexes.
    __table_args__ = (
        UniqueConstraint("key", name="uq_plans_key"),
        Index("ix_plans_key", "key"),
        Index("ix_plans_status", "status"),
    )

    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), default=PlanStatus.ACTIVE.value, nullable=False
    )
    billing_interval: Mapped[str] = mapped_column(
        String(12), default=BillingInterval.NONE.value, nullable=False
    )
    # Prices are operator data. NULL means "no charge", not "free to invent later".
    price_minor_units: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # "digital" (subscription/feature unlocked in-app) vs "physical".
    # App-store rules key off this: digital goods must use Apple IAP /
    # Play Billing on those channels; physical goods must never. Every
    # catalog plan is digital — the column exists so the routing rule is
    # data, not an assumption buried in code.
    goods_kind: Mapped[str] = mapped_column(
        String(16), default="digital", server_default="digital", nullable=False
    )

    features: Mapped[list["PlanFeature"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )


class PlanFeature(UUIDPrimaryKeyMixin, Base):
    """One entitlement a plan grants, e.g. `reports:export` or `marketplace:chat`."""

    __tablename__ = "plan_features"
    __table_args__ = (UniqueConstraint("plan_id", "feature_key", name="uq_plan_feature"),)

    plan_id: Mapped[str] = mapped_column(
        ForeignKey("plans.id", ondelete="CASCADE"), index=True, nullable=False
    )
    feature_key: Mapped[str] = mapped_column(String(80), nullable=False)

    plan: Mapped[Plan] = relationship(back_populates="features")


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (Index("ix_subscriptions_status", "status"),)

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plan_id: Mapped[str] = mapped_column(ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=SubscriptionStatus.TRIALING.value, nullable=False
    )
    current_period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # An expired period is what removes premium access; nothing client-side can
    # extend it, because the value is only written by verified provider events.
    current_period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    external_reference: Mapped[str | None] = mapped_column(String(190), nullable=True)

    plan: Mapped[Plan] = relationship()


class EntitlementOverride(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Administrative grant/deny, always with a reason and an actor."""

    __tablename__ = "entitlement_overrides"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    effect: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PaymentEvent(UUIDPrimaryKeyMixin, Base):
    """Verified provider webhooks, kept for idempotency and audit.

    `provider_event_id` is unique per provider: a redelivered webhook must not
    extend a subscription twice.
    """

    __tablename__ = "payment_events"
    __table_args__ = (
        UniqueConstraint("provider", "provider_event_id", name="uq_provider_event"),
    )

    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(190), nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EligibilityAuditLog(UUIDPrimaryKeyMixin, Base):
    """Who got what access, when, and why. Required by the eligibility brief."""

    __tablename__ = "eligibility_audit_logs"
    __table_args__ = (Index("ix_eligibility_audit_user_id", "user_id"),)

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    event: Mapped[str] = mapped_column(String(60), nullable=False)
    tier: Mapped[str | None] = mapped_column(String(20), nullable=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
