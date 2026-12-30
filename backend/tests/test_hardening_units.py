"""Layer 2 hardening, unit level: hashcash PoW, movement scoring, fingerprint flags,
single-use and replay rejection, and the shifting-wall invariant."""

import math
import random

import pytest

from app.core import challenge as core
from app.core import fingerprint, hashcash, movement
from app.core.config import get_settings
from app.core.kv import KV


# ------------------------------------------------------------- hashcash -------

def _solve(seed: str, bits: int) -> str:
    n = 0
    while not hashcash.meets_difficulty(seed, str(n), bits):
        n += 1
    return str(n)


def test_leading_zero_bits_counts_correctly():
    assert hashcash.leading_zero_bits(bytes([0x00, 0x00, 0x80])) == 16
    assert hashcash.leading_zero_bits(bytes([0x01])) == 7
    assert hashcash.leading_zero_bits(bytes([0xFF])) == 0


@pytest.mark.asyncio
async def test_pow_accepts_a_correct_nonce_once():
    kv = KV()
    seed = await hashcash.issue(kv, bits=10, ttl=60)
    nonce = _solve(seed, 10)
    assert await hashcash.redeem(kv, seed, nonce, ttl=60) == "ok"
    assert await hashcash.redeem(kv, seed, nonce, ttl=60) == "replay"


@pytest.mark.asyncio
async def test_pow_rejects_a_wrong_nonce_without_spending_the_seed():
    kv = KV()
    seed = await hashcash.issue(kv, bits=10, ttl=60)
    wrong = "x"
    while hashcash.meets_difficulty(seed, wrong, 10):
        wrong += "x"
    assert await hashcash.redeem(kv, seed, wrong, ttl=60) == "invalid"
    assert await hashcash.redeem(kv, seed, _solve(seed, 10), ttl=60) == "ok"


@pytest.mark.asyncio
async def test_pow_rejects_unknown_and_expired_seeds():
    kv = KV()
    assert await hashcash.redeem(kv, "f" * 32, "1", ttl=60) == "invalid"
    seed = await hashcash.issue(kv, bits=4, ttl=0)  # already expired
    assert await hashcash.redeem(kv, seed, _solve(seed, 4), ttl=60) == "invalid"


def test_difficulty_rises_with_device_request_rate_and_is_capped(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "CHALLENGE_POW_BASE_BITS", 18)
    monkeypatch.setattr(s, "CHALLENGE_POW_CAP_BITS", 19)
    monkeypatch.setattr(s, "CHALLENGE_POW_STEP", 5)
    assert hashcash.difficulty_for(0) == 18
    assert hashcash.difficulty_for(4) == 18
    assert hashcash.difficulty_for(5) == 19
    assert hashcash.difficulty_for(10) == 19      # would be 20, capped at 19
    assert hashcash.difficulty_for(10_000) == 19


# -------------------------------------------------------------- movement -------

def _human(n: int = 220, seed: int = 7) -> list[tuple[float, float, float]]:
    rng = random.Random(seed)
    t, x, y, heading = 0.0, 100.0, 100.0, 0.0
    samples = []
    speed = 300.0
    for i in range(n):
        dt = max(4.0, rng.gauss(16.0, 5.0))
        speed = max(40.0, speed + rng.gauss(0, 30) + 120 * math.sin(i / 12))
        heading += rng.gauss(0, 0.12)
        x += math.cos(heading) * speed * dt / 1000
        y += math.sin(heading) * speed * dt / 1000
        t += dt
        samples.append((t, x + rng.gauss(0, 1.2), y + rng.gauss(0, 1.2)))
    return samples


def _bot_uniform(n: int = 220) -> list[tuple[float, float, float]]:
    # Fixed 16 ms ticks, constant speed, straight segments: a typical scripted drag.
    samples = []
    t, x, y = 0.0, 0.0, 0.0
    for i in range(n):
        t += 16.0
        x += 4.0
        if i % 40 == 39:
            y += 40.0
        samples.append((t, x, y))
    return samples


def _bot_jittered_clock(n: int = 220) -> list[tuple[float, float, float]]:
    # Random tick timing, but still constant speed on a straight line with no jitter.
    rng = random.Random(3)
    t, x = 0.0, 0.0
    samples = []
    for _ in range(n):
        t += rng.uniform(10, 25)
        x += 3.0
        samples.append((t, x, 50.0))
    return samples


def test_human_like_movement_passes():
    verdict = movement.score_movement(_human())
    assert verdict.human, verdict
    assert verdict.score >= movement.HUMAN_THRESHOLD


def test_fixed_interval_script_is_a_hard_fail():
    verdict = movement.score_movement(_bot_uniform())
    assert not verdict.human
    assert "fixed sampling interval" in verdict.reasons


def test_random_clock_but_uniform_straight_motion_fails_on_shape():
    verdict = movement.score_movement(_bot_jittered_clock())
    assert not verdict.human
    assert "no micro-jitter" in verdict.reasons
    assert "too straight" in verdict.reasons


def test_too_few_or_impossible_samples_are_refused():
    assert not movement.score_movement(_human(10)).human
    rng = random.Random(11)
    t, x, fast = 0.0, 0.0, []
    for _ in range(60):  # jittered clock (so the interval check passes), 50 000 px/s
        t += rng.uniform(9, 11)
        x += 500.0
        fast.append((t, x, 0.0))
    assert "impossibly fast" in movement.score_movement(fast).reasons


# -------------------------------------------------------------- fingerprint ----

CHROME_OK = {
    "ua": "Mozilla/5.0 Chrome/124.0 Safari/537.36", "webdriver": False, "chrome_runtime": True,
    "plugins": 3, "languages": ["en-NG", "en"], "webgl_renderer": "ANGLE (Intel, Iris)",
    "permissions_notification": "prompt", "notification_permission": "prompt",
    "stack_probe_ms": 1.2, "hardware_concurrency": 8, "platform": "Linux x86_64",
    "screen": [1920, 1080], "timezone": "Africa/Lagos", "webgl_vendor": "Google Inc.",
}


def test_ordinary_browser_is_not_flagged():
    verdict = fingerprint.score(CHROME_OK)
    assert verdict.reasons == []
    assert not verdict.flagged


def test_webdriver_flag_is_flagged_on_its_own():
    verdict = fingerprint.score({**CHROME_OK, "webdriver": True})
    assert "navigator.webdriver" in verdict.reasons and verdict.flagged


def test_headless_user_agent_is_flagged_on_its_own():
    verdict = fingerprint.score({**CHROME_OK, "ua": "Mozilla/5.0 HeadlessChrome/124.0"})
    assert verdict.flagged


def test_several_weaker_signals_together_flag():
    verdict = fingerprint.score({**CHROME_OK, "chrome_runtime": False,
                                 "webgl_renderer": "Google SwiftShader"})
    assert set(verdict.reasons) >= {"chrome runtime missing", "software renderer"}
    assert verdict.flagged


def test_one_weak_signal_alone_does_not_flag():
    verdict = fingerprint.score({**CHROME_OK, "stack_probe_ms": 120})
    assert verdict.reasons == ["debugger or CDP latency"]
    assert not verdict.flagged


def test_fingerprint_id_is_stable_across_volatile_fields():
    a = fingerprint.fingerprint_id(CHROME_OK)
    b = fingerprint.fingerprint_id({**CHROME_OK, "stack_probe_ms": 3.3, "webdriver": False})
    c = fingerprint.fingerprint_id({**CHROME_OK, "languages": ["fr"]})
    assert a == b and a != c


# --------------------------------------------- single-use and the wall shifts ---

def test_solution_edges_never_close_while_decoys_do():
    maze = core.new_maze(10, 10)
    solution = {core._edge(a, b) for a, b in zip(maze.solution, maze.solution[1:])}
    any_closed = False
    for step in range(40):
        closed = core.closed_at(maze, step)
        assert not (closed & solution), f"solution edge closed at step {step}"
        any_closed = any_closed or bool(closed)
    assert any_closed, "decoy walls must actually shift"


def test_the_solution_route_is_always_valid():
    maze = core.new_maze(10, 10)
    moves = []
    for a, b in zip(maze.solution, maze.solution[1:]):
        delta = b - a
        move = {1: "E", -1: "W", maze.width: "S", -maze.width: "N"}[delta]
        moves.append((move, len(moves) * 50))
    assert core.route_valid(maze, moves, shift_ms=1000, ttl_ms=60_000)
    assert not core.route_valid(maze, moves[:-1], shift_ms=1000, ttl_ms=60_000)  # stops short
    assert not core.route_valid(maze, [("E", 0)] * 3, shift_ms=1000, ttl_ms=60_000)  # off the map


def test_rendered_frame_is_an_image_only():
    maze = core.new_maze(10, 10)
    png = core.render_png(maze, step=3)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert b"grid" not in png and b"solution" not in png  # no structure in the payload
