"""Maze Step 6: tuning knobs externalized to settings (MAZE_* in config).

Pins the contract that defaults are byte-for-byte the pre-Step-6
hardcoded values, then proves each knob is actually read at use time:
tarpit/jitter shape, twin-clone cache TTL + clone timeout (white-box
through a stub ASGI twin), and the first-trip block TTL (end-to-end).
"""

from datetime import timedelta, timezone

import pytest
from sqlalchemy import select

from app.core import maze as maze_mod
from app.core.config import get_settings
from app.core.maze import _TWIN_ME, _clone_twin, _decoy_delay
from app.modules.admin.models import MazeBlock
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio


def _aware(value):
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _set(monkeypatch, **overrides) -> None:
    settings = get_settings()
    for key, value in overrides.items():
        monkeypatch.setattr(settings, key, value)


# ---------------------------------------------------------------- defaults ----


def test_defaults_match_pre_step6_hardcoded_values() -> None:
    s = get_settings()
    assert (s.MAZE_JITTER_MIN_SECONDS, s.MAZE_JITTER_MAX_SECONDS) == (0.015, 0.080)
    assert (s.MAZE_TARPIT_PER_HIT_SECONDS, s.MAZE_TARPIT_MAX_SECONDS) == (0.06, 1.0)
    assert (s.MAZE_CLONE_TTL_SECONDS, s.MAZE_CLONE_TIMEOUT_SECONDS) == (60.0, 3.0)
    assert s.MAZE_FIRST_BLOCK_HOURS == 24


# -------------------------------------------------------------- tarpit/jitter ----


def test_decoy_delay_follows_tarpit_and_jitter_settings(monkeypatch) -> None:
    _set(monkeypatch, MAZE_TARPIT_PER_HIT_SECONDS=0.5, MAZE_TARPIT_MAX_SECONDS=0.75,
         MAZE_JITTER_MIN_SECONDS=0.0, MAZE_JITTER_MAX_SECONDS=0.0)
    assert _decoy_delay(1) == 0.5
    assert _decoy_delay(2) == 0.75  # capped, not 1.0
    assert _decoy_delay(100) == 0.75

    _set(monkeypatch, MAZE_TARPIT_PER_HIT_SECONDS=0.0, MAZE_TARPIT_MAX_SECONDS=0.0,
         MAZE_JITTER_MIN_SECONDS=0.1, MAZE_JITTER_MAX_SECONDS=0.2)
    for _ in range(50):
        assert 0.1 <= _decoy_delay(5) <= 0.2

    # Swapped bounds stay sane (sorted internally).
    _set(monkeypatch, MAZE_JITTER_MIN_SECONDS=0.2, MAZE_JITTER_MAX_SECONDS=0.1)
    for _ in range(20):
        assert 0.1 <= _decoy_delay(5) <= 0.2


# ------------------------------------------------------------- clone cache ----


class _StubApp:
    """Minimal ASGI app speaking just enough for _call_inner's clone."""

    def __init__(self, delay: float = 0.0):
        self.calls = 0
        self.delay = delay

    async def __call__(self, scope, receive, send):
        import asyncio

        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"ok":true}'})


async def test_clone_cache_honours_ttl_setting(monkeypatch) -> None:
    maze_mod._CLONE_CACHE.clear()
    app = _StubApp()
    try:
        _set(monkeypatch, MAZE_CLONE_TTL_SECONDS=3600.0, MAZE_CLONE_TIMEOUT_SECONDS=3.0)
        first = await _clone_twin(app, _TWIN_ME)
        second = await _clone_twin(app, _TWIN_ME)
        assert first == second and app.calls == 1  # served from cache

        # TTL applies at write time: with zero TTL the entry is written
        # already-expired, so the next call re-clones instead of hitting.
        maze_mod._CLONE_CACHE.clear()
        _set(monkeypatch, MAZE_CLONE_TTL_SECONDS=0.0)
        await _clone_twin(app, _TWIN_ME)
        await _clone_twin(app, _TWIN_ME)
        assert app.calls == 3
    finally:
        maze_mod._CLONE_CACHE.clear()


async def test_clone_timeout_setting_bounds_the_clone(monkeypatch) -> None:
    maze_mod._CLONE_CACHE.clear()
    app = _StubApp(delay=0.2)
    try:
        _set(monkeypatch, MAZE_CLONE_TIMEOUT_SECONDS=0.01)
        assert await _clone_twin(app, _TWIN_ME) is None  # timed out, fail-soft
        _set(monkeypatch, MAZE_CLONE_TIMEOUT_SECONDS=3.0)
        cloned = await _clone_twin(app, _TWIN_ME)
        assert cloned is not None and cloned[0] == 200
    finally:
        maze_mod._CLONE_CACHE.clear()


# ------------------------------------------------------------- block TTL ----


async def test_first_block_ttl_follows_setting(client, session_factory, monkeypatch) -> None:
    _set(monkeypatch, MAZE_FIRST_BLOCK_HOURS=48)
    user = await register_verified(client, phone="08039092001", email="maze-cfg@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    await client.post("/api/v1/auth/admin/login", headers=tok,
                      json={"username": "a", "password": "x"})
    async with session_factory() as db:
        block = (await db.scalars(select(MazeBlock).where(
            MazeBlock.subject_key == f"user:{uid}"))).one()
    assert timedelta(hours=47) < (_aware(block.expires_at) - _aware(block.created_at)) < timedelta(hours=49)
