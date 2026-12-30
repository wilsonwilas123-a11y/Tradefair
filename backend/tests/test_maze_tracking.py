"""Maze: canary tokens, auth-gated account decoys, and tracking of callers who trip the maze.

- A canary minted by the login decoy is recognised when it is presented to the real API.
- Account-data decoys refuse anonymous callers with the same 401 as the real protected route.
- A caller who has tripped the maze is watched: later API requests are recorded in the security
  feed, never refused. A bare network address counts only after MAZE_IP_BLOCK_THRESHOLD trips to
  block, but one trip is enough to watch it.
- Behind a trusted proxy, the attributed address is the forwarded one (same rule as rate limiting).
"""

import asyncio
import time

import pytest
from sqlalchemy import select

from app.core.config import get_settings
import app.core.maze as maze
from app.core.maze import _is_canary_token, drain_recordings
from app.modules.admin.models import SecurityEvent
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio

ME = "/api/v1/auth/me"
LOGIN = "/api/v1/auth/admin/login"
LISTINGS = "/api/v1/marketplace/listings"
HONEY_GET = "/api/v1/users/export"


async def _events(session_factory, reason: str | None = None, ip: str | None = None) -> list[SecurityEvent]:
    async with session_factory() as db:
        stmt = select(SecurityEvent)
        if reason is not None:
            stmt = stmt.where(SecurityEvent.reason == reason)
        if ip is not None:
            stmt = stmt.where(SecurityEvent.ip_address == ip)
        return list((await db.scalars(stmt)).all())


async def _mint(client) -> str:
    resp = await client.post(LOGIN, json={"username": "admin", "password": "x"})
    assert resp.status_code == 200
    return resp.json()["access_token"]


async def test_minted_canary_is_recognised_and_tampering_is_not(client) -> None:
    token = await _mint(client)
    assert _is_canary_token(token)
    head, payload, sig = token.split(".")
    assert not _is_canary_token(f"{head}.{payload[:-2]}ab.{sig}")  # altered payload
    assert not _is_canary_token(f"{head}.{payload}.{sig[:-2]}AA")  # altered signature
    assert not _is_canary_token("not.a.token-at-all")


async def test_canary_presented_to_real_api_is_recorded(client_at, session_factory) -> None:
    async with client_at("127.0.0.31") as attacker:
        token = await _mint(attacker)  # login decoy trip
        resp = await attacker.get(ME, headers=headers(token))
        assert resp.status_code == 401  # the real route still refuses a forged token
    rows = await _events(session_factory, "maze_canary_token", "127.0.0.31")
    assert len(rows) == 1 and rows[0].user_id is None and rows[0].path == ME


async def test_canary_trips_block_the_network_at_threshold(client_at) -> None:
    assert get_settings().MAZE_IP_BLOCK_THRESHOLD == 3
    async with client_at("127.0.0.32") as attacker:
        token = await _mint(attacker)  # trip 1
        await attacker.get(ME, headers=headers(token))  # trip 2: canary
        assert (await attacker.get(LISTINGS)).status_code == 200  # below threshold
        await attacker.get(ME, headers=headers(token))  # trip 3: canary
        assert (await attacker.get(LISTINGS)).status_code == 401  # network blocked


async def test_admin_decoy_refuses_anonymous_like_the_real_route(client) -> None:
    real = await client.get(ME)
    decoy = await client.get("/api/v1/admin/users")
    assert real.status_code == 401 and decoy.status_code == 401
    assert decoy.content == real.content
    assert set(decoy.headers) == set(real.headers)


async def test_admin_decoy_answers_a_signed_in_caller(client) -> None:
    user = await register_verified(client, phone="08067000010", email="trk-admin@e.ng")
    resp = await client.get("/api/v1/admin/users", headers=headers(user["access_token"]))
    assert resp.status_code == 200 and resp.json()["items"]


async def test_watched_account_requests_are_recorded_not_refused(client, session_factory) -> None:
    user = await register_verified(client, phone="08067000011", email="trk-watch@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]
    await client.post(LOGIN, headers=tok, json={"username": "admin", "password": "x"})  # account trip
    resp = await client.get(LISTINGS, headers=tok)
    assert resp.status_code == 401  # blocked from the real route...
    rows = await _events(session_factory, "maze_followup")
    assert any(r.user_id == uid and r.method == "GET" and r.path == LISTINGS for r in rows)  # ...but traced


async def test_one_anonymous_trip_watches_the_network(client_at, session_factory) -> None:
    async with client_at("127.0.0.33") as attacker:
        await attacker.get(HONEY_GET)  # one anonymous touch: watched, not blocked
        assert (await attacker.get(LISTINGS)).status_code == 200
    rows = await _events(session_factory, "maze_followup", "127.0.0.33")
    assert any(r.path == LISTINGS for r in rows)


async def test_clean_caller_is_not_watched(client_at, session_factory) -> None:
    async with client_at("127.0.0.34") as clean:
        assert (await clean.get(LISTINGS)).status_code == 200
    assert await _events(session_factory, "maze_followup", "127.0.0.34") == []


async def test_trip_is_attributed_to_the_forwarded_address_behind_a_trusted_proxy(
    client, session_factory, monkeypatch
) -> None:
    monkeypatch.setattr(get_settings(), "TRUST_PROXY_HEADERS", True)
    await client.get(HONEY_GET, headers={"X-Forwarded-For": "203.0.113.7"})
    rows = await _events(session_factory, "maze_honeytoken", "203.0.113.7")
    assert len(rows) == 1


async def test_blocked_caller_gets_the_anonymous_401_not_a_block_notice(client_at) -> None:
    async with client_at("127.0.0.35") as attacker:
        anonymous = await attacker.get(ME)
        assert anonymous.status_code == 401
        token = await _mint(attacker)  # trip 1
        await attacker.get(ME, headers=headers(token))  # trip 2 (canary)
        await attacker.get(ME, headers=headers(token))  # trip 3 (canary): blocked
        blocked = await attacker.get(ME, headers=headers(token))
        # Indistinguishable from an unauthenticated probe: same status, bytes and headers.
        assert blocked.status_code == 401
        assert blocked.content == anonymous.content
        assert set(blocked.headers) == set(anonymous.headers)


async def test_recording_stays_off_the_response_path(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "MAZE_RECORD_IN_BACKGROUND", True)
    real_record_trip = maze._record_trip
    gate = asyncio.Event()     # held closed until the response has come back
    finished = asyncio.Event()

    async def gated_record_trip(*args, **kwargs):
        await gate.wait()      # a slow database write, released by the test
        await real_record_trip(*args, **kwargs)
        finished.set()

    monkeypatch.setattr(maze, "_record_trip", gated_record_trip)
    # Deterministic, not a wall-clock bound. If the response waited on the recording, the
    # gate would never open and this request would time out. The check does not depend
    # on machine speed or on how long the login itself takes.
    resp = await asyncio.wait_for(
        client.post(LOGIN, json={"username": "admin", "password": "x"}), timeout=20)
    assert resp.status_code == 200
    assert not finished.is_set()
    gate.set()
    await drain_recordings()  # the recording still completes
    assert finished.is_set()
