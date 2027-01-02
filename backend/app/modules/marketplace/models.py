"""Marketplace tables: published listings, wholesale price tiers, buyer orders."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class OrderStatus:
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    SHIPPED = "shipped"
    COMPLETED = "completed"

    ACTIVE = (REQUESTED, APPROVED, SHIPPED)


class Listing(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A catalogue product the seller chose to show buyers.

    The product row stays the source of truth for name, unit, category and retail price;
    a listing only adds what is public-facing. Cost, stock counts and branches never leave
    the seller's side.
    """

    __tablename__ = "listings"
    __table_args__ = (UniqueConstraint("product_id", name="uq_listings_product"),)

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    min_order_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=1, nullable=False)
    image_urls: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ListingPriceTier(UUIDPrimaryKeyMixin, Base):
    """Wholesale price: from `min_quantity` units, each costs `unit_price_minor`."""

    __tablename__ = "listing_price_tiers"
    __table_args__ = (UniqueConstraint("listing_id", "min_quantity", name="uq_tier_listing_qty"),)

    listing_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("listings.id", ondelete="CASCADE"), index=True, nullable=False
    )
    min_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)


class ListingPhoto(UUIDPrimaryKeyMixin, Base):
    """A product photo the seller uploaded. Served publicly, but only while the listing is."""

    __tablename__ = "listing_photos"

    listing_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("listings.id", ondelete="CASCADE"), index=True, nullable=False
    )
    content_type: Mapped[str] = mapped_column(String(20), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(80), nullable=False)
    # Perceptual hash of the stored pixels: a near-identical hash on another
    # seller's listing means the copied photo, however it was re-saved.
    phash: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Camera identity from EXIF ("Make Model") when the file carried it;
    # falls back to the make/model the camera picker reported.
    device_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Order(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "marketplace_orders"
    __table_args__ = (
        UniqueConstraint("buyer_id", "client_reference", name="uq_orders_buyer_reference"),
        Index("ix_orders_business_status", "business_id", "status"),
    )

    order_number: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    buyer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(12), default=OrderStatus.REQUESTED, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    buyer_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    seller_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # The invoice in the seller's ledger, created when the order is approved.
    sale_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sales.id", ondelete="SET NULL"), nullable=True
    )


class OrderItem(UUIDPrimaryKeyMixin, Base):
    """Prices are snapshots: a later price change never rewrites an order."""

    __tablename__ = "marketplace_order_items"

    order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketplace_orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    description: Mapped[str] = mapped_column(String(160), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)


class OrderEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only status history: who moved the order, to what, and why."""

    __tablename__ = "marketplace_order_events"

    order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("marketplace_orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_role: Mapped[str] = mapped_column(String(8), nullable=False)  # buyer | seller
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


_ = Any  # kept for type-checkers that scan annotations


class SellerFollow(UUIDPrimaryKeyMixin, Base):
    """A buyer following a shop. One row per (buyer, shop); removing the row unfollows."""

    __tablename__ = "seller_follows"
    __table_args__ = (UniqueConstraint("user_id", "business_id", name="uq_seller_follow"),)

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
