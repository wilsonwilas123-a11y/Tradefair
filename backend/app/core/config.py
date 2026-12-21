from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

# The checked-in development secret. Named once so every guard that asks "is this
# still the public demo key?" agrees on the answer.
DEV_SECRET_KEY_DEFAULT = "dev-only-insecure-secret-key-change-in-production-32bytes"
# Environments where using it is acceptable, because nothing real is served there.
LOCAL_ENVIRONMENTS = frozenset({"development", "test", "local"})


def secret_is_dev_default(secret: str) -> bool:
    """True when the signing secret is still the one published in this repository.

    A repo-readable attacker can mint HS256 tokens with it, so it must never be
    what a deployed process trusts.
    """
    return secret == DEV_SECRET_KEY_DEFAULT or "dev-only-insecure" in secret or len(secret) < 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "TradeFair API"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = DEV_SECRET_KEY_DEFAULT
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    # `nbf` and `iat` are stamped by whichever process minted the token, and
    # `decode_token` enforces them. With no leeway the minting clock and the
    # verifying clock must agree to the second, so two replicas a second apart
    # -- or one container whose clock steps during an NTP correction -- reject a
    # freshly minted token and answer 401 "Invalid or expired access token."
    # The person holding it did nothing wrong; they were just verified by a
    # clock that has not caught up yet. Seconds of slack absorb that without
    # extending any lifetime: `exp` is still measured from the mint.
    JWT_CLOCK_SKEW_SECONDS: int = 5

    # --- Entitlements: server-side eligibility -------------------------------
    # Country calling codes whose VERIFIED numbers get full access. This is a
    # policy list, not a product opinion: change it in the environment.
    FULL_ACCESS_PHONE_PREFIXES: str = "+234"
    # Incident escape hatch. When false every account is treated as full access
    # so broken entitlement data cannot brick the product.
    ENTITLEMENTS_ENABLED: bool = True

    # Payment provider wiring. Nothing here is a credential and nothing here
    # enables a real charge: the dev provider is loopback-only and refuses to
    # run when APP_ENV=production.
    # Anti-abuse for verified-number changes: entitlement follows the phone, so a
    # SIM-swap or a hijacked session that swaps numbers is capped by count per
    # rolling window and recorded in the eligibility audit trail.
    PHONE_CHANGE_LIMIT_30_DAYS: int = 3

    PAYMENTS_DEV_PROVIDER: bool = False
    PAYMENTS_WEBHOOK_SECRET: str = ""

    # --- Token signing: HS256 -> RS256 migration -----------------------------
    # RS256 means only auth needs the private key; other services verify with
    # public keys from JWT_KEYSET_DIR or a cached JWKS document.
    JWT_SIGNING_ALGORITHM: str = "RS256"
    JWT_ISSUER: str = "tradefair"
    JWT_AUDIENCE: str = "tradefair-app"
    # Migration window. Nothing was ever deployed while HS256 was the only signer,
    # so no real session carries an HS256 token and the window starts closed.
    # create_app() refuses to boot with this on in production, and decode_token()
    # refuses HS256 outside local environments while SECRET_KEY is still the value
    # committed to this repository — an open window makes that secret a signing key
    # whose tokens survive an RS256 rotation.
    JWT_ALLOW_HS256_LEGACY: bool = False
    # Directory holding private_<kid>.pem / public_<kid>.pem / keyset.json.
    # Blank uses ./keys/jwt, which is gitignored. Mount a secret here in prod:
    # the app auto-creates a keyset in development only, never in production.
    JWT_KEYSET_DIR: str | None = None
    # For deployments that verify but must never hold a private key.
    JWT_JWKS_URL: str | None = None
    JWT_JWKS_FETCH_TIMEOUT_SECONDS: float = 5.0
    JWT_JWKS_REFRESH_SECONDS: int = 300
    # How long a rotated-out key stays trusted (>= refresh token lifetime).
    JWT_ROTATED_KEY_RETENTION_DAYS: int = 30
    PASSWORD_RESET_TOKEN_TTL_MINUTES: int = 30

    DATABASE_URL: str = "sqlite+aiosqlite:///./tradefair_dev.db"

    DEFAULT_TIMEZONE: str = "Africa/Lagos"
    DEFAULT_CURRENCY: str = "NGN"

    # OAuth settings
    GOOGLE_CLIENT_ID: str | None = None
    APPLE_CLIENT_ID: str | None = None

    # Phone verification (OTP)
    OTP_TTL_SECONDS: int = 600
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RESEND_SECONDS: int = 60
    OTP_REQUESTS_PER_WINDOW: int = 3
    OTP_REQUEST_WINDOW_SECONDS: int = 900

    # Login identifier rate limiting
    # Paystack (online payments). Unset means the pay routes answer 503, never a half-working flow.
    PAYSTACK_SECRET_KEY: str | None = None
    PAYSTACK_BASE_URL: str = "https://api.paystack.co"
    # OPay hosted checkout. All three are issued from the OPay merchant dashboard; unset means the
    # OPay option is absent from the picker rather than half-working. Keys are `Bearer` material and
    # `PAYMENT`-scoped secrets: never send them to a device.
    OPAY_MERCHANT_ID: str | None = None
    OPAY_PUBLIC_KEY: str | None = None
    OPAY_PRIVATE_KEY: str | None = None
    OPAY_BASE_URL: str = "https://liveapi.opaycheckout.com/api/v1/international"
    # How this deployment is reached from the outside, so a provider can redirect a buyer back.
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    # TradeFair's convenience fee on each online payment: a share of the amount, clamped.
    PLATFORM_FEE_BPS: int = 100
    PLATFORM_FEE_MIN_MINOR: int = 5000       # N50
    PLATFORM_FEE_MAX_MINOR: int = 100000     # N1,000
    # Chat attachments are stored here. In a container, mount a volume at this path.
    UPLOAD_DIR: str = "./uploads"
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_SECONDS: int = 900

    # SMS gateway: Termii by default, or any generic webhook via SMS_PROVIDER_URL
    SMS_PROVIDER: str = "termii"
    SMS_PROVIDER_API_KEY: str | None = None
    SMS_SENDER_ID: str = "TradeFair"
    TERMII_BASE_URL: str = "https://v3.api.termii.com"
    SMS_PROVIDER_URL: str | None = None

    # --- Global request throttling ------------------------------------------
    # Budget for the whole-app limiter. The bucket it is charged against is the
    # caller's verified account when there is one, otherwise the network origin
    # (see app/core/security_middleware.py:get_client_identifier).
    RATE_LIMIT_MAX_REQUESTS: int = 100
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    # Traders reach us through carrier-grade NAT, so one origin address can be a
    # whole market. Authenticated traffic therefore gets its own per-account
    # budget and only the shared origin bucket is widened, by this factor.
    RATE_LIMIT_SHARED_ORIGIN_FACTOR: int = 5
    # Only enable when the process sits behind a proxy that *overwrites*
    # X-Forwarded-For. Otherwise the header is attacker-chosen and trusting it
    # re-creates the bypass this replaced. Prefer `uvicorn --proxy-headers
    # --forwarded-allow-ips=<proxy cidr>`, which sets request.client for us.
    TRUST_PROXY_HEADERS: bool = False

    # Shared rate-limit storage (falls back to in-process when unset)
    REDIS_URL: str | None = None

    # Registration abuse control
    SIGNUP_MAX_PER_IP: int = 5
    SIGNUP_WINDOW_SECONDS: int = 3600

    # Service registry (multi-cloud foundation). Leave blank to run co-located.
    AUTH_SERVICE_URL: str | None = None
    BUSINESSES_SERVICE_URL: str | None = None
    MARKETPLACE_SERVICE_URL: str | None = None
    COMMUNICATION_SERVICE_URL: str | None = None
    ANALYTICS_SERVICE_URL: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
