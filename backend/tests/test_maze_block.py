"""Maze Step 3: honeytoken auto-block policy (app/core/maze.py).

The contract under test (policy decided before the build):
- subject = verified account (`user:<id>`) when the trip rode a token,
  else the `ip:<addr>` network fallback; a block is only ever CREATED
  for the strongest subject present, so an authenticated trip never
  punishes the caller's whole network;
- first trip: 24h block, then auto-expire;
- repeat trip while active: counted, expiry never moves;
- repeat trip after expiry (or after an admin unblock): escalates to
  held-until-admin-unblocks (`expires_at IS NULL`);
- decoys keep responding to a blocked caller; only real routes refuse;
- admins review via GET /admin/maze/blocks and release via
  POST /admin/maze/blocks/{id}/unblock;
- MAZE_ENABLED=false disables decoys AND enforcement together.
"""

from datetime import timedelta, timezone

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.admin.models import MazeBlock
from app.modules.auth.models import User
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio

ME = "/api/v1/auth/me"
HONEY_POST = "/api/v1/auth/admin/login"
HONEY_GET = "/api/v1/users/export"
BLOCKS = "/api/v1/admin/maze/blocks"


def _aware(value):
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


async def _all_blocks(session_factory, key: str | None = None) -> list[MazeBlock]:
    async with session_factory() as db:
        stmt = select(MazeBlock).order_by(MazeBlock.created_at.desc(), MazeBlock.id.desc())
        if key is not None:
            stmt = stmt.where(MazeBlock.subject_key == key)
        return list((await db.scalars(stmt)).all())


async def _grant_admin(session_factory, user_id: str) -> None:
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == user_id).values(is_admin=True))
        await db.commit()


async def test_authenticated_trip_blocks_account_for_24h(client, session_factory) -> None:
    user = await register_verified(client, phone="08039090001", email="mb-auth@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    resp = await client.post(HONEY_POST, headers=tok, json={"username": "admin", "password": "x"})
    assert resp.status_code == 200  # the decoy itself answers as fake as ever

    rows = await _all_blocks(session_factory, f"user:{uid}")
    assert len(rows) == 1
    block = rows[0]
    assert block.subject_kind == "user" and block.user_id == uid
    assert block.escalated is False and block.unblocked_at is None
    assert timedelta(hours=23) < (_aware(block.expires_at) - _aware(block.created_at)) < timedelta(hours=25)

    # Real routes refuse; decoys keep responding. (The decoy-alive check
    # rides the token: an UNAUTHENTICATED honeytoken touch would create
    # its own ip-fallback block - pinned separately below.)
    assert (await client.get(ME, headers=tok)).status_code == 401
    assert (await client.get(HONEY_GET, headers=tok)).status_code == 200

    # The block is account-scoped: another account on the same network
    # (same test-client IP) is untouched.
    other = await register_verified(client, phone="08039090002", email="mb-other@e.ng")
    assert (await client.get(ME, headers=headers(other["access_token"]))).status_code == 200


async def test_unauthenticated_trip_blocks_ip_only_at_threshold(client, session_factory) -> None:
    user = await register_verified(client, phone="08039090003", email="mb-ip@e.ng")

    # One or two anonymous touches: the shared network is NOT blocked yet.
    assert (await client.get(HONEY_GET)).status_code == 200  # no token at all
    assert (await client.get(HONEY_GET)).status_code == 200
    assert [b for b in await _all_blocks(session_factory) if b.subject_kind == "ip"] == []
    assert (await client.get(ME, headers=headers(user["access_token"]))).status_code == 200

    # The third trip from this network reaches MAZE_IP_BLOCK_THRESHOLD.
    assert (await client.get(HONEY_GET)).status_code == 200
    rows = [b for b in await _all_blocks(session_factory) if b.subject_kind == "ip"]
    assert len(rows) == 1
    assert rows[0].user_id is None and rows[0].escalated is False

    # The same network's later authenticated request is refused too
    # (Stage 4's tripwire walks this exact path end to end).
    assert (await client.get(ME, headers=headers(user["access_token"]))).status_code == 401


async def test_repeat_trip_while_active_counts_without_extending(client, session_factory) -> None:
    user = await register_verified(client, phone="08039090004", email="mb-repeat@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    await client.post(HONEY_POST, headers=tok, json={"username": "a", "password": "x"})
    first = (await _all_blocks(session_factory, f"user:{uid}"))[0]
    await client.get(HONEY_GET, headers=tok)  # second trip, still blocked

    rows = await _all_blocks(session_factory, f"user:{uid}")
    assert len(rows) == 1
    assert rows[0].trip_count == 2
    assert _aware(rows[0].expires_at) == _aware(first.expires_at)  # never moves


async def test_repeat_after_expiry_escalates_to_manual_hold(client, session_factory) -> None:
    user = await register_verified(client, phone="08039090005", email="mb-escalate@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    await client.post(HONEY_POST, headers=tok, json={"username": "a", "password": "x"})
    # The 24h pass: wind the first block's clock past its expiry.
    async with session_factory() as db:
        await db.execute(
            update(MazeBlock).where(MazeBlock.subject_key == f"user:{uid}")
            .values(expires_at=utc_now() - timedelta(hours=1)))
        await db.commit()
    assert (await client.get(ME, headers=tok)).status_code == 200  # expired = free again

    await client.post(HONEY_POST, headers=tok, json={"username": "a", "password": "x"})
    rows = await _all_blocks(session_factory, f"user:{uid}")
    assert len(rows) == 2
    latest = rows[0]
    assert latest.escalated is True and latest.expires_at is None  # until admin unblocks
    assert (await client.get(ME, headers=tok)).status_code == 401


async def test_admin_unblock_releases_then_retrip_escalates(client, session_factory) -> None:
    attacker = await register_verified(client, phone="08039090006", email="mb-attacker@e.ng")
    atok = headers(attacker["access_token"])
    admin = await register_verified(client, phone="08039090007", email="mb-admin@e.ng")
    await _grant_admin(session_factory, admin["user"]["id"])
    adm = headers(admin["access_token"])

    await client.post(HONEY_POST, headers=atok, json={"username": "a", "password": "x"})
    assert (await client.get(ME, headers=atok)).status_code == 401

    # Manual review queue shows the block; unblock releases the account.
    listing = await client.get(BLOCKS, headers=adm)
    assert listing.status_code == 200, listing.text
    items = listing.json()
    assert len(items) == 1 and items[0]["subject_key"] == f"user:{attacker['user']['id']}"
    unblocked = await client.post(f"{BLOCKS}/{items[0]['id']}/unblock", headers=adm)
    assert unblocked.status_code == 200, unblocked.text
    assert unblocked.json()["unblocked_at"] is not None
    assert (await client.get(ME, headers=atok)).status_code == 200

    # Tripping again after the admin clearing is a repeat offence: held.
    await client.post(HONEY_POST, headers=atok, json={"username": "a", "password": "x"})
    rows = await _all_blocks(session_factory, f"user:{attacker['user']['id']}")
    assert rows[0].escalated is True and rows[0].expires_at is None
    assert (await client.get(ME, headers=atok)).status_code == 401


async def test_block_endpoints_require_admin(client, session_factory) -> None:
    user = await register_verified(client, phone="08039090008", email="mb-notadmin@e.ng")
    tok = headers(user["access_token"])
    assert (await client.get(BLOCKS, headers=tok)).status_code == 403
    assert (await client.post(f"{BLOCKS}/nope/unblock", headers=tok)).status_code == 403

    await _grant_admin(session_factory, user["user"]["id"])
    assert (await client.get(BLOCKS, headers=tok)).status_code == 200
    assert (await client.post(f"{BLOCKS}/nope/unblock", headers=tok)).status_code == 404


async def test_non_honey_decoy_never_blocks(client, session_factory) -> None:
    user = await register_verified(client, phone="08039090009", email="mb-innocent@e.ng")
    tok = headers(user["access_token"])

    assert (await client.get("/api/v1/admin/users", headers=tok)).status_code == 200  # data decoy
    assert (await client.get(ME, headers=tok)).status_code == 200
    assert await _all_blocks(session_factory) == []


async def test_kill_switch_disables_enforcement(client, session_factory, monkeypatch) -> None:
    user = await register_verified(client, phone="08039090010", email="mb-killswitch@e.ng")
    tok = headers(user["access_token"])

    await client.post(HONEY_POST, headers=tok, json={"username": "a", "password": "x"})
    assert (await client.get(ME, headers=tok)).status_code == 401

    monkeypatch.setattr(get_settings(), "MAZE_ENABLED", False)
    # Enforcement off with the maze: real routes flow, and the decoy path
    # falls through to a real 404 (no route exists there).
    assert (await client.get(ME, headers=tok)).status_code == 200
    assert (await client.get(HONEY_GET)).status_code == 404
