"""Maze honeytoken auto-blocks (Step 3): persistent block episodes.

One row per episode: a subject (verified account `user:<id>`, or the
`ip:<addr>` fallback for unauthenticated scanner trips) blocked from
real routes after touching a honeytoken decoy. First trip expires in
24h; a repeat trip after expiry escalates to expires_at NULL (held
until an admin unblocks). See app/core/maze.py and MazeBlock.

Revision ID: 20261224_27
Revises: 20261224_26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261224_27"
down_revision: Union[str, None] = "20261224_26"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "maze_blocks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("subject_key", sa.String(length=128), nullable=False),
        sa.Column("subject_kind", sa.String(length=16), nullable=False),
        sa.Column(
            "user_id", sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("trip_path", sa.String(length=512), nullable=False),
        sa.Column("trip_count", sa.Integer, nullable=False, server_default="1"),
        sa.Column("escalated", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unblocked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_maze_blocks_subject_key", "maze_blocks", ["subject_key"])


def downgrade() -> None:
    op.drop_index("ix_maze_blocks_subject_key", table_name="maze_blocks")
    op.drop_table("maze_blocks")
