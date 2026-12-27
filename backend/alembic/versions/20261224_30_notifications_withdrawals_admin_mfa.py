"""Notifications infra (push tokens), seller withdrawals, admin MFA roles,
payment settlement snapshot, step-up purpose.

- users.admin_role: operator-set tier; superadmin/finance must enroll in TOTP.
- push_tokens: Expo device tokens per user.
- payout_stepups.purpose: payout_change vs withdrawal codes are not interchangeable.
- payout_accounts.transfer_recipient_code: cached Paystack recipient for the
  current destination; cleared on promotion.
- payments.settlement: snapshot at payment time. Backfilled from provider:
  opay -> remit_by_tradefair, everything else -> at_source.
- withdrawals: remit_by_tradefair seller money-out via Paystack Transfers.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_30"
down_revision: Union[str, None] = "20261224_29"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("admin_role", sa.String(length=32), nullable=True))

    op.create_table(
        "push_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token", sa.String(length=255), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=True),
        sa.Column("device_id", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token"),
    )
    with op.batch_alter_table("push_tokens") as batch_op:
        batch_op.create_index("ix_push_tokens_user_id", ["user_id"])

    with op.batch_alter_table("payout_stepups") as batch_op:
        batch_op.add_column(
            sa.Column("purpose", sa.String(length=20), nullable=False, server_default="payout_change")
        )

    with op.batch_alter_table("payout_accounts") as batch_op:
        batch_op.add_column(sa.Column("transfer_recipient_code", sa.String(length=64), nullable=True))

    with op.batch_alter_table("payments") as batch_op:
        batch_op.add_column(
            sa.Column("settlement", sa.String(length=20), nullable=False, server_default="at_source")
        )
    op.execute("UPDATE payments SET settlement = 'remit_by_tradefair' WHERE provider = 'opay'")

    op.create_table(
        "withdrawals",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reference", sa.String(length=40), nullable=False),
        sa.Column("transfer_code", sa.String(length=64), nullable=True),
        sa.Column("recipient_code", sa.String(length=64), nullable=True),
        sa.Column("destination_last4", sa.String(length=4), nullable=False),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reference"),
    )
    with op.batch_alter_table("withdrawals") as batch_op:
        batch_op.create_index("ix_withdrawals_business_created", ["business_id", "created_at"])


def downgrade() -> None:
    op.drop_table("withdrawals")
    with op.batch_alter_table("payments") as batch_op:
        batch_op.drop_column("settlement")
    with op.batch_alter_table("payout_accounts") as batch_op:
        batch_op.drop_column("transfer_recipient_code")
    with op.batch_alter_table("payout_stepups") as batch_op:
        batch_op.drop_column("purpose")
    op.drop_table("push_tokens")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("admin_role")
