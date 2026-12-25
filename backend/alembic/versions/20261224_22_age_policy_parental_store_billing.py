"""Age policy: user country/verification, parental consents, sessions; plan goods_kind.

Revision ID: 20261224_22
Revises: 20261224_21
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_22"
down_revision: Union[str, None] = "20261224_21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("country_code", sa.String(length=2), nullable=True))
    op.add_column(
        "users", sa.Column("age_verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users", sa.Column("age_verified_method", sa.String(length=32), nullable=True)
    )

    op.create_table(
        "parental_consents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("teen_user_id", sa.String(length=36), nullable=False),
        sa.Column("parent_name", sa.String(length=120), nullable=False),
        sa.Column("parent_email", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("verification_method", sa.String(length=32), nullable=True),
        sa.Column("provider_reference", sa.String(length=255), nullable=True),
        sa.Column("manage_token_hash", sa.String(length=64), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["teen_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_parental_consents_teen_user_id", "parental_consents", ["teen_user_id"]
    )

    op.create_table(
        "age_verification_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("purpose", sa.String(length=16), nullable=False),
        sa.Column("consent_id", sa.String(length=36), nullable=True),
        sa.Column("provider_session_id", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("outcome_method", sa.String(length=32), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["consent_id"], ["parental_consents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_age_verification_sessions_user_id",
        "age_verification_sessions",
        ["user_id"],
    )

    op.add_column(
        "plans",
        sa.Column(
            "goods_kind",
            sa.String(length=16),
            nullable=False,
            server_default="digital",
        ),
    )


def downgrade() -> None:
    op.drop_column("plans", "goods_kind")
    op.drop_index("ix_age_verification_sessions_user_id", table_name="age_verification_sessions")
    op.drop_table("age_verification_sessions")
    op.drop_index("ix_parental_consents_teen_user_id", table_name="parental_consents")
    op.drop_table("parental_consents")
    op.drop_column("users", "age_verified_method")
    op.drop_column("users", "age_verified_at")
    op.drop_column("users", "country_code")
