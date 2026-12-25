"""Task 4: /health/services reporting and the /health exemption rules.

The plan's two tests are kept (endpoint body shape; the exemption must be
prefix-based, not `== "/health"`). The source assertion was moved from
`rate_limit_middleware` to `is_health_path`, because the exemption rule now
lives in one shared helper instead of being duplicated in both middlewares.
Behavioural tests cover what the grep cannot: that nested health paths really
are exempt, and that look-alike paths really are not.
"""

import inspect

from httpx import AsyncClient
import pytest

from app.core.security_middleware import (
    SecurityMiddleware,
    is_health_path,
    rate_limit_middleware,
)


async def test_health_services_unauthenticated_returns_200(client: AsyncClient) -> None:
    res = await client.get("/health/services")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 5
    assert body[0]["name"] == "auth"
    assert body[0]["mode"] == "colocated"


def test_rate_limit_skips_health_prefix() -> None:
    # The exemption is prefix-based (nested probes covered), not an exact match,
    # and both middlewares route through the one shared helper.
    src = inspect.getsource(is_health_path)
    assert 'startswith(HEALTH_PREFIX + "/")' in src
    limiter_src = inspect.getsource(rate_limit_middleware)
    assert "is_public_infra_path(request.url.path)" in limiter_src
    assert "path in self.excluded_paths or is_public_infra_path(path)" in inspect.getsource(
        SecurityMiddleware._is_excluded
    )


@pytest.mark.parametrize(
    "path,exempt",
    [
        ("/health", True),
        ("/health/", True),
        ("/health/services", True),
        ("/health/deep/probe", True),
        # unrelated paths must NOT ride in on a loose prefix match
        ("/healthz", False),
        ("/healthcare", False),
        ("/healthcheck/services", False),
        ("/health-services", False),
        ("/api/v1/auth/me", False),
        ("/", False),
    ],
)
def test_health_exemption_covers_subtree_only(path: str, exempt: bool) -> None:
    assert is_health_path(path) is exempt


async def test_health_probes_are_not_throttled(client: AsyncClient) -> None:
    """150 calls in a row on /health/services: never rate limited, never blocked."""
    codes = set()
    for _ in range(150):
        res = await client.get("/health/services", params={"q": "union select 1=1"})
        codes.add(res.status_code)
    assert codes == {200}


async def test_lookalike_path_is_still_limited(client: AsyncClient) -> None:
    """A non-health path does get counted, so the exemption is not over-wide.

    404 (no such route) rather than an unthrottled pass-through is the point:
    the limiter must still see these requests.
    """
    codes = [(await client.get("/healthz")).status_code for _ in range(130)]
    assert 429 in codes, "look-alike health path escaped rate limiting"


async def test_health_services_reports_remote_and_unreachable(
    client: AsyncClient, monkeypatch
) -> None:
    from app.core.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("MARKETPLACE_SERVICE_URL", "http://127.0.0.1:9/")  # refused
    get_settings.cache_clear()
    try:
        res = await client.get("/health/services")
        assert res.status_code == 200
        by_name = {row["name"]: row for row in res.json()}
        assert by_name["marketplace"]["mode"] == "unreachable"
        assert by_name["marketplace"]["base_url"] == "http://127.0.0.1:9/"
        assert by_name["auth"]["mode"] == "colocated"
        assert by_name["auth"]["base_url"] is None
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


async def test_health_services_redacts_topology_outside_local(
    client: AsyncClient, monkeypatch
) -> None:
    """The probe stays unauthenticated, but in production an anonymous caller
    must not learn internal service URLs: base_url is redacted while the
    liveness mode still reports."""
    from app.core.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("MARKETPLACE_SERVICE_URL", "http://127.0.0.1:9/")
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    try:
        res = await client.get("/health/services")
        assert res.status_code == 200
        by_name = {row["name"]: row for row in res.json()}
        assert by_name["marketplace"]["base_url"] is None
        assert by_name["marketplace"]["mode"] == "unreachable"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
