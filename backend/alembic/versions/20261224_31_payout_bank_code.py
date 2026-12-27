"""Bank CODE (not just name) on payout accounts, current + pending.

Withdrawals create a Paystack transfer recipient, which needs the numeric
bank code; only the display name was stored before. Legacy accounts have no
code until the seller saves the payout account again (surfaced as a clear
409 at withdrawal time rather than a guessed mapping).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_31"
down_revision: Union[str, None] = "20261224_30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("payout_accounts") as batch_op:
        batch_op.add_column(sa.Column("bank_code", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("pending_bank_code", sa.String(length=10), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("payout_accounts") as batch_op:
        batch_op.drop_column("pending_bank_code")
        batch_op.drop_column("bank_code")
