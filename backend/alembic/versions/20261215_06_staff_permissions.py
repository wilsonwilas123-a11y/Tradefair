"""staff permissions: the built-in Owner role follows the registry

Revision ID: 20261215_06
Revises: 20261215_05
Create Date: 2026-12-15

Data only, no schema change.

The employee and role endpoints add two permission keys, ``employees:read`` and
``roles:manage``. A business created before this revision has an Owner role row carrying the
older list, so ``GET /roles`` would report an owner's access as narrower than it is: the gate
in ``require_business_access`` lets owners through on ``is_owner`` regardless of that row, so
the *display* is the thing that would be lying. Owners must not have to re-create their
business to see the truth, and the roles table is where the answer is stored.

The registry is duplicated here rather than imported from
``app.modules.businesses.models.ALL_PERMISSIONS`` on purpose: a migration has to mean the same
thing in five years that it meant today, and it must not change behaviour because application
code was edited. ``tests/test_staff.py::test_owner_backfill_matches_the_live_registry`` keeps
the two from drifting silently.

Nothing else is touched. The Cashier role is unchanged by this stage — the endpoints refuse to
edit either built-in role, so the two rows are the only ones that can hold these values.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261215_06"
down_revision: Union[str, None] = "20261215_05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ALL_PERMISSIONS as of this revision, sorted the way the endpoints store it.
OWNER_PERMISSIONS = sorted(
    (
        "sales:create",
        "sales:read",
        "sales:edit",
        "sales:delete",
        "financials:read",
        "inventory:read",
        "inventory:manage",
        "stock_transfers:approve",
        "customers:read",
        "customers:manage",
        "suppliers:read",
        "suppliers:manage",
        "expenses:manage",
        "employees:read",
        "employees:manage",
        "roles:manage",
        "reports:read",
        "business:manage",
    )
)

# What the Owner role held before this revision: the same list without the two new keys.
OWNER_PERMISSIONS_BEFORE = sorted(
    set(OWNER_PERMISSIONS) - {"employees:read", "roles:manage"}
)

roles = sa.table(
    "roles",
    sa.column("id", sa.String),
    sa.column("name", sa.String),
    sa.column("is_system", sa.Boolean),
    sa.column("permissions", sa.JSON),
)


def _sync_owner_roles(bind, wanted: list[str], unlike: list[str]) -> int:
    """Point every built-in Owner role at `wanted`, and report how many rows changed.

    Row-by-row instead of one UPDATE, because the stored value is JSON and comparing JSON
    text differs between SQLite and Postgres. The count also makes the upgrade idempotent in
    the logs: running it twice changes nothing the second time.
    """
    rows = bind.execute(
        sa.select(roles.c.id, roles.c.permissions).where(
            roles.c.name == "Owner", roles.c.is_system == sa.true()
        )
    ).all()
    changed = 0
    for row in rows:
        current = sorted(row.permissions or [])
        if current == wanted:
            continue
        if current != unlike and current:
            # A row nobody created through `create_business()` — an operator edited it, or a
            # future revision changed the registry. Refusing to guess is better than quietly
            # overwriting deliberate data.
            continue
        bind.execute(
            roles.update().where(roles.c.id == row.id).values(permissions=wanted)
        )
        changed += 1
    return changed


def upgrade() -> None:
    _sync_owner_roles(op.get_bind(), OWNER_PERMISSIONS, OWNER_PERMISSIONS_BEFORE)


def downgrade() -> None:
    _sync_owner_roles(op.get_bind(), OWNER_PERMISSIONS_BEFORE, OWNER_PERMISSIONS)
