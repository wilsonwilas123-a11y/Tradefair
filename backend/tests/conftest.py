from collections.abc import AsyncGenerator, Generator

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings
from app.core.rate_limit import login_attempt_limiter, otp_request_limiter
from app.core.security_middleware import ip_blocker, rate_limiter
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app


@pytest.fixture(autouse=True)
async def reset_rate_limiters() -> None:
    """Keep limiter state from leaking between tests."""
    ip_blocker.reset()
    # The middleware limiter is a module-level singleton: without clearing it, a
    # test that fires >100 requests would make every later test 429.
    rate_limiter.reset()
    await login_attempt_limiter.reset_all()
    await otp_request_limiter.reset_all()


@pytest.fixture(autouse=True)
def reset_settings_cache() -> Generator[None, None, None]:
    """Isolate the cached Settings between tests.

    Tests that monkeypatch ``*_SERVICE_URL`` env vars would otherwise leave
    their config behind in ``get_settings``' lru_cache once monkeypatch undoes
    the variable, so later tests would see services as remote.
    """
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
async def engine() -> AsyncGenerator[AsyncEngine, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@pytest.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
