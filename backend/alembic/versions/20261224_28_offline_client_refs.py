"""Offline sync Stage 6b: client_reference on the widened write set.

Products, customers and suppliers gain a nullable `client_reference`,
unique per business — the same offline-replay guard sales/expenses/
bills already had (`uq_sales_business_client_ref` etc.), so a retried
create answers 409 with the existing row's id instead of double-creating.

`stock_movements` gains the column plus a (business_id,
client_reference) index, but deliberately NO unique constraint: one
receive op writes one movement per line under a single reference, so
uniqueness cannot hold there. Dedup for receives/adjusts is
check-then-write in the service layer (see catalogue.receive_stock).

The column is new, so every existing row is NULL and the unique
constraints cannot collide with pre-existing data (NULLs are distinct
under UniqueConstraint on both SQLite and Postgres).

Revision ID: 20261224_28
Revises: 20261224_27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_28"
down_revision: Union[str, None] = "20261224_27"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # Batch mode for the constrained tables: SQLite cannot ALTER ADD
    # CONSTRAINT, and the test suite migrates on SQLite. (Plain ADD COLUMN
    # would work there; the constraint is what needs copy-and-move.)
    with op.batch_alter_table("customers") as batch:
        batch.add_column(sa.Column("client_reference", sa.String(length=60), nullable=True))
        batch.create_unique_constraint(
            "uq_customers_business_client_ref", ["business_id", "client_reference"]
        )
    with op.batch_alter_table("suppliers") as batch:
        batch.add_column(sa.Column("client_reference", sa.String(length=60), nullable=True))
        batch.create_unique_constraint(
            "uq_suppliers_business_client_ref", ["business_id", "client_reference"]
        )
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("client_reference", sa.String(length=60), nullable=True))
        batch.create_unique_constraint(
            "uq_products_business_client_ref", ["business_id", "client_reference"]
        )
    op.add_column(
        "stock_movements", sa.Column("client_reference", sa.String(length=60), nullable=True)
    )
    op.create_index(
        "ix_stock_movements_business_client_ref",
        "stock_movements",
        ["business_id", "client_reference"],
    )


def downgrade() -> None:
    op.drop_index("ix_stock_movements_business_client_ref", table_name="stock_movements")
    op.drop_column("stock_movements", "client_reference")
    with op.batch_alter_table("products") as batch:
        batch.drop_constraint("uq_products_business_client_ref", type_="unique")
        batch.drop_column("client_reference")
    with op.batch_alter_table("suppliers") as batch:
        batch.drop_constraint("uq_suppliers_business_client_ref", type_="unique")
        batch.drop_column("client_reference")
    with op.batch_alter_table("customers") as batch:
        batch.drop_constraint("uq_customers_business_client_ref", type_="unique")
        batch.drop_column("client_reference")
