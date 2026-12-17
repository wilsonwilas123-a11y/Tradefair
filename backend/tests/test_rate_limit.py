import fakeredis
import fakeredis.aioredis

from app.core.config import get_settings
from app.core.rate_limit import (
    RedisGlobalWindow,
    RedisLoginAttempts,
    RedisSlidingWindow,
)


async def test_redis_sliding_window_blocks_after_limit() -> None:
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = RedisSlidingWindow(client)

    for _ in range(3):
        assert await limiter.allow("otp:user:1", 3, 900) is True

    assert await limiter.allow("otp:user:1", 3, 900) is False
    assert await limiter.retry_after("otp:user:1", 900) > 0

    await limiter.reset_all()
    assert await limiter.allow("otp:user:1", 3, 900) is True


async def test_redis_login_attempts_lock_after_max_failures() -> None:
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = RedisLoginAttempts(client)
    settings = get_settings()
    key = "email:locked@example.com"

    assert await limiter.is_locked(key) is False

    for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS):
        await limiter.record_failure(key)

    assert await limiter.is_locked(key) is True
    retry_after = await limiter.retry_after(key)
    assert 0 < retry_after <= settings.LOGIN_LOCKOUT_SECONDS

    await limiter.clear(key)
    assert await limiter.is_locked(key) is False


async def test_redis_login_attempts_expire_old_failures() -> None:
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    limiter = RedisLoginAttempts(client)
    settings = get_settings()

    # A failure older than the lockout window must not count toward a lock.
    old = 1.0
    await client.zadd(
        "tf:rl:login:fail:email:old@example.com", {"stale": old}
    )
    await limiter.record_failure("email:old@example.com")

    assert await limiter.is_locked("email:old@example.com") is False


# --------------------------- F5: the global limiter must not be per-worker ---
# Measured on the running server: with `rate_limiter = RateLimiter()` hard-wired, a
# single-worker process throttled the 101st rotated-header request while a two-worker
# process on the same origin did not throttle until request 154. The published budget
# was a per-process budget, so deployment topology silently changed the limit.

import fakeredis

from app.core.security_middleware import get_window_limiter, rate_limiter


async def test_two_workers_share_one_redis_budget() -> None:
    """Two limiter instances, one fake Redis: the second must see the first's traffic."""
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    worker_a = RedisGlobalWindow(client)
    worker_b = RedisGlobalWindow(client)   # a separate process, same store

    allowed = []
    for index in range(4):
        store = worker_a if index % 2 == 0 else worker_b
        ok, headers = await store.is_allowed("ip:102.89.44.7", 3, 60)
        allowed.append((ok, headers["remaining"]))

    assert [ok for ok, _ in allowed] == [True, True, True, False], allowed
    assert [remaining for _, remaining in allowed] == [2, 1, 0, 0], allowed


async def test_shared_window_reports_a_full_headers_block() -> None:
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    store = RedisGlobalWindow(client)
    allowed, headers = await store.is_allowed("principal:trader-1", 2, 60)
    assert allowed is True
    assert headers["limit"] == 2 and headers["remaining"] == 1
    assert headers["reset"] > 0
    await store.reset()
    assert (await store.is_allowed("principal:trader-1", 2, 60))[0] is True


def test_window_store_follows_redis_url(monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    get_settings.cache_clear()
    try:
        assert get_window_limiter() is rate_limiter, "no REDIS_URL must keep the in-process store"
        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
        get_settings.cache_clear()
        assert isinstance(get_window_limiter(), RedisGlobalWindow)
    finally:
        monkeypatch.delenv("REDIS_URL", raising=False)
        get_settings.cache_clear()


async def test_middleware_charges_whichever_store_is_configured(monkeypatch) -> None:
    """The middleware must consult get_window_limiter(), not the module singleton."""
    from starlette.requests import Request
    from starlette.responses import Response

    from app.core import security_middleware as mw

    calls: list[tuple[str, int]] = []

    class Recording:
        async def is_allowed(self, key, max_requests, window_seconds):
            calls.append((key, max_requests))
            return True, {"limit": max_requests, "remaining": max_requests, "reset": 1}

    monkeypatch.setattr(mw, "get_window_limiter", lambda: Recording())

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "GET", "path": "/api/v1/businesses", "raw_path": b"/api/v1/businesses",
        "query_string": b"", "root_path": "", "scheme": "http",
        "server": ("testserver", 80), "client": ("197.210.1.5", 4000), "headers": [],
    }

    async def call_next(request: Request) -> Response:
        return Response(status_code=200)

    res = await mw.rate_limit_middleware(Request(scope), call_next, 10, 60)
    assert res.status_code == 200
    assert calls and calls[0][0] == "ip:197.210.1.5", calls
    assert res.headers["X-RateLimit-Limit"] == "10"
