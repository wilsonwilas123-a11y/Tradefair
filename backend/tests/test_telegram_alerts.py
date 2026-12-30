"""Maze Step 5: Telegram security alerts (app/core/alerts.py).

Pins the honest-off default (zero sends until configured), the Bot API
request shape, total failure-swallowing, and the three wired events:
honeytoken trip, auto-block creation (incl. the escalated
until-unblocked wording), and behavioral-scraping flags.
"""

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import update

from app.core import alerts, behavioral
from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.admin.models import MazeBlock
from tests.trade_support import headers, register_verified

HONEY_POST = "/api/v1/auth/admin/login"
ORDERS = "/api/v1/marketplace/orders/{}"


class _FakeTelegram:
    """Captures Bot API calls instead of making them (Stage 6 pattern)."""

    def __init__(self, status: int = 200, fail: bool = False):
        self.calls: list[dict] = []
        self.status = status
        self.fail = fail
        self.timeout = None

    def install(self, monkeypatch):
        outer = self

        class Client:
            def __init__(self, *, timeout=None):
                outer.timeout = timeout

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return None

            async def post(self, url, *, json=None):
                outer.calls.append({"url": url, "json": json})
                if outer.fail:
                    raise RuntimeError("network down")
                return httpx.Response(outer.status, request=httpx.Request("POST", url))

        monkeypatch.setattr("app.core.alerts.httpx.AsyncClient", Client)


def _enable(monkeypatch, token: str = "123456:TESTTOKEN", chat: str = "-100999") -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "TELEGRAM_ALERTS_ENABLED", True)
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setattr(settings, "TELEGRAM_CHAT_ID", chat)


# ------------------------------------------------------------------- unit ----


def test_format_alert_structure() -> None:
    text = alerts.format_alert("maze_honeytoken", {
        "path": "POST /api/v1/auth/admin/login", "subject": "ip:203.0.113.7",
        "user_id": None, "ip": "203.0.113.7",
    })
    lines = text.splitlines()
    assert lines[0] == "TradeFair security alert: Maze honeytoken tripped"
    assert lines[1] == "path: POST /api/v1/auth/admin/login"
    assert lines[2] == "subject: ip:203.0.113.7"
    assert all(not l.startswith("user_id") for l in lines)  # None skipped
    assert lines[-1].startswith("time: ") and lines[-1].endswith("+00:00")

    assert "auto-block created" in alerts.format_alert("maze_block", {})
    assert "Behavioral scraping" in alerts.format_alert("behavioral_scraping", {})
    assert "unknown_kind" in alerts.format_alert("unknown_kind", {})


@pytest.mark.asyncio
async def test_send_telegram_posts_bot_api_shape(monkeypatch) -> None:
    _enable(monkeypatch)
    fake = _FakeTelegram()
    fake.install(monkeypatch)

    assert await alerts.send_telegram("hello ops") is True
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["url"] == "https://api.telegram.org/bot123456:TESTTOKEN/sendMessage"
    assert call["json"] == {"chat_id": "-100999", "text": "hello ops"}
    assert fake.timeout == alerts.SEND_TIMEOUT_S


@pytest.mark.asyncio
async def test_send_failures_are_swallowed(monkeypatch) -> None:
    _enable(monkeypatch)
    fake = _FakeTelegram(status=500)
    fake.install(monkeypatch)
    assert await alerts.send_telegram("x") is False

    fake.fail = True
    assert await alerts.send_telegram("x") is False
    assert await alerts.alert_event("maze_honeytoken", path="/x") is False  # never raises


@pytest.mark.asyncio
async def test_alert_event_noops_until_fully_configured(monkeypatch) -> None:
    fake = _FakeTelegram()
    fake.install(monkeypatch)
    # Defaults: disabled.
    assert alerts.telegram_configured() is False
    assert await alerts.alert_event("maze_honeytoken", path="/x") is False
    # Switched on but unaddressed: still silent.
    monkeypatch.setattr(get_settings(), "TELEGRAM_ALERTS_ENABLED", True)
    assert alerts.telegram_configured() is False
    assert await alerts.alert_event("maze_honeytoken", path="/x") is False
    assert fake.calls == []


# -------------------------------------------------------------- integration ----


@pytest.mark.asyncio
async def test_honeytoken_trip_alerts_then_block_alerts(client, monkeypatch) -> None:
    _enable(monkeypatch)
    fake = _FakeTelegram()
    fake.install(monkeypatch)

    resp = await client.post(HONEY_POST, json={"username": "admin", "password": "x"})
    assert resp.status_code == 200  # decoy answers; alerting never interferes

    # One anonymous trip alerts, but blocks nothing yet (shared-NAT threshold).
    assert len(fake.calls) == 1
    trip_text = fake.calls[0]["json"]["text"]
    assert "honeytoken tripped" in trip_text
    assert "path: POST /api/v1/auth/admin/login" in trip_text
    assert "subject: ip:" in trip_text

    # The third trip from the same network reaches the threshold: trip alert, then block alert.
    await client.post(HONEY_POST, json={"username": "admin", "password": "x"})
    await client.post(HONEY_POST, json={"username": "admin", "password": "x"})
    assert len(fake.calls) == 4
    block_text = fake.calls[3]["json"]["text"]
    assert "auto-block created" in block_text
    assert "escalated: false" in block_text
    assert "expires: " in block_text and "until admin unblocks" not in block_text


@pytest.mark.asyncio
async def test_escalated_block_alert_says_until_unblocked(client, session_factory, monkeypatch) -> None:
    _enable(monkeypatch)
    fake = _FakeTelegram()
    fake.install(monkeypatch)
    user = await register_verified(client, phone="08039091001", email="tg-esc@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    await client.post(HONEY_POST, headers=tok, json={"username": "a", "password": "x"})
    # Wind the first block past expiry, then trip again: escalation.
    async with session_factory() as db:
        await db.execute(
            update(MazeBlock).where(MazeBlock.subject_key == f"user:{uid}")
            .values(expires_at=utc_now() - timedelta(hours=1)))
        await db.commit()
    await client.post(HONEY_POST, headers=tok, json={"username": "a", "password": "x"})

    texts = [c["json"]["text"] for c in fake.calls]
    assert texts[-1].startswith("TradeFair security alert: Maze auto-block created")
    assert "escalated: true" in texts[-1]
    assert "expires: until admin unblocks" in texts[-1]
    assert f"subject: user:{uid}" in texts[-1]


@pytest.mark.asyncio
async def test_behavioral_flag_alerts(client, monkeypatch) -> None:
    _enable(monkeypatch)
    fake = _FakeTelegram()
    fake.install(monkeypatch)
    behavioral.reset_behavioral_state()
    user = await register_verified(client, phone="08039091002", email="tg-behav@e.ng")
    tok = headers(user["access_token"])

    for _ in range(20):
        resp = await client.get(ORDERS.format(uuid.uuid4()), headers=tok)
        assert resp.status_code == 404  # flag-only detection, alert included

    assert len(fake.calls) == 1
    text = fake.calls[0]["json"]["text"]
    assert "Behavioral scraping detected" in text
    assert f"user_id: {user['user']['id']}" in text


@pytest.mark.asyncio
async def test_no_alerts_by_default_and_maze_unaffected(client, monkeypatch) -> None:
    fake = _FakeTelegram()
    fake.install(monkeypatch)  # installed but TELEGRAM_* left at defaults

    resp = await client.post(HONEY_POST, json={"username": "admin", "password": "x"})
    assert resp.status_code == 200
    assert fake.calls == []
