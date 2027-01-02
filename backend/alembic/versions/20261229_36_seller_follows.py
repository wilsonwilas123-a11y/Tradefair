"""Buyers can follow a shop (seller_follows).

Revision ID: 20261229_36
Revises: 20261229_35
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261229_36"
down_revision: Union[str, None] = "20261229_35"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "seller_follows",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("business_id", sa.String(length=36), sa.ForeignKey("businesses.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "business_id", name="uq_seller_follow"),
    )
    op.create_index("ix_seller_follows_user_id", "seller_follows", ["user_id"])
    op.create_index("ix_seller_follows_business_id", "seller_follows", ["business_id"])


def downgrade() -> None:
    op.drop_index("ix_seller_follows_business_id", table_name="seller_follows")
    op.drop_index("ix_seller_follows_user_id", table_name="seller_follows")
    op.drop_table("seller_follows")
