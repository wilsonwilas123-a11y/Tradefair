"""Payout account change lifecycle: pending destination + hold, freeze,
step-up OTP table, sensitive-change timestamps.

A payout-account change no longer swaps the destination instantly: the new
destination sits in `pending_*` until `hold_until`, and payments keep routing
to the current subaccount meanwhile (48h default, PAYOUT_CHANGE_HOLD_HOURS).
`payouts_frozen_at` is the owner-reported-compromise kill switch.
`payout_stepups` holds the one-time SMS codes that authorize a single change.
`users.password_changed_at` / `phone_changed_at` drive the extra-verification
rule after recent credential changes.

Revision ID: 20261224_29
Revises: 20261224_28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_29"
down_revision: Union[str, None] = "20261224_28"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    with op.batch_alter_table("payout_accounts") as batch:
        batch.add_column(sa.Column("pending_subaccount_code", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("pending_bank_name", sa.String(length=80), nullable=True))
        batch.add_column(sa.Column("pending_account_last4", sa.String(length=4), nullable=True))
        batch.add_column(sa.Column("pending_account_name", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("hold_until", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("pending_reminded_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("payouts_frozen_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("freeze_reason", sa.String(length=120), nullable=True))
    op.create_table(
        "payout_stepups",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payout_stepups_user_business", "payout_stepups", ["user_id", "business_id"])
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("phone_changed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("phone_changed_at")
        batch.drop_column("password_changed_at")
    op.drop_index("ix_payout_stepups_user_business", table_name="payout_stepups")
    op.drop_table("payout_stepups")
    with op.batch_alter_table("payout_accounts") as batch:
        batch.drop_column("freeze_reason")
        batch.drop_column("payouts_frozen_at")
        batch.drop_column("pending_reminded_at")
        batch.drop_column("hold_until")
        batch.drop_column("pending_account_name")
        batch.drop_column("pending_account_last4")
        batch.drop_column("pending_bank_name")
        batch.drop_column("pending_subaccount_code")
