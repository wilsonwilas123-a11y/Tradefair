"""Account lock after repeated wrong passwords (cleared only by a password reset).

Revision ID: 20261229_35
Revises: 20261229_34
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261229_35"
down_revision: Union[str, None] = "20261229_34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("login_locked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "login_locked_at")
    op.drop_column("users", "failed_login_count")
