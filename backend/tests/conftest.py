from collections.abc import AsyncGenerator, Generator
import os

import os

os.environ.setdefault("MAZE_PUZZLE_REQUIRED", "false")  # see maze_puzzle; suite default
# Depth delays would push a sign-in lockout window past its length in tests. The
# depth suite sets its own timing; production keeps the real defaults.
os.environ.setdefault("MAZE_DEPTH_DELAY_PER_LEVEL", "0")
os.environ.setdefault("MAZE_DEPTH_TARPIT_SECONDS", "0")
# Trips are recorded inline in the suite so an assertion right after a request sees the
# row. The background path has its own test that turns it on.
os.environ.setdefault("MAZE_RECORD_IN_BACKGROUND", "false")
# Audit records are encrypted to a public key. A throwaway pair per run keeps the audit
# tests real without a checked-in key; the private half is discarded.
from app.core.audit_crypto import generate_asymmetric_keypair as _gen_audit_keys  # noqa: E402
os.environ.setdefault("AUDIT_LOG_PUBLIC_KEY", _gen_audit_keys()[1])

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
from app.core.keys import reset_keyset_cache
from app.core.kv import reset_kv
from app.core.rate_limit import login_attempt_limiter, otp_request_limiter
from app.core.security_middleware import rate_limiter
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app


@pytest.fixture(autouse=True)
async def reset_rate_limiters() -> None:
    """Keep limiter state from leaking between tests."""
    # The middleware limiter is a module-level singleton: without clearing it, a
    # test that fires >100 requests would make every later test 429.
    rate_limiter.reset()
    await login_attempt_limiter.reset_all()
    await otp_request_limiter.reset_all()
    # Per-fingerprint PoW climb counters are per-test state too.
    reset_kv()


@pytest.fixture(autouse=True)
def fresh_depth_store() -> Generator[None, None, None]:
    """Per-address and per-account failure depth is process-wide. Without a reset, failures from one test
    count against every later test that signs in from the same test address (127.0.0.1)."""
    from app.core import maze_depth

    maze_depth.reset_depth_store()
    yield
    maze_depth.reset_depth_store()


@pytest.fixture(autouse=True, scope="session")
def shared_test_keyset(tmp_path_factory) -> Generator[str, None, None]:
    """One throwaway RS256 keyset for the whole run, outside the repository.

    Without this the suite would auto-generate ./keys/jwt inside the working
    tree. Tests that need their own keyset override JWT_KEYSET_DIR.
    """
    directory = tmp_path_factory.mktemp("jwt-keys")
    os.environ["JWT_KEYSET_DIR"] = str(directory)
    # The suite drives most endpoints with plain bearer tokens, so it pins
    # the pre-lock verify-if-present mode; the signing tests flip
    # REQUEST_SIGNING_REQUIRED on themselves.
    os.environ["REQUEST_SIGNING_REQUIRED"] = "false"
    # Enforcement ships ON by default; the general suite drives checkout /
    # payout flows without device grants, so it pins the flag off the same
    # way (attestation suites flip it on themselves). Tarpit delays pin to
    # 0 here too — timing sleeps have no place in the bulk suite; the
    # pinning suite sets its own bounds where it measures them.
    os.environ["ATTESTATION_REQUIRED"] = "false"
    os.environ["ATTESTATION_FAIL_DELAY_MIN_SECONDS"] = "0"
    os.environ["ATTESTATION_FAIL_DELAY_MAX_SECONDS"] = "0"
    # Register enforces PoW by default (POW_REQUIRED_REGISTER=True). The bulk suite registers
    # plain accounts, so it pins the flag off; the PoW suites turn it on themselves.
    os.environ["POW_REQUIRED_REGISTER"] = "false"
    get_settings.cache_clear()
    reset_keyset_cache()
    yield str(directory)
    os.environ.pop("JWT_KEYSET_DIR", None)
    os.environ.pop("REQUEST_SIGNING_REQUIRED", None)
    os.environ.pop("ATTESTATION_REQUIRED", None)
    os.environ.pop("ATTESTATION_FAIL_DELAY_MIN_SECONDS", None)
    os.environ.pop("ATTESTATION_FAIL_DELAY_MAX_SECONDS", None)
    os.environ.pop("POW_REQUIRED_REGISTER", None)
    reset_keyset_cache()
    get_settings.cache_clear()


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


def _test_db_url() -> str:
    """Where the suite's tables live.

    Default is an in-memory SQLite database, which is what makes the suite fast and dependency-free.
    ``TF_TEST_DB_URL`` points the *same* tests at a real server instead — the reason it is an env var
    rather than a separate file is that the engine-specific failures worth catching (JSON columns in
    ``GROUP BY``, strict ``GROUP BY`` itself, ``DateTime(timezone=True)`` coming back naive on one engine
    and aware on the other, server-side default ordering) only appear when the existing assertions are
    run unchanged. A parallel Postgres suite drifts: it gets edited until it passes.
    """
    return os.environ.get("TF_TEST_DB_URL", "sqlite+aiosqlite:///:memory:")


@pytest.fixture
async def engine() -> AsyncGenerator[AsyncEngine, None]:
    url = _test_db_url()
    engine = create_async_engine(url, future=True)
    try:
        if ":memory:" not in url:
            # A server database outlives the process, so yesterday's rows would be today's failing
            # count assertions. Drop first: this fixture is function-scoped, and a suite run against a
            # shared database must still start from an empty one.
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
                await conn.run_sync(Base.metadata.create_all)
        else:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        yield engine
    finally:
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
    # Middleware records security events outside the get_db dependency;
    # point it at the test engine the same way.
    app.state.session_factory = session_factory

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


@pytest.fixture
def client_at(session_factory: async_sessionmaker[AsyncSession]):
    """Factory for extra clients whose requests arrive from a chosen
    source IP (ASGITransport ``client=``). The default test client
    shares one IP across a whole test - exactly the shared-NAT case
    maze/block policies must distinguish from a second caller."""
    def _make(ip: str) -> AsyncClient:
        app = create_app()
        app.state.session_factory = session_factory

        async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
            async with session_factory() as session:
                yield session

        app.dependency_overrides[get_db] = override_get_db
        transport = ASGITransport(app=app, client=(ip, 50000))
        return AsyncClient(transport=transport, base_url="http://test")

    return _make


# Fixed OTP for tests: app.modules.auth.service.secrets.randbelow is patched so
# the code is deterministic without reading it out of the response (the API
# deliberately never returns it).
OTP_CODE = "123456"


async def complete_phone_verification(
    client,
    token: str,
    phone: str,
    *,
    country_code: str = "NG",
    change: bool = False,
) -> dict:
    """Verify ``phone`` by OTP and return the new (full-access) session payload.

    Registration no longer verifies a number, so this is the step that turns a
    restricted session into an entitled one. The original access token is
    revoked by the server on success, which is why the caller must use the
    tokens from this response.
    """
    from unittest.mock import patch

    headers = {"Authorization": f"Bearer {token}"}
    # A verified account replaces its number through the change endpoints, which
    # are the audited and rate-limited path.
    base = "/api/v1/auth/phone/change" if change else "/api/v1/auth/phone"
    with patch("app.modules.auth.service.secrets.randbelow", lambda _: int(OTP_CODE)):
        requested = await client.post(
            f"{base}/request-otp",
            headers=headers,
            json={"phone": phone, "country_code": country_code},
        )
        assert requested.status_code == 202, requested.text
        verified = await client.post(
            f"{base}/confirm-otp" if change else f"{base}/verify-otp",
            headers=headers,
            json={"phone": phone, "country_code": country_code, "otp": OTP_CODE},
        )
    assert verified.status_code == 200, verified.text
    return verified.json()
