import httpx
import pytest
from app.core.service_channel import InternalServiceChannel, ServiceColocatedError

def test_colocated_request_raises(monkeypatch):
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.delenv("AUTH_SERVICE_URL", raising=False)
    ch = InternalServiceChannel()
    with pytest.raises(ServiceColocatedError):
        ch.base_url("auth")

def _channel(handler):
    return InternalServiceChannel(client=httpx.AsyncClient(
        transport=httpx.MockTransport(handler)))

@pytest.mark.asyncio
async def test_trailing_slash_normalized(monkeypatch):
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setenv("AUTH_SERVICE_URL", "https://auth.example.com/")
    seen = {}
    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        return httpx.Response(200)
    ch = _channel(handler)
    await ch.request("auth", "GET", "/health")
    assert seen["url"] == "https://auth.example.com/health"
