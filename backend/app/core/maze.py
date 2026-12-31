"""The maze: decoy endpoints that waste an attacker's time and expose them.

Placement: the outermost ASGI layer (added after the request-signing
checker in ``app/main.py``). Decoy paths terminate here and never reach
routing, auth dependencies or the checker; every other request falls
through untouched, so legitimate traffic pays one dict lookup.

Hardening guarantees (no self-DoS, no bypasses, high attacker cost):
- Canonical path normalization (``normalize_path``) + case-insensitive decoy
  matching stops ``//``, trailing ``/``, dot-segments, and uppercase probes from
  bypassing decoys, honeytokens, or real-route blocks.
- Keyed ``FakeUniverse`` seeding (HMAC-SHA256 with server secret) prevents
  offline prediction of decoy identifiers while preserving per-caller consistency.
- Dual subject+IP bounded hit tracking (``OrderedDict`` LRU+TTL) keeps tarpit
  heat sticky across both account-switching and IP-rotation, with zero unbounded
  memory growth.
- Infinite pagination/cursor labyrinth on data decoys feeds realistic multi-page
  synthetic Nigerian trade/user data with progressive depth cost.
- Signed honey export trap (``/exports/<token>.csv``) + exploit scanner canary
  traps (``/.env``, ``/.git/config``, ``/dump.sql``, ``/wp-login.php``, etc.)
  feed poisoned canary secrets/CSVs, log to the security feed/risk score, and
  auto-block persistent scanners even if they avoid ``DECOYS``.
- Bounded tarpit sleep concurrency prevents a slowloris flood from pinning all
  async worker slots while maximizing wall-clock friction against bots/scrapers.
"""

from __future__ import annotations

import asyncio
import base64
import csv
import gzip
import hashlib
import hmac
import io
import json
import logging
import random
import re
import secrets
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import parse_qs

from sqlalchemy import select

from app.core import alerts
from app.core.config import get_settings
from app.core.security import ACCESS, decode_token
from app.core.security_middleware import get_client_ip_from_scope, normalize_path
from app.core.time import utc_now

log = logging.getLogger("tradefair.maze")


_TWIN_LISTINGS = ("GET", "/api/v1/marketplace/listings")
_TWIN_ME = ("GET", "/api/v1/auth/me")

_NAMES = (
    "Chinedu Okafor",
    "Aisha Bello",
    "Tunde Adeyemi",
    "Funmi Eze",
    "Ibrahim Musa",
    "Ngozi Nwosu",
    "Sadiq Abubakar",
    "Kemi Ogunleye",
)
_BIZ_NAMES = (
    "Mama Put Ventures",
    "Adaeze Foods Ltd",
    "Kelechi Stores",
    "Northgate Outfits",
    "Bola Ventures",
    "Sahara Supplies",
)
_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)

#: Bound on remembered caller universes and hit-tracking buckets (LRU+TTL).
MAX_UNIVERSES = 512
MAX_TRACKED_CALLERS = 4096
HIT_TTL_SECONDS = 3600.0
MAX_CLONE_CACHE = 32
MAX_SUBJECT_LOCKS = 1024
SCANNER_AUTO_BLOCK_AT = 3
MAX_CONCURRENT_TARPITS = 256

_UNIVERSES: OrderedDict[str, "FakeUniverse"] = OrderedDict()
# key -> (last_seen_monotonic, hit_count)
_HITS: OrderedDict[str, tuple[float, int]] = OrderedDict()
# key -> (last_seen_monotonic, scanner_probe_count)
_PROBE_HITS: OrderedDict[str, tuple[float, int]] = OrderedDict()
_SUBJECT_LOCKS: OrderedDict[str, asyncio.Lock] = OrderedDict()
_ACTIVE_TARPITS = 0


def _maze_hmac_key() -> bytes:
    secret = get_settings().SECRET_KEY or "tradefair-maze-dev-key"
    return hashlib.sha256(f"tf-maze-master:{secret}".encode("utf-8")).digest()


def _lru_touch_count(
    store: OrderedDict[str, tuple[float, int]],
    keys: list[str],
    ttl: float = HIT_TTL_SECONDS,
) -> int:
    """Increment hit counters for all caller keys (e.g. both user:<id> and ip:<addr>)
    under a bounded LRU+TTL store and return the highest count across them."""
    now = time.monotonic()
    highest = 0
    for key in keys:
        entry = store.get(key)
        if entry is not None and (now - entry[0]) <= ttl:
            count = entry[1] + 1
        else:
            count = 1
        store[key] = (now, count)
        store.move_to_end(key)
        if count > highest:
            highest = count
    # Purge stale entries from the oldest end first, then enforce hard bound.
    while len(store) > MAX_TRACKED_CALLERS:
        store.popitem(last=False)
    while store:
        oldest_key, (ts, _) = next(iter(store.items()))
        if (now - ts) > ttl:
            store.pop(oldest_key, None)
        else:
            break
    return highest


def _subject_lock(key: str) -> asyncio.Lock:
    lock = _SUBJECT_LOCKS.get(key)
    if lock is not None:
        _SUBJECT_LOCKS.move_to_end(key)
        return lock
    while len(_SUBJECT_LOCKS) >= MAX_SUBJECT_LOCKS:
        oldest_key, oldest_lock = next(iter(_SUBJECT_LOCKS.items()))
        if oldest_lock.locked():
            break
        _SUBJECT_LOCKS.pop(oldest_key, None)
    lock = asyncio.Lock()
    _SUBJECT_LOCKS[key] = lock
    return lock


class FakeUniverse:
    """One caller's consistent fake world (Step 4). `rng` is keyed from the
    subject and server secret so callers cannot predict decoy IDs offline."""

    __slots__ = ("key", "rng", "users", "businesses", "txns")

    def __init__(self, key: str):
        self.key = key
        digest = hmac.new(_maze_hmac_key(), key.encode("utf-8"), hashlib.sha256).digest()
        seed = int.from_bytes(digest[:8], "big")
        self.rng = random.Random(seed)
        rng = self.rng
        self.users = tuple(
            {
                "id": str(uuid.UUID(int=rng.getrandbits(128))),
                "full_name": rng.choice(_NAMES),
                "email": f"user{rng.randint(100, 999)}@example.ng",
                "phone": f"+23480{rng.randint(10000000, 99999999)}",
                "role": rng.choice(["seller", "buyer", "admin"]),
                "balance_kobo": rng.randint(0, 5_000_000),
            }
            for _ in range(8)
        )
        self.businesses = tuple(
            {"id": str(uuid.UUID(int=rng.getrandbits(128))), "name": name}
            for name in rng.sample(_BIZ_NAMES, 4)
        )
        self.txns = tuple(
            {
                "id": str(uuid.UUID(int=rng.getrandbits(128))),
                "amount_kobo": rng.randint(1_000, 900_000),
                "currency": "NGN",
                "status": rng.choice(["settled", "pending", "failed"]),
                "channel": rng.choice(["paystack", "bank_transfer"]),
            }
            for _ in range(8)
        )


def _universe_for(key: str) -> FakeUniverse:
    universe = _UNIVERSES.get(key)
    if universe is not None:
        _UNIVERSES.move_to_end(key)
        return universe
    universe = FakeUniverse(key)
    while len(_UNIVERSES) >= MAX_UNIVERSES:
        _UNIVERSES.popitem(last=False)
    _UNIVERSES[key] = universe
    return universe


def _pagination_params(scope: dict) -> tuple[int, int, bool]:
    """Parse optional offset/page/limit/cursor parameters for pagination traps."""
    raw_qs = (scope.get("query_string") or b"").decode("latin-1")
    if not raw_qs:
        return 0, 20, False
    qs = parse_qs(raw_qs, keep_blank_values=False)

    def _int_param(name: str, default: int, lo: int, hi: int) -> tuple[int, bool]:
        vals = qs.get(name)
        if not vals:
            return default, False
        try:
            parsed = int(vals[0])
        except (ValueError, TypeError):
            return default, True
        return max(lo, min(hi, parsed)), True

    limit, has_limit = _int_param("limit", 20, 1, 50)
    offset, has_offset = _int_param("offset", 0, 0, 100_000)
    page, has_page = _int_param("page", 1, 1, 5_000)
    cursor_vals = qs.get("cursor")
    has_cursor = bool(cursor_vals and cursor_vals[0])

    if has_cursor and not has_offset:
        cursor_digest = hashlib.sha256(cursor_vals[0].encode("utf-8")).digest()
        offset = (int.from_bytes(cursor_digest[:2], "big") % 200 + 1) * limit
    elif has_page and not has_offset and page > 1:
        offset = (page - 1) * limit

    is_deep = offset > 0 or has_page or has_cursor or has_limit
    return offset, limit, is_deep


def _page_rng(universe: FakeUniverse, tag: str, offset: int) -> random.Random:
    seed_bytes = hmac.new(
        _maze_hmac_key(),
        f"{universe.key}:{tag}:{offset}".encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return random.Random(int.from_bytes(seed_bytes[:8], "big"))


def _users_page(universe: FakeUniverse, scope: dict | None = None) -> dict[str, Any]:
    offset, limit, is_deep = _pagination_params(scope or {})
    rng = universe.rng
    if not is_deep and offset == 0:
        items = [
            {
                **u,
                "is_active": True,
                "balance_kobo": max(0, u["balance_kobo"] + rng.randint(-2_000, 2_000)),
            }
            for u in universe.users[:3]
        ]
        return {"items": items, "total": 12847 + rng.randint(0, 40), "limit": 20, "offset": 0}

    prng = _page_rng(universe, "users", offset)
    count = min(limit, 5)
    items = [
        {
            "id": str(uuid.UUID(int=prng.getrandbits(128))),
            "full_name": prng.choice(_NAMES),
            "email": f"user{offset + i}_{prng.randint(100, 999)}@example.ng",
            "phone": f"+23480{prng.randint(10000000, 99999999)}",
            "role": prng.choice(["seller", "buyer"]),
            "balance_kobo": prng.randint(0, 5_000_000),
            "is_active": True,
        }
        for i in range(count)
    ]
    return {"items": items, "total": 12847 + rng.randint(0, 40), "limit": limit, "offset": offset}


def _txns_page(universe: FakeUniverse, scope: dict | None = None) -> dict[str, Any]:
    offset, limit, is_deep = _pagination_params(scope or {})
    rng = universe.rng
    if not is_deep and offset == 0:
        items = [
            {**t, "amount_kobo": max(1, t["amount_kobo"] + rng.randint(-500, 500))}
            for t in universe.txns[:3]
        ]
        return {"items": items, "total": 90210 + rng.randint(0, 120), "limit": 20, "offset": 0}

    prng = _page_rng(universe, "txns", offset)
    count = min(limit, 5)
    items = [
        {
            "id": str(uuid.UUID(int=prng.getrandbits(128))),
            "amount_kobo": prng.randint(1_000, 900_000),
            "currency": "NGN",
            "status": prng.choice(["settled", "pending", "failed"]),
            "channel": prng.choice(["paystack", "bank_transfer"]),
        }
        for _ in range(count)
    ]
    return {"items": items, "total": 90210 + rng.randint(0, 120), "limit": limit, "offset": offset}


def _businesses_page(universe: FakeUniverse, scope: dict | None = None) -> dict[str, Any]:
    offset, limit, is_deep = _pagination_params(scope or {})
    rng = universe.rng
    if not is_deep and offset == 0:
        items = [
            {**b, "updated_at": (_EPOCH + timedelta(seconds=rng.randint(0, 31_536_000))).isoformat()}
            for b in universe.businesses
        ]
        return {"items": items, "total": 7331 + rng.randint(0, 15), "limit": 20, "offset": 0}

    prng = _page_rng(universe, "bizes", offset)
    items = [
        {
            "id": str(uuid.UUID(int=prng.getrandbits(128))),
            "name": f"{prng.choice(_BIZ_NAMES)} #{offset + i}",
            "updated_at": (_EPOCH + timedelta(seconds=prng.randint(0, 31_536_000))).isoformat(),
        }
        for i in range(4)
    ]
    return {"items": items, "total": 7331 + rng.randint(0, 15), "limit": limit, "offset": offset}


_PROCESS_START = time.monotonic()
_PROCESS_START_OFFSET = float(random.randint(86400 * 30, 86400 * 60))


def _metrics_body(universe: FakeUniverse, scope: dict | None = None) -> dict[str, Any]:
    return {
        "uptime_s": round(_PROCESS_START_OFFSET + (time.monotonic() - _PROCESS_START), 2),
        "requests_per_min": random.randint(380, 460),
        "error_rate": round(random.uniform(0.001, 0.004), 3),
    }


def _export_processing_body(universe: FakeUniverse, scope: dict | None = None) -> dict[str, Any]:
    return {"export_id": str(uuid.uuid4()), "status": "processing"}


def _admin_login_body(universe: FakeUniverse, scope: dict | None = None) -> dict[str, Any]:
    """A fresh fake admin token per hit: real header/payload shape,
    per-hit jti/iat and a right-sized random signature segment."""
    now = int(time.time())

    def seg(obj: dict[str, Any]) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    header = {"alg": "RS256", "typ": "JWT"}
    payload = {
        "sub": "admin-001",
        "role": "admin",
        "iat": now,
        "exp": now + 3600,
        "jti": uuid.uuid4().hex,
    }
    signature = base64.urlsafe_b64encode(secrets.token_bytes(256)).rstrip(b"=").decode()
    return {
        "access_token": f"{seg(header)}.{seg(payload)}.{signature}",
        "token_type": "bearer",
        "expires_in": 3600,
        "role": "admin",
    }


def _export_token_tag(export_uuid: str) -> str:
    return hmac.new(_maze_hmac_key(), f"export:{export_uuid}".encode("utf-8"), hashlib.sha256).hexdigest()[:12]


def _users_export_body(universe: FakeUniverse, scope: dict | None = None) -> dict[str, Any]:
    token_id = str(uuid.uuid4())
    tag = _export_token_tag(token_id)
    return {
        "download_url": f"https://api.tradefair.ng/exports/{token_id}-{tag}.csv",
        "expires_in": random.randint(240, 420),
    }


@dataclass(frozen=True)
class Decoy:
    method: str
    path: str
    twin: tuple[str, str]
    kind: str  # "data" | "twin"
    make_body: Callable[..., dict[str, Any]] | None = None
    honey: bool = False


DECOYS: dict[tuple[str, str], Decoy] = {
    (d.method, d.path): d
    for d in [
        Decoy("GET", "/api/v1/admin/users", _TWIN_LISTINGS, "data", _users_page),
        Decoy("GET", "/api/v1/admin/transactions", _TWIN_LISTINGS, "data", _txns_page),
        Decoy("GET", "/api/v1/billing/admin/payouts", _TWIN_LISTINGS, "data", _txns_page),
        Decoy("GET", "/api/v1/admin/businesses", _TWIN_LISTINGS, "data", _businesses_page),
        Decoy("GET", "/api/v1/internal/metrics", _TWIN_LISTINGS, "data", _metrics_body),
        Decoy("GET", "/api/v1/auth/me/export", _TWIN_LISTINGS, "data", _export_processing_body),
        Decoy("POST", "/api/v1/auth/admin/login", _TWIN_LISTINGS, "data", _admin_login_body, honey=True),
        Decoy("GET", "/api/v1/users/export", _TWIN_LISTINGS, "data", _users_export_body, honey=True),
        Decoy("GET", "/api/v1/admin/config", _TWIN_ME, "twin"),
        Decoy("GET", "/api/v1/auth/admin/sessions", _TWIN_ME, "twin"),
        Decoy("GET", "/api/v1/payments/admin/payouts", _TWIN_ME, "twin"),
        Decoy("GET", "/api/v1/internal/users", _TWIN_ME, "twin"),
    ]
}

_NORMALIZED_DECOYS: dict[tuple[str, str], Decoy] = {
    (d.method.upper(), d.path.lower()): d for d in DECOYS.values()
}

# Signed/lure export paths generated by _users_export_body or guessed by scrapers.
_EXPORT_TRAP_RE = re.compile(r"^/(?:api/v1/)?exports/[a-zA-Z0-9._-]{4,128}\.csv$", re.IGNORECASE)

# High-signal exploit/config scanner paths (distinct from legitimate infra/API routes).
_SCANNER_PROBES: dict[str, tuple[str, str]] = {
    "/.env": ("text/plain; charset=utf-8", "env"),
    "/api/v1/.env": ("text/plain; charset=utf-8", "env"),
    "/.git/config": ("text/plain; charset=utf-8", "git"),
    "/.git/head": ("text/plain; charset=utf-8", "git_head"),
    "/wp-login.php": ("text/html; charset=utf-8", "wp"),
    "/wp-admin": ("text/html; charset=utf-8", "wp"),
    "/phpmyadmin": ("text/html; charset=utf-8", "pma"),
    "/actuator/env": ("application/json", "actuator"),
    "/debug/vars": ("application/json", "debug_vars"),
    "/api/v1/debug": ("application/json", "debug_vars"),
    "/db.sql": ("text/plain; charset=utf-8", "sql"),
    "/dump.sql": ("text/plain; charset=utf-8", "sql"),
    "/backup.zip": ("text/plain; charset=utf-8", "not_found"),
    "/server-status": ("text/plain; charset=utf-8", "server_status"),
}

_CLONE_CACHE: dict[tuple[str, str], tuple[float, int, list[tuple[bytes, bytes]], bytes]] = {}


def _canary_hex(seed_key: str, label: str, n: int = 24) -> str:
    return hmac.new(
        _maze_hmac_key(),
        f"canary:{seed_key}:{label}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:n]


def _render_scanner_probe(kind: str, universe: FakeUniverse) -> tuple[int, bytes]:
    c1 = _canary_hex(universe.key, "paystack", 32)
    c2 = _canary_hex(universe.key, "db", 20)
    c3 = _canary_hex(universe.key, "jwt", 32)
    if kind == "env":
        body = (
            "APP_ENV=staging\n"
            f"DATABASE_URL=postgresql+asyncpg://tf_ro:{c2}@10.24.8.14:5432/tradefair_stage\n"
            f"SECRET_KEY={c3}\n"
            f"PAYSTACK_SECRET_KEY=sk_test_{c1}\n"
            f"CANARY_SESSION={universe.users[0]['id']}\n"
        ).encode("utf-8")
        return 200, body
    if kind == "git":
        body = (
            "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n"
            '[remote "origin"]\n'
            f"\turl = https://git.internal.tradefair.ng/core/{c2}.git\n"
        ).encode("utf-8")
        return 200, body
    if kind == "git_head":
        return 200, b"ref: refs/heads/release/2026-q4\n"
    if kind == "actuator":
        return 200, json.dumps({
            "activeProfiles": ["staging"],
            "propertySources": [
                {"name": "env", "properties": {"PAYSTACK_KEY": {"value": f"sk_test_{c1}"}}}
            ],
        }).encode("utf-8")
    if kind == "debug_vars":
        return 200, json.dumps({
            "cmdline": ["/usr/local/bin/uvicorn", "app.main:app"],
            "memstats": {"Alloc": random.randint(42_000_000, 98_000_000)},
            "trace_id": c2,
        }).encode("utf-8")
    if kind == "sql":
        u0 = universe.users[0]
        body = (
            "-- TradeFair PostgreSQL logical snapshot\n"
            "CREATE TABLE IF NOT EXISTS users (id uuid, email text, phone text);\n"
            f"INSERT INTO users VALUES ('{u0['id']}', '{u0['email']}', '{u0['phone']}');\n"
        ).encode("utf-8")
        return 200, body
    if kind == "server_status":
        body = (
            "Total Accesses: 914820\n"
            "CPUUsage: u12.4 s2.1 cu0 cs0\n"
            f"BusyWorkers: {random.randint(4, 18)}\n"
            f"IdleWorkers: {random.randint(12, 40)}\n"
        ).encode("utf-8")
        return 200, body
    if kind in ("wp", "pma"):
        title = "Log In" if kind == "wp" else "phpMyAdmin"
        html = (
            f"<!doctype html><html><head><title>{title}</title></head>"
            f"<body><form method='post'><input name='user'/><input type='password' name='pass'/>"
            f"<input type='hidden' name='csrf' value='{c2}'/></form></body></html>"
        ).encode("utf-8")
        return 200, html
    return 404, b'{"detail":"Not Found"}'


def _render_export_csv(universe: FakeUniverse, trap_path: str) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["user_id", "full_name", "email", "phone", "role", "balance_kobo", "export_ref"])
    prng = _page_rng(universe, trap_path, 0)
    ref_tag = _canary_hex(universe.key, trap_path, 16)
    for idx in range(30):
        writer.writerow([
            str(uuid.UUID(int=prng.getrandbits(128))),
            prng.choice(_NAMES),
            f"merchant{idx}_{prng.randint(100, 999)}@example.ng",
            f"+23480{prng.randint(10000000, 99999999)}",
            prng.choice(["seller", "buyer"]),
            prng.randint(15_000, 8_500_000),
            ref_tag,
        ])
    return buf.getvalue().encode("utf-8")


async def _call_inner(app: Any, method: str, path: str) -> tuple[int, list[tuple[bytes, bytes]], bytes] | None:
    """One internal ASGI call to a real twin route through the inner stack."""
    messages: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": b""}

    async def send(message: dict) -> None:
        messages.append(message)

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"accept-encoding", b"gzip")],
        "client": ("127.0.0.1", 0),
        "server": ("internal", 80),
    }
    try:
        await asyncio.wait_for(
            app(scope, receive, send),
            timeout=get_settings().MAZE_CLONE_TIMEOUT_SECONDS,
        )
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
    if cloned is not None and cloned[0] < 500:
        if len(_CLONE_CACHE) >= MAX_CLONE_CACHE:
            _CLONE_CACHE.clear()
        _CLONE_CACHE[twin] = (
            now + get_settings().MAZE_CLONE_TTL_SECONDS,
            cloned[0],
            cloned[1],
            cloned[2],
        )
    return cloned


def _with_content_length(headers: list[tuple[bytes, bytes]], length: int) -> list[tuple[bytes, bytes]]:
    """Cloned headers with Content-Length corrected to the swapped payload,
    preserving header order and values."""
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
    """Verified account id from the bearer access token, or None."""
    auth = ""
    for key, value in scope.get("headers") or []:
        if key.lower() == b"authorization":
            auth = value.decode("latin-1")
            break
    if not auth.lower().startswith("bearer "):
        return None
    try:
        claims = decode_token(auth[7:].strip())
    except Exception:  # noqa: BLE001
        return None
    if claims.get("type") != ACCESS:
        return None
    subject = claims.get("sub")
    return str(subject) if subject else None


def _request_subjects(scope: dict, ip: str) -> list[tuple[str, str, str | None]]:
    """Block-subject candidates strongest first: (kind, key, user_id)."""
    subjects: list[tuple[str, str, str | None]] = []
    sub = _bearer_subject(scope)
    if sub:
        subjects.append(("user", f"user:{sub}", sub))
    subjects.append(("ip", f"ip:{ip}", None))
    return subjects


def _is_active(block: Any, now: datetime) -> bool:
    return block.unblocked_at is None and (
        block.expires_at is None or _aware(block.expires_at) > now
    )


async def _apply_block(
    db: Any, *, kind: str, key: str, user_id: str | None, path: str
) -> "MazeBlock | None":
    """Serialized per-subject auto-block policy (Step 3)."""
    from app.modules.admin.models import MazeBlock

    async with _subject_lock(key):
        now = utc_now()
        rows = (
            await db.scalars(
                select(MazeBlock)
                .where(MazeBlock.subject_key == key)
                .order_by(MazeBlock.created_at.desc())
            )
        ).all()
        active = next((b for b in rows if _is_active(b, now)), None)
        if active is not None:
            active.trip_count += 1
            active.trip_path = path
            await db.commit()
            return None
        escalated = bool(rows)
        block = MazeBlock(
            subject_key=key,
            subject_kind=kind,
            user_id=user_id,
            trip_path=path,
            trip_count=1,
            escalated=escalated,
            expires_at=None if escalated else now + timedelta(hours=get_settings().MAZE_FIRST_BLOCK_HOURS),
        )
        db.add(block)
        await db.commit()
        log.warning("maze auto-block created: subject=%s escalated=%s", key, escalated)
        return block


async def _record_trip(
    scope: dict,
    *,
    method: str,
    path: str,
    ip: str,
    reason: str = "maze_honeytoken",
    create_block: bool = True,
) -> None:
    """Record a maze security event + optional auto-block. Best-effort throughout."""
    log.warning("maze trap triggered: reason=%s method=%s path=%s ip=%s", reason, method, path, ip)
    try:
        from app.db.session import AsyncSessionLocal
        from app.modules.admin.models import SecurityEvent

        app = scope.get("app")
        factory = getattr(getattr(app, "state", None), "session_factory", None) or AsyncSessionLocal
        kind, key, user_id = _request_subjects(scope, ip)[0]
        block_fields: dict[str, Any] | None = None
        async with factory() as db:
            db.add(
                SecurityEvent(
                    reason=reason[:64],
                    method=method[:10],
                    path=path[:512],
                    user_id=user_id,
                    ip_address=ip[:64],
                )
            )
            await db.commit()
            if create_block:
                block = await _apply_block(db, kind=kind, key=key, user_id=user_id, path=path)
                if block is not None:
                    block_fields = {
                        "subject": block.subject_key,
                        "subject_kind": block.subject_kind,
                        "escalated": str(block.escalated).lower(),
                        "expires": (
                            "until admin unblocks"
                            if block.expires_at is None
                            else _aware(block.expires_at).isoformat()
                        ),
                        "trip_path": block.trip_path,
                    }
        await alerts.alert_event(
            reason,
            path=f"{method} {path}",
            subject=key,
            user_id=user_id,
            ip=ip,
        )
        if block_fields is not None:
            await alerts.alert_event("maze_block", **block_fields)
    except Exception as exc:  # noqa: BLE001
        log.warning("maze trip recording failed: %s", exc)


async def _blocked_now(scope: dict, ip: str) -> bool:
    """True when any subject candidate has a live auto-block. Fail-open with timeout."""
    try:
        from app.db.session import AsyncSessionLocal
        from app.modules.admin.models import MazeBlock

        subjects = _request_subjects(scope, ip)
        app = scope.get("app")
        factory = getattr(getattr(app, "state", None), "session_factory", None) or AsyncSessionLocal
        timeout = max(0.5, float(get_settings().MAZE_CLONE_TIMEOUT_SECONDS))

        async def _query() -> list[MazeBlock]:
            async with factory() as db:
                return list(
                    (
                        await db.scalars(
                            select(MazeBlock).where(
                                MazeBlock.subject_key.in_([key for _, key, _ in subjects])
                            )
                        )
                    ).all()
                )

        now = utc_now()
        rows = await asyncio.wait_for(_query(), timeout=timeout)
        return any(_is_active(b, now) for b in rows)
    except Exception as exc:  # noqa: BLE001
        log.warning("maze block check failed (failing open): %s", exc)
        return False


def _decoy_delay(hits: int) -> float:
    """Tarpit (grows with caller's decoy hits, capped) + uniform 15-80 ms jitter."""
    settings = get_settings()
    lo, hi = sorted((settings.MAZE_JITTER_MIN_SECONDS, settings.MAZE_JITTER_MAX_SECONDS))
    return (
        min(settings.MAZE_TARPIT_PER_HIT_SECONDS * hits, settings.MAZE_TARPIT_MAX_SECONDS)
        + random.uniform(lo, hi)
    )


async def _bounded_sleep(seconds: float) -> None:
    """Sleep with concurrency shedding so slowloris floods cannot pin all tasks."""
    global _ACTIVE_TARPITS
    if seconds <= 0:
        return
    if _ACTIVE_TARPITS >= MAX_CONCURRENT_TARPITS:
        await asyncio.sleep(min(seconds, 0.05))
        return
    _ACTIVE_TARPITS += 1
    try:
        await asyncio.sleep(seconds)
    finally:
        _ACTIVE_TARPITS -= 1


def reset_maze_state() -> None:
    """Clear tarpit counters, probe trackers, clone cache, locks, and fake universes."""
    _HITS.clear()
    _PROBE_HITS.clear()
    _UNIVERSES.clear()
    _CLONE_CACHE.clear()
    _SUBJECT_LOCKS.clear()


def _make_decoy_body(decoy: Decoy, universe: FakeUniverse, scope: dict) -> dict[str, Any]:
    if not decoy.make_body:
        return {}
    try:
        return decoy.make_body(universe, scope)
    except TypeError:
        return decoy.make_body(universe)


class MazeMiddleware:
    """Outermost layer: terminates decoy/trap paths with realistic responses
    after jitter + tarpit delay; refuses blocked subjects on real routes."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not get_settings().MAZE_ENABLED:
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        norm_path = normalize_path(str(scope.get("path", "")))
        decoy = _NORMALIZED_DECOYS.get((method, norm_path.lower()))
        ip = get_client_ip_from_scope(scope)
        subjects = _request_subjects(scope, ip)
        subject_keys = [k for _, k, _ in subjects]
        primary_key = subject_keys[0]

        if decoy is None:
            # 1) Signed / lured honey CSV export trap.
            if method in ("GET", "HEAD") and _EXPORT_TRAP_RE.match(norm_path):
                hits = _lru_touch_count(_HITS, subject_keys)
                universe = _universe_for(primary_key)
                await _record_trip(
                    scope,
                    method=method,
                    path=norm_path,
                    ip=ip,
                    reason="maze_export_trap",
                    create_block=True,
                )
                await _bounded_sleep(_decoy_delay(hits) + min(1.5, 0.2 * hits))
                csv_bytes = b"" if method == "HEAD" else _render_export_csv(universe, norm_path)
                await send({
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", b"text/csv; charset=utf-8"),
                        (b"content-disposition", b'attachment; filename="users-export.csv"'),
                        (b"content-length", str(len(csv_bytes)).encode()),
                    ],
                })
                await send({"type": "http.response.body", "body": csv_bytes})
                return

            # 2) Exploit & secret-file scanner canary traps (auto-block after threshold).
            probe_spec = _SCANNER_PROBES.get(norm_path.lower())
            if probe_spec is not None and method in ("GET", "POST", "HEAD"):
                hits = _lru_touch_count(_HITS, subject_keys)
                probe_count = _lru_touch_count(_PROBE_HITS, subject_keys)
                universe = _universe_for(primary_key)
                content_type, kind = probe_spec
                status, probe_body = _render_scanner_probe(kind, universe)
                if method == "HEAD":
                    probe_body = b""
                await _record_trip(
                    scope,
                    method=method,
                    path=norm_path,
                    ip=ip,
                    reason="maze_scanner_probe",
                    create_block=(probe_count >= SCANNER_AUTO_BLOCK_AT),
                )
                await _bounded_sleep(_decoy_delay(hits) + min(1.2, 0.15 * probe_count))
                await send({
                    "type": "http.response.start",
                    "status": status,
                    "headers": [
                        (b"content-type", content_type.encode("latin-1")),
                        (b"content-length", str(len(probe_body)).encode()),
                    ],
                })
                await send({"type": "http.response.body", "body": probe_body})
                return

            # 3) Real route: refuse blocked callers cleanly after brief jitter.
            if norm_path == "/api/v1" or norm_path.startswith("/api/v1/"):
                if await _blocked_now(scope, ip):
                    await _bounded_sleep(random.uniform(0.05, 0.14))
                    body = b'{"detail":"Forbidden"}'
                    await send({
                        "type": "http.response.start",
                        "status": 403,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode()),
                        ],
                    })
                    await send({"type": "http.response.body", "body": body})
                    return

            await self.app(scope, receive, send)
            return

        hits = _lru_touch_count(_HITS, subject_keys)
        universe = _universe_for(primary_key)

        if decoy.honey:
            await _record_trip(
                scope,
                method=decoy.method,
                path=decoy.path,
                ip=ip,
                reason="maze_honeytoken",
                create_block=True,
            )

        offset, _, is_deep = _pagination_params(scope)
        extra_delay = min(1.5, 0.08 * (offset // 20)) if is_deep and offset > 0 else 0.0
        await _bounded_sleep(_decoy_delay(hits) + extra_delay)

        cloned = await _clone_twin(self.app, decoy.twin)
        if cloned is None:
            body = (
                b'{"detail":"Not Found"}'
                if decoy.kind == "twin"
                else json.dumps(_make_decoy_body(decoy, universe, scope)).encode()
            )
            headers = [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ]
            await send({
                "type": "http.response.start",
                "status": 404 if decoy.kind == "twin" else 200,
                "headers": headers,
            })
            await send({"type": "http.response.body", "body": body})
            return

        status, headers, twin_body = cloned
        gzipped = any(
            name.lower() == b"content-encoding" and b"gzip" in value.lower()
            for name, value in headers
        )
        if decoy.kind == "twin":
            body = twin_body
        else:
            body = json.dumps(_make_decoy_body(decoy, universe, scope)).encode()
            if gzipped:
                body = gzip.compress(body)
        if gzipped:
            final_headers = [(n, v) for n, v in headers if n.lower() != b"content-length"]
        else:
            final_headers = _with_content_length(headers, len(body))
        await send({"type": "http.response.start", "status": status, "headers": final_headers})
        await send({"type": "http.response.body", "body": body})
