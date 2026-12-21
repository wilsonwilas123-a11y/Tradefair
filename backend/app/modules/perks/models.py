from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, UUIDPrimaryKeyMixin


class Perk(UUIDPrimaryKeyMixin, Base):
    """A partner offer shown only inside the optional Business Tools & Perks tab."""

    __tablename__ = "perks"

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    partner_name: Mapped[str] = mapped_column(String(80), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)  # payments | banking | loans | logistics | tools
    url: Mapped[str] = mapped_column(String(512), nullable=False)       # https only, checked on write
    cta: Mapped[str] = mapped_column(String(40), default="Learn more", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PerkClick(UUIDPrimaryKeyMixin, Base):
    """One row per tap, so referral commissions can be reconciled with the partner's own numbers."""

    __tablename__ = "perk_clicks"
    __table_args__ = (Index("ix_perk_clicks_perk_created", "perk_id", "created_at"),)

    perk_id: Mapped[str] = mapped_column(String(36), ForeignKey("perks.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class UserConsent(UUIDPrimaryKeyMixin, Base):
    """Append-only record of what a person agreed to or declined, and which wording they saw.

    The latest row per (user, kind) is the current choice; older rows are the audit trail.
    """

    __tablename__ = "user_consents"
    __table_args__ = (Index("ix_consents_user_kind", "user_id", "kind", "created_at"),)

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
