"""Random per-session signing locks, stored encrypted on the session.

Revision ID: 20261224_26
Revises: 20261224_25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_26"
down_revision: Union[str, None] = "20261224_25"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column("user_sessions", sa.Column("signing_key_enc", sa.Text(), nullable=True))
    op.add_column("user_sessions", sa.Column("signing_key_prev_enc", sa.Text(), nullable=True))
    op.add_column("user_sessions", sa.Column("signing_kid", sa.String(length=8), nullable=True))


def downgrade() -> None:
    op.drop_column("user_sessions", "signing_kid")
    op.drop_column("user_sessions", "signing_key_prev_enc")
    op.drop_column("user_sessions", "signing_key_enc")
