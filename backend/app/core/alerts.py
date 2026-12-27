"""Out-of-band security alerts (maze Step 5): Telegram notifications.

Three event kinds, mirroring the admin security feed:

* ``maze_honeytoken`` - a decoy honeytoken was touched (path, subject, ip).
* ``maze_block`` - an auto-block episode was created: first trip (24h) or
  an escalation held until an admin unblocks it.
* ``behavioral_scraping`` - an account crossed the distinct-404
  enumeration threshold (app/core/behavioral.py).

Honest-off by default: nothing sends unless ``TELEGRAM_ALERTS_ENABLED``
and a bot token + chat id are configured (see app/core/config.py).
Delivery is best-effort with a tight timeout and total
failure-swallowing - alerting must never delay (beyond the bounded
timeout), alter, or break the request that triggered it, mirroring the
feed recorder's `_flag` philosophy one layer up.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import get_settings

log = logging.getLogger("tradefair.alerts")

#: Hard bound on one send attempt, so a hung Telegram API can never pin
#: a decoy/middleware response.
SEND_TIMEOUT_S = 3.0

_API_ROOT = "https://api.telegram.org"

_TITLES = {
    "maze_honeytoken": "Maze honeytoken tripped",
    "maze_block": "Maze auto-block created",
    "behavioral_scraping": "Behavioral scraping detected",
}


def telegram_configured() -> bool:
    """True only when alerts are switched on AND fully addressed."""
    settings = get_settings()
    return bool(
        settings.TELEGRAM_ALERTS_ENABLED
        and settings.TELEGRAM_BOT_TOKEN
        and settings.TELEGRAM_CHAT_ID
    )


def format_alert(kind: str, fields: dict[str, Any]) -> str:
    """One plain-text Telegram message: title, fields in caller order
    (None values skipped), UTC timestamp. Pure - unit-tested directly."""
    title = _TITLES.get(kind, f"Security event ({kind})")
    lines = [f"TradeFair security alert: {title}"]
    for key, value in fields.items():
        if value is None:
            continue
        lines.append(f"{key}: {value}")
    lines.append(f"time: {datetime.now(timezone.utc).isoformat()}")
    return "\n".join(lines)


async def send_telegram(text: str) -> bool:
    """POST one message via the Bot API. True on a 2xx; never raises."""
    settings = get_settings()
    url = f"{_API_ROOT}/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=SEND_TIMEOUT_S) as client:
            resp = await client.post(url, json={
                "chat_id": settings.TELEGRAM_CHAT_ID,
                "text": text,
            })
        return 200 <= resp.status_code < 300
    except Exception as exc:  # noqa: BLE001 - alerting must never break traffic
        log.warning("telegram alert send failed: %s", exc)
        return False


async def alert_event(kind: str, **fields: Any) -> bool:
    """Best-effort security alert. No-op (False) unless Telegram is
    configured; failures are logged and swallowed - callers fire and
    forget."""
    if not telegram_configured():
        return False
    try:
        return await send_telegram(format_alert(kind, fields))
    except Exception as exc:  # noqa: BLE001 - send_telegram already swallows; belt and braces
        log.warning("security alert (%s) failed: %s", kind, exc)
        return False
