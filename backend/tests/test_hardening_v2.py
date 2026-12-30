"""Follow-up hardening: fingerprint watch vs IP blocks, per-device PoW, the accessible
challenge, and the movement-scoring calibration flag.

Each group maps to one decision. The thresholds are set in config.py; these tests pin
the behaviour those thresholds produce, not the numbers alone.
"""

import json

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core import accessible
from app.core import challenge as core
from app.core import fingerprint, hashcash, maze
from app.core.config import Settings, get_settings, movement_calibration_problem
from app.core.kv import get_kv, reset_kv
from app.modules.admin.models import MazeBlock, SecurityEvent
from tests.test_hardening_units import CHROME_OK

BASE = "/api/v1/auth/challenge"
STRONG = {**CHROME_OK, "webdriver": True}  # automation marker: flagged on its own
HINT = {**CHROME_OK, "plugins": 0}         # one weak reason: not flagged, counted against the device


def device(i: int) -> dict:
    """A distinct device fingerprint (the screen field differs)."""
    return {**CHROME_OK, "screen": [1920, 1000 + i]}


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    reset_kv()
    s = get_settings()
    monkeypatch.setattr(s, "CHALLENGE_POW_BASE_BITS", 8)
    monkeypatch.setattr(s, "CHALLENGE_POW_CAP_BITS", 20)
    monkeypatch.setattr(s, "CHALLENGE_POW_STEP", 5)
    monkeypatch.setattr(s, "CHALLENGE_FP_LIMIT_PER_MINUTE", 30)
    monkeypatch.setattr(s, "CHALLENGE_IP_LIMIT_PER_MINUTE", 60)
    monkeypatch.setattr(s, "FP_SUSPICION_MAX_EXTRA_BITS", 2)
    monkeypatch.setattr(s, "MOVEMENT_SCORING_CALIBRATED", False)
    yield
    reset_kv()


async def _pow(client: AsyncClient, fp: dict):
    return await client.post(f"{BASE}/pow", json={"fingerprint": fp})


async def _bits(client: AsyncClient, fp: dict) -> int:
    resp = await _pow(client, fp)
    assert resp.status_code == 200, resp.text
    return resp.json()["bits"]


def _nonce_for(seed: str, bits: int) -> str:
    n = 0
    while not hashcash.meets_difficulty(seed, str(n), bits):
        n += 1
    return str(n)


async def _accessible_issue(client: AsyncClient, fp: dict):
    pow_resp = await _pow(client, fp)
    assert pow_resp.status_code == 200, pow_resp.text
    body = pow_resp.json()
    nonce = _nonce_for(body["seed"], body["bits"])
    return await client.post(f"{BASE}/accessible",
                             json={"seed": body["seed"], "nonce": nonce, "fingerprint": fp}), body


async def _stored_answers(challenge_id: str) -> list[str]:
    raw = await get_kv().get(f"accessible:{challenge_id}")
    return [q["answer"] for q in json.loads(raw)["q"]]


async def _count(session_factory, reason: str) -> int:
    async with session_factory() as db:
        return int(await db.scalar(select(func.count()).select_from(SecurityEvent)
                                   .where(SecurityEvent.reason == reason)) or 0)


# --- 1. fingerprint watch vs IP blocks --------------------------------------------

def test_fingerprint_reason_is_not_a_trip_reason():
    assert "maze_fingerprint_flagged" not in maze.TRIP_REASONS
    assert "maze_fingerprint_weak" not in maze.TRIP_REASONS
    # IP-blocking reasons are unchanged: no legitimate-user false positives.
    assert {"maze_honeytoken", "maze_canary_token", "maze_challenge_replay"} <= set(maze.TRIP_REASONS)


@pytest.mark.asyncio
async def test_fingerprint_flags_never_block_the_shared_address(client: AsyncClient, session_factory):
    # A shared NAT address: a dozen automation-flagged devices behind it.
    for i in range(12):
        resp = await _pow(client, {**STRONG, "screen": [1, i]})
        assert resp.status_code == 403
    assert await _count(session_factory, "maze_fingerprint_flagged") == 12
    async with session_factory() as db:
        assert await maze._ip_trip_count(db, "127.0.0.1") == 0
        blocks = (await db.scalars(select(func.count()).select_from(MazeBlock))).one()
        assert blocks == 0
    # An ordinary device on the same address is still served.
    assert (await _pow(client, device(99))).status_code == 200


@pytest.mark.asyncio
async def test_weak_hints_raise_only_that_devices_difficulty(client: AsyncClient):
    from app.core import fingerprint as fp_mod
    verdict = fp_mod.score(HINT)
    assert verdict.reasons and not verdict.flagged  # a single weak hint: not refused

    first = await _bits(client, HINT)
    second = await _bits(client, HINT)
    third = await _bits(client, HINT)
    # Each hint adds one unit of suspicion, capped at FP_SUSPICION_MAX_EXTRA_BITS (2).
    assert (first, second, third) == (9, 10, 10)
    # A different device on the same address is unaffected.
    assert await _bits(client, device(5)) == 8


@pytest.mark.asyncio
async def test_suspicion_bonus_is_capped():
    from app.modules.auth import challenge_router as cr
    kv = get_kv()
    for _ in range(9):
        await cr._bump_suspicion(kv, "devfid")
    assert await cr._suspicion_bonus(kv, "devfid") == get_settings().FP_SUSPICION_MAX_EXTRA_BITS


# --- 2. PoW keyed per device, lower ceiling, IP as a secondary signal ------------------

def test_difficulty_has_no_address_input_and_respects_the_ceiling():
    # Per-device climb only: one input for the device's rate, one for the bonus.
    assert hashcash.difficulty_for(0) == 8
    assert hashcash.difficulty_for(10) == 10
    assert hashcash.difficulty_for(10_000) == 20          # ceiling
    assert hashcash.difficulty_for(0, bonus_bits=5) == 13  # base + bonus, under the ceiling
    assert hashcash.difficulty_for(10_000, bonus_bits=5) == 20  # the bonus cannot exceed the ceiling


def test_default_ceiling_is_19_bits():
    s = Settings(_env_file=None)
    assert s.CHALLENGE_POW_CAP_BITS == 19
    assert s.CHALLENGE_POW_BASE_BITS == 18


@pytest.mark.asyncio
async def test_bits_follow_one_device_not_its_shared_address(client: AsyncClient):
    # Twelve different devices from one address: each is still at base difficulty.
    for i in range(12):
        assert await _bits(client, device(i)) == 8
    # One device hammering the endpoint: its own climb, +1 bit per 5 requests a minute.
    seen = [await _bits(client, device(500)) for _ in range(12)]
    assert seen[0] == 8
    assert seen[-1] == 10


@pytest.mark.asyncio
async def test_ip_escalates_only_when_many_distinct_devices_escalate(client: AsyncClient, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "CHALLENGE_POW_STEP", 2)
    monkeypatch.setattr(s, "CHALLENGE_IP_ESCALATION_FINGERPRINTS", 3)
    monkeypatch.setattr(s, "CHALLENGE_IP_ESCALATION_BONUS_BITS", 1)
    # One busy device alone never escalates the address.
    for _ in range(10):
        await _pow(client, device(700))
    assert await _bits(client, device(800)) == 8
    # Two more devices escalate (three distinct in total): the address is escalated.
    for i in (901, 902):
        await _pow(client, device(i))
        await _pow(client, device(i))
    assert await _bits(client, device(950)) == 9  # base + IP bonus


# --- 3. accessible challenge: equivalence to the visual path ---------------------------

def test_accessible_questions_are_self_consistent():
    qs = accessible.make_questions(3)
    assert len(qs) == 3
    assert all(q.answer for q in qs)
    # Three different kinds in one challenge.
    def kind(prompt: str) -> str:
        return "arith" if " plus " in prompt else "count" if "letters" in prompt else "reverse"
    assert {kind(q.prompt) for q in qs} == {"arith", "count", "reverse"}


def test_answer_check_is_forgiving_on_form_but_strict_on_value():
    qs = [{"prompt": "p", "answer": "48"}, {"prompt": "p", "answer": "harbour"}]
    assert accessible.check(qs, [" 048 ", " Harbour "])
    assert not accessible.check(qs, ["48"])            # missing one answer
    assert not accessible.check(qs, ["49", "harbour"])  # wrong value
    assert not accessible.check(qs, ["48", "harbour", "x"])  # wrong count


@pytest.mark.asyncio
async def test_accessible_questions_never_reveal_answers(client: AsyncClient):
    resp, _ = await _accessible_issue(client, device(1))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["questions"]) == get_settings().ACCESSIBLE_QUESTIONS
    assert all(set(q) == {"prompt"} for q in body["questions"])
    assert "answer" not in resp.text.lower()


@pytest.mark.asyncio
async def test_correct_answers_mint_the_same_token_the_maze_mints(client: AsyncClient):
    fp = device(2)
    resp, _ = await _accessible_issue(client, fp)
    cid = resp.json()["challenge_id"]
    answered = await client.post(f"{BASE}/accessible/{cid}/answer",
                                 json={"answers": await _stored_answers(cid), "fingerprint": fp})
    assert answered.status_code == 200, answered.text
    token = answered.json()["challenge_token"]
    fid = fingerprint.fingerprint_id(fp)
    assert answered.json()["fingerprint_id"] == fid
    # Accepted by the same gate the sign-in endpoint uses, once.
    assert await core.redeem_token(get_kv(), token, fid) is True
    assert await core.redeem_token(get_kv(), token, fid) is False


@pytest.mark.asyncio
async def test_accessible_challenge_is_single_use(client: AsyncClient, session_factory):
    fp = device(3)
    resp, _ = await _accessible_issue(client, fp)
    cid = resp.json()["challenge_id"]
    answers = await _stored_answers(cid)
    assert (await client.post(f"{BASE}/accessible/{cid}/answer",
                              json={"answers": answers, "fingerprint": fp})).status_code == 200
    again = await client.post(f"{BASE}/accessible/{cid}/answer",
                              json={"answers": answers, "fingerprint": fp})
    assert again.status_code == 403
    assert await _count(session_factory, "maze_challenge_replay") == 1


@pytest.mark.asyncio
async def test_wrong_answers_are_limited_and_then_spend_the_challenge(client: AsyncClient, session_factory):
    fp = device(4)
    resp, _ = await _accessible_issue(client, fp)
    cid = resp.json()["challenge_id"]
    answers = await _stored_answers(cid)
    wrong = ["nope"] * len(answers)
    first = await client.post(f"{BASE}/accessible/{cid}/answer", json={"answers": wrong, "fingerprint": fp})
    assert first.status_code == 403 and "not right" in first.text  # attempts remain: says so
    second = await client.post(f"{BASE}/accessible/{cid}/answer", json={"answers": wrong, "fingerprint": fp})
    assert second.status_code == 403 and "not right" in second.text
    last = await client.post(f"{BASE}/accessible/{cid}/answer", json={"answers": wrong, "fingerprint": fp})
    assert last.status_code == 403 and "refused" in last.text  # the last allowed attempt is spent
    # Even the right answers no longer work once spent.
    spent = await client.post(f"{BASE}/accessible/{cid}/answer", json={"answers": answers, "fingerprint": fp})
    assert spent.status_code == 403
    assert await _count(session_factory, "maze_challenge_replay") == 1


@pytest.mark.asyncio
async def test_accessible_issuance_is_rate_limited_per_device(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(get_settings(), "ACCESSIBLE_FP_LIMIT_PER_MINUTE", 2)
    fp = device(6)
    assert (await _accessible_issue(client, fp))[0].status_code == 200
    assert (await _accessible_issue(client, fp))[0].status_code == 200
    assert (await _accessible_issue(client, fp))[0].status_code == 429
    # Another device is not limited by this one.
    assert (await _accessible_issue(client, device(7)))[0].status_code == 200


@pytest.mark.asyncio
async def test_accessible_path_keeps_the_pow_gate(client: AsyncClient, session_factory):
    fp = device(8)
    pow_resp = await _pow(client, fp)
    body = pow_resp.json()
    # No valid work: refused.
    bad = await client.post(f"{BASE}/accessible",
                            json={"seed": body["seed"], "nonce": "definitely-not", "fingerprint": fp})
    assert bad.status_code == 403
    # Valid work, used once: a second use of the same seed is a replay.
    nonce = _nonce_for(body["seed"], body["bits"])
    ok = await client.post(f"{BASE}/accessible", json={"seed": body["seed"], "nonce": nonce, "fingerprint": fp})
    assert ok.status_code == 200
    reused = await client.post(f"{BASE}/accessible", json={"seed": body["seed"], "nonce": nonce, "fingerprint": fp})
    assert reused.status_code == 403
    assert await _count(session_factory, "maze_challenge_replay") == 1


@pytest.mark.asyncio
async def test_accessible_challenge_expires(client: AsyncClient, monkeypatch):
    fp = device(9)
    resp, _ = await _accessible_issue(client, fp)
    cid = resp.json()["challenge_id"]
    answers = await _stored_answers(cid)
    real_now = core.now_ms()
    monkeypatch.setattr(core, "now_ms", lambda: real_now + 10 * 60 * 1000)  # ten minutes later
    late = await client.post(f"{BASE}/accessible/{cid}/answer", json={"answers": answers, "fingerprint": fp})
    assert late.status_code == 403


@pytest.mark.asyncio
async def test_answers_from_a_different_device_are_refused_and_spend_the_challenge(client: AsyncClient):
    resp, _ = await _accessible_issue(client, device(10))
    cid = resp.json()["challenge_id"]
    answers = await _stored_answers(cid)
    stolen = await client.post(f"{BASE}/accessible/{cid}/answer",
                               json={"answers": answers, "fingerprint": device(11)})
    assert stolen.status_code == 403
    # The challenge is spent; the owner cannot retry it either.
    retry = await client.post(f"{BASE}/accessible/{cid}/answer",
                              json={"answers": answers, "fingerprint": device(10)})
    assert retry.status_code == 403


# --- 4. movement scoring: calibration flag and log-only mode ---------------------------

def test_calibration_flag_defaults_off():
    assert Settings(_env_file=None).MOVEMENT_SCORING_CALIBRATED is False


def _record(path, *, humans=300, reviewed="yes", thresholds="yes", date="2027-02-15",
            dataset="real-sessions-2027-02", reviewer="A. Reviewer") -> str:
    path.write_text(
        "# Calibration\n\n<!-- calibration-record:start -->\n"
        f"- Dataset reference: {dataset}\n"
        f"- Calibration date (ISO): {date}\n"
        f"- Real human sessions in dataset: {humans}\n"
        "- Other sessions in dataset (scripted, bot, synthetic): 120\n"
        f"- Score distributions reviewed (yes/no): {reviewed}\n"
        f"- Thresholds set from this dataset (yes/no): {thresholds}\n"
        f"- Reviewer: {reviewer}\n"
        "<!-- calibration-record:end -->\n", encoding="utf-8")
    return str(path)


def _enforcing(doc: str, **overrides) -> Settings:
    values = dict(_env_file=None, MOVEMENT_SCORING_CALIBRATED=True,
                  MOVEMENT_CALIBRATION_DATASET="real-sessions-2027-02",
                  MOVEMENT_CALIBRATION_DATE="2027-02-15", MOVEMENT_CALIBRATION_DOC=doc)
    values.update(overrides)
    return Settings(**values)


def test_calibration_flag_on_without_a_record_is_refused(tmp_path):
    s = _enforcing(str(tmp_path / "missing.md"))
    assert "was not found" in movement_calibration_problem(s)


def test_calibration_requires_the_config_fields_before_the_record():
    s = Settings(_env_file=None, MOVEMENT_SCORING_CALIBRATED=True)
    assert "MOVEMENT_CALIBRATION_DATASET" in movement_calibration_problem(s)
    bad = _enforcing("x", MOVEMENT_CALIBRATION_DATE="15/02/2027")
    assert "ISO date" in movement_calibration_problem(bad)


def test_shipped_template_is_refused(tmp_path):
    # The checked-in template is NOT a calibration. Turning enforcement on with it must fail.
    from pathlib import Path
    template = Path(__file__).resolve().parents[2] / "docs" / "MOVEMENT_CALIBRATION.md"
    assert template.is_file()
    problem = movement_calibration_problem(_enforcing(str(template)))
    assert problem is not None


def test_calibration_below_the_minimum_session_count_is_refused(tmp_path):
    doc = _record(tmp_path / "rec.md", humans=299)
    problem = movement_calibration_problem(_enforcing(doc, MOVEMENT_CALIBRATION_MIN_SESSIONS=300))
    assert "299 real human sessions" in problem


def test_calibration_needs_reviewed_distributions_and_thresholds(tmp_path):
    no_review = _record(tmp_path / "a.md", reviewed="no")
    assert "reviewed" in movement_calibration_problem(_enforcing(no_review))
    no_thresholds = _record(tmp_path / "b.md", thresholds="no")
    assert "thresholds were set" in movement_calibration_problem(_enforcing(no_thresholds))
    no_reviewer = _record(tmp_path / "c.md", reviewer="")
    assert "reviewer" in movement_calibration_problem(_enforcing(no_reviewer))


def test_calibration_record_must_match_the_config(tmp_path):
    doc = _record(tmp_path / "rec.md")
    assert "dataset reference does not match" in movement_calibration_problem(
        _enforcing(doc, MOVEMENT_CALIBRATION_DATASET="another-dataset"))
    assert "date does not match" in movement_calibration_problem(
        _enforcing(doc, MOVEMENT_CALIBRATION_DATE="2027-03-01"))


def test_a_complete_record_allows_enforcement(tmp_path):
    doc = _record(tmp_path / "rec.md", humans=412)
    assert movement_calibration_problem(_enforcing(doc, MOVEMENT_CALIBRATION_MIN_SESSIONS=300)) is None
    # Not enforcing: nothing to document.
    assert movement_calibration_problem(Settings(_env_file=None)) is None


def test_production_refuses_to_start_when_calibration_is_undocumented(monkeypatch):
    from app.main import create_app
    s = get_settings()
    monkeypatch.setattr(s, "APP_ENV", "production")
    monkeypatch.setattr(s, "MOVEMENT_SCORING_CALIBRATED", True)
    monkeypatch.setattr(s, "MOVEMENT_CALIBRATION_DATASET", None)
    monkeypatch.setattr(s, "MOVEMENT_CALIBRATION_DATE", None)
    with pytest.raises(RuntimeError, match="calibration pass"):
        create_app()


@pytest.mark.asyncio
async def test_log_only_mode_logs_every_score_and_refuses_nothing_on_it(client: AsyncClient, caplog, session_factory):
    from tests.test_hardening_units import _human
    from tests.test_challenge_flow import _issue, _solution_moves
    issued = await _issue(client)
    moves = await _solution_moves(issued["challenge_id"])
    with caplog.at_level("INFO", logger="tradefair.movement"):
        solved = await client.post(f"{BASE}/{issued['challenge_id']}/solve",
                                   json={"moves": moves, "telemetry": [list(s) for s in _human()],
                                         "fingerprint": CHROME_OK})
    assert solved.status_code == 200
    lines = [r.message for r in caplog.records if r.name == "tradefair.movement"]
    assert len(lines) == 1 and "calibrated=False" in lines[0] and "human=True" in lines[0]
    # The payload is not logged, only the verdict.
    assert "telemetry" not in lines[0] and "[" not in lines[0]
