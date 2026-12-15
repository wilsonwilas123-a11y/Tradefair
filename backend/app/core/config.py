from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    SECRET_KEY: str = "dev-only-insecure-secret-key-change-in-production-32bytes"
    ALGORITHM: str = "HS256"  # legacy name, superseded by JWT_SIGNING_ALGORITHM
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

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
    # Migration window. Keep true until every pre-cutover refresh token has
    # expired or rotated, then set false to stop accepting HS256 entirely.
    JWT_ALLOW_HS256_LEGACY: bool = True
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
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_SECONDS: int = 900

    # SMS gateway: Termii by default, or any generic webhook via SMS_PROVIDER_URL
    SMS_PROVIDER: str = "termii"
    SMS_PROVIDER_API_KEY: str | None = None
    SMS_SENDER_ID: str = "TradeFair"
    TERMII_BASE_URL: str = "https://v3.api.termii.com"
    SMS_PROVIDER_URL: str | None = None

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
