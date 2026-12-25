"""Monetization: tracking consent, delivery platform fee, partner region.

Revision ID: 20261224_18
Revises: 20261224_17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_18"
down_revision: Union[str, None] = "20261224_17"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("tracking_consent_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("delivery_requests") as batch:
        batch.add_column(sa.Column("platform_fee_minor", sa.BigInteger(), nullable=True))
    with op.batch_alter_table("partners") as batch:
        batch.add_column(sa.Column("region", sa.String(length=120), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("tracking_consent_at")
    with op.batch_alter_table("delivery_requests") as batch:
        batch.drop_column("platform_fee_minor")
    with op.batch_alter_table("partners") as batch:
        batch.drop_column("region")
