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
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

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
