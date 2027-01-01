import asyncio
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
import time

from app.core.config import LOCAL_ENVIRONMENTS, get_settings, secret_is_dev_default
from app.core.keys import KeySetError, get_keyset, refresh_remote_jwks
from app.core.behavioral import BehavioralMiddleware
from app.modules.auth.challenge_router import router as challenge_router
from app.core.maze import MazeMiddleware
from app.core.request_signing import RequestSigningMiddleware
from app.core.route_tokens import RouteTokenMiddleware
from app.core.security_middleware import SecurityMiddleware, rate_limit_middleware
from app.core.time import lagos_now
from app.db.base import Base
from app.core.log_retention import purge_expired_admin_logs
from app.db.session import AsyncSessionLocal, engine
from app.modules.auth.router import router as auth_router
from app.modules.admin.router import router as admin_router
from app.modules.billing.router import router as billing_router
from app.modules.communication.router import router as chat_router
from app.modules.markets.router import router as markets_router
from app.modules.recommendations.router import router as recommendations_router
from app.modules.seller_ads.router import business_router as seller_ads_business_router
from app.modules.seller_ads.router import public_router as seller_ads_public_router
from app.modules.partners.router import router as partners_router
from app.modules.payments.router import router as payments_router
from app.modules.perks.router import router as perks_router
from app.modules.marketplace.router import public_router as marketplace_public_router
from app.modules.marketplace.router import seller_router as marketplace_seller_router
from app.modules.trade.router import router as trade_router
from app.modules.businesses.router import router as businesses_router
from app.modules.invitations.router import (
    invitee_router as invitations_me_router,
    owner_router as invitations_owner_router,
    public_router as invitations_public_router,
)
from app.modules.system.router import router as system_router
from app.modules.ai.router import router as ai_router

# Ensure all models are registered on Base.metadata
import app.core.throttle  # noqa: F401
import app.modules.marketplace.models  # noqa: F401
import app.modules.communication.models  # noqa: F401
import app.modules.markets.models  # noqa: F401
import app.modules.partners.models  # noqa: F401
import app.modules.payments.models  # noqa: F401
import app.modules.perks.models  # noqa: F401
import app.modules.auth.models  # noqa: F401
import app.modules.admin.models  # noqa: F401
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


async def _admin_log_retention_loop(app: FastAPI) -> None:
    """Sweep admin-facing logs (platform audit + signing-checker flags) older
    than ``ADMIN_LOG_RETENTION_HOURS`` (24 h by default). Runs once at boot —
    so a restart also clears anything that aged out while down — then hourly.
    Server-side only; the swept rows are never sent to any device."""
    factory = getattr(app.state, "session_factory", None) or AsyncSessionLocal
    while True:
        try:
            swept = await purge_expired_admin_logs(factory)
            if swept:
                log.info("admin log retention swept %d expired rows", swept)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - housekeeping must not kill the app
            log.warning("admin log retention sweep failed: %s", exc)
        await asyncio.sleep(3600)


async def _payout_reminder_sweep_loop(app: FastAPI) -> None:
    """Periodically remind owners whose pending payout change is about to
    take effect (the timely path; effective_payout also arms it lazily on
    reads). Housekeeping failures are logged, never fatal."""
    from app.modules.payments.service import remind_due_payout_changes

    factory = getattr(app.state, "session_factory", None) or AsyncSessionLocal
    interval = max(30, get_settings().PAYOUT_REMINDER_SWEEP_INTERVAL_SECONDS)
    while True:
        try:
            async with factory() as session:
                reminded = await remind_due_payout_changes(session)
            if reminded:
                log.info("payout hold reminder sweep reminded %d owner(s)", reminded)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - housekeeping must not kill the app
            log.warning("payout reminder sweep failed: %s", exc)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # Outside a local sandbox the schema belongs to Alembic. Creating tables here as well
    # made the next migration fail with "already exists".
    if settings.APP_ENV in LOCAL_ENVIRONMENTS:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    task: asyncio.Task | None = None
    if settings.JWT_JWKS_URL:
        try:
            log.info("JWKS primed with %d keys", await refresh_remote_jwks())
        except Exception as exc:  # noqa: BLE001
            log.warning("initial JWKS fetch failed (%s); verification falls back to the local keyset", exc)
        task = asyncio.create_task(_jwks_refresh_loop())
    retention_task: asyncio.Task | None = None
    if settings.ADMIN_LOG_RETENTION_HOURS > 0:
        retention_task = asyncio.create_task(_admin_log_retention_loop(_app))
    reminder_task: asyncio.Task | None = None
    if settings.PAYOUT_REMINDER_SWEEP_INTERVAL_SECONDS > 0:
        reminder_task = asyncio.create_task(_payout_reminder_sweep_loop(_app))
    yield
    if task is not None:
        task.cancel()
    if retention_task is not None:
        retention_task.cancel()
    if reminder_task is not None:
        reminder_task.cancel()


def create_app() -> FastAPI:
    settings = get_settings()

    # Movement scoring must not enforce on uncalibrated thresholds (see config.py).
    # A warning everywhere; a refusal to start in production.
    from app.core.config import movement_calibration_problem
    calibration_problem = movement_calibration_problem(settings)
    if calibration_problem:
        if settings.APP_ENV == "production":
            raise RuntimeError(calibration_problem)
        log.warning("%s (allowed outside production)", calibration_problem)

    if settings.APP_ENV == "production":
        # Fail fast rather than silently running with the checked-in dev secret.
        if secret_is_dev_default(settings.SECRET_KEY):
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value in production."
            )
        # The request-signing master falls back to SECRET_KEY, so it inherits
        # the guard above; a *separate* signing secret must meet the same bar
        # before the checker is allowed to become the only lock on the API.
        if settings.REQUEST_SIGNING_REQUIRED and settings.REQUEST_SIGNING_SECRET and secret_is_dev_default(settings.REQUEST_SIGNING_SECRET):
            raise RuntimeError(
                "REQUEST_SIGNING_SECRET must be a strong random value in production."
            )
        if settings.JWT_ALLOW_HS256_LEGACY:
            raise RuntimeError(
                "JWT_ALLOW_HS256_LEGACY must stay false in production: no session was "
                "ever minted with HS256 here, so the window grants nothing and lets a "
                "leaked SECRET_KEY mint tokens that survive RS256 key rotation."
            )
        # Shared state. Lockouts, rate limits, step-up attempts and the PoW climb live in
        # KV. Without REDIS_URL each worker keeps its own copy and it resets on restart.
        if not settings.REDIS_URL:
            raise RuntimeError(
                "REDIS_URL must be set in production: the in-process fallback gives each worker "
                "its own rate limits, lockouts and step-up attempts."
            )
        # The audit log is encrypted to a public key. Without it the audit writer cannot run,
        # so refuse to start rather than fail on the first audited action.
        if settings.AUDIT_LOG_MODE == "asymmetric" and not settings.AUDIT_LOG_PUBLIC_KEY:
            raise RuntimeError(
                "AUDIT_LOG_PUBLIC_KEY must be set in production (AUDIT_LOG_MODE=asymmetric)."
            )
        if settings.PAYMENTS_DEV_PROVIDER:
            raise RuntimeError("PAYMENTS_DEV_PROVIDER must be false in production.")
        if not settings.CORS_ALLOWED_ORIGINS or any(
            "localhost" in origin or "127.0.0.1" in origin for origin in settings.CORS_ALLOWED_ORIGINS
        ):
            raise RuntimeError(
                "CORS_ALLOWED_ORIGINS must list the production app origins, with no localhost entries."
            )
        # A production process must not mint a throwaway keyset at boot: the key
        # would vanish on restart and every token issued with it would become
        # unverifiable. Mount a keyset instead (see docs/KEY_MANAGEMENT.md).
        if (settings.JWT_SIGNING_ALGORITHM or "RS256").upper() == "RS256" and not settings.JWT_JWKS_URL:
            try:
                get_keyset().load()
            except KeySetError as exc:
                raise RuntimeError(str(exc)) from exc

    if settings.JWT_ALLOW_HS256_LEGACY and settings.APP_ENV == "staging":
        log.warning(
            "JWT_ALLOW_HS256_LEGACY is on in staging: HS256 tokens will be trusted "
            "against SECRET_KEY, and they survive an RS256 key rotation. Close the "
            "window unless this release really is the cutover."
        )

    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.APP_ENV == "production" else "/docs",
        redoc_url=None if settings.APP_ENV == "production" else "/redoc",
        openapi_url=None if settings.APP_ENV == "production" else "/openapi.json",
    )

    # Session factory handle for middleware that must record server-side
    # security events (request signing flags). Tests point this at their own
    # engine; production uses the real factory.
    app.state.session_factory = AsyncSessionLocal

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

    # Add rate limiting middleware. The budget comes from settings so the number
    # appears in exactly one place; the bucket keys are derived inside
    # rate_limit_middleware from the verified subject and the observed origin.
    @app.middleware("http")
    async def rate_limiter(request: Request, call_next):
        return await rate_limit_middleware(
            request,
            call_next,
            max_requests=settings.RATE_LIMIT_MAX_REQUESTS,
            window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
        )

    # Request timing middleware + one structured access-log line per request.
    # Method/path/status/latency only — never headers or bodies, so the log
    # doubles as a safe analytics feed (slow endpoints, error rates by route)
    # without becoming a place secrets can leak into.
    access_log = logging.getLogger("tradefair.access")

    # Auth responses carry session-bound data: never let a browser or proxy cache them.
    # setdefault keeps any stricter or explicit header an auth route already sets.
    @app.middleware("http")
    async def no_store_auth_responses(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/v1/auth/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.middleware("http")
    async def add_timing_header(request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time
        response.headers["X-Process-Time"] = str(process_time)
        access_log.info(
            "%s %s %s %.1fms",
            request.method,
            request.url.path,
            response.status_code,
            process_time * 1000,
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.CORS_ALLOWED_ORIGINS),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        # Browsers hide non-safelisted response headers from cross-origin JS.
        # The step-up prompt needs X-Step-Up-Required to be readable.
        expose_headers=["X-Step-Up-Required", "X-TF-Server-Time"],
    )

    # GZip compression
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # Route tokens (Layer 4): /api/r/{token}/... is rewritten to the real route. Added
    # before the signing checker so it sits inside it (outermost first: maze, behavioral,
    # signing, route tokens). Inert until ROUTE_TOKENS_REQUIRED is on.
    app.add_middleware(RouteTokenMiddleware)

    # Request-signature checker (the lock): added last so it is the outermost
    # layer — unsigned or badly-signed app traffic is refused before routing,
    # auth dependencies or handlers spend anything on it. Inert for unsigned
    # traffic until REQUEST_SIGNING_REQUIRED is flipped (see
    # app/core/request_signing.py for the rollout contract).
    app.add_middleware(RequestSigningMiddleware)

    # Behavioral detection: added before the maze so it sits INSIDE it —
    # an account enumerating distinct unseen resources (authenticated
    # 404 probing) is flagged into the risk feed, while decoy responses
    # the maze serves itself never reach this layer. Flag-only: it never
    # alters a response (see app/core/behavioral.py).
    app.add_middleware(BehavioralMiddleware)

    # The maze (decoy endpoints): added after the signing checker so it is
    # the outermost layer — decoy paths terminate here with responses whose
    # headers are cloned from real twin routes inside, and never reach
    # routing or the checker. All other traffic falls through untouched.
    app.add_middleware(MazeMiddleware)

    @app.get("/health", tags=["System"])
    async def health_check() -> dict[str, str]:
        return {
            "status": "ok",
            "currency": settings.DEFAULT_CURRENCY,
            "timezone": settings.DEFAULT_TIMEZONE,
            "lagos_time": lagos_now().isoformat(),
        }

    app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
    # Image-challenge endpoints (Layer 2): /auth/challenge/pow, /auth/challenge, frame, solve.
    app.include_router(challenge_router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin_router, prefix=settings.API_V1_PREFIX)
    app.include_router(businesses_router, prefix=settings.API_V1_PREFIX)
    app.include_router(billing_router, prefix=settings.API_V1_PREFIX)
    app.include_router(trade_router, prefix=settings.API_V1_PREFIX)
    app.include_router(marketplace_public_router, prefix=settings.API_V1_PREFIX)
    app.include_router(marketplace_seller_router, prefix=settings.API_V1_PREFIX)
    app.include_router(chat_router, prefix=settings.API_V1_PREFIX)
    app.include_router(markets_router, prefix=settings.API_V1_PREFIX)
    app.include_router(recommendations_router, prefix=settings.API_V1_PREFIX)
    app.include_router(partners_router, prefix=settings.API_V1_PREFIX)
    app.include_router(payments_router, prefix=settings.API_V1_PREFIX)
    app.include_router(perks_router, prefix=settings.API_V1_PREFIX)
    app.include_router(ai_router, prefix=settings.API_V1_PREFIX)
    app.include_router(seller_ads_business_router, prefix=settings.API_V1_PREFIX)
    app.include_router(seller_ads_public_router, prefix=settings.API_V1_PREFIX)
    # Invitations live in their own module but wear three prefixes: the owner surface hangs off
    # /businesses/{id}, the invitee surface is /me/invitations, and the invite link resolves
    # without any authentication. Mounted after the businesses router so the existing
    # /businesses/{business_id} route keeps its own match order for everything else.
    app.include_router(invitations_owner_router, prefix=settings.API_V1_PREFIX)
    app.include_router(invitations_me_router, prefix=settings.API_V1_PREFIX)
    app.include_router(invitations_public_router, prefix=settings.API_V1_PREFIX)
    # System router carries its own paths (/health/services) — no prefix.
    app.include_router(system_router)
    return app


app = create_app()