"""Tests for the multi-cloud schema migration (Task 5).

Two tiers:

* Always-on: the revision chain is linear and the SQLite path is a clean no-op,
  which is what `alembic upgrade head` does on every dev machine and CI run.
* Opt-in Postgres tier: skipped unless TF_TEST_PG_ADMIN_URL points at a
  throwaway database server. That is the only way to prove the schemas are
  really created and that no table or foreign key moved; it is not run in CI
  because CI has no Postgres.
"""

import contextlib
import importlib.util
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = BACKEND_DIR / "alembic"
# The six application tables that existed before the entitlements revision. Read
# from a migrated database, not from memory: alembic_version is excluded below.
BASELINE_TABLES = {
    "users",
    "user_sessions",
    "businesses",
    "branches",
    "roles",
    "business_memberships",
}

# Added by revision 20261215_05 (the trade spine).
TRADE_TABLES = {
    "customers",
    "suppliers",
    "products",
    "stock_movements",
    "sales",
    "sale_items",
    "sale_payments",
    "expenses",
    "supplier_bills",
    "bill_payments",
    "audit_events",
}

# Added by revision 20261215_04. They live in public like everything else until
# Phase A of the schema-separation plan moves them.
ENTITLEMENT_TABLES = {
    "plans",
    "plan_features",
    "subscriptions",
    "entitlement_overrides",
    "payment_events",
    "eligibility_audit_logs",
}

# Added by revision 20261215_07. Also that revision's nine new columns on `businesses`
# (logo_url, cover_image_url, tagline, announcement, is_discoverable, social_links,
# contact_whatsapp, storefront_updated_at, storefront_updated_by), asserted by name below
# rather than counted, so a renamed column is caught and a reordering is not.
INVITATION_TABLES = {"invitations"}

# Added by revision 20261217_08.
THROTTLE_TABLES = {"throttle_attempts", "throttle_blocks"}

# Added by revision 20261218_09.
CHAT_MARKET_PARTNER_TABLES = {"payout_accounts", "payments", "perks", "perk_clicks", "user_consents", "listing_photos", "chat_conversations", "chat_reads", "chat_attachments", "chat_messages",
                              "markets", "market_price_reports", "partners", "business_partners",
                              "delivery_requests", "delivery_events", "partner_charges"}
MARKETPLACE_TABLES = {"listings", "listing_price_tiers", "marketplace_orders",
                      "marketplace_order_items", "marketplace_order_events"}
# Added by revision 20261224_15: the append-only signal log the recommendation scorers read.
RECOMMENDATION_TABLES = {"recommendation_events"}

BUSINESS_STOREFRONT_COLUMNS = {
    "logo_url",
    "cover_image_url",
    "tagline",
    "announcement",
    "is_discoverable",
    "social_links",
    "contact_whatsapp",
    "storefront_updated_at",
    "storefront_updated_by",
}

EXPECTED_SCHEMAS = ("auth", "market", "biz", "comm", "analytics")


def _load_revision():
    path = MIGRATIONS_DIR / "versions" / "20261215_02_service_schemas.py"
    spec = importlib.util.spec_from_file_location("rev_20261215_02", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_staff_revision():
    path = MIGRATIONS_DIR / "versions" / "20261215_06_staff_permissions.py"
    spec = importlib.util.spec_from_file_location("rev_20261215_06", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    return cfg


def test_revision_chain_is_linear_with_schemas_on_top() -> None:
    rev = _load_revision()
    assert rev.revision == "20261215_02"
    assert rev.down_revision == "20261211_00"
    assert rev.SERVICE_SCHEMAS == EXPECTED_SCHEMAS


def test_schemas_cover_every_registered_service() -> None:
    """Every logical service in the registry gets exactly one schema."""
    from app.core.service_registry import SERVICE_PREFIXES

    assert len(EXPECTED_SCHEMAS) == len(SERVICE_PREFIXES)
    # auth is shared by name; the other four are deliberately abbreviated.
    assert set(EXPECTED_SCHEMAS) == {"auth", "market", "biz", "comm", "analytics"}


def test_upgrade_on_sqlite_is_a_noop_but_records_revision(tmp_path, monkeypatch) -> None:
    import sqlite3

    from app.core.config import get_settings

    db_file = tmp_path / "migrate.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file}")
    get_settings.cache_clear()
    try:
        command.upgrade(_alembic_config(), "head")

        with contextlib.closing(sqlite3.connect(db_file)) as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "select name from sqlite_master where type = 'table'"
                )
            }
            version = {row[0] for row in conn.execute("select version_num from alembic_version")}
            business_cols = {row[1] for row in conn.execute("pragma table_info(businesses)")}
            invitation_cols = {row[1] for row in conn.execute("pragma table_info(invitations)")}
            # The two partial unique indexes are what stop two live invites for one contact,
            # and a plain (non-partial) index would also block re-inviting after an answer.
            partials = {
                row[0]
                for row in conn.execute(
                    "select name from sqlite_master where type = 'index'"
                    " and tbl_name = 'invitations' and sql like '%WHERE%status%'"
                )
            }

        # The baseline schema came through, and the new revision was recorded...
        assert {"users", "businesses", "branches", "roles", "business_memberships"} <= tables
        # The schemas revision must have run (as a no-op) and head must be recorded.
        assert version == {"20261224_22"}, f"unexpected alembic head: {version}"
        # Every revision applies on SQLite too (no PG-only DDL in any of them). The 07 revision in
        # particular reaches this engine through batch_alter_table: SQLite cannot ALTER a
        # constraint, so a plain create_foreign_key would have raised NotImplementedError here.
        assert ENTITLEMENT_TABLES <= tables
        assert TRADE_TABLES <= tables
        assert INVITATION_TABLES <= tables
        missing = BUSINESS_STOREFRONT_COLUMNS - business_cols
        assert not missing, f"storefront columns absent on SQLite: {sorted(missing)}"
        assert {
            "token_hash", "expires_at", "status", "role_id", "branch_id",
            "invitee_email", "invitee_phone", "permissions", "accepted_user_id",
        } <= invitation_cols, sorted(invitation_cols)
        assert partials == {"uq_invitations_pending_email", "uq_invitations_pending_phone"}, partials
        # ...without SQLite ever seeing a CREATE SCHEMA it cannot parse.
        assert db_file.exists()
    finally:
        get_settings.cache_clear()


pg_admin_url = os.environ.get("TF_TEST_PG_ADMIN_URL")


@pytest.mark.skipif(pg_admin_url is None, reason="no Postgres available for this run")
def test_schemas_created_on_postgres_without_moving_tables(pg_db_url, monkeypatch) -> None:
    import psycopg

    from app.core.config import get_settings

    monkeypatch.setenv("DATABASE_URL", pg_db_url)
    get_settings.cache_clear()
    try:
        command.upgrade(_alembic_config(), "head")

        dsn = pg_db_url.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute(
                "select schema_name from information_schema.schemata "
                "where schema_name = any(%s) order by 1",
                (list(EXPECTED_SCHEMAS),),
            )
            schemas = [row[0] for row in cur.fetchall()]

            cur.execute(
                "select table_name from information_schema.tables "
                "where table_schema = 'public'"
            )
            public_names = {row[0] for row in cur.fetchall()} - {"alembic_version"}
            # Baseline tables must all still be here (nothing moved), and the only
            # additions are this phase's entitlement tables.
            assert BASELINE_TABLES <= public_names, sorted(BASELINE_TABLES - public_names)
            expected = (
                BASELINE_TABLES | ENTITLEMENT_TABLES | TRADE_TABLES | INVITATION_TABLES | THROTTLE_TABLES | MARKETPLACE_TABLES | CHAT_MARKET_PARTNER_TABLES | RECOMMENDATION_TABLES
            )
            assert public_names == expected, sorted(public_names ^ expected)
            public_tables = len(public_names)
            assert "alembic_version" not in public_names

            cur.execute("select count(*) from pg_constraint where contype = 'f'")
            fks = cur.fetchone()[0]
            cur.execute(
                "select conrelid::regclass::text, conname from pg_constraint "
                "where contype = 'f' and conrelid::regclass::text = any(%s)",
                (sorted(BASELINE_TABLES),),
            )
            baseline_fk_set = {(row[0], row[1]) for row in cur.fetchall()}
            baseline_fks = len(baseline_fk_set)

            cur.execute(
                "select count(*) from information_schema.tables "
                "where table_schema = any(%s)",
                (list(EXPECTED_SCHEMAS),),
            )
            tables_in_schemas = cur.fetchone()[0]

        assert schemas == sorted(EXPECTED_SCHEMAS)
        # Counted from the sets above rather than from a number typed in by hand. The identity of the tables is
        # already asserted against `expected`, so a literal here only ever goes stale on the day somebody adds a
        # migration — which is exactly what happened when recommendation_events landed — and a stale literal
        # makes an unrelated feature look like it broke the schema plan.
        assert public_tables == len(expected), "no table may move out of public in this phase"
        # The original relationships survive verbatim; the entitlement tables add
        # their own on top. A drop here would be a silent data-integrity loss.
        # Eight baseline FKs, plus the one 20261215_07 adds (`businesses.storefront_updated_by`
        # -> users). Pinned as a set rather than only a count so that "drop one, invent another"
        # cannot keep the total at nine while losing a relationship.
        assert baseline_fks == 9, f"unexpected foreign key set on the baseline tables: {sorted(baseline_fk_set)}"
        assert ("businesses", "fk_businesses_storefront_updated_by") in baseline_fk_set, (
            "the storefront author FK is missing or renamed: "
            f"{sorted(name for tbl, name in baseline_fk_set if tbl == 'businesses')}"
        )
        # Derived from the models rather than counted by hand. A literal here is a trap: it passes for months,
        # then an unrelated feature adds one table with two keys and the failure reads like the schema plan
        # broke. What this assertion is really for is "the database has every relationship the models declare"
        # — which is what the comparison below actually says, and it stays true across migrations.
        from app.db.base import Base  # every module's models are imported by the time the app has started

        declared = sum(len(table.foreign_keys) for table in Base.metadata.tables.values())
        assert fks == declared, (
            f"the database has {fks} foreign keys but the models declare {declared}; "
            "a migration and a model have drifted apart"
        )
        assert tables_in_schemas == 0, "the five schemas must still be empty"
    finally:
        get_settings.cache_clear()


@pytest.fixture
def pg_db_url():
    """Create (and later drop) a throwaway database on the test server."""
    import psycopg

    dbname = "tf_migration_test"
    admin_dsn = pg_admin_url.replace("postgresql+psycopg://", "postgresql://")
    # Same server, same credentials, throwaway database.
    base = pg_admin_url.rsplit("/", 1)[0]
    with psycopg.connect(admin_dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {dbname}")
        cur.execute(f"CREATE DATABASE {dbname}")
    try:
        yield f"{base}/{dbname}"
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {dbname}")




def test_owner_backfill_matches_the_live_registry() -> None:
    """The migration copies the registry, so the copy must be the registry.

    A migration deliberately cannot import application code — it has to mean the same thing in
    five years — which means the only thing standing between the two lists and a silent lie is
    this assertion.
    """
    from app.modules.businesses.models import ALL_PERMISSIONS as _LIVE

    # Revision 06 froze the registry as it stood then; later keys (marketplace) are not its
    # business, and owners hold every permission by being owners.
    ALL_PERMISSIONS = tuple(set(_LIVE) - {"listings:manage", "orders:manage"})  # noqa: N806

    module = _load_staff_revision()

    assert module.OWNER_PERMISSIONS == sorted(ALL_PERMISSIONS)
    assert module.OWNER_PERMISSIONS_BEFORE == sorted(
        set(ALL_PERMISSIONS) - {"employees:read", "roles:manage"}
    )
    assert module.revision == "20261215_06"
    assert module.down_revision == "20261215_05"


def test_owner_role_backfill_roundtrips(tmp_path, monkeypatch) -> None:
    """Upgrade fills the two new keys in; downgrade removes exactly them.

    Four rows, four different fates, because the interesting part of a data migration is what
    it refuses to touch: a stale-but-untouched Cashier, a hand-edited Owner row, and a custom
    role that merely happens to be called Owner all have to survive unchanged.
    """
    import json
    import sqlite3

    from alembic import command

    from app.core.config import get_settings
    from app.modules.businesses.models import ALL_PERMISSIONS as _LIVE

    # Revision 06 froze the registry as it stood then; later keys (marketplace) are not its
    # business, and owners hold every permission by being owners.
    ALL_PERMISSIONS = tuple(set(_LIVE) - {"listings:manage", "orders:manage"})  # noqa: N806

    db_file = tmp_path / "backfill.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file}")
    get_settings.cache_clear()
    cfg = _alembic_config()

    old_owner = sorted(set(ALL_PERMISSIONS) - {"employees:read", "roles:manage"})
    hand_edited = ["sales:create", "financials:read"]
    shipped_cashier = [
        "customers:read",
        "inventory:read",
        "sales:create",
        "sales:read",
    ]
    try:
        command.upgrade(cfg, "20261215_05")
        conn = sqlite3.connect(db_file)
        try:
            # Three businesses, because `roles` is unique on (business_id, name): two rows
            # called Owner in one business is a constraint violation, not a scenario.
            for uid, bid, code in (
                ("u1", "b1", "TF-AAA11111"),
                ("u2", "b2", "TF-BBB22222"),
                ("u3", "b3", "TF-CCC33333"),
            ):
                conn.execute(
                    "insert into users (id, full_name, is_active, is_phone_verified,"
                    " is_email_verified, created_at, updated_at) values"
                    " (?, ?, 1, 1, 0, '2026-12-15', '2026-12-15')",
                    (uid, f"Owner {uid}"),
                )
                conn.execute(
                    "insert into businesses (id, owner_id, seller_code, name, category,"
                    " operating_type, country_code, has_employees, has_multiple_branches,"
                    " currency, timezone, verification_status, is_active, created_at,"
                    " updated_at) values (?, ?, ?, ?, 'frozen_food', 'retailer', 'NG', 0, 0,"
                    " 'NGN', 'Africa/Lagos', 'unverified', 1, '2026-12-15', '2026-12-15')",
                    (bid, uid, code, f"Shop {bid}"),
                )
            rows = [
                # (role, business, name, is_system, permissions)
                ("r_owner", "b1", "Owner", 1, old_owner),
                ("r_cashier", "b1", "Cashier", 1, list(shipped_cashier)),
                # A system Owner row whose contents match no registry version: somebody
                # edited it by hand, and a migration must not guess what they meant.
                ("r_hacked", "b2", "Owner", 1, hand_edited),
                # Already current: idempotent, so the upgrade must not rewrite it either.
                ("r_current", "b2", "Cashier", 1, list(shipped_cashier)),
                # Same name, not a system row: somebody's custom role, none of this
                # migration's business.
                ("r_custom", "b3", "Owner", 0, ["sales:read"]),
            ]
            for rid, bid, name, is_system, perms in rows:
                conn.execute(
                    "insert into roles (id, business_id, name, is_system, permissions,"
                    " created_at, updated_at) values (?, ?, ?, ?, ?, '2026-12-15',"
                    " '2026-12-15')",
                    (rid, bid, name, is_system, json.dumps(perms)),
                )
            conn.commit()
        finally:
            conn.close()

        command.upgrade(cfg, "head")
        got = _read_roles(db_file)
        assert got["r_owner"] == sorted(ALL_PERMISSIONS), "the stale row is brought forward"
        assert got["r_cashier"] == shipped_cashier, "Cashier is not this migration's concern"
        assert got["r_current"] == shipped_cashier
        assert got["r_hacked"] == sorted(hand_edited), (
            "a row nobody created through the app is left alone"
        )
        assert got["r_custom"] == ["sales:read"]
        head = _version(db_file)
        assert head == {"20261224_22"}, head

        command.downgrade(cfg, "20261215_05")
        back = _read_roles(db_file)
        assert back["r_owner"] == old_owner
        assert back["r_hacked"] == sorted(hand_edited)
        assert back["r_custom"] == ["sales:read"]
        assert set(back) == {"r_owner", "r_cashier", "r_hacked", "r_current", "r_custom"}, (
            "a data migration must not add or drop rows"
        )
    finally:
        get_settings.cache_clear()


def _read_roles(db_file) -> dict[str, list[str]]:
    import json
    import sqlite3

    conn = sqlite3.connect(db_file)
    try:
        return {row[0]: sorted(json.loads(row[1] or "[]")) for row in conn.execute("select id, permissions from roles")}
    finally:
        conn.close()


def _version(db_file) -> set[str]:
    import sqlite3

    conn = sqlite3.connect(db_file)
    try:
        return {row[0] for row in conn.execute("select version_num from alembic_version")}
    finally:
        conn.close()
