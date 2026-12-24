"""recommendation_events: the append-only log every suggestion is computed from

Four signals are recorded here — view, save, order, sale — against a product, its seller and optionally
the acting user. The tables that already exist cannot answer the questions the scorers ask: `sales` is a
shop's ledger (a voided sale must stay in it, but must not count as demand), `marketplace_order_items`
records transactions only, and neither knows anything about a product someone looked at and did not buy.

`user_id` is nullable because the marketplace stays reachable when signed out, and an anonymous view is
still a real signal about a product. It is not usable for collaborative filtering, which is why that
scorer is gated on *distinct users* rather than event volume.

Nothing back-fills: the log starts empty, and every scorer is specified to fall back to "popular and
nearby" until it is not. A recommendation invented from data that was never captured is a lie about a
trader's shop.

Revision ID: 20261224_15
Revises: 20261223_15
Create Date: 2026-12-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '20261224_15'
down_revision: Union[str, None] = '20261223_15'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'recommendation_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=True),
        sa.Column('business_id', sa.String(length=36), nullable=False),
        sa.Column('product_id', sa.String(length=36), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=14, scale=3), nullable=True),
        sa.Column('is_backfilled', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['business_id'], ['businesses.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_recommendation_events_id', 'recommendation_events', ['id'], unique=False)
    op.create_index(
        'ix_recommendation_events_created_at', 'recommendation_events', ['created_at'], unique=False
    )
    # The three shapes every query takes: a shop's recent activity by kind, one person's recent activity
    # by kind, and everything said about one product.
    op.create_index(
        'ix_rec_events_business_kind_time', 'recommendation_events',
        ['business_id', 'kind', 'created_at'], unique=False,
    )
    op.create_index(
        'ix_rec_events_user_kind_time', 'recommendation_events',
        ['user_id', 'kind', 'created_at'], unique=False,
    )
    op.create_index(
        'ix_rec_events_product_time', 'recommendation_events',
        ['product_id', 'created_at'], unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_rec_events_product_time', table_name='recommendation_events')
    op.drop_index('ix_rec_events_user_kind_time', table_name='recommendation_events')
    op.drop_index('ix_rec_events_business_kind_time', table_name='recommendation_events')
    op.drop_index('ix_recommendation_events_created_at', table_name='recommendation_events')
    op.drop_index('ix_recommendation_events_id', table_name='recommendation_events')
    op.drop_table('recommendation_events')
