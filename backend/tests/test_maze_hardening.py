"""Regression & hardening tests for the maze, path canonicalization,
bounded in-memory stores, upload key safety, and webhook bypass protection."""

import csv
import io
import time

import pytest
from sqlalchemy import select

from app.core import maze, uploads
from app.core.request_signing import _MemoryNonceStore, _is_webhook_path
from app.core.risk import evaluate_risk
from app.core.security_middleware import normalize_path
from app.modules.admin.models import MazeBlock, SecurityEvent
from app.modules.trade.reports import _csv_safe_cell
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _clean_maze():
    maze.reset_maze_state()
    yield
    maze.reset_maze_state()


def test_normalize_path_collapses_slashes_dots_and_backslashes() -> None:
    assert normalize_path("//api/v1/admin/users/") == "/api/v1/admin/users"
    assert normalize_path("/health/../api/v1/auth/me") == "/api/v1/auth/me"
    assert normalize_path(r"/api/v1\webhooks\paystack") == "/api/v1/webhooks/paystack"
    assert normalize_path("/api/v1/%2e%2e/health") == "/api/health"
    assert normalize_path("/api/v1/%2e%2e/%2e%2e/health") == "/health"


def test_webhook_path_matching_blocks_arbitrary_substring_bypass() -> None:
    assert _is_webhook_path("/api/v1/webhooks/paystack") is True
    assert _is_webhook_path("/api/v1/webhooks/opay") is True
    assert _is_webhook_path("/api/v1/billing/webhooks/paystack") is True
    assert _is_webhook_path("/api/v1/billing/webhook") is True
    assert _is_webhook_path("/api/v1/partners/shipbubble/webhook") is True

    assert _is_webhook_path("/api/v1/orders/webhook") is False
    assert _is_webhook_path("/api/v1/users/webhook-bypass") is False
    assert _is_webhook_path("/api/v1/billing/webhooks/paystack/extra") is False
    assert _is_webhook_path("//api/v1/orders/webhook") is False


def test_upload_load_rejects_traversal_keys(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("app.core.config.get_settings", lambda: type("S", (), {"UPLOAD_DIR": str(tmp_path)})())
    assert uploads.load("../etc/passwd") is None
    assert uploads.load("../../secret") is None
    assert uploads.load("not-hex-key") is None
    key = uploads.store(b"hello")
    assert uploads.load(key) == b"hello"
    uploads.delete(key)
    assert uploads.load(key) is None


def test_csv_safe_cell_neutralizes_extended_formula_prefixes() -> None:
    assert _csv_safe_cell("\t=1+1") == "'\t=1+1"
    assert _csv_safe_cell("\r+cmd") == "'\r+cmd"
    assert _csv_safe_cell("  =SUM(A1)") == "'  =SUM(A1)"
    assert _csv_safe_cell("Rice 50kg") == "Rice 50kg"


async def test_memory_nonce_store_evicts_when_bounded() -> None:
    store = _MemoryNonceStore()
    store._MAX_ENTRIES = 5
    for i in range(8):
        assert await store.claim(f"k:{i}", 60) is True
    assert len(store._seen) <= 5


def test_maze_hit_tracker_stays_bounded_under_ip_spray() -> None:
    original_max = maze.MAX_TRACKED_CALLERS
    maze.MAX_TRACKED_CALLERS = 64
    try:
        for i in range(150):
            maze._lru_touch_count(maze._HITS, [f"ip:10.0.{i // 255}.{i % 255}"])
        assert len(maze._HITS) <= 64
    finally:
        maze.MAX_TRACKED_CALLERS = original_max


async def test_honeytoken_path_normalization_cannot_be_bypassed(client, session_factory) -> None:
    user = await register_verified(client, phone="08039099001", email="maze-norm@e.ng")
    tok = headers(user["access_token"])

    resp = await client.post("//API/V1/AUTH/ADMIN/LOGIN/", headers=tok, json={"username": "a", "password": "x"})
    assert resp.status_code == 200
    assert (await client.get("/health/../api/v1/auth/me", headers=tok)).status_code == 403

    async with session_factory() as db:
        blocks = (await db.scalars(select(MazeBlock).where(MazeBlock.user_id == user["user"]["id"]))).all()
        assert len(blocks) == 1


async def test_export_trap_feeds_synthetic_csv_and_blocks_caller(client, session_factory) -> None:
    export_resp = await client.get("/api/v1/users/export")
    assert export_resp.status_code == 200
    dl_url = export_resp.json()["download_url"]
    trap_path = "/" + dl_url.split("/", 3)[3]

    csv_resp = await client.get(trap_path)
    assert csv_resp.status_code == 200
    assert csv_resp.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert len(rows) == 31  # header + 30 canary rows

    async with session_factory() as db:
        events = (await db.scalars(select(SecurityEvent).where(SecurityEvent.reason == "maze_export_trap"))).all()
        assert len(events) >= 1


async def test_pagination_labyrinth_generates_distinct_consistent_pages(client) -> None:
    p0 = (await client.get("/api/v1/admin/users")).json()
    p1 = (await client.get("/api/v1/admin/users?offset=20&limit=5")).json()
    p2 = (await client.get("/api/v1/admin/users?offset=40&limit=5")).json()
    p_cur = (await client.get("/api/v1/admin/users?cursor=next_batch_9")).json()

    assert set(p0) == set(p1) == set(p2) == set(p_cur) == {"items", "total", "limit", "offset"}
    assert p1["offset"] == 20 and p2["offset"] == 40 and p_cur["offset"] > 0
    assert {u["id"] for u in p1["items"]} != {u["id"] for u in p2["items"]}


async def test_scanner_canary_probes_score_risk_and_autolock(client, session_factory) -> None:
    user = await register_verified(client, phone="08039099002", email="maze-probe@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    env_resp = await client.get("/.env", headers=tok)
    assert env_resp.status_code == 200
    assert "PAYSTACK_SECRET_KEY=sk_test_" in env_resp.text

    assert (await client.get("/.git/config", headers=tok)).status_code == 200
    assert (await client.get("/dump.sql", headers=tok)).status_code == 200

    # 3 probes accrued 3 * 35 = 105 risk and engaged auto-block on real API routes.
    assert (await client.get("/api/v1/auth/me", headers=tok)).status_code == 403
    async with session_factory() as db:
        score, decision = await evaluate_risk(db, uid)
        assert score >= 105 and decision == "block"
