"""System health monitoring for the five logical services.

GET /health/services reports each service's placement (co-located vs remote)
and, for remote services, its reachability. The endpoint always returns 200
so it can be used as a liveness probe; per-service status is in the body.

It stays unauthenticated (orchestrators poll it), so it must not hand the
internal topology to anyone who can reach the API: remote ``base_url``
values are redacted unless the caller is a platform admin or the process
runs in a local environment.
"""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
import httpx
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import LOCAL_ENVIRONMENTS, get_settings
from app.core.keys import KeySetError, get_keyset
from app.core.security_middleware import get_current_user_id
from app.core.service_channel import InternalServiceChannel
from app.core.service_registry import get_routing_table
from app.db.session import get_db
from app.modules.auth.models import User

router = APIRouter(tags=["System"])


class ServiceHealthOut(BaseModel):
    name: str
    prefix: str
    base_url: str | None
    mode: Literal["colocated", "remote", "unreachable"]


async def _caller_sees_topology(request: Request, db: AsyncSession) -> bool:
    """Full placement detail is for local runs and platform admins only."""
    if get_settings().APP_ENV in LOCAL_ENVIRONMENTS:
        return True
    subject = await get_current_user_id(request)
    if not subject:
        return False
    try:
        user_id = UUID(str(subject))
    except ValueError:
        return False
    user = await db.get(User, str(user_id))
    return bool(user and user.is_admin)


@router.get("/health/services", response_model=list[ServiceHealthOut])
async def health_services(
    request: Request, db: AsyncSession = Depends(get_db)
) -> list[ServiceHealthOut]:
    show_topology = await _caller_sees_topology(request, db)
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
                    base_url=info.base_url if show_topology else None,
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

