"""Expo push notifications (https://exp.host).

Tokens are registered per user/device (auth PushToken rows). Sending is a
single JSON POST of up to 100 messages; Expo answers one ticket per message
in request order, and a DeviceNotRegistered error ticket means that token is
dead — callers revoke those rows so we stop paying for them. The optional
access token (EXPO_PUSH_ACCESS_TOKEN) raises rate limits for production.
"""

import logging
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
_CHUNK = 100

# Test seam, mirroring payments/paystack.py: swap in an httpx.MockTransport.
TRANSPORT: httpx.AsyncBaseTransport | None = None


class PushDeliveryError(RuntimeError):
    """Raised when the Expo push service is unreachable or rejects the batch."""


async def send_push(
    tokens: list[str],
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
) -> list[str]:
    """Send to every token; return the subset Expo reported as not registered."""
    if not tokens:
        return []
    settings = get_settings()
    headers = {"Accept": "application/json", "Accept-Encoding": "gzip, deflate", "Content-Type": "application/json"}
    if settings.EXPO_PUSH_ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {settings.EXPO_PUSH_ACCESS_TOKEN}"
        headers["host"] = "exp.host"
    dead: list[str] = []
    async with httpx.AsyncClient(timeout=15.0, transport=TRANSPORT) as client:
        for offset in range(0, len(tokens), _CHUNK):
            chunk = tokens[offset:offset + _CHUNK]
            payload = [
                {"to": tok, "title": title, "body": body, "sound": "default", "data": data or {}}
                for tok in chunk
            ]
            try:
                response = await client.post(EXPO_PUSH_URL, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                raise PushDeliveryError("Push delivery failed.") from exc
            if response.status_code != 200:
                raise PushDeliveryError(f"Push delivery failed: HTTP {response.status_code}")
            try:
                tickets = response.json()["data"]
            except (ValueError, KeyError, TypeError) as exc:
                raise PushDeliveryError("Push delivery failed: malformed response.") from exc
            for tok, ticket in zip(chunk, tickets):
                if not isinstance(ticket, dict):
                    continue
                if ticket.get("status") == "error" and (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                    dead.append(tok)
    return dead
