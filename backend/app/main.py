import asyncio
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
import logging

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
import time

from app.core.config import get_settings
from app.core.keys import KeySetError, get_keyset, refresh_remote_jwks
from app.core.security_middleware import SecurityMiddleware, rate_limit_middleware
from app.core.time import lagos_now
from app.db.base import Base
from app.db.session import engine
from app.modules.auth.router import router as auth_router
from app.modules.billing.router import router as billing_router
from app.modules.trade.router import router as trade_router
from app.modules.businesses.router import router as businesses_router
from app.modules.system.router import router as system_router

# Ensure all models are registered on Base.metadata
import app.modules.auth.models  # noqa: F401
import app.modules.billing.models  # noqa: F401  (plans, subscriptions, audit trail)
import app.modules.trade.models  # noqa: F401  (products, stock, sales, expenses, bills)
import app.modules.businesses.models  # noqa: F401


log = logging.getLogger("tradefair.startup")


async def _jwks_refresh_loop() -> None:
    """Keep a verifier-only deployment's JWKS cache warm.

    Verification never blocks on network I/O: request handlers read the process
    cache this task maintains (see app.core.keys.resolve_verification_key).
    """
    settings = get_settings()
    interval = max(30, settings.JWT_JWKS_REFRESH_SECONDS)
    while True:
        try:
            count = await refresh_remote_jwks()
            log.info("JWKS cache refreshed (%d keys)", count)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - a bad fetch must not kill the app
            log.warning("JWKS refresh failed: %s", exc)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    settings = get_settings()
    task: asyncio.Task | None = None
    if settings.JWT_JWKS_URL:
        try:
            log.info("JWKS primed with %d keys", await refresh_remote_jwks())
        except Exception as exc:  # noqa: BLE001
            log.warning("initial JWKS fetch failed (%s); verification falls back to the local keyset", exc)
        task = asyncio.create_task(_jwks_refresh_loop())
    yield
    if task is not None:
        task.cancel()


def create_app() -> FastAPI:
    settings = get_settings()

    if settings.APP_ENV == "production":
        # Fail fast rather than silently running with the checked-in dev secret.
        if "dev-only-insecure" in settings.SECRET_KEY or len(settings.SECRET_KEY) < 32:
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value in production."
            )
        # A production process must not mint a throwaway keyset at boot: the key
        # would vanish on restart and every token issued with it would become
        # unverifiable. Mount a keyset instead (see docs/KEY_MANAGEMENT.md).
        if (settings.JWT_SIGNING_ALGORITHM or "RS256").upper() == "RS256" and not settings.JWT_JWKS_URL:
            try:
                get_keyset().load()
            except KeySetError as exc:
                raise RuntimeError(str(exc)) from exc
        if settings.JWT_ALLOW_HS256_LEGACY:
            log.warning(
                "JWT_ALLOW_HS256_LEGACY is on: pre-migration HS256 tokens are still "
                "accepted. Turn it off once every old refresh token has rotated out."
            )

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.APP_ENV == "production" else "/docs",
        redoc_url=None if settings.APP_ENV == "production" else "/redoc",
        openapi_url=None if settings.APP_ENV == "production" else "/openapi.json",
    )

    # Add security middleware (must be first to catch all requests)
    app.add_middleware(
        SecurityMiddleware,
        # "/health" also exempts its sub-paths (see SecurityMiddleware._is_excluded),
        # so new probes like /health/services need no extra wiring.
        excluded_paths=[
            "/health",
            "/health/services",
            "/.well-known/jwks.json",
            "/docs",
            "/redoc",
            "/openapi.json",
        ],
    )

    # Add rate limiting middleware
    @app.middleware("http")
    async def rate_limiter(request: Request, call_next):
        return await rate_limit_middleware(request, call_next, max_requests=100, window_seconds=60)

    # Request timing middleware
    @app.middleware("http")
    async def add_timing_header(request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time
        response.headers["X-Process-Time"] = str(process_time)
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://localhost:8081"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # GZip compression
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    @app.get("/health", tags=["System"])
    async def health_check() -> dict[str, str]:
        return {
            "status": "ok",
            "currency": settings.DEFAULT_CURRENCY,
            "timezone": settings.DEFAULT_TIMEZONE,
            "lagos_time": lagos_now().isoformat(),
        }

    app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
    app.include_router(businesses_router, prefix=settings.API_V1_PREFIX)
    app.include_router(billing_router, prefix=settings.API_V1_PREFIX)
    app.include_router(trade_router, prefix=settings.API_V1_PREFIX)
    # System router carries its own paths (/health/services) — no prefix.
    app.include_router(system_router)
    return app


app = create_app()