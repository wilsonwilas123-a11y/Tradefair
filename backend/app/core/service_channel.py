"""Provider-independent internal service channel.

Services are reached by logical name. When a service is co-located in this
process (its configured URL is blank), no HTTP call is ever made: callers
must use the in-process code path instead. When a URL is configured, this
channel performs the internal HTTP call to that service's base URL.
"""

import httpx

from app.core.service_registry import ServiceName, get_service_url


class ServiceColocatedError(RuntimeError):
    """Raised when an HTTP call is attempted for a co-located service."""


class InternalServiceChannel:
    """Internal HTTP channel for cross-service calls.

    Args:
        client: Optional pre-configured async HTTP client (e.g. with a
            MockTransport in tests). When omitted, a default
            ``httpx.AsyncClient`` is created.
        timeout: Default request timeout in seconds.
    """

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        timeout: float = 10.0,
    ) -> None:
        self._client = client if client is not None else httpx.AsyncClient(timeout=timeout)
        self._timeout = timeout
        self._owns_client = client is None

    def is_colocated(self, service: ServiceName) -> bool:
        """Return True when the service runs co-located in this process."""
        return get_service_url(service) is None

    def base_url(self, service: ServiceName) -> str:
        """Return the service base URL without a trailing slash.

        Raises:
            ServiceColocatedError: If the service is co-located.
        """
        url = get_service_url(service)
        if url is None:
            raise ServiceColocatedError(
                f"Service '{service}' is co-located; no internal HTTP call is made."
            )
        return url.rstrip("/")

    async def request(
        self,
        service: ServiceName,
        method: str,
        path: str,
        *,
        json: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Perform an internal HTTP request to a remote service."""
        url = f"{self.base_url(service)}{path}"
        return await self._client.request(
            method,
            url,
            json=json,
            headers=headers,
            timeout=self._timeout,
        )

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()
