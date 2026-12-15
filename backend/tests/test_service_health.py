import httpx
from httpx import AsyncClient


async def test_health_services_unauthenticated_returns_200(client: AsyncClient) -> None:
    res = await client.get("/health/services")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 5
    assert body[0]["name"] == "auth"
    assert body[0]["mode"] == "colocated"


def test_rate_limit_skips_health_prefix() -> None:
    # verify skip condition is startswith('/health'), not exact match
    from app.core.security_middleware import rate_limit_middleware
    import inspect
    src = inspect.getsource(rate_limit_middleware)
    assert 'startswith("/health")' in src
