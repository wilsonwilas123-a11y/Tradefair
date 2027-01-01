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

Attribution (this revision): an account is blocked on its first honeytoken
trip. A bare network address is blocked only after MAZE_IP_BLOCK_THRESHOLD
trips, because one carrier-grade NAT address can hold many people. Decoys
that return account data require a bearer token; anonymous callers get the
same 401 the real protected routes give. The login decoy mints canary tokens:
their signature is recomputable by the server, so a canary presented to the
real API is recorded as a trip. Callers who have tripped are watched: their
later API requests are recorded in the security feed (never refused), so an
attacker who leaves the maze stays traceable.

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
import hmac
import json
import logging
import random
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import func, or_, select
from starlette.requests import Request

from app.core import alerts
from app.core.config import get_settings
from app.core.security import ACCESS, decode_token
from app.core.security_middleware import get_client_ip
from app.core.audit_crypto import AuditEventType
from app.core.audit_log import write_audit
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
    """A fresh fake admin token per hit: real header/payload shape and a
    per-hit jti/iat, with a right-sized signature segment that is a canary."""
    now = int(time.time())

    def seg(obj: dict[str, Any]) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    header = {"alg": "RS256", "typ": "JWT"}
    payload = {"sub": "admin-001", "role": "admin", "iat": now,
               "exp": now + 3600, "jti": uuid.uuid4().hex}
    # Canary: the signature is recomputable by the server (see _canary_signature),
    # so any later use of this token against the real API is recognised as a trip.
    signing_input = f"{seg(header)}.{seg(payload)}"
    signature = _canary_signature(signing_input.encode())
    return {"access_token": f"{signing_input}.{signature}",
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
    # Account data: anonymous callers get the twin's 401 (what the real protected route gives).
    needs_auth: bool = False


DECOYS: dict[tuple[str, str], Decoy] = {
    (d.method, d.path): d
    for d in [
        Decoy("GET", "/api/v1/admin/users", _TWIN_LISTINGS, "data", _users_page, needs_auth=True),
        Decoy("GET", "/api/v1/admin/transactions", _TWIN_LISTINGS, "data", _txns_page, needs_auth=True),
        Decoy("GET", "/api/v1/billing/admin/payouts", _TWIN_LISTINGS, "data", _txns_page, needs_auth=True),
        Decoy("GET", "/api/v1/admin/businesses", _TWIN_LISTINGS, "data", _businesses_page, needs_auth=True),
        Decoy("GET", "/api/v1/internal/metrics", _TWIN_LISTINGS, "data", _metrics_body, needs_auth=True),
        Decoy("GET", "/api/v1/auth/me/export", _TWIN_LISTINGS, "data",
              _export_processing_body, needs_auth=True),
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


def _bearer_token(scope: dict) -> str | None:
    """The bearer credential on the request, or None."""
    for key, value in scope.get("headers") or []:
        if key == b"authorization":
            auth = value.decode("latin-1")
            if auth.lower().startswith("bearer "):
                return auth[7:].strip() or None
            return None
    return None


def _client_ip(scope: dict) -> str:
    """The caller's network address as the rest of the app sees it: the same
    proxy-aware rule as the rate limiter (see get_client_ip)."""
    try:
        return get_client_ip(Request(scope))
    except Exception:  # noqa: BLE001 - fall back to the raw peer address
        client = scope.get("client") or ("unknown", 0)
        return str(client[0])


def _bearer_subject(scope: dict) -> str | None:
    """Verified account id from the bearer access token, or None.

    Mirrors app/core/behavioral.py: an unverified or non-access token
    attributes the request to nobody - route auth refuses it anyway,
    and a forged `sub` must never frame an account."""
    token = _bearer_token(scope)
    if not token:
        return None
    try:
        claims = decode_token(token)
    except Exception:  # noqa: BLE001 - any decode failure means unattributed
        return None
    if claims.get("type") != ACCESS:
        return None
    subject = claims.get("sub")
    return str(subject) if subject else None


_CANARY_LABEL = b"tradefair-maze-canary-v1"


def _canary_signature(signing_input: bytes) -> str:
    """256 bytes of keyed, random-looking signature (the size of an RS256 one),
    derived from the server secret so the server can recompute it."""
    key = hmac.new(get_settings().SECRET_KEY.encode(), _CANARY_LABEL, hashlib.sha256).digest()
    raw = b"".join(
        hmac.new(key, signing_input + bytes([block]), hashlib.sha512).digest() for block in range(4))
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _is_canary_token(token: str) -> bool:
    """True when the token is one the login decoy minted."""
    parts = token.split(".")
    if len(parts) != 3:
        return False
    expected = _canary_signature(f"{parts[0]}.{parts[1]}".encode())
    return hmac.compare_digest(expected, parts[2])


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


_PENDING_RECORDINGS: set["asyncio.Future[Any]"] = set()


async def _dispatch(recording: Any) -> None:
    """Run a recording (trip, watch, follow-up) off the response path.

    Production: scheduled in the background, so the response to the caller is
    decided and sent without waiting on the database. Tests (and the fallback
    setting) run it inline so assertions can read the security feed directly."""
    if get_settings().MAZE_RECORD_IN_BACKGROUND:
        task = asyncio.ensure_future(recording)
        _PENDING_RECORDINGS.add(task)
        task.add_done_callback(_PENDING_RECORDINGS.discard)
    else:
        await recording


async def drain_recordings() -> None:
    """Wait for background recordings to finish (tests and orderly shutdown)."""
    if _PENDING_RECORDINGS:
        await asyncio.gather(*list(_PENDING_RECORDINGS), return_exceptions=True)


#: Security-feed reasons that count as a trip (tripwire, not ordinary traffic).
# Only reasons with no legitimate-user false positives count toward an IP block:
# a decoy credential, a planted canary, or a replayed challenge. Fingerprint flags
# (maze_fingerprint_flagged / _weak) and rejected telemetry are recorded for review
# and feed the per-DEVICE suspicion score (raising that device's PoW difficulty).
# They never block or watch a network address, so a shared NAT is never punished for
# one bot-looking device behind it.
# DECISION (confirmed): these three reasons keep the IP-block threshold of 3
# (MAZE_IP_BLOCK_THRESHOLD, counted over 24 h). They are NOT folded into the
# 50-distinct-account rule that governs heuristic signals.
#
# Why a low threshold is safe for them:
#   * maze_honeytoken / maze_canary_token: a decoy path or planted credential is one no
#     normal client reaches. Touching it means probing, not browsing.
#   * maze_challenge_replay: an attempt to reuse a spent solve or a spent PoW seed.
#
# Known narrow exception for replay (documented, not hidden): a non-page client that
# resends a solve after losing the response will be counted. The shipped challenge page
# never resends a solve or a seed on its own, so the path needs a custom client. If such
# a client shows up in the feed, move replay to the per-device score rather than
# raising the threshold.
#
# Heuristic and score-based signals (fingerprint flags, weak hints, rejected telemetry)
# are NOT listed here. They raise a device's PoW difficulty and never block an address
# on their own. Their only IP-level effect is the Layer 5 rule (50+ distinct accounts
# failing from one address in the window), which is about account spraying, not devices.
TRIP_REASONS = ("maze_honeytoken", "maze_canary_token", "maze_challenge_replay")
#: Watch decisions are cached this long per caller (keeps DB lookups off the hot path).
_WATCH_CACHE_SECONDS = 5.0
_WATCH_CACHE: dict[str, tuple[float, bool]] = {}


def _session_factory(scope: dict) -> Any:
    from app.db.session import AsyncSessionLocal

    app = scope.get("app")
    return getattr(getattr(app, "state", None), "session_factory", None) or AsyncSessionLocal


async def _record_trip(scope: dict, *, method: str, path: str, ip: str, reason: str) -> None:
    """Tripwire hit -> admin security feed + block policy (Step 3).
    Best-effort throughout: a failed insert never changes the response.
    An account is blocked on its first trip; a bare network address only
    once it has tripped MAZE_IP_BLOCK_THRESHOLD times in 24h."""
    log.warning("maze trip: reason=%s method=%s path=%s ip=%s", reason, method, path, ip)
    try:
        from app.modules.admin.models import SecurityEvent

        kind, key, user_id = _request_subjects(scope, ip)[0]
        block_fields: dict[str, Any] | None = None
        async with _session_factory(scope)() as db:
            db.add(SecurityEvent(
                reason=reason, method=method, path=path,
                user_id=user_id, ip_address=ip,
            ))
            # Encrypted copy of the same trip (the plaintext feed above stays
            # for the admin list until it is retired).
            await write_audit(db, AuditEventType.honeypot_trigger, {
                "reason": reason, "method": method, "path": path,
                "ip": ip, "user_id": user_id,
                "at": utc_now().isoformat(),
            })
            await db.commit()
            # A new trip changes who is watched: drop cached decisions so the
            # caller's very next request sees it.
            _WATCH_CACHE.clear()
            block = None
            if kind == "user" or await _ip_trip_count(db, ip) >= get_settings().MAZE_IP_BLOCK_THRESHOLD:
                block = await _apply_block(db, kind=kind, key=key, user_id=user_id, path=path)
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
            "maze_honeytoken", path=f"{method} {path}", subject=key, user_id=user_id, ip=ip)
        if block_fields is not None:
            await alerts.alert_event("maze_block", **block_fields)
    except Exception as exc:  # noqa: BLE001 - recording must never break the response
        log.warning("maze trip recording failed: %s", exc)


async def _ip_trip_count(db: Any, ip: str) -> int:
    from app.modules.admin.models import SecurityEvent

    since = utc_now() - timedelta(hours=24)
    count = await db.scalar(select(func.count()).select_from(SecurityEvent).where(
        SecurityEvent.ip_address == ip,
        SecurityEvent.reason.in_(TRIP_REASONS),
        SecurityEvent.created_at >= since,
    ))
    return int(count or 0)


async def _is_watched(scope: dict, ip: str) -> bool:
    """True when this caller (account or network address) has tripped the
    maze within MAZE_WATCH_HOURS. Fail-open: a lookup failure means unwatched."""
    from app.modules.admin.models import SecurityEvent

    subjects = _request_subjects(scope, ip)
    user_id = subjects[0][2]
    cache_key = f"{user_id or ''}|{ip}"
    now = time.monotonic()
    cached = _WATCH_CACHE.get(cache_key)
    if cached is not None and cached[0] > now:
        return cached[1]
    try:
        since = utc_now() - timedelta(hours=get_settings().MAZE_WATCH_HOURS)
        same_caller = [SecurityEvent.ip_address == ip]
        if user_id:
            same_caller.append(SecurityEvent.user_id == user_id)
        async with _session_factory(scope)() as db:
            hit = await db.scalar(select(SecurityEvent.id).where(
                SecurityEvent.reason.in_(TRIP_REASONS),
                SecurityEvent.created_at >= since,
                or_(*same_caller),
            ).limit(1))
        watched = hit is not None
    except Exception as exc:  # noqa: BLE001 - fail open: watching is never load-bearing
        log.warning("maze watch lookup failed (failing open): %s", exc)
        return False
    if len(_WATCH_CACHE) > 10_000:
        _WATCH_CACHE.clear()
    _WATCH_CACHE[cache_key] = (now + _WATCH_CACHE_SECONDS, watched)
    return watched


async def _observe_watched(scope: dict, *, method: str, path: str, ip: str) -> None:
    """Record this request if its caller is on the watch list (never refused)."""
    if await _is_watched(scope, ip):
        await _record_followup(scope, method=method, path=path, ip=ip)


async def _record_followup(scope: dict, *, method: str, path: str, ip: str) -> None:
    """A watched caller's API request: recorded for the operator, never refused."""
    try:
        from app.modules.admin.models import SecurityEvent

        _, _, user_id = _request_subjects(scope, ip)[0]
        async with _session_factory(scope)() as db:
            db.add(SecurityEvent(
                reason="maze_followup", method=method, path=path,
                user_id=user_id, ip_address=ip,
            ))
            await db.commit()
    except Exception as exc:  # noqa: BLE001 - recording must never break the response
        log.warning("maze follow-up recording failed: %s", exc)


async def _blocked_now(scope: dict, ip: str) -> bool:
    """True when any subject candidate has a live auto-block. Fail-open:
    enforcement trouble degrades to plain passthrough - the maze must
    never take the real app down with it."""
    try:
        from app.modules.admin.models import MazeBlock

        subjects = _request_subjects(scope, ip)
        now = utc_now()
        async with _session_factory(scope)() as db:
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
#: Bounded like _UNIVERSES and _WATCH_CACHE: an attacker varying apparent
#: source IPs (or just organic scanning traffic accumulating over the
#: process lifetime) must not grow this dict without limit. Evicting the
#: oldest-inserted IP just resets that caller's tarpit ramp to zero on
#: their next hit - a minor fidelity cost, not a correctness issue, and
#: far cheaper than unbounded memory growth.
MAX_HIT_COUNTERS = 4096
_HITS: dict[str, int] = {}


def _bump_hits(ip: str) -> int:
    """Increment and return this IP's decoy-hit counter, evicting the
    oldest tracked IP first if the table is already full."""
    is_new = ip not in _HITS
    count = _HITS.get(ip, 0) + 1
    if is_new and len(_HITS) >= MAX_HIT_COUNTERS:
        _HITS.pop(next(iter(_HITS)))
    _HITS[ip] = count
    return count


def reset_maze_state() -> None:
    """Clear tarpit counters and fake universes. For tests."""
    _HITS.clear()
    _UNIVERSES.clear()
    _WATCH_CACHE.clear()


class MazeMiddleware:
    """Outermost layer: terminates decoy paths with cloned-from-real
    responses after jitter + tarpit delay; records tripwire and watched-caller
    traffic; passes everything else on."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not get_settings().MAZE_ENABLED:
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "GET")
        path = scope.get("path", "")
        ip = _client_ip(scope)
        token = _bearer_token(scope)

        # Attacker traffic from a caller already on the tripwire is recorded
        # (not refused), so their later requests stay traceable outside the maze.
        if path.startswith(("/api/v1/", "/api/r/")):
            await _dispatch(_observe_watched(scope, method=method, path=path, ip=ip))

        # A canary minted by the maze, presented to the real API: a trip.
        if token is not None and _is_canary_token(token):
            await _dispatch(_record_trip(scope, method=method, path=path, ip=ip,
                                         reason="maze_canary_token"))

        decoy = DECOYS.get((method, path))
        if decoy is None:
            # Real route: a live auto-block refuses it here, before any
            # inner layer spends anything. Decoy paths never reach this
            # branch, so a blocked caller keeps receiving maze - never
            # real data, and never a signal that the maze noticed.
            if path.startswith(("/api/v1/", "/api/r/")) and await _blocked_now(scope, ip):
                # A blocked caller gets exactly what an anonymous caller gets from
                # a protected route (the twin's 401, same bytes and headers), with
                # the same tarpit timing as a decoy. A 403 would announce the block.
                hits = _bump_hits(ip)
                await asyncio.sleep(_decoy_delay(hits))
                cloned = await _clone_twin(self.app, _TWIN_ME)
                if cloned is None:
                    body = b'{"detail":"Not authenticated"}'
                    await send({"type": "http.response.start", "status": 401,
                                "headers": [(b"content-type", b"application/json"),
                                            (b"content-length", str(len(body)).encode())]})
                    await send({"type": "http.response.body", "body": body})
                    return
                status, headers, body = cloned
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return
            await self.app(scope, receive, send)
            return

        hits = _bump_hits(ip)

        # The caller's fake universe (Step 4): seeded by strongest
        # subject (account, else network) so decoy identities are stable
        # per caller while representations jitter per hit.
        universe = _universe_for(_request_subjects(scope, ip)[0][1])

        if decoy.honey:
            await _dispatch(_record_trip(scope, method=method, path=decoy.path, ip=ip,
                                         reason="maze_honeytoken"))

        # Account data needs a token, exactly as the real routes do: an
        # anonymous caller gets the same 401 the twin route gives.
        twin, kind, make_body = decoy.twin, decoy.kind, decoy.make_body
        if decoy.needs_auth and token is None:
            twin, kind, make_body = _TWIN_ME, "twin", None

        # Jitter masks timing fingerprints; the tarpit makes repeat
        # probing progressively expensive for this caller only.
        await asyncio.sleep(_decoy_delay(hits))

        cloned = await _clone_twin(self.app, twin)
        if cloned is None:  # twin unreachable: minimal but valid fallback
            body = b'{"detail":"Not Found"}' if kind == "twin" else json.dumps(
                make_body(universe) if make_body else {}).encode()
            headers = [(b"content-type", b"application/json"),
                       (b"content-length", str(len(body)).encode())]
            await send({"type": "http.response.start", "status": 404 if kind == "twin" else 200,
                        "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return

        status, headers, twin_body = cloned
        gzipped = any(name.lower() == b"content-encoding" and b"gzip" in value.lower()
                      for name, value in headers)
        if kind == "twin":
            body = twin_body  # already framed exactly as the twin framed it
        else:
            body = json.dumps(make_body(universe) if make_body else {}).encode()
            if gzipped:
                body = gzip.compress(body)
        if gzipped:
            # Mirror the real GZip framing: streamed, no Content-Length.
            final_headers = [(n, v) for n, v in headers if n.lower() != b"content-length"]
        else:
            final_headers = _with_content_length(headers, len(body))
        await send({"type": "http.response.start", "status": status, "headers": final_headers})
        await send({"type": "http.response.body", "body": body})