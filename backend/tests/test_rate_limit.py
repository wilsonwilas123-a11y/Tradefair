import fakeredis.aioredis

from app.core.config import get_settings
from app.core.rate_limit import RedisLoginAttempts, RedisSlidingWindow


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
