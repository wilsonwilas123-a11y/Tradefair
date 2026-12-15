"""System health monitoring for the five logical services.

GET /health/services reports each service's placement (co-located vs remote)
and, for remote services, its reachability. The endpoint always returns 200
so it can be used as a liveness probe; per-service status is in the body.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException
import httpx
from pydantic import BaseModel

from app.core.keys import KeySetError, get_keyset
from app.core.service_channel import InternalServiceChannel
from app.core.service_registry import get_routing_table

router = APIRouter(tags=["System"])


class ServiceHealthOut(BaseModel):
    name: str
    prefix: str
    base_url: str | None
    mode: Literal["colocated", "remote", "unreachable"]


@router.get("/health/services", response_model=list[ServiceHealthOut])
async def health_services() -> list[ServiceHealthOut]:
    table = get_routing_table()
    channel = InternalServiceChannel(timeout=2.0)
    try:
        results: list[ServiceHealthOut] = []
        for info in table:
            if info.base_url is None:
                mode: Literal["colocated", "remote", "unreachable"] = "colocated"
            else:
                try:
                    resp = await channel.request(info.name, "GET", "/health")
                    mode = "remote" if 200 <= resp.status_code < 300 else "unreachable"
                except httpx.HTTPError:
                    mode = "unreachable"
            results.append(
                ServiceHealthOut(
                    name=info.name,
                    prefix=info.prefix,
                    base_url=info.base_url,
                    mode=mode,
                )
            )
        return results
    finally:
        await channel.aclose()


class JWKKeyOut(BaseModel):
    kty: str
    use: str
    alg: str
    kid: str
    n: str
    e: str


class JWKSOut(BaseModel):
    keys: list[JWKKeyOut]
    active_kid: str


@router.get(
    "/.well-known/jwks.json",
    response_model=JWKSOut,
    response_model_exclude_none=True,
    include_in_schema=True,
)
async def jwks() -> JWKSOut:
    """Public verification keys for other services and the future gateway.

    Deliberately contains no private material — `SigningKey.as_jwk()` emits only
    `kty/use/alg/kid/n/e`. `keys` includes rotated-out keys while they are still
    trusted, so a rotation never invalidates in-flight tokens.
    """
    try:
        return JWKSOut(**get_keyset().jwks())
    except KeySetError as exc:  # misconfigured keyset: never fabricate a document
        raise HTTPException(status_code=503, detail=str(exc)) from exc

