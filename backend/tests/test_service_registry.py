from app.core.service_registry import (
    SERVICE_PREFIXES, get_service_info, get_routing_table, get_service_url,
)

def test_prefixes_cover_five_services():
    assert SERVICE_PREFIXES == {
        "auth": "/auth",
        "businesses": "/businesses",
        "marketplace": "/marketplace",
        "communication": "/communication",
        "analytics": "/analytics",
    }

def test_missing_env_url_is_colocated(monkeypatch):
    monkeypatch.delenv("AUTH_SERVICE_URL", raising=False)
    from app.core.config import get_settings
    get_settings.cache_clear()
    info = get_service_info("auth")
    assert info.base_url is None
    assert info.is_colocated is True

def test_routing_table_has_five_entries_order_stable(monkeypatch):
    from app.core.config import get_settings
    get_settings.cache_clear()
    tbl = get_routing_table()
    assert [s.name for s in tbl] == ["auth", "businesses", "marketplace", "communication", "analytics"]
