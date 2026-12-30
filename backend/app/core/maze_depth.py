"""Layer 5: adaptive maze depth for failed sign-ins.

Two depths, kept apart on purpose:

* IP depth: failures from one address. It sets short delays only. Shared IPs
  (campus wifi, NAT, carrier, VPN exits) take mild friction, not a lockout.
* Account depth: failures against one identifier (email or phone). It sets the
  puzzle requirement at 3+, the tarpit at 6+, and a temporary ban of that
  account at 10+. A successful sign-in clears only that account's depth.

IP-level ban is separate. It fires only when one address fails against
MAZE_IP_BAN_DISTINCT_ACCOUNTS different accounts inside the window, which
is credential stuffing rather than a shared network.

State lives in Redis when REDIS_URL is set, so every worker shares it. Without
Redis an in-process store is used. That store is for local development only: it
is not shared across workers and resets on restart.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings


@dataclass(frozen=True)
class DepthAction:
    depth: int
    delay_seconds: float = 0.0
    require_puzzle: bool = False
    tarpit: bool = False
    ban: bool = False


def ip_delay(depth: int) -> float:
    """Short delay from IP depth. Never blocks, never requires a puzzle."""
    return get_settings().MAZE_DEPTH_DELAY_PER_LEVEL * depth


def account_action_for(depth: int) -> DepthAction:
    """Pure policy for ACCOUNT depth: what an attempt against this account must endure."""
    s = get_settings()
    if depth >= s.MAZE_DEPTH_BAN_AT:
        return DepthAction(depth, delay_seconds=s.MAZE_DEPTH_TARPIT_SECONDS,
                           require_puzzle=True, tarpit=True, ban=True)
    if depth >= s.MAZE_DEPTH_TARPIT_AT:
        return DepthAction(depth, delay_seconds=s.MAZE_DEPTH_TARPIT_SECONDS,
                           require_puzzle=True, tarpit=True)
    if depth >= s.MAZE_DEPTH_PUZZLE_AT:
        return DepthAction(depth, delay_seconds=ip_delay(depth), require_puzzle=True)
    return DepthAction(depth, delay_seconds=ip_delay(depth))


class DepthStore(Protocol):
    async def add_event(self, key: str, member: str, now: float, window: int) -> None: ...
    async def count(self, key: str, now: float, window: int) -> int: ...
    async def clear(self, key: str) -> None: ...
    async def ban(self, key: str, seconds: int) -> None: ...
    async def is_banned(self, key: str) -> bool: ...


class MemoryDepthStore:
    """Development / single-process store. A sorted-set analogue: member -> time."""

    def __init__(self) -> None:
        self._events: dict[str, dict[str, float]] = {}
        self._bans: dict[str, float] = {}

    async def add_event(self, key: str, member: str, now: float, window: int) -> None:
        events = self._events.setdefault(key, {})
        events[member] = now  # re-adding a member refreshes it (distinct counting)
        self._trim(key, now, window)

    async def count(self, key: str, now: float, window: int) -> int:
        if key not in self._events:
            return 0
        self._trim(key, now, window)
        return len(self._events.get(key, {}))

    async def clear(self, key: str) -> None:
        self._events.pop(key, None)

    async def ban(self, key: str, seconds: int) -> None:
        self._bans[key] = time.time() + seconds

    async def is_banned(self, key: str) -> bool:
        until = self._bans.get(key)
        if until is None:
            return False
        if until <= time.time():
            self._bans.pop(key, None)
            return False
        return True

    def _trim(self, key: str, now: float, window: int) -> None:
        events = self._events.get(key)
        if events is None:
            return
        for member in [m for m, t in events.items() if t <= now - window]:
            del events[member]
        if not events:
            self._events.pop(key, None)


class RedisDepthStore:
    """Shared across workers. One sorted set per key, scored by timestamp."""

    def __init__(self, client) -> None:  # redis.asyncio.Redis
        self._r = client

    async def add_event(self, key: str, member: str, now: float, window: int) -> None:
        k = f"maze:{key}"
        async with self._r.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(k, 0, now - window)
            pipe.zadd(k, {member: now})
            pipe.expire(k, window)
            await pipe.execute()

    async def count(self, key: str, now: float, window: int) -> int:
        k = f"maze:{key}"
        await self._r.zremrangebyscore(k, 0, now - window)
        return int(await self._r.zcard(k))

    async def clear(self, key: str) -> None:
        await self._r.delete(f"maze:{key}")

    async def ban(self, key: str, seconds: int) -> None:
        await self._r.set(f"maze:{key}", "1", ex=seconds)

    async def is_banned(self, key: str) -> bool:
        return bool(await self._r.exists(f"maze:{key}"))


_STORE: DepthStore | None = None


def get_depth_store() -> DepthStore:
    global _STORE
    if _STORE is None:
        settings = get_settings()
        if settings.REDIS_URL:
            from redis.asyncio import Redis

            _STORE = RedisDepthStore(Redis.from_url(settings.REDIS_URL, decode_responses=True))
        else:
            _STORE = MemoryDepthStore()
    return _STORE


def reset_depth_store(store: DepthStore | None = None) -> None:
    """Swap or clear the store (tests)."""
    global _STORE
    _STORE = store


# --- keys -----------------------------------------------------------------

def _ip_key(ip: str) -> str:
    return f"ip:{ip}"


def _account_key(rate_key: str) -> str:
    return f"acct:{rate_key}"


def _ip_accounts_key(ip: str) -> str:
    return f"ipacct:{ip}"


# --- public API ------------------------------------------------------------

async def ip_depth(ip: str) -> int:
    return await get_depth_store().count(_ip_key(ip), time.time(), get_settings().MAZE_DEPTH_WINDOW_SECONDS)


async def account_depth(rate_key: str) -> int:
    return await get_depth_store().count(_account_key(rate_key), time.time(),
                                         get_settings().MAZE_DEPTH_WINDOW_SECONDS)


async def ip_distinct_accounts(ip: str) -> int:
    return await get_depth_store().count(_ip_accounts_key(ip), time.time(),
                                         get_settings().MAZE_DEPTH_WINDOW_SECONDS)


async def record_failure(ip: str | None, rate_key: str) -> None:
    """One failed (or refused) sign-in: raises IP depth, account depth, and the
    distinct-account count for this IP."""
    now = time.time()
    s = get_settings()
    store = get_depth_store()
    await store.add_event(_account_key(rate_key), uuid.uuid4().hex, now, s.MAZE_DEPTH_WINDOW_SECONDS)
    if ip:
        await store.add_event(_ip_key(ip), uuid.uuid4().hex, now, s.MAZE_DEPTH_WINDOW_SECONDS)
        await store.add_event(_ip_accounts_key(ip), rate_key, now, s.MAZE_DEPTH_WINDOW_SECONDS)


async def record_ip_failure(ip: str) -> None:
    """A failed sign-in where no account is identified yet (e.g. a rejected OAuth
    token). Raises IP depth only. It adds no distinct-account event, so it can
    never count toward the 50-account IP ban, which is for credential stuffing."""
    s = get_settings()
    await get_depth_store().add_event(_ip_key(ip), uuid.uuid4().hex, time.time(),
                                      s.MAZE_DEPTH_WINDOW_SECONDS)


async def clear_account_depth(rate_key: str) -> None:
    """A successful sign-in resets THIS account's depth only."""
    await get_depth_store().clear(_account_key(rate_key))


async def ban_ip(ip: str) -> None:
    await get_depth_store().ban(f"ban:ip:{ip}", get_settings().MAZE_DEPTH_BAN_SECONDS)


async def is_ip_banned(ip: str) -> bool:
    return await get_depth_store().is_banned(f"ban:ip:{ip}")


async def ban_account(rate_key: str) -> None:
    await get_depth_store().ban(f"ban:acct:{rate_key}", get_settings().MAZE_DEPTH_BAN_SECONDS)


async def is_account_banned(rate_key: str) -> bool:
    return await get_depth_store().is_banned(f"ban:acct:{rate_key}")
