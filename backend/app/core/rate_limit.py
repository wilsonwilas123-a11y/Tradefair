"""Rate limiting for login attempts and OTP requests.

Storage is in-process by default. Set ``REDIS_URL`` to share limits across
workers; the public API is identical either way. The Redis implementation
uses plain sorted-set commands (no Lua), so under a rare concurrent race the
limit may be overshot by one request, which is acceptable for throttling.
"""

from collections import OrderedDict, deque
import threading
import time
from typing import Protocol
import uuid

from redis.asyncio import Redis

from app.core.config import get_settings

KEY_PREFIX = "tf:rl"


class SlidingWindowLimiter(Protocol):
    async def allow(self, key: str, limit: int, window_seconds: int) -> bool: ...

    async def retry_after(self, key: str, window_seconds: int) -> int: ...

    async def reset_all(self) -> None: ...


class LoginAttemptLimiter(Protocol):
    async def is_locked(self, key: str) -> bool: ...

    async def retry_after(self, key: str) -> int: ...

    async def record_failure(self, key: str) -> None: ...

    async def clear(self, key: str) -> None: ...

    async def reset_all(self) -> None: ...


MAX_IN_MEMORY_KEYS = 8192


class InMemorySlidingWindow:
    """Counts events in a rolling window."""

    def __init__(self, max_keys: int = MAX_IN_MEMORY_KEYS) -> None:
        self._events: OrderedDict[str, deque[float]] = OrderedDict()
        self._max_keys = max_keys
        self._lock = threading.Lock()

    async def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events.get(key)
            if events is None:
                if len(self._events) >= self._max_keys:
                    stale = [k for k, q in self._events.items() if not q or q[-1] <= cutoff]
                    for k in stale:
                        del self._events[k]
                    while len(self._events) >= self._max_keys:
                        self._events.popitem(last=False)
                events = deque()
                self._events[key] = events
            else:
                self._events.move_to_end(key)
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            return True

    async def retry_after(self, key: str, window_seconds: int) -> int:
        now = time.monotonic()
        with self._lock:
            events = self._events.get(key)
            if not events:
                return 0
            return max(1, int(window_seconds - (now - events[0])) + 1)

    async def reset_all(self) -> None:
        with self._lock:
            self._events.clear()


class InMemoryLoginAttempts:
    """Locks a normalized login identifier after repeated failures."""

    def __init__(self, max_keys: int = MAX_IN_MEMORY_KEYS) -> None:
        self._failures: OrderedDict[str, deque[float]] = OrderedDict()
        self._locked_until: dict[str, float] = {}
        self._max_keys = max_keys
        self._lock = threading.Lock()

    async def is_locked(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            until = self._locked_until.get(key)
            if until is None:
                return False
            if now < until:
                return True
            self._locked_until.pop(key, None)
            self._failures.pop(key, None)
            return False

    async def retry_after(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            until = self._locked_until.get(key)
            if until is None or now >= until:
                return 0
            return int(until - now) + 1

    async def record_failure(self, key: str) -> None:
        settings = get_settings()
        now = time.monotonic()
        cutoff = now - settings.LOGIN_LOCKOUT_SECONDS
        with self._lock:
            failures = self._failures.get(key)
            if failures is None:
                if len(self._failures) >= self._max_keys:
                    stale = [
                        k for k, q in self._failures.items()
                        if (not q or q[-1] <= cutoff) and self._locked_until.get(k, 0.0) <= now
                    ]
                    for k in stale:
                        self._failures.pop(k, None)
                        self._locked_until.pop(k, None)
                    while len(self._failures) >= self._max_keys:
                        evicted, _ = self._failures.popitem(last=False)
                        self._locked_until.pop(evicted, None)
                failures = deque()
                self._failures[key] = failures
            else:
                self._failures.move_to_end(key)
            while failures and failures[0] <= cutoff:
                failures.popleft()
            failures.append(now)
            if len(failures) >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
                self._locked_until[key] = now + settings.LOGIN_LOCKOUT_SECONDS

    async def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    async def reset_all(self) -> None:
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()


class RedisSlidingWindow:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def _full_key(self, key: str) -> str:
        return f"{KEY_PREFIX}:{key}"

    async def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.time()
        cutoff = now - window_seconds
        full_key = self._full_key(key)
        pipe = self._client.pipeline(transaction=False)
        pipe.zremrangebyscore(full_key, "-inf", cutoff)
        pipe.zcard(full_key)
        _, count = await pipe.execute()
        if count >= limit:
            return False
        member = f"{now}:{uuid.uuid4().hex}"
        await self._client.zadd(full_key, {member: now})
        await self._client.expire(full_key, window_seconds + 1)
        return True

    async def retry_after(self, key: str, window_seconds: int) -> int:
        oldest = await self._client.zrange(
            self._full_key(key), 0, 0, withscores=True
        )
        if not oldest:
            return 0
        return max(1, int(window_seconds - (time.time() - oldest[0][1])) + 1)

    async def reset_all(self) -> None:
        keys = [key async for key in self._client.scan_iter(f"{KEY_PREFIX}:*")]
        if keys:
            await self._client.delete(*keys)


class RedisGlobalWindow:
    """The global request limiter's shared counter.

    ``rate_limit_middleware`` used to be hard-wired to an in-process
    ``RateLimiter``, so the advertised 100 req/60 s was really 100 req/60 s *per
    worker*: measured on the running server, a single-worker process answered the
    first 101st rotated-header request with 429 while an identical two-worker
    process on the same origin did not throttle until request 154. Setting
    ``REDIS_URL`` now makes every worker charge the same bucket.

    It returns the middleware's ``(allowed, headers)`` shape rather than a bare bool
    because the throttle response publishes X-RateLimit-Remaining on every request,
    which needs the post-decrement count in the same round trip.
    """

    def __init__(self, client: Redis) -> None:
        self._client = client

    def _full_key(self, key: str) -> str:
        return f"{KEY_PREFIX}:global:{key}"

    async def is_allowed(
        self, key: str, max_requests: int, window_seconds: int
    ) -> tuple[bool, dict[str, int]]:
        now = time.time()
        cutoff = now - window_seconds
        full_key = self._full_key(key)
        pipe = self._client.pipeline(transaction=False)
        pipe.zremrangebyscore(full_key, "-inf", cutoff)
        pipe.zcard(full_key)
        _, count = await pipe.execute()
        allowed = count < max_requests
        if allowed:
            member = f"{now}:{uuid.uuid4().hex}"
            await self._client.zadd(full_key, {member: now})
            await self._client.expire(full_key, window_seconds + 1)
        used = count + (1 if allowed else 0)
        return allowed, {
            "limit": max_requests,
            "remaining": max(0, max_requests - used),
            "reset": int(now + window_seconds),
        }

    async def reset(self) -> None:
        keys = [key async for key in self._client.scan_iter(f"{KEY_PREFIX}:global:*")]
        if keys:
            await self._client.delete(*keys)


class RedisLoginAttempts:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def _failures_key(self, key: str) -> str:
        return f"{KEY_PREFIX}:login:fail:{key}"

    def _lock_key(self, key: str) -> str:
        return f"{KEY_PREFIX}:login:lock:{key}"

    async def is_locked(self, key: str) -> bool:
        return bool(await self._client.exists(self._lock_key(key)))

    async def retry_after(self, key: str) -> int:
        ttl = await self._client.ttl(self._lock_key(key))
        return max(0, ttl)

    async def record_failure(self, key: str) -> None:
        settings = get_settings()
        now = time.time()
        cutoff = now - settings.LOGIN_LOCKOUT_SECONDS
        failures_key = self._failures_key(key)
        member = f"{now}:{uuid.uuid4().hex}"
        pipe = self._client.pipeline(transaction=False)
        pipe.zremrangebyscore(failures_key, "-inf", cutoff)
        pipe.zadd(failures_key, {member: now})
        pipe.expire(failures_key, settings.LOGIN_LOCKOUT_SECONDS + 1)
        pipe.zcard(failures_key)
        results = await pipe.execute()
        count = results[-1]
        if count >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
            await self._client.set(
                self._lock_key(key), "1", ex=settings.LOGIN_LOCKOUT_SECONDS
            )

    async def clear(self, key: str) -> None:
        await self._client.delete(self._failures_key(key), self._lock_key(key))

    async def reset_all(self) -> None:
        keys = [
            key
            async for key in self._client.scan_iter(f"{KEY_PREFIX}:login:*")
        ]
        if keys:
            await self._client.delete(*keys)


def build_sliding_window() -> SlidingWindowLimiter:
    """A fresh rolling-window counter set, on Redis when the deployment has it.

    Exposed so a feature with its own budget (the AI chat, say) does not share a key namespace with the login
    throttles. With Redis configured, a limit like "4 a minute" means four per user across all workers, which
    is the only version of the rule that survives the app running more than one process.
    """
    settings = get_settings()
    if settings.REDIS_URL:
        client: Redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)
        return RedisSlidingWindow(client)
    return InMemorySlidingWindow()


def _build_limiters() -> tuple[LoginAttemptLimiter, SlidingWindowLimiter]:
    settings = get_settings()
    if settings.REDIS_URL:
        client: Redis = Redis.from_url(settings.REDIS_URL, decode_responses=True)
        return RedisLoginAttempts(client), RedisSlidingWindow(client)
    return InMemoryLoginAttempts(), InMemorySlidingWindow()


login_attempt_limiter, otp_request_limiter = _build_limiters()
