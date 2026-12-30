"""Environment guards that existed only as `if APP_ENV == "production"` branches.

Every one of these was found while asking "is this true today *and* pinned?" after the live
infiltration pass: the code was right, and nothing tested it, so any of them could have been
deleted by a refactor without a single test going red. That is the failure mode the pass kept
running into — a guard nobody pins is a guard nobody has.

One of them (the reset token) was in fact too narrow in the way it was written: it excluded
only "production", so staging handed out a bearer credential.
"""

from httpx import AsyncClient
import pytest

from app.core.config import LOCAL_ENVIRONMENTS, get_settings
from app.core.keys import get_keyset, reset_keyset_cache
from app.core.security_middleware import apply_security_headers
from app.core.sms import SmsDeliveryError, send_sms
from app.main import create_app

OAUTH_UNCONFIGURED = (
    "Google sign-in is not configured on this deployment.",
    "Apple sign-in is not configured on this deployment.",
)


# ------------------------------------------------- F6: no 5xx on a live route --
@pytest.mark.parametrize("provider", ["google", "apple"])
async def test_unconfigured_oauth_is_unavailable_not_an_error(
    client: AsyncClient, monkeypatch, provider: str
) -> None:
    """`POST /auth/oauth/login` answered 500 to an anonymous caller.

    Nothing failed server-side — the feature is not wired up. That is 503, the same way
    the payment provider and the trade sequence helper report a missing dependency.
    """
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("APPLE_CLIENT_ID", raising=False)
    get_settings.cache_clear()

    res = await client.post(
        "/api/v1/auth/oauth/login",
        json={
            "provider": provider,
            "id_token": "x" * 400,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert res.status_code != 500, "a configuration gap must not surface as an internal error"
    assert res.status_code == 503, f"{provider}: {res.status_code} {res.text[:120]}"
    assert res.json()["detail"] in OAUTH_UNCONFIGURED


# ------------------------------------- F7: the reset token is a credential ----
async def test_reset_token_is_not_echoed_outside_local_environments(
    client: AsyncClient, monkeypatch
) -> None:
    """Staging used to return the reset token in the response body.

    `APP_ENV != "production"` was the old condition; staging is not production, so any
    caller who POSTed an identifier got the credential that changes that account's
    password. The echo is now limited to LOCAL_ENVIRONMENTS — the same set that decides
    whether the repository SECRET_KEY is acceptable.
    """
    assert "staging" not in LOCAL_ENVIRONMENTS
    assert "production" not in LOCAL_ENVIRONMENTS

    await client.post(
        "/api/v1/auth/register",
        json={
            "phone": "08031114455",
            "email": "echo-guard@e.ng",
            "full_name": "Echo Guard",
            "password": "Str0ngPassw0rd!23",
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )

    for env in ("production", "staging"):
        monkeypatch.setenv("APP_ENV", env)
        get_settings.cache_clear()
        res = await client.post(
            "/api/v1/auth/password/reset",
            json={"identifier": "08031114455", "identifier_type": "phone"},
        )
        assert res.status_code == 503, res.text[:120]  # no SMS provider here
        assert res.json().get("reset_token") is None, (
            f"APP_ENV={env} handed the caller a live password-reset token"
        )

    # ...and it still works locally, so the field is real and not permanently null.
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    res = await client.post(
        "/api/v1/auth/password/reset",
        json={"identifier": "08031114455", "identifier_type": "phone"},
    )
    assert res.json()["reset_token"], "local convenience echo removed by accident"


# --------------------------- production boots with no API surface exposed ----
def test_production_publishes_no_docs_or_openapi(tmp_path, monkeypatch) -> None:
    """`docs_url=None` had no test; a rename would have silently exposed the map."""
    keydir = tmp_path / "keys"
    monkeypatch.setenv("JWT_KEYSET_DIR", str(keydir))
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    reset_keyset_cache()
    get_keyset().load()  # mint under development, then hand the same dir to prod

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "p" * 48)
    monkeypatch.setenv("JWT_ALLOW_HS256_LEGACY", "false")
    # Production also refuses to start without shared state, an audit key and real CORS origins
    # (see create_app). Supply them so this test reaches the docs assertion.
    monkeypatch.setenv("REDIS_URL", "redis://cache.internal:6379/0")
    monkeypatch.setenv("AUDIT_LOG_PUBLIC_KEY", "ab" * 32)
    monkeypatch.setenv("PAYMENTS_DEV_PROVIDER", "false")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", '["https://app.tradefair.ng"]')
    get_settings.cache_clear()
    reset_keyset_cache()
    try:
        app = create_app()
        assert app.docs_url is None and app.redoc_url is None and app.openapi_url is None
        exposed = {
            getattr(route, "path", "")
            for route in app.routes
            if getattr(route, "path", "") in {"/docs", "/redoc", "/openapi.json"}
        }
        assert exposed == set(), f"production app still serves {exposed}"
    finally:
        reset_keyset_cache()
        get_settings.cache_clear()


def test_development_does_serve_docs_so_the_check_above_is_not_vacuous(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("JWT_KEYSET_DIR", str(tmp_path / "dev-keys"))
    get_settings.cache_clear()
    reset_keyset_cache()
    try:
        app = create_app()
        assert app.docs_url == "/docs"
        assert app.openapi_url == "/openapi.json"
    finally:
        reset_keyset_cache()
        get_settings.cache_clear()


# ---------------------------------------- HSTS/CSP and the SMS fail-closed ----
def test_hsts_and_csp_are_production_only_and_present_there() -> None:
    from starlette.responses import Response

    prod = apply_security_headers(Response(), get_settings().model_copy(update={"APP_ENV": "production"}))
    assert prod.headers["Strict-Transport-Security"].startswith("max-age=31536000")
    assert "frame-ancestors 'none'" in prod.headers["Content-Security-Policy"]

    dev = apply_security_headers(Response(), get_settings().model_copy(update={"APP_ENV": "development"}))
    assert "Strict-Transport-Security" not in dev.headers
    assert dev.headers["X-Content-Type-Options"] == "nosniff"  # baseline still applies


async def test_send_sms_raises_in_production_and_logs_locally(monkeypatch) -> None:
    monkeypatch.delenv("SMS_PROVIDER_URL", raising=False)
    monkeypatch.delenv("SMS_PROVIDER_API_KEY", raising=False)

    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    with pytest.raises(SmsDeliveryError):
        await send_sms("+2348031112223", "code 123456")

    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    await send_sms("+2348031112223", "code 123456")  # console sender, must not raise


def test_production_refuses_the_repository_default_secret(monkeypatch) -> None:
    """The check existed before this file; pinned now so it cannot be dropped quietly."""
    from app.core.config import DEV_SECRET_KEY_DEFAULT

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", DEV_SECRET_KEY_DEFAULT)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app()
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
