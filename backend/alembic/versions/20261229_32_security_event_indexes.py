"""Indexes for the maze watch lookups on security_events.

The maze checks, on every API request, whether the caller has tripped a
honeytoken or canary (by network address or account). Without these
indexes that check scans the whole security feed.

Revision ID: 20261229_32
Revises: 20261224_31
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261229_32"
down_revision: Union[str, None] = "20261224_31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_security_events_ip_address", "security_events", ["ip_address"])
    op.create_index("ix_security_events_user_id", "security_events", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_security_events_user_id", table_name="security_events")
    op.drop_index("ix_security_events_ip_address", table_name="security_events")
