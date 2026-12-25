"""Device attestation (Play Integrity / App Attest) + photo device model.

Revision ID: 20261224_25
Revises: 20261224_24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_25"
down_revision: Union[str, None] = "20261224_24"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "device_attestations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("platform", sa.String(length=10), nullable=False),
        sa.Column("key_id", sa.String(length=128), nullable=False),
        sa.Column("public_key_pem", sa.Text(), nullable=True),
        sa.Column("counter", sa.BigInteger(), nullable=False),
        sa.Column("app_package", sa.String(length=128), nullable=True),
        sa.Column("last_attested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "key_id", name="uq_device_attestations_user_key"),
    )
    op.create_index("ix_device_attestations_user_id", "device_attestations", ["user_id"])
    op.create_table(
        "attestation_challenges",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("nonce_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nonce_hash"),
    )
    op.create_index("ix_attestation_challenges_user_id", "attestation_challenges", ["user_id"])
    op.create_table(
        "attestation_grants",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("platform", sa.String(length=10), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_attestation_grants_user_id", "attestation_grants", ["user_id"])
    op.create_index("ix_attestation_grants_action", "attestation_grants", ["action"])
    op.add_column("listing_photos", sa.Column("device_model", sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column("listing_photos", "device_model")
    op.drop_index("ix_attestation_grants_action", table_name="attestation_grants")
    op.drop_index("ix_attestation_grants_user_id", table_name="attestation_grants")
    op.drop_table("attestation_grants")
    op.drop_index("ix_attestation_challenges_user_id", table_name="attestation_challenges")
    op.drop_table("attestation_challenges")
    op.drop_index("ix_device_attestations_user_id", table_name="device_attestations")
    op.drop_table("device_attestations")
