"""shared failed-attempt tracking

Revision ID: 20261217_08
Revises: 20261215_07
Create Date: 2026-12-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261217_08"
down_revision: Union[str, None] = "20261215_07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "throttle_attempts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.Float(precision=53), nullable=False),
        sa.Column("expires_at", sa.Float(precision=53), nullable=False),
    )
    op.create_index("ix_throttle_attempts_key_time", "throttle_attempts", ["key_hash", "created_at"])
    op.create_index("ix_throttle_attempts_expires_at", "throttle_attempts", ["expires_at"])
    op.create_table(
        "throttle_blocks",
        sa.Column("key_hash", sa.String(length=64), primary_key=True),
        sa.Column("blocked_until", sa.Float(precision=53), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("throttle_blocks")
    op.drop_table("throttle_attempts")
