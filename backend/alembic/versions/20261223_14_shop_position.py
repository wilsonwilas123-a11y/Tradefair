"""shop position, market name, street name and line/block on the business record

The setup screen asks where the shop physically sits because that is how Nigerian buyers and riders
navigate: "inside Computer Village, Line 4, Shop B12". `address` is one free line and cannot be
searched, which is why no location autocomplete was ever possible. `city` already carries the LGA /
area the screen labels "LGA / Area", so no column is added for it.

All four are nullable: every business registered before this migration simply has no declared
position, and back-filling one would invent a claim about a real shop's address.

Revision ID: 20261223_14
Revises: 20261222_13
Create Date: 2026-12-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '20261223_14'
down_revision: Union[str, None] = '20261222_13'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('businesses') as batch:
        batch.add_column(sa.Column('shop_position', sa.String(length=20), nullable=True))
        batch.add_column(sa.Column('market_name', sa.String(length=160), nullable=True))
        batch.add_column(sa.Column('street_name', sa.String(length=160), nullable=True))
        batch.add_column(sa.Column('line_block', sa.String(length=80), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('businesses') as batch:
        batch.drop_column('shop_position')
        batch.drop_column('market_name')
        batch.drop_column('street_name')
        batch.drop_column('line_block')
