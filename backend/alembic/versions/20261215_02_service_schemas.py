"""five-service schemas (Postgres only)

Revision ID: 20261215_02
Revises: 20261211_00
Create Date: 2026-12-15

Creates the five logical-service schemas used when the monolith is split
across clouds: ``auth``, ``market``, ``biz``, ``comm``, ``analytics``.

This revision deliberately creates the schemas ONLY. No table is moved and no
foreign key is touched: tables keep living wherever the initial schema put
them, so a deployment that stays co-located is unaffected. Moving tables into
their schema (with the cross-schema FK rewrite) is a later phase and requires
``search_path`` to be set per service role -- see deploy/infra/init_roles.sql.

SQLite (dev and tests) has no CREATE SCHEMA, so the whole revision is a no-op
there rather than a failing statement.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261215_02"
down_revision: Union[str, None] = "20261211_00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SERVICE_SCHEMAS: tuple[str, ...] = ("auth", "market", "biz", "comm", "analytics")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return  # SQLite dev/tests: schemas are unsupported; no-op.
    for schema in SERVICE_SCHEMAS:
        # Names are literals from this module, never user input.
        op.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))


def downgrade() -> None:
    # Intentionally a no-op. By the time this revision is reverted the schemas
    # may hold tables, so DROP SCHEMA ... CASCADE could delete real data.
    # Emptying them is an explicit operator action, not a migration side effect.
    pass
