"""The staff module against the engine that actually ships.

Opt-in, like the migration tier: skipped unless ``TF_TEST_PG_ADMIN_URL`` points at a server.

Why this file exists rather than one more SQLite test — the roles list originally aggregated
the membership counts with a LEFT JOIN and named every selected column in GROUP BY, including
``roles.permissions``. On SQLite that runs. On Postgres it is a 500: the ``json`` type has no
equality operator, so it cannot be a grouping key. The whole staff screen would have failed
on the first request in production while the suite stayed green, which is the failure this
tier is for. The same queries are exercised here because they also cover JSON round-tripping
of the permission list and the ``is_system`` boolean comparison in the data migration.
"""

import asyncio
import contextlib
import os

import pytest

pg_admin_url = os.environ.get("TF_TEST_PG_ADMIN_URL")

pytestmark = pytest.mark.skipif(pg_admin_url is None, reason="no Postgres available for this run")


@contextlib.contextmanager
def migrated_database():
    """A throwaway database, migrated to head, for the staff queries."""
    import psycopg

    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    from app.core.config import get_settings

    dbname = "tf_staff_pg_test"
    admin_dsn = pg_admin_url.replace("postgresql+psycopg://", "postgresql://")
    base = pg_admin_url.rsplit("/", 1)[0]
    with psycopg.connect(admin_dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {dbname}")
        cur.execute(f"CREATE DATABASE {dbname}")
    url = f"{base}/{dbname}"
    backend_dir = Path(__file__).resolve().parents[1]
    try:
        # alembic's env.py builds its engine from settings, so the URL has to be in the
        # environment while the run happens, and the settings cache dropped around it.
        os.environ["DATABASE_URL"] = url
        get_settings.cache_clear()
        try:
            cfg = Config(str(backend_dir / "alembic.ini"))
            cfg.set_main_option("script_location", str(backend_dir / "alembic"))
            command.upgrade(cfg, "head")
        finally:
            get_settings.cache_clear()
        yield url
    finally:
        os.environ.pop("DATABASE_URL", None)
        get_settings.cache_clear()
        with psycopg.connect(admin_dsn, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {dbname}")


async def _scenario(pg_staff_url: str) -> None:
    """Every read the staff endpoints make, against a real schema.

    Sessions come from an engine built here rather than from `app.db.session`, whose module
    level engine was created for the SQLite test URL at import time.
    """
    from fastapi import HTTPException
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.deps import BusinessContext
    from app.modules.auth.models import User
    from app.modules.businesses.models import (
        ALL_PERMISSIONS,
        BusinessMembership,
        Role,
    )
    from app.modules.businesses.schemas import BusinessCreate
    from app.modules.businesses.service import create_business
    from app.modules.businesses.staff import (
        add_employee,
        create_role,
        delete_role,
        list_employees,
        list_roles,
        set_employee_active,
        update_role,
    )

    engine = create_async_engine(pg_staff_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            owner = User(
                phone="+2348031110001",
                email="pgowner@example.com",
                full_name="PG Owner",
                is_active=True,
                is_phone_verified=True,
            )
            worker = User(
                phone="+2348031110002",
                email="pgworker@example.com",
                full_name="PG Worker",
                is_active=True,
                is_phone_verified=True,
            )
            db.add_all([owner, worker])
            await db.flush()
            business = await create_business(
                db, owner, BusinessCreate(name="PG Cold Store", category="frozen_food")
            )
            await db.commit()

            owner_membership = await db.scalar(
                select(BusinessMembership).where(
                    BusinessMembership.business_id == business.id
                )
            )
            ctx = BusinessContext(
                business=business,
                membership=owner_membership,
                permissions=set(ALL_PERMISSIONS),
            )

            roles = {r["name"]: r for r in await list_roles(db, business.id)}
            assert roles["Owner"]["permissions"] == sorted(ALL_PERMISSIONS)
            assert roles["Cashier"]["permissions"] == [
                "customers:read",
                "inventory:read",
                "sales:create",
                "sales:read",
            ]
            assert (roles["Owner"]["employee_count"], roles["Owner"]["ever_held_by"]) == (1, 1)
            assert roles["Owner"]["editable"] is False and roles["Cashier"]["editable"] is False

            stock_role = await create_role(
                db,
                ctx,
                owner,
                {"name": "Stock", "permissions": ["inventory:read", "inventory:manage"]},
            )
            assert stock_role["editable"] is True

            # Matched by the local format the owner types, stored as E.164.
            hired = await add_employee(
                db, ctx, owner, {"phone": "08031110002", "role_id": stock_role["id"]}
            )
            assert hired["phone"] == "+2348031110002"
            assert hired["role_name"] == "Stock"
            assert hired["permissions"] == ["inventory:manage", "inventory:read"]

            roles = {r["name"]: r for r in await list_roles(db, business.id)}
            assert (roles["Stock"]["employee_count"], roles["Stock"]["ever_held_by"]) == (1, 1)

            # Deletion: unused is fine, held is not — and "held" includes the deactivated.
            spare = await create_role(db, ctx, owner, {"name": "Spare", "permissions": []})
            assert (await delete_role(db, ctx, spare["id"], owner))["name"] == "Spare"
            with pytest.raises(HTTPException) as held:
                await delete_role(db, ctx, stock_role["id"], owner)
            assert held.value.status_code == 409

            await set_employee_active(
                db, ctx, hired["membership_id"], owner, active=False, reason="season over"
            )
            roles = {r["name"]: r for r in await list_roles(db, business.id)}
            assert (roles["Stock"]["employee_count"], roles["Stock"]["ever_held_by"]) == (0, 1)
            with pytest.raises(HTTPException) as still_held:
                await delete_role(db, ctx, stock_role["id"], owner)
            assert still_held.value.status_code == 409

            active_only = await list_employees(db, business.id, include_inactive=False)
            assert [e["full_name"] for e in active_only] == ["PG Owner"]

            # A non-owner holding only roles:manage cannot lift a role into the books.
            manager = User(
                phone="+2348031110003",
                email="pgmanager@example.com",
                full_name="PG Manager",
                is_active=True,
                is_phone_verified=True,
            )
            db.add(manager)
            await db.flush()
            lead = await create_role(
                db, ctx, owner, {"name": "Shift lead", "permissions": ["roles:manage"]}
            )
            lead_membership = BusinessMembership(
                business_id=business.id,
                user_id=manager.id,
                role_id=lead["id"],
                is_owner=False,
                is_active=True,
            )
            db.add(lead_membership)
            await db.commit()
            await db.refresh(lead_membership)
            limited = BusinessContext(
                business=business, membership=lead_membership, permissions={"roles:manage"}
            )
            with pytest.raises(HTTPException) as refused:
                await update_role(
                    db, limited, stock_role["id"], manager, {"permissions": ["financials:read"]}
                )
            assert refused.value.status_code == 403

            stored = await db.scalar(
                select(Role.permissions).where(Role.id == stock_role["id"])
            )
            assert sorted(stored) == ["inventory:manage", "inventory:read"], (
                "the refused write must not have reached the JSON column"
            )
    finally:
        await engine.dispose()


def test_role_queries_run_on_postgres() -> None:
    with migrated_database() as url:
        asyncio.run(_scenario(url))
