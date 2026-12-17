"""invitations + storefront: the join door, and the shop's public face

Revision ID: 20261215_07
Revises: 20261215_06
Create Date: 2026-12-17

Two additive changes.

**``invitations``** — the record behind ``POST /businesses/{id}/invitations``. Until now the only
way to put a person in a business was to hire an account that already existed, so the flow started
with the owner phoning the employee. A row here is an offer addressed to a normalised email or
phone, carrying the role and a snapshot of that role's permissions at the moment the owner sent it.
The token is stored only as SHA-256 (same reasoning as the password reset token in 20261215_03),
and two *partial* unique indexes guarantee one live invitation per contact per business — partial
because an accepted or revoked invitation must stay in the table as history, and a contact who was
invited twice in a year should be able to be invited a third time.

**storefront columns on ``businesses``** — ``logo_url``, ``cover_image_url``, ``tagline``,
``announcement``, ``is_discoverable``, ``social_links``, ``contact_whatsapp``,
``storefront_updated_at``, ``storefront_updated_by``. There were no image or storefront columns at
all before this revision; the shop's identity was the bare ``name``/``description``/``phone``/
``email`` on the business row, written through the same ``PATCH`` that a member holding
``business:manage`` could reach. Those four columns are unchanged here — only the code path that
writes them moves, to an owner-only route.

Nothing existing is dropped or altered, so the downgrade is a straight ``drop_table`` plus
``drop_column``. No data is seeded and no row is updated: an existing business simply has an empty
storefront and ``is_discoverable = false`` until its owner fills it in.

``is_discoverable`` is added NOT NULL with ``DEFAULT false`` and the default is *kept*, so rows
that predate the column get ``false`` rather than ``NULL``. It is not dropped afterwards because
SQLite cannot execute the ``ALTER COLUMN ... DROP DEFAULT`` that would do it — the two engines end
up with identical DDL here, which is worth more than one engine's tidiness.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261215_07"
down_revision: Union[str, None] = "20261215_06"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("logo_url", sa.String(length=512), nullable=True))
    op.add_column("businesses", sa.Column("cover_image_url", sa.String(length=512), nullable=True))
    op.add_column("businesses", sa.Column("tagline", sa.String(length=160), nullable=True))
    op.add_column("businesses", sa.Column("announcement", sa.String(length=240), nullable=True))
    op.add_column(
        "businesses",
        sa.Column("is_discoverable", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    # The server default stays. Dropping it is what you would do in Postgres alone —
    # `op.alter_column(..., server_default=None)` emits `ALTER TABLE ... ALTER COLUMN ... DROP
    # DEFAULT`, which SQLite rejects outright, and a schema that only migrates on one engine is
    # worse than a column that carries `DEFAULT 0`. The ORM always writes an explicit value, so
    # the default only matters for SQL-level inserts, where `false` is the safe answer anyway.
    op.add_column("businesses", sa.Column("social_links", sa.JSON(), nullable=True))
    op.add_column("businesses", sa.Column("contact_whatsapp", sa.String(length=20), nullable=True))
    op.add_column(
        "businesses",
        sa.Column("storefront_updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "businesses",
        sa.Column("storefront_updated_by", sa.String(length=36), nullable=True),
    )
    # Batch mode, not create_foreign_key: SQLite has no ALTER TABLE ... ADD CONSTRAINT, so a
    # plain op.create_foreign_key raises NotImplementedError there. batch_alter_table reflects the
    # table and rebuilds it on SQLite while emitting a normal ALTER on Postgres, which keeps the
    # foreign key present on both engines instead of quietly dropping it on one.
    with op.batch_alter_table("businesses") as batch_op:
        batch_op.create_foreign_key(
            "fk_businesses_storefront_updated_by",
            "users",
            ["storefront_updated_by"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "invitations",
        sa.Column("business_id", sa.String(length=36), nullable=False),
        sa.Column("inviter_id", sa.String(length=36), nullable=False),
        sa.Column("role_id", sa.String(length=36), nullable=True),
        sa.Column("branch_id", sa.String(length=36), nullable=True),
        sa.Column("channel", sa.String(length=10), nullable=False),
        sa.Column("invitee_email", sa.String(length=255), nullable=True),
        sa.Column("invitee_phone", sa.String(length=20), nullable=True),
        sa.Column("permissions", sa.JSON(), nullable=False),
        sa.Column("message", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_user_id", sa.String(length=36), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["accepted_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["inviter_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token"),
    )
    op.create_index(
        "ix_invitations_business_status", "invitations", ["business_id", "status"], unique=False
    )
    op.create_index(
        "ix_invitations_email_pending", "invitations", ["invitee_email", "status"], unique=False
    )
    op.create_index(
        "ix_invitations_phone_pending", "invitations", ["invitee_phone", "status"], unique=False
    )
    op.create_index(op.f("ix_invitations_business_id"), "invitations", ["business_id"], unique=False)
    op.create_index(op.f("ix_invitations_inviter_id"), "invitations", ["inviter_id"], unique=False)
    op.create_index(op.f("ix_invitations_role_id"), "invitations", ["role_id"], unique=False)
    # One live invitation per contact per business. Partial so that history rows (accepted,
    # declined, revoked) never collide, and so a re-invite after an answer is allowed.
    op.create_index(
        "uq_invitations_pending_email",
        "invitations",
        ["business_id", "invitee_email"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
        sqlite_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "uq_invitations_pending_phone",
        "invitations",
        ["business_id", "invitee_phone"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
        sqlite_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_invitations_pending_phone", table_name="invitations")
    op.drop_index("uq_invitations_pending_email", table_name="invitations")
    op.drop_index(op.f("ix_invitations_role_id"), table_name="invitations")
    op.drop_index(op.f("ix_invitations_inviter_id"), table_name="invitations")
    op.drop_index(op.f("ix_invitations_business_id"), table_name="invitations")
    op.drop_index("ix_invitations_phone_pending", table_name="invitations")
    op.drop_index("ix_invitations_email_pending", table_name="invitations")
    op.drop_index("ix_invitations_business_status", table_name="invitations")
    op.drop_table("invitations")
    with op.batch_alter_table("businesses") as batch_op:
        batch_op.drop_constraint("fk_businesses_storefront_updated_by", type_="foreignkey")
    op.drop_column("businesses", "storefront_updated_by")
    op.drop_column("businesses", "storefront_updated_at")
    op.drop_column("businesses", "contact_whatsapp")
    op.drop_column("businesses", "social_links")
    op.drop_column("businesses", "is_discoverable")
    op.drop_column("businesses", "announcement")
    op.drop_column("businesses", "tagline")
    op.drop_column("businesses", "cover_image_url")
    op.drop_column("businesses", "logo_url")
