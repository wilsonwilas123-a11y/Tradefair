"""Behavioral detection v1: valid-credential scraping.

Every request in a scrape is individually legitimate - valid token,
well-formed path - so per-request controls (auth, signing, rate limits
keyed on volume alone) see nothing wrong. The abuse is in the *pattern*:
one account enumerating resource after resource it cannot see.

Detector: per authenticated account, count DISTINCT `/api/v1/` GET paths
that answered 404 inside a rolling window. Twenty distinct unseen
resources in a minute is enumeration, not browsing - shoppers who
mistype hit one or two 404s, and a client polling one deleted resource
repeats a single path, which the distinct counter ignores by design.
Crossing the line records a `behavioral_scraping` signal in the unified
risk feed (weight 50 in app/core/risk.py: one flag = step-up, two
inside 24h = block, on every surface that consults the score).

Flag-only by design: this middleware never alters, delays or blocks a
response. Enforcement stays with the risk decision (the AI assistant
today) and route-level adoption is a later, deliberate step - detection
ships with no false-positive lockout path. Harvesting *visible*
resources at velocity (all 200s) is a deliberate non-goal for v1:
velocity alone punishes keen shoppers, while the 404-probing signature
is near-zero false-positive.

State is in-memory per process (probe rings + flag cooldowns), the same
trade-off the maze tarpit makes; the durable record is the feed row.
"""

from __future__ import annotations

import logging
import time
from collections import OrderedDict, deque
from typing import Any, Deque

from app.core.alerts import alert_event
from app.core.risk import record_risk_signal
from app.core.security import ACCESS, decode_token
from app.core.security_middleware import get_client_ip_from_scope, normalize_path

log = logging.getLogger("tradefair.behavioral")

#: Distinct 404 paths inside the window that marks enumeration.
DISTINCT_404_THRESHOLD = 20
#: Rolling window (seconds) the distinct paths must fall inside.
WINDOW_SECONDS = 60.0
#: After a flag, suppress re-flagging this account for this long - the
#: feed gets one signal per episode, not one per request.
COOLDOWN_SECONDS = 600.0

REASON = "behavioral_scraping"

MAX_TRACKED_USERS = 8192

# user_id -> ring of (monotonic_ts, path) probes still inside the window.
_PROBES: OrderedDict[str, Deque[tuple[float, str]]] = OrderedDict()
# user_id -> monotonic_ts of the last flag (cooldown bookkeeping).
_FLAGGED_AT: OrderedDict[str, float] = OrderedDict()


def reset_behavioral_state() -> None:
    """Test hook: forget every account's probe history and cooldown."""
    _PROBES.clear()
    _FLAGGED_AT.clear()


def observe_probe(user_id: str, path: str, *, now: float | None = None) -> bool:
    """Record one authenticated 404 probe; True iff this probe crosses
    the flag line (the caller then records the risk signal).

    Distinct paths are counted, so re-hitting one resource never
    accumulates towards the threshold; stale probes fall out of the
    rolling window as time passes.
    """
    ts = time.monotonic() if now is None else now
    probes = _PROBES.get(user_id)
    if probes is None:
        if len(_PROBES) >= MAX_TRACKED_USERS:
            _PROBES.popitem(last=False)
        probes = deque()
        _PROBES[user_id] = probes
    else:
        _PROBES.move_to_end(user_id)
    probes.append((ts, path))
    cutoff = ts - WINDOW_SECONDS
    while probes and probes[0][0] < cutoff:
        probes.popleft()
    if len({p for _, p in probes}) < DISTINCT_404_THRESHOLD:
        return False
    last = _FLAGGED_AT.get(user_id)
    if last is not None and ts - last < COOLDOWN_SECONDS:
        return False
    if len(_FLAGGED_AT) >= MAX_TRACKED_USERS:
        _FLAGGED_AT.popitem(last=False)
    _FLAGGED_AT[user_id] = ts
    _FLAGGED_AT.move_to_end(user_id)
    # The episode is flagged; start the ring fresh for the next one.
    _PROBES.pop(user_id, None)
    return True


def _verified_subject(scope: dict) -> str | None:
    """The account id of the bearer access token, verified - or None.

    Mirrors the rate limiter's per-account key extraction: an unverified
    or non-access token attributes probes to nobody (route auth will
    refuse it anyway), so a forged `sub` can never frame an account.
    """
    auth = ""
    for key, value in scope.get("headers") or []:
        if key == b"authorization":
            auth = value.decode("latin-1")
            break
    if not auth.lower().startswith("bearer "):
        return None
    try:
        claims = decode_token(auth[7:].strip())
    except Exception:  # noqa: BLE001 - any decode failure means unattributed
        return None
    if claims.get("type") != ACCESS:
        return None
    subject = claims.get("sub")
    return str(subject) if subject else None


async def _record(scope: dict, user_id: str, method: str, path: str, ip: str) -> None:
    """Append the flag to the risk feed (best-effort inside
    record_risk_signal); middleware session handle mirrors the maze's."""
    from app.db.session import AsyncSessionLocal

    app = scope.get("app")
    factory = getattr(getattr(app, "state", None), "session_factory", None) or AsyncSessionLocal
    async with factory() as db:
        await record_risk_signal(
            db, reason=REASON, user_id=user_id,
            method=method, path=path, ip_address=ip)


class BehavioralMiddleware:
    """Observer for authenticated 404 enumeration. Installed inside the
    maze (added before it), so decoy responses the maze serves itself
    never reach this layer and cannot pollute a real account's history.
    Never blocks, delays (beyond the one flagging insert) or rewrites a
    response; any failure degrades to silence."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        method = str(scope.get("method", "GET")).upper()
        path = normalize_path(str(scope.get("path", "")))
        if method != "GET" or not path.startswith("/api/v1/"):
            await self.app(scope, receive, send)
            return

        async def _send(message: dict) -> None:
            if message.get("type") == "http.response.start" and message.get("status") == 404:
                await self._maybe_flag(scope, method, path)
            await send(message)

        await self.app(scope, receive, _send)

    async def _maybe_flag(self, scope: dict, method: str, path: str) -> None:
        try:
            user_id = _verified_subject(scope)
            if user_id is None:
                return
            if not observe_probe(user_id, path):
                return
            ip = get_client_ip_from_scope(scope)
            log.warning(
                "behavioral scraping flagged: user=%s path=%s ip=%s",
                user_id, path, ip)
            await _record(scope, user_id, method, path, ip)
            await alert_event(
                "behavioral_scraping", user_id=user_id, path=path, ip=ip)
        except Exception as exc:  # noqa: BLE001 - detection must never break a response
            log.warning("behavioral detection failed: %s", exc)
