"""Listing photo perceptual hashes for copied-photo detection.

Revision ID: 20261224_24
Revises: 20261224_23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_24"
down_revision: Union[str, None] = "20261224_23"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column("listing_photos", sa.Column("phash", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("listing_photos", "phash")
