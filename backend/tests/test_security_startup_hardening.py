"""Startup and provider hardening: each guard is pinned so a refactor cannot remove it silently.

Each production test satisfies every other check and breaks exactly one, so the assertion proves
that guard is the one refusing to start.
"""

import secrets

import pytest

from app.core.config import get_settings
from app.core.payments import LocalDevelopmentProvider, PaymentProviderNotConfigured
from app.main import create_app

STRONG_SECRET = secrets.token_urlsafe(48)
PUBLIC_KEY_HEX = "ab" * 32


def _production_env(monkeypatch, **overrides: str) -> None:
    env = {
        "APP_ENV": "production",
        "SECRET_KEY": STRONG_SECRET,
        "REQUEST_SIGNING_SECRET": secrets.token_urlsafe(48),
        "JWT_ALLOW_HS256_LEGACY": "false",
        "REDIS_URL": "redis://cache.internal:6379/0",
        "AUDIT_LOG_MODE": "asymmetric",
        "AUDIT_LOG_PUBLIC_KEY": PUBLIC_KEY_HEX,
        "PAYMENTS_DEV_PROVIDER": "false",
        "CORS_ALLOWED_ORIGINS": '["https://app.tradefair.ng"]',
    }
    env.update(overrides)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


def _refused_with(monkeypatch, fragment: str, **overrides: str) -> None:
    _production_env(monkeypatch, **overrides)
    with pytest.raises(RuntimeError) as info:
        create_app()
    assert fragment in str(info.value)
    get_settings.cache_clear()


# ---------------------------------------------------------------- shared state ---
def test_production_refuses_without_redis(monkeypatch) -> None:
    _refused_with(monkeypatch, "REDIS_URL must be set in production", REDIS_URL="")


# ------------------------------------------------------------------ audit log ---
def test_production_refuses_without_audit_public_key(monkeypatch) -> None:
    _refused_with(monkeypatch, "AUDIT_LOG_PUBLIC_KEY must be set", AUDIT_LOG_PUBLIC_KEY="")


# ------------------------------------------------------------ payments provider ---
def test_production_refuses_dev_payment_provider(monkeypatch) -> None:
    _refused_with(monkeypatch, "PAYMENTS_DEV_PROVIDER must be false", PAYMENTS_DEV_PROVIDER="true")


def test_dev_payment_provider_refuses_staging(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("PAYMENTS_DEV_PROVIDER", "true")
    get_settings.cache_clear()
    with pytest.raises(PaymentProviderNotConfigured, match="cannot run in 'staging'"):
        LocalDevelopmentProvider()
    get_settings.cache_clear()


def test_dev_payment_provider_runs_locally(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("PAYMENTS_DEV_PROVIDER", "true")
    monkeypatch.delenv("PAYMENTS_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()
    LocalDevelopmentProvider()
    get_settings.cache_clear()


def test_dev_payment_provider_never_uses_a_known_constant_secret(monkeypatch) -> None:
    """The old fallback was the public string 'dev-only-payments-secret'. Unset now means random."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("PAYMENTS_DEV_PROVIDER", "true")
    monkeypatch.delenv("PAYMENTS_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()
    body = b'{"event":"checkout.completed","reference":"dev_x"}'
    forged = LocalDevelopmentProvider().sign(body)
    assert forged != __import__("hmac").new(b"dev-only-payments-secret", body, "sha256").hexdigest()
    get_settings.cache_clear()


# ----------------------------------------------------------------------- CORS ---
def test_production_refuses_localhost_cors_origin(monkeypatch) -> None:
    _refused_with(
        monkeypatch,
        "CORS_ALLOWED_ORIGINS must list the production app origins",
        CORS_ALLOWED_ORIGINS='["http://localhost:3000"]',
    )


def test_cors_defaults_to_local_dev_servers_only() -> None:
    assert set(get_settings().CORS_ALLOWED_ORIGINS) == {"http://localhost:3000", "http://localhost:8081"}
