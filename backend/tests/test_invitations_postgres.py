"""Invitations and the storefront against the engine that actually ships.

Opt-in like the other Postgres tiers: skipped unless ``TF_TEST_PG_ADMIN_URL`` points at a server.

Why this file exists rather than one more SQLite test — three of the rules here are enforced by
things SQLite implements differently or not at all:

* the **partial unique indexes** (``... WHERE status = 'pending'``) are the database's answer to
  "one live invitation per contact". The SQLite HTTP tests insert duplicates through the API, which
  is guarded by a select-then-insert check as well; only a direct insert proves the index itself
  holds, and only on the engine where the constraint is load-bearing under concurrency.
* ``role_id`` is ``ON DELETE SET NULL``, and the accept path branches on that null. Cascade
  behaviour is a property of the real database.
* the invitation queries use ``outerjoin`` against a ``json`` column (``permissions``). That is the
  exact shape that produced a Postgres-only 500 in the roles list (`test_staff_postgres.py` records
  it), so the same queries are run here rather than assumed portable.
"""

import asyncio
import contextlib
import os
import uuid

import pytest

from tests.test_staff_postgres import migrated_database

pg_admin_url = os.environ.get("TF_TEST_PG_ADMIN_URL")

pytestmark = pytest.mark.skipif(
    pg_admin_url is None, reason="no Postgres available for this run"
)


def _run(coro):
    return asyncio.run(coro)


def _sessionmaker(url):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(url, future=True)
    return engine, async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextlib.contextmanager
def seeded(url):
    """A migrated database plus one business, two users, a role and a branch."""
    from app.modules.businesses.models import Branch, Business, BusinessMembership, Role
    from app.modules.auth.models import User
    from sqlalchemy import select

    engine, factory = _sessionmaker(url)

    async def setup():
        async with factory() as session:
            user = User(
                id=str(uuid.uuid4()), phone="+2348034005001", email="pg-owner@e.ng",
                full_name="PG Owner", password_hash="x", is_active=True,
                is_phone_verified=True,
            )
            other = User(
                id=str(uuid.uuid4()), phone="+2348034005002", email="pg-clerk@e.ng",
                full_name="PG Clerk", password_hash="x", is_active=True,
                is_phone_verified=True,
            )
            session.add_all([user, other])
            business = Business(
                id=str(uuid.uuid4()), owner_id=user.id, seller_code="PG00001",
                name="PG Shop", category="retail", country_code="NG",
            )
            session.add(business)
            await session.flush()
            role = Role(
                id=str(uuid.uuid4()), business_id=business.id, name="Runner",
                permissions=["sales:read"], is_system=False,
            )
            branch = Branch(id=str(uuid.uuid4()), business_id=business.id, name="Stall 9")
            session.add_all([role, branch])
            await session.commit()
            return {
                "user_id": user.id,
                "other_id": other.id,
                "business_id": business.id,
                "role_id": role.id,
                "branch_id": branch.id,
            }

    ids = _run(setup())
    try:
        yield factory, ids
    finally:
        _run(engine.dispose())


def _invitation(factory, ids, **overrides):
    from app.modules.businesses.models import Invitation
    from app.core.time import utc_now
    from datetime import timedelta

    async def insert():
        async with factory() as session:
            row = Invitation(
                id=str(uuid.uuid4()),
                business_id=ids["business_id"],
                inviter_id=ids["user_id"],
                role_id=ids["role_id"],
                branch_id=ids["branch_id"],
                channel=overrides.get("channel", "phone"),
                invitee_email=overrides.get("invitee_email"),
                invitee_phone=overrides.get("invitee_phone", "+2348034005002"),
                permissions=["sales:read"],
                status=overrides.get("status", "pending"),
                token_hash=overrides.get("token_hash", uuid.uuid4().hex),
                expires_at=utc_now() + timedelta(days=7),
            )
            session.add(row)
            await session.commit()
            return row.id

    return _run(insert())


def test_a_second_pending_invitation_for_the_same_contact_is_rejected_by_postgres():
    from sqlalchemy.exc import IntegrityError

    with migrated_database() as url:
        factory, ids = None, None
        with seeded(url) as (factory, ids):
            _invitation(factory, ids, invitee_phone="+2348034005002")

            async def duplicate():
                from app.modules.businesses.models import Invitation
                from app.core.time import utc_now
                from datetime import timedelta

                async with factory() as session:
                    session.add(
                        Invitation(
                            id=str(uuid.uuid4()), business_id=ids["business_id"],
                            inviter_id=ids["user_id"], role_id=ids["role_id"],
                            channel="phone", invitee_phone="+2348034005002",
                            permissions=[], status="pending",
                            token_hash=uuid.uuid4().hex,
                            expires_at=utc_now() + timedelta(days=1),
                        )
                    )
                    await session.commit()

            with pytest.raises(IntegrityError):
                _run(duplicate())


def test_the_index_is_partial_so_an_answered_contact_can_be_invited_again():
    with migrated_database() as url:
        with seeded(url) as (factory, ids):
            first = _invitation(
                factory, ids, invitee_phone="+2348034005002", status="declined"
            )
            assert first

            async def second():
                from app.modules.businesses.models import Invitation
                from app.core.time import utc_now
                from datetime import timedelta

                async with factory() as session:
                    row = Invitation(
                        id=str(uuid.uuid4()), business_id=ids["business_id"],
                        inviter_id=ids["user_id"], role_id=ids["role_id"],
                        channel="phone", invitee_phone="+2348034005002",
                        permissions=[], status="pending",
                        token_hash=uuid.uuid4().hex,
                        expires_at=utc_now() + timedelta(days=1),
                    )
                    session.add(row)
                    await session.commit()
                    return row.id

            # No IntegrityError: the unique index only covers `status = 'pending'`.
            new_id = _run(second())
            assert new_id

            # ...and a third pending one *is* refused.
            with pytest.raises(Exception):
                _run(second())


def test_deleting_the_role_nulls_the_invitation_rather_than_removing_it():
    from sqlalchemy import delete, select

    with migrated_database() as url:
        with seeded(url) as (factory, ids):
            invitation_id = _invitation(factory, ids)

            async def drop_role():
                from app.modules.businesses.models import Invitation, Role

                async with factory() as session:
                    await session.execute(delete(Role).where(Role.id == ids["role_id"]))
                    await session.commit()
                    row = await session.scalar(
                        select(Invitation).where(Invitation.id == invitation_id)
                    )
                    return row.status, row.role_id

            status, role_id = _run(drop_role())
            assert role_id is None, "ON DELETE SET NULL is what the accept path branches on"
            assert status == "pending", "the invitation survives, unusable but visible"


def test_the_invitation_reads_run_on_postgres_with_a_json_permissions_column():
    """`list_for_user` and `list_invitations` outerjoin a row carrying `json`.

    The roles list died on exactly this on Postgres and not on SQLite, so the queries are issued
    here for real rather than trusted.
    """
    from app.modules.auth.models import User
    from app.modules.invitations import service
    from sqlalchemy import select

    with migrated_database() as url:
        with seeded(url) as (factory, ids):
            _invitation(factory, ids, invitee_phone="+2348034005002")

            async def reads():
                async with factory() as session:
                    owner = await session.scalar(select(User).where(User.id == ids["user_id"]))
                    clerk = await session.scalar(select(User).where(User.id == ids["other_id"]))
                    listed = await service.list_for_user(session, clerk)
                    owner_view = await service.list_invitations(session, ids["business_id"])
                    return len(listed), len(owner_view), listed[0][0].permissions

            mine, theirs, perms = _run(reads())
            assert mine == 1, "the invitee sees their own pending invitation"
            assert theirs == 1
            assert perms == ["sales:read"]
