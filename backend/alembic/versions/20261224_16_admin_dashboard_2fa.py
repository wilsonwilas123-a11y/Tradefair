"""admin dashboard, feature switches, platform audit and administrator 2FA

Revision ID: 20261224_16
Revises: 20261224_15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_16"
down_revision: Union[str, None] = "20261224_15"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_SWITCHES = {
    "ad_free": "Ad-free subscription capability; purchase behavior is not active.",
    "boost": "Boost capability; purchase behavior is not active.",
    "verified_status": "Paid verified-status capability; purchase behavior is not active.",
    "ai_premium": "Premium AI capability; purchase behavior is not active.",
    "escrow": "Escrow capability; transaction behavior is not active.",
    "wallet": "Wallet capability; transaction behavior is not active.",
}


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("admin_totp_secret_encrypted", sa.String(length=512), nullable=True))
        batch.add_column(sa.Column("admin_totp_temp_secret_encrypted", sa.String(length=512), nullable=True))
        batch.add_column(
            sa.Column("admin_totp_enabled", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch.add_column(sa.Column("admin_totp_last_counter", sa.Integer(), nullable=True))

    op.create_table(
        "feature_switches",
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "platform_admin_audit",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("actor_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("entity_type", sa.String(length=80), nullable=False),
        sa.Column("entity_id", sa.String(length=160), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_platform_admin_audit_created_at", "platform_admin_audit", ["created_at"], unique=False
    )
    op.create_index(
        "ix_platform_admin_audit_actor_created",
        "platform_admin_audit",
        ["actor_id", "created_at"],
        unique=False,
    )
    switches = sa.table(
        "feature_switches",
        sa.column("key", sa.String),
        sa.column("enabled", sa.Boolean),
        sa.column("description", sa.Text),
    )
    op.bulk_insert(
        switches,
        [{"key": key, "enabled": False, "description": text} for key, text in _SWITCHES.items()],
    )


def downgrade() -> None:
    op.drop_index("ix_platform_admin_audit_actor_created", table_name="platform_admin_audit")
    op.drop_index("ix_platform_admin_audit_created_at", table_name="platform_admin_audit")
    op.drop_table("platform_admin_audit")
    op.drop_table("feature_switches")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("admin_totp_last_counter")
        batch.drop_column("admin_totp_enabled")
        batch.drop_column("admin_totp_temp_secret_encrypted")
        batch.drop_column("admin_totp_secret_encrypted")
