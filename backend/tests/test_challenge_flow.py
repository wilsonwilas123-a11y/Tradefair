"""Layer 2 hardening over HTTP: PoW, image frames, solve, replay, flags, and token sign-in."""

import json

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import challenge as core
from app.core import hashcash
from app.core.config import get_settings
from app.core.kv import get_kv
from app.modules.admin.models import SecurityEvent
from tests.test_auth import PASSWORD, _register
from tests.test_hardening_units import CHROME_OK, _bot_uniform, _human

BASE = "/api/v1/auth/challenge"


@pytest.fixture(autouse=True)
def cheap_pow(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "CHALLENGE_POW_BASE_BITS", 8)
    monkeypatch.setattr(s, "CHALLENGE_POW_CAP_BITS", 8)
    monkeypatch.setattr(s, "CHALLENGE_FRAME_LIMIT_PER_SECOND", 2)


def _nonce_for(seed: str, bits: int) -> str:
    n = 0
    while not hashcash.meets_difficulty(seed, str(n), bits):
        n += 1
    return str(n)


async def _issue(client: AsyncClient, fp=None) -> dict:
    fp = CHROME_OK if fp is None else fp
    pow_resp = await client.post(f"{BASE}/pow", json={"fingerprint": fp})
    assert pow_resp.status_code == 200, pow_resp.text
    body = pow_resp.json()
    nonce = _nonce_for(body["seed"], body["bits"])
    issued = await client.post(BASE, json={"seed": body["seed"], "nonce": nonce, "fingerprint": fp})
    assert issued.status_code == 200, issued.text
    return issued.json()


async def _solution_moves(challenge_id: str, spacing_ms: int = 60) -> list[dict]:
    raw = await get_kv().get(f"challenge:{challenge_id}")
    maze = core.ServerMaze.from_json(json.loads(raw)["maze"])
    moves = []
    for i, (a, b) in enumerate(zip(maze.solution, maze.solution[1:])):
        move = {1: "E", -1: "W", maze.width: "S", -maze.width: "N"}[b - a]
        moves.append({"m": move, "t": i * spacing_ms})
    return moves


async def _flags(session_factory, reason: str) -> int:
    async with session_factory() as db:
        rows = (await db.scalars(select(SecurityEvent).where(SecurityEvent.reason == reason))).all()
        return len(rows)


@pytest.mark.asyncio
async def test_issue_returns_no_maze_structure(client: AsyncClient):
    issued = await _issue(client)
    assert set(issued) >= {"challenge_id", "width", "height", "issued_at_ms", "frame_interval_ms"}
    for forbidden in ("grid", "solution", "passages", "secret", "exit", "start"):
        assert forbidden not in issued


@pytest.mark.asyncio
async def test_frame_is_a_png_and_carries_no_json(client: AsyncClient):
    issued = await _issue(client)
    frame = await client.get(f"{BASE}/{issued['challenge_id']}/frame")
    assert frame.status_code == 200
    assert frame.headers["content-type"] == "image/png"
    assert frame.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert frame.headers.get("cache-control") == "no-store"


@pytest.mark.asyncio
async def test_frames_are_rate_limited_per_challenge(client: AsyncClient):
    issued = await _issue(client)
    codes = [(await client.get(f"{BASE}/{issued['challenge_id']}/frame")).status_code for _ in range(4)]
    assert codes[:2] == [200, 200]
    assert 429 in codes[2:]


@pytest.mark.asyncio
async def test_pow_without_a_valid_nonce_is_refused(client: AsyncClient):
    body = (await client.post(f"{BASE}/pow", json={"fingerprint": CHROME_OK})).json()
    bad = await client.post(BASE, json={"seed": body["seed"], "nonce": "definitely-wrong",
                                        "fingerprint": CHROME_OK})
    assert bad.status_code == 403


@pytest.mark.asyncio
async def test_pow_seed_reuse_is_refused_and_flagged(client: AsyncClient, session_factory):
    body = (await client.post(f"{BASE}/pow", json={"fingerprint": CHROME_OK})).json()
    nonce = _nonce_for(body["seed"], body["bits"])
    first = await client.post(BASE, json={"seed": body["seed"], "nonce": nonce, "fingerprint": CHROME_OK})
    assert first.status_code == 200
    second = await client.post(BASE, json={"seed": body["seed"], "nonce": nonce, "fingerprint": CHROME_OK})
    assert second.status_code == 403
    assert await _flags(session_factory, "maze_challenge_replay") == 1


@pytest.mark.asyncio
async def test_flagged_fingerprint_is_refused_at_pow(client: AsyncClient, session_factory):
    resp = await client.post(f"{BASE}/pow", json={"fingerprint": {**CHROME_OK, "webdriver": True}})
    assert resp.status_code == 403
    assert resp.json() == {"detail": "Request refused."}  # generic: no reason leaked
    assert await _flags(session_factory, "maze_fingerprint_flagged") == 1


@pytest.mark.asyncio
async def test_human_solve_yields_a_token_and_the_challenge_is_spent(client: AsyncClient, session_factory):
    issued = await _issue(client)
    moves = await _solution_moves(issued["challenge_id"])
    telemetry = [list(s) for s in _human()]
    solved = await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                               json={"moves": moves, "telemetry": telemetry, "fingerprint": CHROME_OK})
    assert solved.status_code == 200, solved.text
    assert solved.json()["challenge_token"].count(".") == 4  # challenge_id.fingerprint.exp.tier.sig
    assert solved.json()["fingerprint_id"]

    again = await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                              json={"moves": moves, "telemetry": telemetry, "fingerprint": CHROME_OK})
    assert again.status_code == 403
    assert await _flags(session_factory, "maze_challenge_replay") == 1


@pytest.mark.asyncio
async def test_scripted_telemetry_is_logged_not_refused_by_default(client: AsyncClient, session_factory, caplog):
    # MOVEMENT_SCORING_CALIBRATED defaults to False: the scorer runs and logs, but a
    # scripted drag with the right route is not refused on its telemetry (see test_hardening_v2).
    issued = await _issue(client)
    moves = await _solution_moves(issued["challenge_id"])
    telemetry = [list(s) for s in _bot_uniform()]
    with caplog.at_level("INFO", logger="tradefair.movement"):
        solved = await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                                   json={"moves": moves, "telemetry": telemetry, "fingerprint": CHROME_OK})
    assert solved.status_code == 200, solved.text
    assert await _flags(session_factory, "maze_telemetry_suspect") == 0
    assert any("calibrated=False" in r.message and "human=False" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_scripted_telemetry_is_refused_when_scoring_is_enforced(client: AsyncClient, session_factory, monkeypatch):
    monkeypatch.setattr(get_settings(), "MOVEMENT_SCORING_CALIBRATED", True)
    issued = await _issue(client)
    moves = await _solution_moves(issued["challenge_id"])
    telemetry = [list(s) for s in _bot_uniform()]
    solved = await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                               json={"moves": moves, "telemetry": telemetry, "fingerprint": CHROME_OK})
    assert solved.status_code == 403
    assert await _flags(session_factory, "maze_telemetry_suspect") == 1


@pytest.mark.asyncio
async def test_wrong_route_is_refused_without_a_flag(client: AsyncClient, session_factory):
    issued = await _issue(client)
    solved = await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                               json={"moves": [{"m": "E", "t": 0}], "telemetry": [list(s) for s in _human()],
                                     "fingerprint": CHROME_OK})
    assert solved.status_code == 403
    assert await _flags(session_factory, "maze_telemetry_suspect") == 0


@pytest.mark.asyncio
async def test_challenge_token_passes_the_sign_in_gate_once(client: AsyncClient, monkeypatch):
    # Turn the gate on for this test (the suite default is off).
    monkeypatch.setattr(get_settings(), "MAZE_PUZZLE_REQUIRED", True)
    await _register(client, phone="08031234801", email="image-challenge@example.com")
    issued = await _issue(client)
    moves = await _solution_moves(issued["challenge_id"])
    solved = (await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                                json={"moves": moves, "telemetry": [list(s) for s in _human()],
                                      "fingerprint": CHROME_OK})).json()
    creds = {"phone_or_email": "image-challenge@example.com", "password": PASSWORD,
             "challenge_token": solved["challenge_token"], "fingerprint_id": solved["fingerprint_id"]}
    ok = await client.post("/api/v1/auth/login", json=creds)
    assert ok.status_code == 200, ok.text
    replay = await client.post("/api/v1/auth/login", json=creds)
    assert replay.status_code == 403


@pytest.mark.asyncio
async def test_token_is_bound_to_its_fingerprint(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "MAZE_PUZZLE_REQUIRED", True)
    await _register(client, phone="08031234802", email="bound-token@example.com")
    issued = await _issue(client)
    moves = await _solution_moves(issued["challenge_id"])
    solved = (await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                                json={"moves": moves, "telemetry": [list(s) for s in _human()],
                                      "fingerprint": CHROME_OK})).json()
    stolen = await client.post("/api/v1/auth/login", json={
        "phone_or_email": "bound-token@example.com", "password": PASSWORD,
        "challenge_token": solved["challenge_token"], "fingerprint_id": "0" * 32})
    assert stolen.status_code == 403


@pytest.mark.asyncio
async def test_pre_login_challenge_is_exempt_from_signing(client: AsyncClient, monkeypatch):
    # With signing required, pre-login POSTs must still work: no key exists yet.
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)
    pow_resp = await client.post(f"{BASE}/pow", json={"fingerprint": CHROME_OK})
    assert pow_resp.status_code == 200, pow_resp.text
    issued = await client.post(BASE, json={"seed": pow_resp.json()["seed"], "nonce": _nonce_for(
        pow_resp.json()["seed"], pow_resp.json()["bits"]), "fingerprint": CHROME_OK})
    assert issued.status_code == 200, issued.text


@pytest.mark.asyncio
async def test_weak_fingerprint_is_recorded_but_does_not_count_toward_a_block(client: AsyncClient, session_factory):
    from app.core.maze import TRIP_REASONS
    weak = {**CHROME_OK, "chrome_runtime": False, "webgl_renderer": "Google SwiftShader"}
    resp = await client.post(f"{BASE}/pow", json={"fingerprint": weak})
    assert resp.status_code == 403
    assert await _flags(session_factory, "maze_fingerprint_weak") == 1
    assert await _flags(session_factory, "maze_fingerprint_flagged") == 0
    assert "maze_fingerprint_weak" not in TRIP_REASONS


def test_trip_policy_counts_only_high_confidence_reasons():
    from app.core.maze import TRIP_REASONS
    assert "maze_telemetry_suspect" not in TRIP_REASONS
    assert "maze_fingerprint_weak" not in TRIP_REASONS
    # Fingerprint flags feed per-device suspicion, never an IP block (see test_hardening_v2).
    assert "maze_fingerprint_flagged" not in TRIP_REASONS
    assert {"maze_challenge_replay", "maze_honeytoken", "maze_canary_token"} <= set(TRIP_REASONS)


def test_android_webview_is_not_treated_as_fake_chrome():
    from app.core import fingerprint
    webview = {**CHROME_OK, "ua": "Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Version/4.0 Chrome/124.0.0.0 Mobile Safari/537.36",
               "chrome_runtime": False, "plugins": 0}
    verdict = fingerprint.score(webview)
    assert verdict.reasons == []
    assert not verdict.flagged
