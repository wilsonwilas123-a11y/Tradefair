"""marketplace listings, price tiers and orders

Revision ID: 20261218_09
Revises: 20261217_08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261218_09"
down_revision: Union[str, None] = "20261217_08"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ts = lambda: [  # noqa: E731
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
]


def upgrade() -> None:
    op.create_table(
        "listings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.String(36), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("min_order_quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("image_urls", sa.JSON()),
        sa.Column("is_published", sa.Boolean(), nullable=False),
        *_ts(),
        sa.UniqueConstraint("product_id", name="uq_listings_product"),
    )
    op.create_index("ix_listings_business_id", "listings", ["business_id"])
    op.create_table(
        "listing_price_tiers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("listing_id", sa.String(36), sa.ForeignKey("listings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("min_quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("listing_id", "min_quantity", name="uq_tier_listing_qty"),
    )
    op.create_index("ix_listing_price_tiers_listing_id", "listing_price_tiers", ["listing_id"])
    op.create_table(
        "marketplace_orders",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("order_number", sa.String(24), nullable=False, unique=True),
        sa.Column("buyer_id", sa.String(36), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("business_id", sa.String(36), sa.ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("total_minor", sa.BigInteger(), nullable=False),
        sa.Column("buyer_note", sa.String(500)),
        sa.Column("seller_note", sa.String(500)),
        sa.Column("client_reference", sa.String(60)),
        sa.Column("sale_id", sa.String(36), sa.ForeignKey("sales.id", ondelete="SET NULL")),
        *_ts(),
        sa.UniqueConstraint("buyer_id", "client_reference", name="uq_orders_buyer_reference"),
    )
    op.create_index("ix_marketplace_orders_buyer_id", "marketplace_orders", ["buyer_id"])
    op.create_index("ix_orders_business_status", "marketplace_orders", ["business_id", "status"])
    op.create_table(
        "marketplace_order_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("order_id", sa.String(36), sa.ForeignKey("marketplace_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.String(36), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("description", sa.String(160), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_price_minor", sa.BigInteger(), nullable=False),
        sa.Column("line_total_minor", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_marketplace_order_items_order_id", "marketplace_order_items", ["order_id"])
    op.create_table(
        "marketplace_order_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("order_id", sa.String(36), sa.ForeignKey("marketplace_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("actor_role", sa.String(8), nullable=False),
        sa.Column("note", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_marketplace_order_events_order_id", "marketplace_order_events", ["order_id"])


def downgrade() -> None:
    for table in ("marketplace_order_events", "marketplace_order_items", "marketplace_orders",
                  "listing_price_tiers", "listings"):
        op.drop_table(table)
