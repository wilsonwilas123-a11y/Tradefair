"""A small Paystack client: only the calls TradeFair makes."""

import hashlib
import hmac
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings

# Tests replace this with httpx.MockTransport; production leaves it None.
TRANSPORT: httpx.AsyncBaseTransport | None = None


def configured() -> bool:
    return bool(get_settings().PAYSTACK_SECRET_KEY)


def require_configured() -> None:
    if not configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Online payments are not available right now.")


def valid_signature(body: bytes, signature: str) -> bool:
    key = get_settings().PAYSTACK_SECRET_KEY
    if not key or not signature:
        return False
    expected = hmac.new(key.encode(), body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)


async def call(method: str, path: str, *, json: dict[str, Any] | None = None,
               params: dict[str, Any] | None = None) -> dict[str, Any]:
    require_configured()
    settings = get_settings()
    try:
        async with httpx.AsyncClient(base_url=settings.PAYSTACK_BASE_URL, timeout=15, transport=TRANSPORT,
                                     headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"}) as client:
            res = await client.request(method, path, json=json, params=params)
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not reach the payment provider. Try again.") from exc
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code >= 400 or not body.get("status"):
        # Paystack's message is meant for the integrator but is safe and useful here (e.g. bad account number).
        raise HTTPException(status.HTTP_502_BAD_GATEWAY if res.status_code >= 500 else status.HTTP_422_UNPROCESSABLE_ENTITY,
                            body.get("message") or "The payment provider refused the request.")
    return body.get("data") or {}
