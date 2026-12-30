"""Solve-timeout reports from the app, and the timing contract between client and server.

Covers: the endpoint logs only the event fields under the `tradefair.pow` logger (device id
hashed, user agent stripped of control characters); invalid events are refused; the per-IP
limit drops over-budget reports without a log line; and the server's claim lifetime is longer
than the client's 20 s solve budget, with the 18-bit register floor unchanged.
"""

import hashlib
import logging

import pytest

from app.core.config import get_settings
from app.modules.auth import router as auth_router

API = "/api/v1"
CLIENT_BUDGET_MS = 20_000  # frontend/src/utils/proofOfWork.ts POW_SOLVE_BUDGET_MS


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


@pytest.fixture
def pow_log():
    handler = _Capture()
    logger = logging.getLogger("tradefair.pow")
    previous = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    yield handler
    logger.removeHandler(handler)
    logger.setLevel(previous)


@pytest.fixture(autouse=True)
async def _fresh_event_limiter():
    await auth_router.pow_event_limiter.reset_all()
    yield
    await auth_router.pow_event_limiter.reset_all()


def _event(**overrides) -> dict:
    body = {
        "event": "pow_solve_timeout",
        "purpose": "register",
        "difficulty": 18,
        "budget_ms": CLIENT_BUDGET_MS,
        "elapsed_ms": 20_410,
        "platform": "android",
        "device_id": "tf-device-secret-abcdef",
        "user_agent": "Mozilla/5.0\x00 (Linux; Android 9)\x07",
    }
    body.update(overrides)
    return body


async def test_a_timeout_report_is_accepted_and_logged_under_the_pow_tag(client, pow_log):
    resp = await client.post(f"{API}/auth/pow-client-event", json=_event())
    assert resp.status_code == 204, resp.text
    assert len(pow_log.lines) == 1
    line = pow_log.lines[0]
    assert line.startswith("event=pow_solve_timeout ")
    assert "purpose=register" in line and "difficulty=18" in line
    assert f"budget_ms={CLIENT_BUDGET_MS}" in line and "elapsed_ms=20410" in line
    assert "platform=android" in line


async def test_the_device_id_is_hashed_and_the_user_agent_is_cleaned(client, pow_log):
    await client.post(f"{API}/auth/pow-client-event", json=_event())
    line = pow_log.lines[0]
    assert "tf-device-secret-abcdef" not in line
    assert hashlib.sha256(b"tf-device-secret-abcdef").hexdigest()[:16] in line
    assert "\x00" not in line and "\x07" not in line
    assert "Mozilla/5.0 (Linux; Android 9)" in line


async def test_invalid_reports_are_refused_and_not_logged(client, pow_log):
    for bad in (
        _event(event="something_else"),
        _event(purpose="login"),
        _event(difficulty=99),
        _event(budget_ms=-1),
        _event(platform="windows"),
    ):
        resp = await client.post(f"{API}/auth/pow-client-event", json=bad)
        assert resp.status_code == 422, (bad, resp.text)
    assert pow_log.lines == []


async def test_reports_over_the_per_ip_limit_are_dropped_without_a_log_line(client, pow_log):
    limit = auth_router.POW_EVENT_LIMIT_PER_MINUTE
    for _ in range(limit + 5):
        resp = await client.post(f"{API}/auth/pow-client-event", json=_event())
        # Always 204, so a probe cannot tell an accepted report from a dropped one.
        assert resp.status_code == 204
    assert len(pow_log.lines) == limit


def test_the_register_floor_is_still_18_bits():
    assert get_settings().POW_BITS_REGISTER == 18


def test_server_claim_lifetime_outlasts_the_client_solve_budget():
    """A claim must still be valid when a slow device finishes at its budget."""
    assert get_settings().POW_TTL_SECONDS * 1000 > CLIENT_BUDGET_MS * 3
