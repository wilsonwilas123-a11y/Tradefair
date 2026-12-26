"""The maze: decoy endpoints that waste an attacker's time and expose them.

Placement: the outermost ASGI layer (added after the request-signing
checker in ``app/main.py``). Decoy paths terminate here and never reach
routing, auth dependencies or the checker; every other request falls
through untouched, so legitimate traffic pays one dict lookup. An
outside proxy could serve static fakes, but only an in-app layer can
tarpit a specific caller progressively, tailor fakes per session, and
write trips into the admin security feed — hence inside, at the
server's front door.

Steps 1-2 — response fidelity + adaptive payloads (this module's current contract):
- Every decoy response carries 15–80 ms of uniform random jitter on top
  of the per-IP tarpit delay, so timing cannot fingerprint fake vs real.
- Decoy headers are never hand-written: each decoy names a real "twin"
  route, and the response headers (names, order, values — security
  headers, server-time, process-time, content-type…) are cloned from a
  live internal call to that twin through the full inner stack. Only
  the payload (and therefore Content-Length) differs. Twin-401 decoys
  clone status and body too, making them byte-identical to the real
  unauthenticated response. Clones are cached 60 s per twin.
- Decoys are exact (method, path) matches from a registry that tests
  prove disjoint from the real route table: a decoy can never shadow
  or alter a real endpoint.
- Data-decoy payloads regenerate per request (Step 2): fresh
  identifiers, drifting metrics and per-hit token material, so no two
  hits are byte-identical. Twin decoys are exempt by design -
  byte-identical to the live twin IS their fidelity property.

Honeytoken hits (decoys marked ``honey=True``) are written to the
admin security-event feed immediately AND auto-block the caller
(Step 3): the subject - a verified account (`user:<id>`) when the trip
rode a token, else the network fallback (`ip:<addr>`) for
unauthenticated scanners - is refused real routes from a persistent
`maze_blocks` row (one indexed lookup per real request, fail-open).
First trip auto-expires after 24h so a false positive self-heals; a
repeat trip after expiry (or after an admin unblock) escalates to
held-until-admin-unblocks, cleared via the admin surface. Decoys keep
responding to a blocked caller - only real routes refuse. Each caller's decoy
world is a seeded fake universe (Step 4): identities consistent per
caller, representations still varying per hit (Step 2);
security events alert to Telegram when configured (Step 5,
app/core/alerts.py); no non-honey decoy traffic ever blocks anyone.

Honest limit: the real app binary contains the real routes, so the
maze cannot hide them from a targeted attacker holding the app. It
misleads scanners/fuzzers/credential stuffers, slows them ~25x, and
detects intrusion via honeytokens. It complements the signing lock
and device attestation; it does not replace them.
"""

import asyncio
import base64
import gzip
import hashlib
import json
import logging
import random
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import select

from app.core import alerts
from app.core.config import get_settings
from app.core.security import ACCESS, decode_token
from app.core.time import utc_now

log = logging.getLogger("tradefair.maze")

# Tuning knobs (jitter/tarpit shape, clone TTL + timeout, first-block TTL)
# live in app/core/config.py as MAZE_* settings and are read at use time,
# so ops can retune without a code change. Defaults preserve the
# pre-Step-6 behaviour exactly (pinned by tests/test_maze_config.py).


_TWIN_LISTINGS = ("GET", "/api/v1/marketplace/listings")
_TWIN_ME = ("GET", "/api/v1/auth/me")


# Step 4 (fake universe): identities are seeded per caller-subject, so
# one caller's decoy world is internally consistent across hits - the
# same fake users/businesses/transactions every time - while different
# callers see different worlds. Representations still vary per hit
# (Step 2): volatile fields draw from the universe's own RNG stream,
# whose state advances on every hit, so no two hits serialize alike.
_NAMES = ("Chinedu Okafor", "Aisha Bello", "Tunde Adeyemi", "Funmi Eze", "Ibrahim Musa")
_BIZ_NAMES = ("Mama Put Ventures", "Adaeze Foods Ltd", "Kelechi Stores",
              "Northgate Outfits", "Bola Ventures", "Sahara Supplies")
_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)

#: Bound on remembered caller universes (oldest evicted first).
MAX_UNIVERSES = 512
_UNIVERSES: dict[str, "FakeUniverse"] = {}


class FakeUniverse:
    """One caller's consistent fake world (Step 4). `rng` is seeded
    from the subject key and advances per hit - it is the source of
    per-hit representation jitter; entity identities never change."""

    __slots__ = ("key", "rng", "users", "businesses", "txns")

    def __init__(self, key: str):
        self.key = key
        seed = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big")
        self.rng = random.Random(seed)
        rng = self.rng
        self.users = tuple({
            "id": str(uuid.UUID(int=rng.getrandbits(128))),
            "full_name": rng.choice(_NAMES),
            "email": f"user{rng.randint(100, 999)}@example.ng",
            "phone": f"+23480{rng.randint(10000000, 99999999)}",
            "role": rng.choice(["seller", "buyer", "admin"]),
            "balance_kobo": rng.randint(0, 5_000_000),
        } for _ in range(8))
        self.businesses = tuple(
            {"id": str(uuid.UUID(int=rng.getrandbits(128))), "name": name}
            for name in rng.sample(_BIZ_NAMES, 4))
        self.txns = tuple({
            "id": str(uuid.UUID(int=rng.getrandbits(128))),
            "amount_kobo": rng.randint(1_000, 900_000),
            "currency": "NGN",
            "status": rng.choice(["settled", "pending", "failed"]),
            "channel": rng.choice(["paystack", "bank_transfer"]),
        } for _ in range(8))


def _universe_for(key: str) -> FakeUniverse:
    universe = _UNIVERSES.get(key)
    if universe is not None:
        return universe
    universe = FakeUniverse(key)
    if len(_UNIVERSES) >= MAX_UNIVERSES:  # bound memory: evict oldest caller
        _UNIVERSES.pop(next(iter(_UNIVERSES)))
    _UNIVERSES[key] = universe
    return universe


def _users_page(universe: FakeUniverse) -> dict[str, Any]:
    rng = universe.rng
    items = [{**u, "is_active": True,
              "balance_kobo": max(0, u["balance_kobo"] + rng.randint(-2_000, 2_000))}
             for u in universe.users[:3]]
    return {"items": items, "total": 12847 + rng.randint(0, 40), "limit": 20, "offset": 0}


def _txns_page(universe: FakeUniverse) -> dict[str, Any]:
    rng = universe.rng
    items = [{**t, "amount_kobo": max(1, t["amount_kobo"] + rng.randint(-500, 500))}
             for t in universe.txns[:3]]
    return {"items": items, "total": 90210 + rng.randint(0, 120), "limit": 20, "offset": 0}


def _businesses_page(universe: FakeUniverse) -> dict[str, Any]:
    rng = universe.rng
    items = [{**b, "updated_at": (_EPOCH + timedelta(seconds=rng.randint(0, 31_536_000))).isoformat()}
             for b in universe.businesses]
    return {"items": items, "total": 7331 + rng.randint(0, 15), "limit": 20, "offset": 0}


# Step 2 (adaptive decoys): data-decoy payloads are regenerated per
# request through these named generators - the `make_body` callable on
# each Decoy is the swap point. Fresh identifiers, drifting metrics and
# per-hit token material mean no two hits serialize identically. Twin
# decoys deliberately keep cloning the live twin response instead:
# byte-identical to the real thing IS their fidelity property.
_PROCESS_START = time.monotonic()
_PROCESS_START_OFFSET = float(random.randint(86400 * 30, 86400 * 60))


def _metrics_body(universe: FakeUniverse) -> dict[str, Any]:
    return {
        # Float tail on a monotonic uptime: two hits can never serialize
        # the same, and the shape stays a believable metrics payload.
        "uptime_s": round(_PROCESS_START_OFFSET + (time.monotonic() - _PROCESS_START), 2),
        "requests_per_min": random.randint(380, 460),
        "error_rate": round(random.uniform(0.001, 0.004), 3),
    }


def _export_processing_body(universe: FakeUniverse) -> dict[str, Any]:
    return {"export_id": str(uuid.uuid4()), "status": "processing"}


def _admin_login_body(universe: FakeUniverse) -> dict[str, Any]:
    """A fresh fake admin token per hit: real header/payload shape,
    per-hit jti/iat and a right-sized random signature segment, so a
    scanner replaying the 'token' never reuses yesterday's."""
    now = int(time.time())

    def seg(obj: dict[str, Any]) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    header = {"alg": "RS256", "typ": "JWT"}
    payload = {"sub": "admin-001", "role": "admin", "iat": now,
               "exp": now + 3600, "jti": uuid.uuid4().hex}
    signature = base64.urlsafe_b64encode(secrets.token_bytes(256)).rstrip(b"=").decode()
    return {"access_token": f"{seg(header)}.{seg(payload)}.{signature}",
            "token_type": "bearer", "expires_in": 3600, "role": "admin"}


def _users_export_body(universe: FakeUniverse) -> dict[str, Any]:
    return {"download_url": f"https://api.tradefair.ng/exports/{uuid.uuid4()}.csv",
            "expires_in": random.randint(240, 420)}


@dataclass(frozen=True)
class Decoy:
    method: str
    path: str
    twin: tuple[str, str]  # real route whose response headers are cloned
    kind: str  # "data" (fake payload, twin status/headers) | "twin" (clone everything)
    make_body: Callable[[FakeUniverse], dict[str, Any]] | None = None  # receives the caller universe (Step 4)
    honey: bool = False  # tripwire: touching it is recorded in the security feed


DECOYS: dict[tuple[str, str], Decoy] = {
    (d.method, d.path): d
    for d in [
        Decoy("GET", "/api/v1/admin/users", _TWIN_LISTINGS, "data", _users_page),
        Decoy("GET", "/api/v1/admin/transactions", _TWIN_LISTINGS, "data", _txns_page),
        Decoy("GET", "/api/v1/billing/admin/payouts", _TWIN_LISTINGS, "data", _txns_page),
        Decoy("GET", "/api/v1/admin/businesses", _TWIN_LISTINGS, "data", _businesses_page),
        Decoy("GET", "/api/v1/internal/metrics", _TWIN_LISTINGS, "data", _metrics_body),
        Decoy("GET", "/api/v1/auth/me/export", _TWIN_LISTINGS, "data",
              _export_processing_body),
        Decoy("POST", "/api/v1/auth/admin/login", _TWIN_LISTINGS, "data",
              _admin_login_body, honey=True),
        Decoy("GET", "/api/v1/users/export", _TWIN_LISTINGS, "data",
              _users_export_body, honey=True),
        Decoy("GET", "/api/v1/admin/config", _TWIN_ME, "twin"),
        Decoy("GET", "/api/v1/auth/admin/sessions", _TWIN_ME, "twin"),
        Decoy("GET", "/api/v1/payments/admin/payouts", _TWIN_ME, "twin"),
        Decoy("GET", "/api/v1/internal/users", _TWIN_ME, "twin"),
    ]
}

# (status, headers, body) cloned from a twin, cached briefly per twin so
# decoy hits don't each pay a sub-request (or burn rate-limit budget).
_CLONE_CACHE: dict[tuple[str, str], tuple[float, int, list[tuple[bytes, bytes]], bytes]] = {}


async def _call_inner(app: Any, method: str, path: str) -> tuple[int, list[tuple[bytes, bytes]], bytes] | None:
    """One internal ASGI call to a real twin route through the inner stack."""
    messages: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": b""}

    async def send(message: dict) -> None:
        messages.append(message)

    scope = {
        "type": "http", "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        # Match what a real client sends, so the clone captures the same
        # header set (content-encoding/vary from GZipMiddleware) a real
        # response would carry.
        "headers": [(b"accept-encoding", b"gzip")],
        "client": ("127.0.0.1", 0), "server": ("internal", 80),
    }
    try:
        await asyncio.wait_for(app(scope, receive, send),
                           timeout=get_settings().MAZE_CLONE_TIMEOUT_SECONDS)
    except Exception:  # noqa: BLE001 - cloning must never break the decoy response
        return None
    start = next((m for m in messages if m["type"] == "http.response.start"), None)
    if start is None:
        return None
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return int(start["status"]), list(start.get("headers") or []), body


async def _clone_twin(app: Any, twin: tuple[str, str]) -> tuple[int, list[tuple[bytes, bytes]], bytes] | None:
    cached = _CLONE_CACHE.get(twin)
    now = time.monotonic()
    if cached is not None and cached[0] > now:
        return cached[1], cached[2], cached[3]
    cloned = await _call_inner(app, twin[0], twin[1])
    if cloned is not None:
        _CLONE_CACHE[twin] = (now + get_settings().MAZE_CLONE_TTL_SECONDS,
                            cloned[0], cloned[1], cloned[2])
    return cloned


def _with_content_length(headers: list[tuple[bytes, bytes]], length: int) -> list[tuple[bytes, bytes]]:
    """Cloned headers with Content-Length corrected to the swapped payload,
    preserving the original header order and every other value verbatim."""
    out: list[tuple[bytes, bytes]] = []
    placed = False
    for name, value in headers:
        if name.lower() == b"content-length":
            if not placed:
                out.append((name, str(length).encode()))
                placed = True
            continue
        out.append((name, value))
    if not placed:
        out.append((b"content-length", str(length).encode()))
    return out


def _aware(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; domain code speaks aware UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _bearer_subject(scope: dict) -> str | None:
    """Verified account id from the bearer access token, or None.

    Mirrors app/core/behavioral.py: an unverified or non-access token
    attributes the request to nobody - route auth refuses it anyway,
    and a forged `sub` must never frame an account."""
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


def _request_subjects(scope: dict, ip: str) -> list[tuple[str, str, str | None]]:
    """Block-subject candidates for this request, strongest first:
    (kind, key, user_id). The verified account when a valid token rides
    along - the padlock binds devices per session and sessions rotate
    at every login, so the account is the stable session/device
    identity an edge layer can hold a repeat offender to. The
    `ip:<addr>` fallback always joins enforcement matching (a block
    from an unauthenticated trip still catches that caller's later
    authenticated requests from the same network), but a block is only
    ever CREATED for the strongest subject present - an authenticated
    trip never punishes the caller's whole network."""
    subjects: list[tuple[str, str, str | None]] = []
    sub = _bearer_subject(scope)
    if sub:
        subjects.append(("user", f"user:{sub}", sub))
    subjects.append(("ip", f"ip:{ip}", None))
    return subjects


def _is_active(block: Any, now: datetime) -> bool:
    return block.unblocked_at is None and (
        block.expires_at is None or _aware(block.expires_at) > now)


async def _apply_block(
    db: Any, *, kind: str, key: str, user_id: str | None, path: str
) -> "MazeBlock | None":
    """One honeytoken trip -> block policy (Step 3), in the caller's
    session: an already-active block just counts the trip (its expiry
    never moves, so a shared-network accident cannot roll forever); a
    prior episode that expired or was admin-unblocked escalates to
    held-until-unblocked; otherwise a fresh 24h block. Returns the
    created block (None when an active block just counted the trip)
    so the caller can alert on episodes, not on every touch."""
    from app.modules.admin.models import MazeBlock

    now = utc_now()
    rows = (await db.scalars(
        select(MazeBlock).where(MazeBlock.subject_key == key)
        .order_by(MazeBlock.created_at.desc()))).all()
    active = next((b for b in rows if _is_active(b, now)), None)
    if active is not None:
        active.trip_count += 1
        active.trip_path = path
        await db.commit()
        return None
    escalated = bool(rows)  # any prior episode: expired or admin-cleared
    block = MazeBlock(
        subject_key=key, subject_kind=kind, user_id=user_id, trip_path=path,
        trip_count=1, escalated=escalated,
        expires_at=None if escalated else now + timedelta(hours=get_settings().MAZE_FIRST_BLOCK_HOURS))
    db.add(block)
    await db.commit()
    log.warning("maze auto-block created: subject=%s escalated=%s", key, escalated)
    return block


async def _record_trip(scope: dict, decoy: Decoy, ip: str) -> None:
    """Honeytoken hit -> admin security feed + auto-block (Step 3).
    Best-effort throughout, mirroring the signing checker's `_flag`:
    a failed insert never changes the decoy response."""
    log.warning("maze honeytoken trip: method=%s path=%s ip=%s", decoy.method, decoy.path, ip)
    try:
        from app.db.session import AsyncSessionLocal
        from app.modules.admin.models import SecurityEvent

        app = scope.get("app")
        factory = getattr(getattr(app, "state", None), "session_factory", None) or AsyncSessionLocal
        kind, key, user_id = _request_subjects(scope, ip)[0]
        block_fields: dict[str, Any] | None = None
        async with factory() as db:
            db.add(SecurityEvent(
                reason="maze_honeytoken", method=decoy.method, path=decoy.path,
                user_id=user_id, ip_address=ip,
            ))
            await db.commit()
            block = await _apply_block(db, kind=kind, key=key, user_id=user_id, path=decoy.path)
            if block is not None:
                # Copy scalars while the session is open (detached objects
                # must not be touched on the way out).
                block_fields = {
                    "subject": block.subject_key, "subject_kind": block.subject_kind,
                    "escalated": str(block.escalated).lower(),
                    "expires": ("until admin unblocks" if block.expires_at is None
                                else _aware(block.expires_at).isoformat()),
                    "trip_path": block.trip_path,
                }
        # Step 5 operator alerts: best-effort inside alerts.py and a no-op
        # unless Telegram is configured.
        await alerts.alert_event(
            "maze_honeytoken", path=f"{decoy.method} {decoy.path}",
            subject=key, user_id=user_id, ip=ip)
        if block_fields is not None:
            await alerts.alert_event("maze_block", **block_fields)
    except Exception as exc:  # noqa: BLE001 - recording must never break the response
        log.warning("maze trip recording failed: %s", exc)


async def _blocked_now(scope: dict, ip: str) -> bool:
    """True when any subject candidate has a live auto-block. Fail-open:
    enforcement trouble degrades to plain passthrough - the maze must
    never take the real app down with it."""
    try:
        from app.db.session import AsyncSessionLocal
        from app.modules.admin.models import MazeBlock

        subjects = _request_subjects(scope, ip)
        app = scope.get("app")
        factory = getattr(getattr(app, "state", None), "session_factory", None) or AsyncSessionLocal
        now = utc_now()
        async with factory() as db:
            rows = (await db.scalars(select(MazeBlock).where(
                MazeBlock.subject_key.in_([key for _, key, _ in subjects])))).all()
        return any(_is_active(b, now) for b in rows)
    except Exception as exc:  # noqa: BLE001 - fail open, see docstring
        log.warning("maze block check failed (failing open): %s", exc)
        return False


def _decoy_delay(hits: int) -> float:
    """Tarpit (grows with this caller's decoy hits, capped) + uniform
    15–80 ms jitter so no timing signature separates fake from real."""
    settings = get_settings()
    lo, hi = sorted((settings.MAZE_JITTER_MIN_SECONDS, settings.MAZE_JITTER_MAX_SECONDS))
    return (min(settings.MAZE_TARPIT_PER_HIT_SECONDS * hits,
                settings.MAZE_TARPIT_MAX_SECONDS)
            + random.uniform(lo, hi))


#: Per-caller decoy-hit counters driving the tarpit. Module-level (one
#: middleware instance exists) so tests can reset between scenarios.
_HITS: dict[str, int] = {}


def reset_maze_state() -> None:
    """Clear tarpit counters and fake universes. For tests."""
    _HITS.clear()
    _UNIVERSES.clear()


class MazeMiddleware:
    """Outermost layer: terminates decoy paths with cloned-from-real
    responses after jitter + tarpit delay; passes everything else on."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not get_settings().MAZE_ENABLED:
            await self.app(scope, receive, send)
            return
        decoy = DECOYS.get((scope.get("method", "GET"), scope.get("path", "")))
        if decoy is None:
            # Real route: a live auto-block refuses it here, before any
            # inner layer spends anything. Decoy paths never reach this
            # branch, so a blocked caller keeps receiving maze - never
            # real data, and never a signal that the maze noticed.
            if scope.get("path", "").startswith("/api/v1/"):
                client = scope.get("client") or ("unknown", 0)
                if await _blocked_now(scope, str(client[0])):
                    body = b'{"detail":"Forbidden"}'
                    await send({"type": "http.response.start", "status": 403,
                                "headers": [(b"content-type", b"application/json"),
                                            (b"content-length", str(len(body)).encode())]})
                    await send({"type": "http.response.body", "body": body})
                    return
            await self.app(scope, receive, send)
            return

        client = scope.get("client") or ("unknown", 0)
        ip = str(client[0])
        hits = _HITS[ip] = _HITS.get(ip, 0) + 1

        # The caller's fake universe (Step 4): seeded by strongest
        # subject (account, else network) so decoy identities are stable
        # per caller while representations jitter per hit.
        universe = _universe_for(_request_subjects(scope, ip)[0][1])

        if decoy.honey:
            await _record_trip(scope, decoy, ip)

        # Jitter masks timing fingerprints; the tarpit makes repeat
        # probing progressively expensive for this caller only.
        await asyncio.sleep(_decoy_delay(hits))

        cloned = await _clone_twin(self.app, decoy.twin)
        if cloned is None:  # twin unreachable: minimal but valid fallback
            body = b'{"detail":"Not Found"}' if decoy.kind == "twin" else json.dumps(
                decoy.make_body(universe) if decoy.make_body else {}).encode()
            headers = [(b"content-type", b"application/json"),
                       (b"content-length", str(len(body)).encode())]
            await send({"type": "http.response.start", "status": 404 if decoy.kind == "twin" else 200,
                        "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return

        status, headers, twin_body = cloned
        gzipped = any(name.lower() == b"content-encoding" and b"gzip" in value.lower()
                      for name, value in headers)
        if decoy.kind == "twin":
            body = twin_body  # already framed exactly as the twin framed it
        else:
            body = json.dumps(decoy.make_body(universe) if decoy.make_body else {}).encode()
            if gzipped:
                body = gzip.compress(body)
        if gzipped:
            # Mirror the real GZip framing: streamed, no Content-Length.
            final_headers = [(n, v) for n, v in headers if n.lower() != b"content-length"]
        else:
            final_headers = _with_content_length(headers, len(body))
        await send({"type": "http.response.start", "status": status, "headers": final_headers})
        await send({"type": "http.response.body", "body": body})
