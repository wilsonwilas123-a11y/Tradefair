"""Session trust tier and per-session step-up code.

Revision ID: 20261229_34
Revises: 20261229_33
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261229_34"
down_revision: Union[str, None] = "20261229_33"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing sessions were all opened before the tier existed: they keep "visual".
    op.add_column("user_sessions", sa.Column(
        "trust_level", sa.String(16), nullable=False, server_default="visual"))
    op.add_column("user_sessions", sa.Column("stepup_code_hash", sa.String(64), nullable=True))
    op.add_column("user_sessions", sa.Column(
        "stepup_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("user_sessions", sa.Column(
        "stepup_attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("user_sessions", "stepup_attempts")
    op.drop_column("user_sessions", "stepup_expires_at")
    op.drop_column("user_sessions", "stepup_code_hash")
    op.drop_column("user_sessions", "trust_level")
