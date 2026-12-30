"""Layer 2: maze generation, the removed JSON puzzle, and the sign-in gate.

The sign-in gate now requires the image challenge token (see test_challenge_flow).
The old JSON puzzle endpoint is gone: it was scriptable and is not reachable."""

from collections import deque

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.maze_puzzle import _DIRS, challenge_enforced, generate_grid
from app.core.kv import get_kv
from tests.test_auth import PASSWORD, _register
from tests.test_challenge_flow import CHROME_OK, _human, _issue, _solution_moves

LOGIN = "/api/v1/auth/login"


@pytest.fixture(autouse=True)
def enforce(monkeypatch):
    # This suite exercises the gate itself, so it turns the gate back on.
    monkeypatch.setattr(get_settings(), "MAZE_PUZZLE_REQUIRED", True)


def test_generated_maze_is_perfect_and_connected():
    w, h = 12, 12
    grid = generate_grid(w, h)
    passages = sum(
        1 for y in range(h) for x in range(w) for name, (dx, dy, bit, _) in _DIRS.items()
        if grid[y * w + x] & bit and dx + dy > 0  # count each open edge once
    )
    assert passages == w * h - 1  # a tree: exactly one route between any two cells
    seen, q = {(0, 0)}, deque([(0, 0)])
    while q:
        x, y = q.popleft()
        for dx, dy, bit, _ in _DIRS.values():
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and grid[y * w + x] & bit and (nx, ny) not in seen:
                seen.add((nx, ny))
                q.append((nx, ny))
    assert len(seen) == w * h


def test_production_always_enforces_the_challenge(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "MAZE_PUZZLE_REQUIRED", False)
    monkeypatch.setattr(s, "APP_ENV", "production")
    assert challenge_enforced() is True
    monkeypatch.setattr(s, "APP_ENV", "development")
    assert challenge_enforced() is False


@pytest.mark.asyncio
async def test_json_puzzle_endpoint_is_gone(client: AsyncClient):
    resp = await client.post("/api/v1/auth/login/puzzle")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_sign_in_needs_a_challenge_token(client: AsyncClient):
    await _register(client, phone="08031234601", email="puzzle@example.com")
    creds = {"phone_or_email": "puzzle@example.com", "password": PASSWORD}

    no_token = await client.post(LOGIN, json=creds)
    assert no_token.status_code == 403

    issued = await _issue(client)
    moves = await _solution_moves(issued["challenge_id"])
    solved = (await client.post(
        f"/api/v1/auth/challenge/{issued['challenge_id']}/solve",
        json={"moves": moves, "telemetry": [list(s) for s in _human()], "fingerprint": CHROME_OK},
    )).json()
    token_creds = {**creds, "challenge_token": solved["challenge_token"],
                   "fingerprint_id": solved["fingerprint_id"]}
    ok = await client.post(LOGIN, json=token_creds)
    assert ok.status_code == 200, ok.text

    # The token is single-use.
    replay = await client.post(LOGIN, json=token_creds)
    assert replay.status_code == 403
