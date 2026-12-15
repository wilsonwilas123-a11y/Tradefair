"""password reset token fields

Revision ID: 20261215_03
Revises: 20261215_02
Create Date: 2026-12-15

Adds the server-side state that makes password reset real instead of a stub:
the Argon2 hash of the single-use reset token, its expiry, and an attempt
counter so a stolen-link guess cannot be brute forced.

The previous code path crashed with AttributeError for any *existing* account
(it read settings.JWT_SECRET_KEY, a field that does not exist), so nothing was
ever stored and no confirm endpoint existed. No data is migrated here; the
columns start NULL for every user.

Same dialect guard pattern as the schemas revision: these columns exist on both
SQLite and Postgres, so the operations run on either engine — no skip needed.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261215_03"
down_revision: Union[str, None] = "20261215_02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("password_reset_hash", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("password_reset_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("password_reset_attempts", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    # Dropping these columns discards only outstanding (never completed) reset
    # tokens, which are worthless once the feature is rolled back.
    op.drop_column("users", "password_reset_attempts")
    op.drop_column("users", "password_reset_expires_at")
    op.drop_column("users", "password_reset_hash")
