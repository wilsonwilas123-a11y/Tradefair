"""Layer 4: signed route tokens.

Authenticated API routes can be reached at ``/api/r/{token}/{rest}`` as well as
at their normal ``/api/v1/{rest}`` path. A token names one route (method plus
path template) and expires after TOKEN_TTL_SECONDS. A client gets its tokens
from ``GET /api/v1/auth/me/route-manifest`` after it signs in.

* The middleware checks the token and that ``rest`` matches the route template,
  then rewrites the path to the real route. The real handler runs unchanged.
* Request signing (layer 7) checks the ``/api/r`` path the client actually sent,
  because this middleware sits inside the signing layer.
* Pre-login routes (sign-in, registration, OTP, public listings) have no tokens:
  a client has nothing to present before it signs in, so they keep their paths.
* A token is an alias, not a credential. It needs a valid bearer token, a valid
  signature, and the route's own permission checks to do anything.
* Unknown, expired, mismatched or wrong-method tokens get a generic 404, the
  same as an unknown path.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from dataclasses import dataclass
from typing import Any

from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from app.core.config import get_settings
from app.core.deps import get_current_session_id, get_current_user

API_PREFIX = "/api/v1"
ROUTE_PREFIX = "/api/r/"
TOKEN_TTL_SECONDS = 900
_PARAM = re.compile(r"\{[^}]+\}")


@dataclass(frozen=True)
class RouteEntry:
    route_id: str
    method: str
    template: str  # path under /api/v1, e.g. "/listings/{listing_id}"
    regex: re.Pattern[str]


def _template_regex(template: str) -> re.Pattern[str]:
    parts, last = [], 0
    for match in _PARAM.finditer(template):
        parts.append(re.escape(template[last:match.start()]))
        parts.append(r"[^/]+")
        last = match.end()
    parts.append(re.escape(template[last:]))
    return re.compile("^" + "".join(parts) + "$")


def route_id_for(method: str, template: str) -> str:
    return hashlib.sha256(f"{method} {template}".encode()).hexdigest()[:24]


def _requires_auth(dependant: Any) -> bool:
    for dep in dependant.dependencies:
        if dep.call in (get_current_user, get_current_session_id):
            return True
        if _requires_auth(dep):
            return True
    return False


def build_registry(app: Any) -> dict[str, RouteEntry]:
    """Every authenticated /api/v1 route, keyed by route id."""
    registry: dict[str, RouteEntry] = {}
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith(API_PREFIX + "/"):
            continue
        if not _requires_auth(route.dependant):
            continue
        template = route.path[len(API_PREFIX):]
        regex = _template_regex(template)
        for method in route.methods - {"HEAD"}:
            rid = route_id_for(method, template)
            registry[rid] = RouteEntry(rid, method, template, regex)
    return registry


def get_registry(app: Any) -> dict[str, RouteEntry]:
    registry = getattr(app.state, "route_registry", None)
    if registry is None:
        registry = build_registry(app)
        app.state.route_registry = registry
    return registry


def _key() -> bytes:
    return hmac.new(get_settings().SECRET_KEY.encode(), b"tf-route-token:v1", hashlib.sha256).digest()


def _sign(route_id: str, exp: int) -> str:
    return hmac.new(_key(), f"{route_id}.{exp}".encode(), hashlib.sha256).hexdigest()[:40]


def mint(route_id: str, now: float | None = None) -> tuple[str, int]:
    exp = int((now if now is not None else time.time()) + TOKEN_TTL_SECONDS)
    return f"{route_id}.{exp}.{_sign(route_id, exp)}", exp


def verify(token: str, registry: dict[str, RouteEntry], now: float | None = None) -> RouteEntry | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    route_id, exp_raw, sig = parts
    entry = registry.get(route_id)
    if entry is None or not exp_raw.isdigit():
        return None
    exp = int(exp_raw)
    if exp <= (now if now is not None else time.time()):
        return None
    if not hmac.compare_digest(sig, _sign(route_id, exp)):
        return None
    return entry


def manifest(registry: dict[str, RouteEntry]) -> dict[str, Any]:
    """Tokens for the caller's authenticated routes (the endpoint's body)."""
    now = time.time()
    routes = []
    expires = int(now + TOKEN_TTL_SECONDS)
    for entry in sorted(registry.values(), key=lambda e: (e.template, e.method)):
        token, _ = mint(entry.route_id, now)
        routes.append({"method": entry.method, "path": entry.template, "token": token})
    return {"expires_at": expires, "routes": routes}


class RouteTokenMiddleware:
    """Rewrites /api/r/{token}/{rest} to /api/v1/{rest} for a valid token."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path.startswith(API_PREFIX + "/") and get_settings().ROUTE_TOKENS_REQUIRED:
            registry = get_registry(scope["app"])
            tail_v1 = path[len(API_PREFIX):]
            if any(e.method == scope["method"] and e.regex.match(tail_v1) for e in registry.values()):
                response = JSONResponse({"detail": "Not Found"}, status_code=404)
                await response(scope, receive, send)
                return
        if not path.startswith(ROUTE_PREFIX):
            await self.app(scope, receive, send)
            return
        registry = get_registry(scope["app"])
        token, _, tail = scope["path"][len(ROUTE_PREFIX):].partition("/")
        tail = "/" + tail if tail else "/"
        entry = verify(token, registry)
        if entry is None or scope["method"] != entry.method or not entry.regex.match(tail):
            response = JSONResponse({"detail": "Not Found"}, status_code=404)
            await response(scope, receive, send)
            return
        scope = dict(scope)
        scope["path"] = API_PREFIX + tail
        scope["raw_path"] = scope["path"].encode()
        await self.app(scope, receive, send)
