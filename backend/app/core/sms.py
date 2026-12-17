"""SMS delivery.

Termii (https://termii.com) is the default gateway: set
``SMS_PROVIDER_API_KEY`` to a Termii API key. ``SMS_PROVIDER_URL`` overrides
everything and posts ``{"to", "message", "sender"}`` to any webhook. Without
either, development logs the message to the console; production refuses to
silently drop codes.
"""

import logging

import httpx

from app.core.config import LOCAL_ENVIRONMENTS, Settings, get_settings

logger = logging.getLogger(__name__)


class SmsDeliveryError(RuntimeError):
    """Raised when the SMS gateway is missing or rejects the message."""


def sms_is_configured(settings: Settings) -> bool:
    return bool(
        settings.SMS_PROVIDER_URL
        or (settings.SMS_PROVIDER == "termii" and settings.SMS_PROVIDER_API_KEY)
    )


async def send_sms(phone: str, message: str) -> None:
    settings = get_settings()

    if settings.SMS_PROVIDER_URL:
        await _send_via_webhook(settings, phone, message)
        return

    if settings.SMS_PROVIDER == "termii" and settings.SMS_PROVIDER_API_KEY:
        await _send_via_termii(settings, phone, message)
        return

    # Messages carry codes: only a local sandbox may print them.
    if settings.APP_ENV not in LOCAL_ENVIRONMENTS:
        raise SmsDeliveryError("SMS provider is not configured.")
    logger.warning("SMS to %s (development console sender): %s", phone, message)


async def _send_via_termii(settings: Settings, phone: str, message: str) -> None:
    url = f"{settings.TERMII_BASE_URL.rstrip('/')}/api/sms/send"
    payload = {
        "api_key": settings.SMS_PROVIDER_API_KEY,
        "to": phone.lstrip("+"),
        "from": settings.SMS_SENDER_ID,
        "sms": message,
        "type": "plain",
        "channel": "generic",
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            raise SmsDeliveryError("SMS delivery failed.") from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise SmsDeliveryError("SMS delivery failed.") from exc

    if response.status_code != 200 or data.get("code") != "ok":
        detail = data.get("message") or data.get("sms_status") or "gateway error"
        raise SmsDeliveryError(f"SMS delivery failed: {detail}")


async def _send_via_webhook(settings: Settings, phone: str, message: str) -> None:
    headers = {"Content-Type": "application/json"}
    if settings.SMS_PROVIDER_API_KEY:
        headers["Authorization"] = f"Bearer {settings.SMS_PROVIDER_API_KEY}"

    payload = {
        "to": phone,
        "message": message,
        "sender": settings.SMS_SENDER_ID,
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            response = await client.post(
                settings.SMS_PROVIDER_URL,
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SmsDeliveryError("SMS delivery failed.") from exc
