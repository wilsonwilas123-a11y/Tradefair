"""Outbound email via SMTP.

Configuration is environment-only (EMAIL_SMTP_*). Without a configured host,
development logs the message to the console and non-local environments raise
— the same contract as SMS (``core/sms.py``): notification bodies carry no
one-time codes (codes stay SMS-only by design), but silently dropping mail in
production would hide a misconfiguration, so it stays loud.

Sending is blocking smtplib work, run in a thread so the event loop is never
stalled on a slow mail server.
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import LOCAL_ENVIRONMENTS, Settings, get_settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(RuntimeError):
    """Raised when SMTP is missing or the server rejects the message."""


def email_is_configured(settings: Settings) -> bool:
    return bool(settings.EMAIL_SMTP_HOST)


async def send_email(to: str, subject: str, text: str) -> None:
    settings = get_settings()
    if not settings.EMAIL_SMTP_HOST:
        if settings.APP_ENV not in LOCAL_ENVIRONMENTS:
            raise EmailDeliveryError("Email provider is not configured.")
        logger.warning("Email to %s (development console sender): %s: %s", to, subject, text)
        return
    await asyncio.to_thread(_send_smtp, settings, to, subject, text)


def _send_smtp(settings: Settings, to: str, subject: str, text: str) -> None:
    message = EmailMessage()
    message["From"] = settings.EMAIL_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    try:
        with smtplib.SMTP(settings.EMAIL_SMTP_HOST, settings.EMAIL_SMTP_PORT, timeout=15) as server:
            if settings.EMAIL_USE_TLS:
                server.starttls()
            if settings.EMAIL_SMTP_USERNAME:
                server.login(settings.EMAIL_SMTP_USERNAME, settings.EMAIL_SMTP_PASSWORD or "")
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailDeliveryError("Email delivery failed.") from exc
