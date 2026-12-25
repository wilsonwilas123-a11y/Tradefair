"""Saved locations: buyer default delivery address, shop pin, delivery snapshot.

Coordinates plus Google's formatted address, captured by the Maps location
picker and reused verbatim at shipment time (no server-side re-geocoding).

Revision ID: 20261224_19
Revises: 20261224_18
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_19"
down_revision: Union[str, None] = "20261224_18"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("default_delivery_lat", sa.Float(), nullable=True))
        batch.add_column(sa.Column("default_delivery_lng", sa.Float(), nullable=True))
        batch.add_column(sa.Column("default_delivery_address", sa.String(length=512), nullable=True))
    with op.batch_alter_table("businesses") as batch:
        batch.add_column(sa.Column("location_lat", sa.Float(), nullable=True))
        batch.add_column(sa.Column("location_lng", sa.Float(), nullable=True))
        batch.add_column(sa.Column("location_address", sa.String(length=512), nullable=True))
    with op.batch_alter_table("delivery_requests") as batch:
        batch.add_column(sa.Column("pickup_lat", sa.Float(), nullable=True))
        batch.add_column(sa.Column("pickup_lng", sa.Float(), nullable=True))
        batch.add_column(sa.Column("dropoff_lat", sa.Float(), nullable=True))
        batch.add_column(sa.Column("dropoff_lng", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("delivery_requests") as batch:
        batch.drop_column("dropoff_lng")
        batch.drop_column("dropoff_lat")
        batch.drop_column("pickup_lng")
        batch.drop_column("pickup_lat")
    with op.batch_alter_table("businesses") as batch:
        batch.drop_column("location_address")
        batch.drop_column("location_lng")
        batch.drop_column("location_lat")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("default_delivery_address")
        batch.drop_column("default_delivery_lng")
        batch.drop_column("default_delivery_lat")
