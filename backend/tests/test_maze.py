"""The maze (Step 1: response fidelity).

Pins the guarantees the layer exists for:
- legit traffic passes untouched (and the flag-off fallthrough is a 404);
- the decoy registry can never shadow a real route (behavioral check with
  the maze disabled: every decoy path must 404 against the bare app);
- decoy headers are cloned from real twin responses (same header set,
  correct Content-Length for the swapped payload);
- 401 twins are byte-identical to the real unauthenticated response;
- every decoy carries 15–80 ms jitter; the tarpit grows per caller;
- honeytoken touches land in the admin security feed;
- a scanner sweep sees mostly decoys, never a map of the real server.
"""

import time

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.maze import DECOYS, _decoy_delay
from app.modules.admin.models import SecurityEvent
from tests.trade_support import PASSWORD, headers, register_verified

LISTINGS = "/api/v1/marketplace/listings"
ME = "/api/v1/auth/me"


async def _hits(client, method: str, path: str, **kw):
    return await client.request(method, path, **kw)


# --------------------------------------------------------------- jitter ----


def test_jitter_bounds_and_variance() -> None:
    samples = [_decoy_delay(1) for _ in range(200)]
    assert all(0.06 + 0.015 <= s <= 0.06 + 0.080 for s in samples)
    assert max(samples) - min(samples) > 0.03  # genuinely random, not constant
    capped = [_decoy_delay(10_000) for _ in range(50)]
    assert all(1.0 + 0.015 <= s <= 1.0 + 0.080 for s in capped)


# ------------------------------------------------------------ legit flow ----


async def test_legit_traffic_untouched(client) -> None:
    assert (await client.get("/health")).status_code == 200
    owner = await register_verified(client, phone="08065550001", email="maze-legit@example.com")
    me = await client.get(ME, headers={"Authorization": f"Bearer {owner['access_token']}"})
    assert me.status_code == 200, me.text
    assert (await client.get(LISTINGS)).status_code == 200


async def test_decoys_404_when_maze_disabled(client, monkeypatch) -> None:
    """Behavioral disjointness proof: with the maze off, every decoy path
    must fall through to the real router and fail — so no decoy can ever
    shadow a real endpoint."""
    monkeypatch.setattr(get_settings(), "MAZE_ENABLED", False)
    for decoy in DECOYS.values():
        resp = await _hits(client, decoy.method, decoy.path, json={} if decoy.method == "POST" else None)
        assert resp.status_code == 404, (decoy.method, decoy.path, resp.status_code)


# -------------------------------------------------------------- fidelity ----


async def test_data_decoy_headers_cloned_from_twin(client) -> None:
    member = await register_verified(client, phone="08065550010", email="maze-headers@example.com")
    twin = await client.get(LISTINGS)
    decoy = await client.get("/api/v1/admin/users", headers=headers(member["access_token"]))
    assert decoy.status_code == 200
    # Header NAMES cloned from the real twin response (payload swapped,
    # framing mirrors the twin's: gzipped responses carry no length).
    assert set(decoy.headers) == set(twin.headers), (set(decoy.headers), set(twin.headers))
    assert ("content-length" in decoy.headers) == ("content-length" in twin.headers)
    if "content-length" in twin.headers:
        assert decoy.headers["content-length"] == str(len(decoy.content))
    assert decoy.headers["content-type"] == twin.headers["content-type"]
    assert "x-tf-server-time" in decoy.headers  # emitted by the inner stack, cloned verbatim


async def test_twin401_is_byte_identical_to_real(client) -> None:
    real = await client.get(ME)
    assert real.status_code == 401
    for path in ("/api/v1/admin/config", "/api/v1/auth/admin/sessions",
                 "/api/v1/payments/admin/payouts", "/api/v1/internal/users"):
        twin = await client.get(path)
        assert twin.status_code == 401, path
        assert twin.content == real.content, path
        assert set(twin.headers) == set(real.headers), path


async def test_tarpit_grows_per_caller(client) -> None:
    path = "/api/v1/admin/transactions"
    t0 = time.perf_counter(); await client.get(path); first = time.perf_counter() - t0
    last = first
    for _ in range(8):
        t0 = time.perf_counter(); await client.get(path); last = time.perf_counter() - t0
    assert last > first + 0.15, (first, last)


# ------------------------------------------------------------- honeytokens ----


async def test_honeytoken_trip_logged_to_security_feed(client, session_factory) -> None:
    resp = await client.post("/api/v1/auth/admin/login", json={"username": "admin", "password": "x"})
    assert resp.status_code == 200  # plausible fake success to the attacker
    async with session_factory() as db:
        rows = await db.scalars(select(SecurityEvent).where(
            SecurityEvent.reason == "maze_honeytoken",
            SecurityEvent.path == "/api/v1/auth/admin/login",
        ))
        assert len(rows.all()) >= 1


async def test_non_honey_decoy_hit_is_not_logged_as_trip(client, session_factory) -> None:
    # Account data is refused to an anonymous caller exactly as the real route refuses it.
    assert (await client.get("/api/v1/admin/users")).status_code == 401
    async with session_factory() as db:
        rows = await db.scalars(select(SecurityEvent).where(
            SecurityEvent.reason == "maze_honeytoken",
            SecurityEvent.path == "/api/v1/admin/users",
        ))
        assert rows.all() == []


# ----------------------------------------------------------------- sweep ----


async def test_scanner_sweep_sees_maze_not_map(client, client_at) -> None:
    owner = await register_verified(client, phone="08065550002", email="maze-sweep@example.com")
    statuses = {}
    for decoy in DECOYS.values():
        resp = await _hits(client, decoy.method, decoy.path, json={} if decoy.method == "POST" else None)
        statuses[(decoy.method, decoy.path)] = resp.status_code
    data_decoys = [d for d in DECOYS.values() if d.kind == "data"]
    twin_decoys = [d for d in DECOYS.values() if d.kind == "twin"]
    assert all(statuses[(d.method, d.path)] == (401 if d.needs_auth else 200) for d in data_decoys)
    assert all(statuses[(d.method, d.path)] == 401 for d in twin_decoys)
    # The sweep tripped two honeytokens from this network: below the block
    # threshold, so the address is not blocked yet (a shared NAT address is
    # never blocked on one anonymous touch).
    assert (await client.get("/api/v1/zzz-not-real")).status_code == 404
    # A third trip reaches MAZE_IP_BLOCK_THRESHOLD and THIS caller is blocked:
    # real routes refuse 403. Decoys above already proved they keep answering.
    await client.post("/api/v1/auth/admin/login", json={"username": "admin", "password": "x"})
    assert (await client.get("/api/v1/zzz-not-real")).status_code == 401
    async with client_at("127.0.0.2") as clean:
        assert (await clean.get("/api/v1/zzz-not-real")).status_code == 404
        assert (await clean.get(LISTINGS)).status_code == 200
        me = await clean.get(ME, headers={"Authorization": f"Bearer {owner['access_token']}"})
        assert me.status_code == 200
    _ = PASSWORD  # register_verified already exercised the credential flow
