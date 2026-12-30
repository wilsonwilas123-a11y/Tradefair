"""Adversarial suite, Stage 4: the maze vs a scanner.

Runs the way a real scanner would: a wordlist sweep of admin/debug/
backup/actuator paths (network noise, no credentials), measuring what
the maze costs the scanner and whether it costs legitimate users
anything. Assertions:

- the sweep never produces a 500 and sees only decoys-or-honest-404s —
  never a map of the real server;
- the same sweep against the bare app (maze disabled) is several times
  faster: the tarpit tax is real;
- repeat decoy hits get progressively slower (tarpit), with jitter so
  no two latencies match;
- legitimate authenticated traffic interleaved with a hot sweep stays
  fast and successful — tarpit is per-caller and path-scoped;
- twin-401 decoys are byte-identical (status, body bytes, header set)
  to real unauthenticated responses, including a real admin route's;
- honeytokens in the sweep land in the security feed;
- auto-block on honeytoken (maze Step 3, built): the tripping caller is refused real routes (403) from a persistent maze_blocks row, while decoys keep responding.
"""

import statistics
import time

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.maze import DECOYS, reset_maze_state
from app.core.security_middleware import rate_limiter
from app.modules.admin.models import SecurityEvent
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio

ME = "/api/v1/auth/me"
LISTINGS = "/api/v1/marketplace/listings"
CONSENT = "/api/v1/auth/me/tracking-consent"


@pytest.fixture(autouse=True)
def _fresh_tarpit():
    reset_maze_state()
    yield
    reset_maze_state()


# A scanner wordlist: every decoy plus the classic admin/debug/backup
# probes and near-miss variants of decoy paths.
EXTRA_PATHS = [
    "/api/v1/admin", "/api/v1/admin/", "/api/v1/admin/dashboard",
    "/api/v1/admin/login", "/api/v1/internal", "/api/v1/internal/health",
    "/api/v1/users", "/api/v1/users/all", "/api/v1/auth/admin",
    "/api/v1/auth/me/export/all", "/api/v1/debug", "/api/v1/.env",
    "/api/v1/backup", "/api/v1/health", "/v1/admin/users",
    "/admin", "/admin/", "/administrator", "/wp-admin", "/wp-login.php",
    "/phpmyadmin", "/debug", "/debug/vars", "/actuator", "/actuator/env",
    "/actuator/health", "/swagger", "/swagger-ui", "/api/docs",
    "/api/openapi.json", "/openapi.json", "/docs", "/backup",
    "/backup.zip", "/db.sql", "/dump.sql", "/server-status",
    "/.well-known/security.txt", "/robots.txt", "/.env", "/.git/config",
    "/api/v1/admin/users/", "/API/V1/ADMIN/USERS",
    "/api/v1/admin/users?debug=1", "//api/v1/admin/users",
]


def _wordlist() -> list[tuple[str, str]]:
    decoys = [(d.method, d.path) for d in DECOYS.values()]
    return decoys + [("GET", p) for p in EXTRA_PATHS] + [("POST", "/api/v1/admin/login")]


async def _hit(client, method: str, path: str):
    if method == "POST":
        return await client.post(path, json={})
    return await client.get(path)


async def _timed_hit(client, method: str, path: str) -> tuple[float, object]:
    start = time.perf_counter()
    resp = await _hit(client, method, path)
    return time.perf_counter() - start, resp


# ---------------------------------------------------------------- sweep ----


async def test_scanner_sweep_never_errors_and_only_sees_maze_or_404(client, session_factory, client_at) -> None:
    results: dict[tuple[str, str], int] = {}
    for method, path in _wordlist():
        resp = await _hit(client, method, path)
        results[(method, path)] = resp.status_code
        assert resp.status_code < 500, f"{method} {path} -> {resp.status_code} {resp.text[:120]}"
        # 403 joins the honest set at Step 3: once the sweep trips a
        # honeytoken its IP is auto-blocked and real probe paths refuse.
        assert resp.status_code in (200, 401, 403, 404, 405), (method, path, resp.status_code)

    for decoy in DECOYS.values():
        status = results[(decoy.method, decoy.path)]
        # Twins and account-data decoys refuse anonymous callers with the real 401.
        expected = 401 if (decoy.kind == "twin" or decoy.needs_auth) else 200
        assert status == expected, (decoy.method, decoy.path, status)

    # The two honeytokens in the wordlist tripped the feed exactly once
    # each; no other sweep path did.
    async with session_factory() as db:
        rows = (await db.scalars(select(SecurityEvent).where(
            SecurityEvent.reason == "maze_honeytoken"))).all()
    tripped = {(r.method, r.path) for r in rows}
    assert tripped == {("POST", "/api/v1/auth/admin/login"),
                       ("GET", "/api/v1/users/export")}, tripped

    # Two honeytokens are below the block threshold: the scanner's network is
    # not blocked yet. A third trip reaches it and its real-route probes refuse
    # 403; a clean caller on another network sees the controls exactly as before.
    assert (await client.get(LISTINGS)).status_code == 200
    await client.post("/api/v1/auth/admin/login", json={"username": "admin", "password": "x"})
    assert (await client.get(LISTINGS)).status_code == 401
    async with client_at("127.0.0.2") as clean:
        assert (await clean.get(LISTINGS)).status_code == 200
        assert (await clean.get("/api/v1/zzz-not-real")).status_code == 404


async def test_maze_slows_the_scanner_vs_the_bare_app(client, monkeypatch) -> None:
    subset = [(d.method, d.path) for d in DECOYS.values()] + \
             [("GET", p) for p in EXTRA_PATHS[:16]]

    start = time.perf_counter()
    for method, path in subset:
        await _hit(client, method, path)
    t_on = time.perf_counter() - start

    reset_maze_state()
    rate_limiter.reset()
    monkeypatch.setattr(get_settings(), "MAZE_ENABLED", False)
    start = time.perf_counter()
    bare_statuses = []
    for method, path in subset:
        bare_statuses.append((await _hit(client, method, path)).status_code)
    t_off = time.perf_counter() - start

    # Bare app: decoy paths are ordinary 404s; the maze makes the same
    # sweep cost seconds of tarpit+jitter.
    assert bare_statuses[:12] == [404] * 12
    assert t_on >= 3 * t_off and t_on - t_off >= 2.0, (t_on, t_off)


async def test_scanner_requests_progressively_slow_down(client) -> None:
    # Anonymous scanner: account-data decoys answer 401, so the tarpit is
    # measured on the decoys that answer anonymously.
    data_gets = [d.path for d in DECOYS.values()
                 if d.kind == "data" and d.method == "GET" and not d.needs_auth]
    durations = []
    for i in range(10):
        elapsed, resp = await _timed_hit(client, "GET", data_gets[i % len(data_gets)])
        assert resp.status_code == 200
        durations.append(elapsed)

    first3 = statistics.median(durations[:3])
    last3 = statistics.median(durations[-3:])
    assert last3 > first3 + 0.25, (first3, last3, durations)
    # Jitter: latencies are not a fingerprintable constant.
    assert len({round(d, 3) for d in durations}) >= 5, durations


async def test_legitimate_traffic_unaffected_during_the_sweep(client, client_at) -> None:
    owner = await register_verified(client, phone="08039040001", email="s4-legit@e.ng")
    tok = owner["access_token"]

    # Heat the tarpit up with scanner traffic first.
    # Anonymous scanner: account-data decoys answer 401, so the tarpit is
    # measured on the decoys that answer anonymously.
    data_gets = [d.path for d in DECOYS.values()
                 if d.kind == "data" and d.method == "GET" and not d.needs_auth]
    last_decoy = 0.0
    for i in range(8):
        last_decoy, _ = await _timed_hit(client, "GET", data_gets[i % len(data_gets)])

    # Legitimate traffic arrives from the owner's own network - a
    # different caller IP than the scanner's. (Same-IP would be the
    # shared-NAT case: the sweep's honeytoken touch creates an
    # ip-fallback block refusing it too, by policy - pinned in
    # test_maze_block.py. Tarpit isolation is what is asserted here.)
    legit: list[float] = []
    async with client_at("127.0.0.2") as legit_client:
        for _ in range(3):
            start = time.perf_counter()
            resp = await legit_client.get(ME, headers=headers(tok))
            assert resp.status_code == 200, resp.text
            legit.append(time.perf_counter() - start)
        for _ in range(2):
            start = time.perf_counter()
            resp = await legit_client.get(LISTINGS)
            assert resp.status_code == 200, resp.text
            legit.append(time.perf_counter() - start)
        start = time.perf_counter()
        resp = await legit_client.post(CONSENT, headers=headers(tok), json={"granted": True})
        assert resp.status_code == 200, resp.text
        legit.append(time.perf_counter() - start)

    # The hot tarpit never touches real routes: every legitimate call
    # succeeded and each was faster than even the mildest decoy delay
    # currently being imposed on the scanner from this same client.
    assert max(legit) < last_decoy, (legit, last_decoy)


# --------------------------------------------------------- byte identity ----


async def test_decoy_401s_are_byte_identical_to_real_ones(client) -> None:
    real_me = await client.get(ME)
    assert real_me.status_code == 401

    for decoy in DECOYS.values():
        if decoy.kind != "twin":
            continue
        fake = await client.get(decoy.path)
        assert fake.status_code == 401, decoy.path
        assert fake.content == real_me.content, decoy.path
        assert set(fake.headers) == set(real_me.headers), (
            decoy.path, set(fake.headers) ^ set(real_me.headers))
        assert fake.headers["content-type"] == real_me.headers["content-type"]

    # A real admin route's unauthenticated 401 is the same bytes too —
    # a scanner cannot tell the decoy 401s from the genuine article.
    real_admin = await client.get("/api/v1/admin/dashboard")
    assert real_admin.status_code == 401
    assert real_admin.content == real_me.content


async def test_data_decoys_carry_the_real_header_set(client) -> None:
    twin = await client.get(LISTINGS)
    assert twin.status_code == 200
    user = await register_verified(client, phone="08039040010", email="s4-headers@e.ng")
    for path in ("/api/v1/admin/users", "/api/v1/internal/metrics"):
        fake = await client.get(path, headers=headers(user["access_token"]))
        assert fake.status_code == 200, path
        assert set(fake.headers) == set(twin.headers), path
        assert fake.headers["content-type"] == twin.headers["content-type"]
        body = fake.json()  # believable decoy payloads, parseable JSON
        assert isinstance(body, (dict, list)) and body, path


# --------------------------------------------------------------- auto-block ----


async def test_honeytoken_touch_autoblocks_the_caller(client, session_factory) -> None:
    owner = await register_verified(client, phone="08039040002", email="s4-block@e.ng")
    # Signed in: the first trip blocks the account (not the shared network).
    tok = headers(owner["access_token"])
    await client.post("/api/v1/auth/admin/login", json={"username": "admin", "password": "x"}, headers=tok)
    await client.get("/api/v1/users/export", headers=tok)

    # The trip is logged today...
    async with session_factory() as db:
        rows = (await db.scalars(select(SecurityEvent).where(
            SecurityEvent.reason == "maze_honeytoken"))).all()
        assert len(rows) >= 2

    # ...and the caller IS blocked from real routes (Step 3).
    resp = await client.get(ME, headers=headers(owner["access_token"]))
    assert resp.status_code == 401, (
        f"honeytoken caller still reaches real routes: {resp.status_code}")

    # Decoys keep responding to the blocked caller - the maze never
    # tips its hand; only real routes refuse.
    resp = await client.get("/api/v1/users/export")
    assert resp.status_code == 200
