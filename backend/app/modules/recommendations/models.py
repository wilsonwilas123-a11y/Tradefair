"""The event log every recommendation is computed from.

Four things are worth saying about the shape before the code:

**Why one table for four event kinds.** Views, saves, orders and sales are different verbs on the same
object, and every scorer wants them together — a feed score is a weighted sum across all four. Splitting
them into tables would mean four joins to answer one question and a threshold per table to keep in sync.

**Why `product_id` and not `listing_id`.** `listings.product_id` is unique, and marketplace order items
carry `product_id` directly, so the product row is the one identity that exists on both the seller's side
(`sales` → `sale_items`) and the buyer's side (`marketplace_orders` → `order_items`). Naming a listing here
would make the seller's own sales unjoinable to the same objects.

**Why `created_at` is the only time column.** An event is a fact about a moment; the product's price,
stock and owner are read live when a score is computed. Denormalising them in would mean recommendations
reporting last month's price as this month's signal.

**Why `user_id` is nullable but `business_id` is not.** A logged-out buyer browsing the marketplace is a
real signal (and this app deliberately keeps the marketplace reachable when signed out), but it is not
identifiable, so it cannot feed collaborative filtering — which is exactly why that scorer counts
*distinct users* rather than raw events. Every event has a seller, because it is always about someone's
product.
"""

from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class EventKind(str, Enum):
    """The four signals the spec asks for. Values are stored as text, so adding one is not a migration."""

    VIEW = "view"
    SAVE = "save"
    ORDER = "order"
    SALE = "sale"


# The weights are config, but which kinds *count* is structure: an unknown kind here is a bug in the
# caller, not a thing to average over.
KNOWN_KINDS: frozenset[str] = frozenset(k.value for k in EventKind)


class RecommendationEvent(UUIDPrimaryKeyMixin, Base):
    """One product interaction, appended and never updated.

    Rows are append-only on purpose. A recommendation is a claim about what happened, and the only way to
    audit a surprising list ("why is this being restocked?") is to read the events that produced it.
    """

    __tablename__ = "recommendation_events"
    __table_args__ = (
        # Every seller-side query is "this shop's recent activity, by kind".
        Index("ix_rec_events_business_kind_time", "business_id", "kind", "created_at"),
        # Every buyer-side query is "what did this person do recently".
        Index("ix_rec_events_user_kind_time", "user_id", "kind", "created_at"),
        Index("ix_rec_events_product_time", "product_id", "created_at"),
    )

    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    # An order or a sale carries its size: restocking is about units moved, not times observed. Same
    # precision as `sale_items.quantity` and `marketplace_order_items.quantity`, so a summed quantity
    # here means the same number as the ledger it came from.
    quantity: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    # Set when the event was replayed from a device queue rather than sent live, so a burst of
    # back-filled views after a reconnect can be told apart from genuine interest.
    is_backfilled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
