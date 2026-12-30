"""Small key-value store with TTLs for short-lived security state: PoW seeds,
challenge state, single-use marks, and fixed-window counters.

Redis when REDIS_URL is set (shared across workers). Otherwise in-process,
which is for local development only: not shared, lost on restart."""

from __future__ import annotations

import time
from typing import Any

from app.core.config import get_settings


class KV:
    def __init__(self, client: Any | None = None) -> None:
        self._r = client
        self._mem: dict[str, tuple[float, str]] = {}

    def _live(self, key: str) -> str | None:
        entry = self._mem.get(key)
        if entry is None:
            return None
        if entry[0] <= time.time():
            self._mem.pop(key, None)
            return None
        return entry[1]

    async def put(self, key: str, value: str, ttl: int) -> None:
        if self._r is not None:
            await self._r.set(f"kv:{key}", value, ex=ttl)
        else:
            self._mem[key] = (time.time() + ttl, value)

    async def get(self, key: str) -> str | None:
        if self._r is not None:
            return await self._r.get(f"kv:{key}")
        return self._live(key)

    async def take(self, key: str) -> str | None:
        """Read and delete in one step."""
        if self._r is not None:
            return await self._r.getdel(f"kv:{key}")
        value = self._live(key)
        self._mem.pop(key, None)
        return value

    async def mark(self, key: str, ttl: int) -> bool:
        """Set only if absent. True the first time, False after (single-use marks)."""
        if self._r is not None:
            return bool(await self._r.set(f"kv:{key}", "1", nx=True, ex=ttl))
        if self._live(key) is not None:
            return False
        self._mem[key] = (time.time() + ttl, "1")
        return True

    async def incr(self, key: str, window: int) -> int:
        """Fixed-window counter: the window opens on the first increment."""
        if self._r is not None:
            n = int(await self._r.incr(f"kv:{key}"))
            if n == 1:
                await self._r.expire(f"kv:{key}", window)
            return n
        current = self._live(key)
        if current is None:
            self._mem[key] = (time.time() + window, "1")
            return 1
        n = int(current) + 1
        expires = self._mem[key][0]
        self._mem[key] = (expires, str(n))
        return n


_KV: KV | None = None


def get_kv() -> KV:
    global _KV
    if _KV is None:
        settings = get_settings()
        if settings.REDIS_URL:
            from redis.asyncio import Redis

            _KV = KV(Redis.from_url(settings.REDIS_URL, decode_responses=True))
        else:
            _KV = KV()
    return _KV


def reset_kv(kv: KV | None = None) -> None:
    global _KV
    _KV = kv
