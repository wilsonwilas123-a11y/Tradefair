"""Persist per-user AI assistant preferences.

Revision ID: 20261224_17
Revises: 20261224_16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_17"
down_revision: Union[str, None] = "20261224_16"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("assistant_name", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("assistant_language", sa.String(length=12), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("assistant_language")
        batch.drop_column("assistant_name")
