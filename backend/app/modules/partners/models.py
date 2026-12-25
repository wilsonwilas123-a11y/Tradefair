"""Partner registry, delivery jobs and partner billing."""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, UUIDPrimaryKeyMixin


class Partner(UUIDPrimaryKeyMixin, Base):
    """A delivery company or bank. Added by a platform admin, never by a business.

    `webhook_secret` is a server-side signing key for that partner's status callbacks. It is
    shown once when the partner is created and never returned by any other route.
    """

    __tablename__ = "partners"

    slug: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # delivery | bank
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    fee_flat_minor: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    fee_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # of the order total
    # The area this partner dominates (e.g. one side of a city). Label only —
    # businesses enable whichever partners serve them; routing picks by enablement.
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    webhook_secret: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BusinessPartner(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "business_partners"
    __table_args__ = (UniqueConstraint("business_id", "partner_id", name="uq_business_partner"),)

    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    partner_id: Mapped[str] = mapped_column(String(36), ForeignKey("partners.id", ondelete="CASCADE"), nullable=False)
    enabled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DeliveryRequest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "delivery_requests"
    __table_args__ = (Index("ix_delivery_business_created", "business_id", "created_at"),)

    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)
    partner_id: Mapped[str] = mapped_column(String(36), ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False)
    order_id: Mapped[str] = mapped_column(String(36), ForeignKey("marketplace_orders.id", ondelete="CASCADE"), nullable=False)
    tracking_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="requested", nullable=False)
    pickup_address: Mapped[str] = mapped_column(String(255), nullable=False)
    dropoff_address: Mapped[str] = mapped_column(String(255), nullable=False)
    # Coordinates snapshot taken at booking from the seller's shop pin and the
    # buyer's saved default address, so pickup/drop-off pins stay stable on
    # screens even if either side later changes their saved location.
    pickup_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    pickup_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    dropoff_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    dropoff_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    external_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    fee_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # TradeFair's flat service fee on this booking (regional DELIVERY_FEE_*
    # anchors by seller country), on top of the partner's own fee_minor. Set at
    # booking time so later price changes never rewrite history.
    platform_fee_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DeliveryEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "delivery_events"

    request_id: Mapped[str] = mapped_column(String(36), ForeignKey("delivery_requests.id", ondelete="CASCADE"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PartnerCharge(UUIDPrimaryKeyMixin, Base):
    """What a business owes a partner for one delivered job. One row per job, never edited."""

    __tablename__ = "partner_charges"
    __table_args__ = (Index("ix_charges_partner_period", "partner_id", "period"),)

    partner_id: Mapped[str] = mapped_column(String(36), ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False)
    delivery_request_id: Mapped[str] = mapped_column(String(36), ForeignKey("delivery_requests.id", ondelete="RESTRICT"), unique=True, nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    period: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
    status: Mapped[str] = mapped_column(String(10), default="accrued", nullable=False)  # accrued|invoiced|paid
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
