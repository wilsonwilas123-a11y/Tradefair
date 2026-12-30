"""Pre-login challenge (layer 2 hardening), two paths to the same token.

Visual path (default for pointer users):
   POST /auth/challenge/pow        fingerprint in, PoW seed out
   -> solve the PoW off-server
   POST /auth/challenge            seed + nonce in, challenge id out (no maze data)
   GET  /auth/challenge/{id}/frame PNG, polled ~1/s, rate-limited
   POST /auth/challenge/{id}/solve moves + pointer telemetry in, token out

Accessible path (keyboard / screen-reader users, WCAG):
   POST /auth/challenge/pow        same PoW gate
   POST /auth/challenge/accessible seed + nonce in, text questions out (no answers)
   POST /auth/challenge/accessible/{id}/answer answers in, token out

Both paths end in the same signed, single-use, fingerprint-bound token; sign-in
accepts either. Every refusal is the same generic 403 (429 for rate limits); the
reason is kept server-side in the security feed.

Fingerprint watch vs IP blocks: fingerprint events never count toward an IP block
(see TRIP_REASONS in maze.py). They raise that fingerprint's PoW difficulty instead.
A shared IP escalates only when many distinct escalating fingerprints share it.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import accessible
from app.core import challenge as core
from app.core import fingerprint, hashcash, movement
from app.core.audit_crypto import AuditEventType
from app.core.audit_log import write_audit
from app.core.config import get_settings
from app.core.kv import KV, get_kv
from app.db.session import get_db

router = APIRouter(prefix="/auth")
log = logging.getLogger("tradefair.challenge")
movement_log = logging.getLogger("tradefair.movement")
trust_log = logging.getLogger("tradefair.trust")
#: Feed entry for a completed accessible-path pass. Informational: it is not in
#: TRIP_REASONS, so it never counts toward an IP block.
ACCESSIBLE_PASS_REASON = "accessible_challenge_passed"


def _ensure_stderr_handler(logger: logging.Logger) -> None:
    """The app configures no logging, so root stays at WARNING and INFO records vanish.
    Calibration data must not depend on that: this logger gets its own INFO handler on
    stderr. Propagation stays on, so the records also reach any root handler (tests, a
    log shipper). Route ``tradefair.movement`` to the analysis store in deployment."""
    if getattr(logger, "_tradefair_configured", False):
        return
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger._tradefair_configured = True  # type: ignore[attr-defined]


_ensure_stderr_handler(movement_log)
_ensure_stderr_handler(trust_log)
_ID = re.compile(r"^[0-9a-f]{32}$")
FP_REASONS = frozenset({"maze_fingerprint_flagged", "maze_fingerprint_weak"})


class PowRequest(BaseModel):
    fingerprint: dict[str, Any] = Field(default_factory=dict)


class ChallengeRequest(BaseModel):
    seed: str = Field(..., min_length=1, max_length=64)
    nonce: str = Field(..., min_length=1, max_length=64)
    fingerprint: dict[str, Any] = Field(default_factory=dict)


class MoveIn(BaseModel):
    m: Literal["N", "E", "S", "W"]
    t: int = Field(..., ge=0, le=600_000)


class SolveRequest(BaseModel):
    moves: list[MoveIn] = Field(..., max_length=2000)
    telemetry: list[tuple[float, float, float]] = Field(..., max_length=5000)
    fingerprint: dict[str, Any] = Field(default_factory=dict)


class AccessibleAnswers(BaseModel):
    answers: list[str] = Field(..., max_length=8)
    fingerprint: dict[str, Any] = Field(default_factory=dict)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _fingerprint_reason(verdict: fingerprint.Verdict) -> str:
    return "maze_fingerprint_flagged" if verdict.strong else "maze_fingerprint_weak"


def _refused() -> HTTPException:
    return HTTPException(status_code=403, detail="Request refused.")


async def _flag(db: AsyncSession, reason: str, request: Request, fid: str | None = None) -> None:
    """Security feed. Whether a reason counts toward an IP block is decided by
    TRIP_REASONS in maze.py; fingerprint reasons are not in it, so they never do."""
    from app.modules.admin.models import SecurityEvent

    ip = _ip(request)
    db.add(SecurityEvent(reason=reason, method=request.method, path=request.url.path[:512],
                         user_id=None, ip_address=ip[:64]))
    await write_audit(db, AuditEventType.honeypot_trigger,
                      {"reason": reason, "path": request.url.path, "ip": ip})
    await db.commit()
    if fid and reason in FP_REASONS:
        await _bump_suspicion(get_kv(), fid)


# --- fingerprint watch (per device, never per IP) ---------------------------------

def _suspicion_key(fid: str) -> str:
    return f"fp:suspect:{fid}"


async def _bump_suspicion(kv: KV, fid: str) -> None:
    await kv.incr(_suspicion_key(fid), get_settings().MAZE_WATCH_HOURS * 3600)


async def _suspicion_bonus(kv: KV, fid: str) -> int:
    raw = await kv.get(_suspicion_key(fid))
    return min(get_settings().FP_SUSPICION_MAX_EXTRA_BITS, int(raw or 0))


async def _note_weak_hints(kv: KV, verdict: fingerprint.Verdict, fid: str) -> None:
    """A single weak hint is not a refusal, but it still counts against this device."""
    if verdict.reasons and not verdict.flagged:
        await _bump_suspicion(kv, fid)


# --- secondary IP signal: many distinct escalating fingerprints -------------------

async def _track_escalation(kv: KV, ip: str, fid: str) -> None:
    s = get_settings()
    window = s.CHALLENGE_IP_ESCALATION_WINDOW_SECONDS
    # Count each escalating fingerprint once per window (single-use mark).
    if not await kv.mark(f"pow:esc:{ip}:{fid}", window):
        return
    n = await kv.incr(f"pow:esc-n:{ip}", window)
    if n >= s.CHALLENGE_IP_ESCALATION_FINGERPRINTS:
        await kv.put(f"pow:ip-esc:{ip}", "1", window)


@router.post("/challenge/pow")
async def challenge_pow(payload: PowRequest, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    s = get_settings()
    kv = get_kv()
    verdict = fingerprint.score(payload.fingerprint)
    fid = fingerprint.fingerprint_id(payload.fingerprint)
    if verdict.flagged:
        await _flag(db, _fingerprint_reason(verdict), request, fid)
        raise _refused()
    await _note_weak_hints(kv, verdict, fid)
    ip = _ip(request)
    fp_count = await kv.incr(f"issue:fp:{fid}", 60)
    ip_count = await kv.incr(f"issue:ip:{ip}", 60)
    if fp_count > s.CHALLENGE_FP_LIMIT_PER_MINUTE or ip_count > s.CHALLENGE_IP_LIMIT_PER_MINUTE:
        raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")
    # The climb is keyed on this device's rate. The IP's own count only gates the hard
    # limit above; it never adds bits.
    if fp_count >= s.CHALLENGE_POW_STEP:
        await _track_escalation(kv, ip, fid)
    bonus = await _suspicion_bonus(kv, fid)
    if await kv.get(f"pow:ip-esc:{ip}") is not None:
        bonus += s.CHALLENGE_IP_ESCALATION_BONUS_BITS
    bits = hashcash.difficulty_for(fp_count, bonus)
    seed = await hashcash.issue(kv, bits, ttl=s.CHALLENGE_TTL_SECONDS)
    return {"seed": seed, "bits": bits, "expires_in": s.CHALLENGE_TTL_SECONDS}


@router.post("/challenge")
async def challenge_issue(payload: ChallengeRequest, request: Request,
                          db: AsyncSession = Depends(get_db)) -> dict:
    s = get_settings()
    kv = get_kv()
    verdict = fingerprint.score(payload.fingerprint)
    fid = fingerprint.fingerprint_id(payload.fingerprint)
    if verdict.flagged:
        await _flag(db, _fingerprint_reason(verdict), request, fid)
        raise _refused()
    status = await hashcash.redeem(kv, payload.seed, payload.nonce, ttl=s.CHALLENGE_TTL_SECONDS)
    if status == "replay":
        await _flag(db, "maze_challenge_replay", request)
        raise _refused()
    if status != "ok":
        raise _refused()
    maze = core.new_maze(s.CHALLENGE_WIDTH, s.CHALLENGE_HEIGHT)
    challenge_id = uuid.uuid4().hex
    issued = core.now_ms()
    record = {"maze": maze.to_json(), "fid": fid, "created_ms": issued}
    await kv.put(f"challenge:{challenge_id}", json.dumps(record), ttl=s.CHALLENGE_TTL_SECONDS)
    return {
        "challenge_id": challenge_id,
        "width": s.CHALLENGE_WIDTH,
        "height": s.CHALLENGE_HEIGHT,
        "cell": core.CELL,
        "margin": core.MARGIN,
        "issued_at_ms": issued,
        "frame_interval_ms": s.CHALLENGE_SHIFT_MS,
        "expires_in": s.CHALLENGE_TTL_SECONDS,
    }


@router.get("/challenge/{challenge_id}/frame")
async def challenge_frame(challenge_id: str, request: Request) -> Response:
    s = get_settings()
    kv = get_kv()
    if not _ID.match(challenge_id):
        raise HTTPException(status_code=404, detail="Not found")
    count = await kv.incr(f"frame:{challenge_id}", 1)
    if count > s.CHALLENGE_FRAME_LIMIT_PER_SECOND:
        raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")
    raw = await kv.get(f"challenge:{challenge_id}")
    if raw is None:
        raise HTTPException(status_code=404, detail="Not found")
    record = json.loads(raw)
    maze = core.ServerMaze.from_json(record["maze"])
    step = core.step_for(record["created_ms"], core.now_ms(), s.CHALLENGE_SHIFT_MS)
    return Response(content=core.render_png(maze, step), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.post("/challenge/{challenge_id}/solve")
async def challenge_solve(challenge_id: str, payload: SolveRequest, request: Request,
                          db: AsyncSession = Depends(get_db)) -> dict:
    s = get_settings()
    kv = get_kv()
    if not _ID.match(challenge_id):
        raise _refused()
    raw = await kv.take(f"challenge:{challenge_id}")  # single-use: any attempt spends it
    if raw is None:
        if await kv.get(f"challenge-done:{challenge_id}") is not None:
            await _flag(db, "maze_challenge_replay", request)
        raise _refused()
    await kv.put(f"challenge-done:{challenge_id}", "1", ttl=s.CHALLENGE_TTL_SECONDS)
    record = json.loads(raw)
    fid = fingerprint.fingerprint_id(payload.fingerprint)
    verdict = fingerprint.score(payload.fingerprint)
    if fid != record["fid"] or verdict.flagged:
        await _flag(db, _fingerprint_reason(verdict), request, fid)
        raise _refused()
    movement_verdict = movement.score_movement(payload.telemetry)
    # Every solve is logged with its score so real sessions can calibrate the scorer.
    # The payload itself is not logged (it is pointer data about a person).
    movement_log.info(
        "movement_score challenge=%s calibrated=%s human=%s score=%.2f samples=%d reasons=%s",
        challenge_id, s.MOVEMENT_SCORING_CALIBRATED, movement_verdict.human,
        movement_verdict.score, len(payload.telemetry), ",".join(movement_verdict.reasons),
    )
    if not movement_verdict.human and s.MOVEMENT_SCORING_CALIBRATED:
        await _flag(db, "maze_telemetry_suspect", request, fid)
        raise _refused()
    maze = core.ServerMaze.from_json(record["maze"])
    moves = [(m.m, m.t) for m in payload.moves]
    if not core.route_valid(maze, moves, s.CHALLENGE_SHIFT_MS, s.CHALLENGE_TTL_SECONDS * 1000):
        raise _refused()
    return {
        "challenge_token": core.mint_token(challenge_id, fid, trust=core.TRUST_VISUAL),
        "fingerprint_id": fid,
        "expires_in": s.CHALLENGE_TOKEN_TTL_SECONDS,
    }


# --- accessible path ----------------------------------------------------------------

@router.post("/challenge/accessible")
async def accessible_issue(payload: ChallengeRequest, request: Request,
                           db: AsyncSession = Depends(get_db)) -> dict:
    s = get_settings()
    kv = get_kv()
    verdict = fingerprint.score(payload.fingerprint)
    fid = fingerprint.fingerprint_id(payload.fingerprint)
    if verdict.flagged:
        await _flag(db, _fingerprint_reason(verdict), request, fid)
        raise _refused()
    await _note_weak_hints(kv, verdict, fid)
    ip = _ip(request)
    fp_n = await kv.incr(f"acc:fp:{fid}", 60)
    ip_n = await kv.incr(f"acc:ip:{ip}", 60)
    if fp_n > s.ACCESSIBLE_FP_LIMIT_PER_MINUTE or ip_n > s.ACCESSIBLE_IP_LIMIT_PER_MINUTE:
        raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")
    status = await hashcash.redeem(kv, payload.seed, payload.nonce, ttl=s.CHALLENGE_TTL_SECONDS)
    if status == "replay":
        await _flag(db, "maze_challenge_replay", request)
        raise _refused()
    if status != "ok":
        raise _refused()
    questions = accessible.make_questions(s.ACCESSIBLE_QUESTIONS)
    challenge_id = uuid.uuid4().hex
    expires_ms = core.now_ms() + s.CHALLENGE_TTL_SECONDS * 1000
    record = {
        "q": [{"prompt": q.prompt, "answer": q.answer} for q in questions],
        "fid": fid, "attempts": 0, "exp_ms": expires_ms,
    }
    await kv.put(f"accessible:{challenge_id}", json.dumps(record), ttl=s.CHALLENGE_TTL_SECONDS)
    return {
        "challenge_id": challenge_id,
        "questions": [{"prompt": q.prompt} for q in questions],
        "max_attempts": s.ACCESSIBLE_MAX_ATTEMPTS,
        "expires_in": s.CHALLENGE_TTL_SECONDS,
    }


def _trust_fail(reason: str, fid: str | None, challenge_id: str) -> None:
    """Every failed accessible attempt lands in the trust log, next to the passes, so the
    two can be read side by side (result=pass / result=fail)."""
    trust_log.info("trust_tier=%s result=fail reason=%s fingerprint=%s challenge=%s",
                   core.TRUST_ACCESSIBLE, reason, fid or "-", challenge_id)


@router.post("/challenge/accessible/{challenge_id}/answer")
async def accessible_answer(challenge_id: str, payload: AccessibleAnswers, request: Request,
                            db: AsyncSession = Depends(get_db)) -> dict:
    s = get_settings()
    kv = get_kv()
    if not _ID.match(challenge_id):
        raise _refused()
    raw = await kv.take(f"accessible:{challenge_id}")  # serialized: one attempt at a time
    if raw is None:
        if await kv.get(f"challenge-done:{challenge_id}") is not None:
            _trust_fail("replayed", None, challenge_id)
            await _flag(db, "maze_challenge_replay", request)
        else:
            _trust_fail("missing_or_expired", None, challenge_id)
        raise _refused()
    record = json.loads(raw)
    fid = fingerprint.fingerprint_id(payload.fingerprint)
    verdict = fingerprint.score(payload.fingerprint)
    remaining_ms = record["exp_ms"] - core.now_ms()
    if fid != record["fid"] or verdict.flagged or remaining_ms <= 0:
        await kv.put(f"challenge-done:{challenge_id}", "1", ttl=s.CHALLENGE_TTL_SECONDS)
        if fid != record["fid"] or verdict.flagged:
            _trust_fail(_fingerprint_reason(verdict), fid, challenge_id)
            await _flag(db, _fingerprint_reason(verdict), request, fid)
        else:
            _trust_fail("expired", fid, challenge_id)
        raise _refused()
    if accessible.check(record["q"], payload.answers):
        await kv.put(f"challenge-done:{challenge_id}", "1", ttl=s.CHALLENGE_TTL_SECONDS)
        # Lower-trust pass: the session it opens is limited until a step-up (see
        # app/core/deps.py require_trusted_session). Logged with its own tag, and
        # recorded in the feed without counting toward any IP block.
        trust_log.info("trust_tier=%s result=pass fingerprint=%s challenge=%s",
                       core.TRUST_ACCESSIBLE, fid, challenge_id)
        await _flag(db, ACCESSIBLE_PASS_REASON, request)
        return {
            "challenge_token": core.mint_token(challenge_id, fid, trust=core.TRUST_ACCESSIBLE),
            "fingerprint_id": fid,
            "expires_in": s.CHALLENGE_TOKEN_TTL_SECONDS,
        }
    attempts = record["attempts"] + 1
    if attempts < s.ACCESSIBLE_MAX_ATTEMPTS:
        # Wrong, but attempts remain: put the challenge back with its remaining lifetime.
        record["attempts"] = attempts
        await kv.put(f"accessible:{challenge_id}", json.dumps(record),
                     ttl=max(1, remaining_ms // 1000))
        _trust_fail("wrong_answers", fid, challenge_id)
        raise HTTPException(status_code=403, detail="Some answers are not right. Try again.")
    # Last allowed attempt is spent: the challenge is gone for good.
    await kv.put(f"challenge-done:{challenge_id}", "1", ttl=s.CHALLENGE_TTL_SECONDS)
    _trust_fail("attempts_exhausted", fid, challenge_id)
    raise _refused()
