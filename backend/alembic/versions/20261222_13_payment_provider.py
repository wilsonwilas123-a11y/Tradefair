"""payment provider

Revision ID: 20261222_13
Revises: 20261221_12
Create Date: 2026-12-22 09:12:44.118203

Which provider took each payment. This is not bookkeeping for its own sake: a Paystack charge is
split at source and settles to the seller's own sub-account, while an OPay cashier charge lands in
TradeFair's merchant account and the seller's share still has to be paid out. Without the column
there is no way to tell the two apart after the fact, and a seller could be shown money as settled
that nobody has sent them yet.

Existing rows are Paystack — that was the only rail — hence the server_default rather than a backfill.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '20261222_13'
down_revision: Union[str, None] = '20261221_12'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('payments') as batch:
        batch.add_column(sa.Column('provider', sa.String(length=12), server_default='paystack', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('payments') as batch:
        batch.drop_column('provider')
