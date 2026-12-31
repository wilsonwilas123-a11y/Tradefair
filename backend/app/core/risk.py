"""Unified per-account risk score — the plumbing later stages build on.

There is no separate risk database: the signals ARE the admin security
feed (`SecurityEvent` rows), which already records every trip this
platform detects (signing failures, maze honeytokens, AI output-filter
hits, injection fingerprints). The score is a weighted count of an
account's recent signals, computed at decision time:

* **24-hour rolling window** — old behaviour decays on its own; no
  timers, no background jobs, and a quiet month fully rehabilitates.
* **Weights per reason** (`WEIGHTS`): a fingerprint-matched injection
  attempt is worth 20, a model answer that actually leaked (and was
  filtered) 35, a confirmed scraping episode (behavioral.py) 50.
  New detectors (maze blocks next) add their reason here and
  immediately join the same score — that is the point of keeping one
  store.
* **Decisions are three-staged**: allow → degraded (step-up) → block.
  Callers map the decision to their surface: the AI chat degrades to
  public-only context at step-up and refuses at block; other routes
  consult the same function as they adopt it.

Recording is best-effort (a failed insert never changes the response,
mirroring the signing checker's `_flag` and the maze's trip log): the
feed gaps are acceptable, a broken request path is not.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.modules.admin.models import SecurityEvent

log = logging.getLogger("tradefair.risk")

#: Points per signal, by feed reason. Only reasons listed here score.
WEIGHTS: dict[str, int] = {
    "ai_injection_attempt": 20,
    "ai_output_filtered": 35,
    # One confirmed enumeration episode (behavioral.py) is worth an
    # immediate step-up; a second inside the window blocks.
    "behavioral_scraping": 50,
    # Sensitive write signed with no motion claim (or an unparseable one).
    # Absence-of-evidence is weak — a quarter of an injection fingerprint —
    # but it accrues per op: ~10 headless sensitive writes inside the window
    # step the account up, while a phone whose sensor capture fails accrues
    # slowly (and today only ever degrades AI assistance).
    "motion_absent": 5,
    "motion_malformed": 5,
    # Bootstrap attempt with no PoW claim while PoW is in optional mode:
    # a client that never implemented the solver. Weak per attempt.
    "pow_absent": 5,
    # PoW claim presented but invalid/expired/replayed: refused either way.
    "pow_failed": 10,
    # Motion v2 spectral bucket 2 (strongly periodic/mechanical): weak —
    # car mounts and engine vibration are legitimate commerce.
    "motion_periodic": 5,
    # Device claim present but unparseable: telemetry-grade suspicion.
    "device_malformed": 5,
    # Exactly one strong on-device compromise signal (emulator model,
    # hook trace, debugger, tampered toString): weak, proceeds.
    "device_signal": 5,
    # >= 2 strong signals: sensitive writes are refused outright, and the
    # signal carries real weight toward PDP decisions elsewhere.
    "device_strong_signals": 20,
    # Failed device-attestation attempt (bad verdict, wrong identity, or a
    # gated action presented without a grant): probing the attestation
    # layer accrues real weight on top of the tarpit delay.
    "attestation_failed": 10,
    # Maze intrusion traps: touching a honeytoken or signed honey export link
    # immediately moves the account to block-tier risk; scanner exploit probes
    # accrue rapidly toward block.
    "maze_honeytoken": 100,
    "maze_export_trap": 100,
    "maze_scanner_probe": 35,
}

#: Rolling window the score looks back over.
WINDOW = timedelta(hours=24)

STEP_UP_AT = 50
BLOCK_AT = 100


async def record_risk_signal(
    db: AsyncSession,
    *,
    reason: str,
    user_id: str | None,
    method: str = "POST",
    path: str = "",
    ip_address: str = "",
) -> None:
    """Append one signal to the feed. Best-effort: never raises."""
    try:
        db.add(SecurityEvent(
            reason=reason, method=method, path=path,
            user_id=user_id, ip_address=ip_address))
        await db.commit()
    except Exception as exc:  # noqa: BLE001 - logging must never break the request
        await db.rollback()
        log.warning("risk signal recording failed (%s): %s", reason, exc)


async def risk_score(db: AsyncSession, user_id: str | None) -> int:
    """Weighted count of this account's signals inside the window."""
    if not user_id:
        return 0
    cutoff = utc_now() - WINDOW
    rows = (
        await db.execute(
            select(SecurityEvent.reason, func.count(SecurityEvent.id))
            .where(
                SecurityEvent.user_id == user_id,
                SecurityEvent.created_at >= cutoff,
                SecurityEvent.reason.in_(WEIGHTS),
            )
            .group_by(SecurityEvent.reason)
        )
    ).all()
    return sum(WEIGHTS[reason] * count for reason, count in rows)


def risk_decision(score: int) -> str:
    """Pure threshold mapping: ``allow`` | ``step_up`` | ``block``."""
    if score >= BLOCK_AT:
        return "block"
    if score >= STEP_UP_AT:
        return "step_up"
    return "allow"


async def evaluate_risk(db: AsyncSession, user_id: str | None) -> tuple[int, str]:
    """(score, decision) for one account, now."""
    score = await risk_score(db, user_id)
    return score, risk_decision(score)
