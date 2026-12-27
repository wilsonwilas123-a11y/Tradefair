"""Behavioral detection v1 (app/core/behavioral.py): valid-credential
scraping — every request legitimate, the pattern abusive.

Unit tests pin the detector's exact semantics with injected timestamps
(threshold, distinctness, window decay, cooldown, per-account rings);
integration tests drive the real middleware: enumeration flags exactly
one `behavioral_scraping` signal worth a risk step-up, responses stay
untouched (flag-only), and hammering a single path never flags.
"""

import uuid

import pytest
from sqlalchemy import select

from app.core import behavioral
from app.core.risk import evaluate_risk
from app.modules.admin.models import SecurityEvent
from tests.trade_support import headers, register_verified

ORDERS = "/api/v1/marketplace/orders/{}"


# ------------------------------------------------------------- unit logic ----


def test_threshold_is_exactly_twenty_distinct_paths() -> None:
    behavioral.reset_behavioral_state()
    for i in range(19):
        assert behavioral.observe_probe("u1", f"/api/v1/x/{i}", now=1000.0 + i) is False
    assert behavioral.observe_probe("u1", "/api/v1/x/19", now=1019.0) is True


def test_repeating_one_path_never_trips() -> None:
    behavioral.reset_behavioral_state()
    for i in range(60):
        assert behavioral.observe_probe("u2", "/api/v1/x/same", now=2000.0 + i) is False


def test_probes_age_out_of_the_window() -> None:
    behavioral.reset_behavioral_state()
    for i in range(10):
        assert behavioral.observe_probe("u3", f"/api/v1/x/a{i}", now=3000.0) is False
    # 70s later the first batch has aged out: ten fresh probes alone do
    # not reach the line...
    for i in range(10):
        assert behavioral.observe_probe("u3", f"/api/v1/x/b{i}", now=3070.0) is False
    # ...until ten more land inside the same window.
    result = False
    for i in range(10):
        result = behavioral.observe_probe("u3", f"/api/v1/x/c{i}", now=3070.0)
    assert result is True


def test_cooldown_suppresses_reflag_and_accounts_are_independent() -> None:
    behavioral.reset_behavioral_state()
    t = 5000.0
    for i in range(20):
        behavioral.observe_probe("u4", f"/api/v1/x/{i}", now=t)
    # Twenty more distinct probes inside the cooldown: suppressed.
    for i in range(20, 40):
        assert behavioral.observe_probe("u4", f"/api/v1/x/{i}", now=t + 1) is False
    # A different account is judged on its own ring.
    for i in range(19):
        assert behavioral.observe_probe("u5", f"/api/v1/y/{i}", now=t + 1) is False
    assert behavioral.observe_probe("u5", "/api/v1/y/19", now=t + 1) is True
    # After the cooldown the first account can flag a fresh episode.
    result = False
    for i in range(20):
        result = behavioral.observe_probe(
            "u4", f"/api/v1/z/{i}", now=t + behavioral.COOLDOWN_SECONDS + 1)
    assert result is True


# -------------------------------------------------------------- integration ----


@pytest.mark.asyncio
async def test_enumeration_flags_once_and_scores_step_up(client, session_factory) -> None:
    behavioral.reset_behavioral_state()
    user = await register_verified(client, phone="08039080011", email="behav1@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    for n in range(40):
        resp = await client.get(ORDERS.format(uuid.uuid4()), headers=tok)
        # Flag-only detection: the probing itself is answered exactly as
        # before - the signal is the only difference.
        assert resp.status_code == 404, (n, resp.text)

    async with session_factory() as db:
        rows = (await db.scalars(select(SecurityEvent).where(
            SecurityEvent.user_id == uid,
            SecurityEvent.reason == "behavioral_scraping"))).all()
        score, decision = await evaluate_risk(db, uid)
    assert len(rows) == 1  # one signal per episode, not one per probe
    assert (score, decision) == (50, "step_up")


@pytest.mark.asyncio
async def test_repeated_single_path_does_not_flag(client, session_factory) -> None:
    behavioral.reset_behavioral_state()
    user = await register_verified(client, phone="08039080012", email="behav2@e.ng")
    tok = headers(user["access_token"])
    uid = user["user"]["id"]

    target = ORDERS.format(uuid.uuid4())
    for _ in range(40):
        assert (await client.get(target, headers=tok)).status_code == 404

    async with session_factory() as db:
        rows = (await db.scalars(select(SecurityEvent).where(
            SecurityEvent.user_id == uid,
            SecurityEvent.reason == "behavioral_scraping"))).all()
    assert rows == []
