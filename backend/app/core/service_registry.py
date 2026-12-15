"""Config-driven service registry for the multi-cloud split.

Each logical service has a stable path prefix and an env-driven base URL.
A URL left blank (None) means the service runs co-located in this process:
no internal HTTP call is ever made for it.
"""

from dataclasses import dataclass
from typing import Literal

from app.core.config import Settings, get_settings

ServiceName = Literal["auth", "businesses", "marketplace", "communication", "analytics"]

SERVICE_PREFIXES: dict[ServiceName, str] = {
    "auth": "/auth",
    "businesses": "/businesses",
    "marketplace": "/marketplace",
    "communication": "/communication",
    "analytics": "/analytics",
}

_SERVICE_URL_FIELDS: dict[ServiceName, str] = {
    "auth": "AUTH_SERVICE_URL",
    "businesses": "BUSINESSES_SERVICE_URL",
    "marketplace": "MARKETPLACE_SERVICE_URL",
    "communication": "COMMUNICATION_SERVICE_URL",
    "analytics": "ANALYTICS_SERVICE_URL",
}


@dataclass(frozen=True)
class ServiceInfo:
    name: ServiceName
    prefix: str
    base_url: str | None

    @property
    def is_colocated(self) -> bool:
        return self.base_url is None


def _read_url(settings: Settings, name: ServiceName) -> str | None:
    value: str | None = getattr(settings, _SERVICE_URL_FIELDS[name])
    if value is not None and value.strip() == "":
        return None
    return value


def get_service_url(name: ServiceName) -> str | None:
    """Return the configured base URL for a service, or None when co-located."""
    return _read_url(get_settings(), name)


def get_service_info(name: ServiceName) -> ServiceInfo:
    return ServiceInfo(name=name, prefix=SERVICE_PREFIXES[name], base_url=get_service_url(name))


def get_routing_table() -> list[ServiceInfo]:
    return [get_service_info(name) for name in SERVICE_PREFIXES]
