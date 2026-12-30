"""Tier rules after the payout change.

* Payout and fund-moving routes need the SMS step-up on EVERY session tier. A visual
  session is refused too, until the step-up moves it to "stepped_up".
* Admin routes keep the tier gate: visual, oauth_delegated and stepped_up pass; accessible
  is refused until step-up. oauth_delegated is no longer treated as accessible-equivalent.
"""

import pytest
from sqlalchemy import update

from app.modules.auth.models import UserSession
from tests.test_trust_tiers import _admin_with_session
from tests.trade_support import headers, step_up_session

PAYOUT = "/api/v1/businesses/00000000-0000-0000-0000-000000000000/payout-account"
ADMIN = "/api/v1/admin/dashboard"


async def _set_tier(session_factory, session_id: str, tier: str) -> None:
    async with session_factory() as db:
        await db.execute(update(UserSession).where(UserSession.id == session_id).values(trust_level=tier))
        await db.commit()


async def _session(client, session_factory, tier: str, phone: str, email: str) -> dict:
    return await _admin_with_session(client, session_factory, phone=phone, email=email, tier=tier)


def _refused_for_step_up(resp) -> bool:
    return resp.status_code == 403 and resp.headers.get("X-Step-Up-Required") == "sms"


@pytest.mark.parametrize("tier", ["visual", "oauth_delegated", "accessible"])
async def test_payouts_are_refused_on_every_tier_until_step_up(client, session_factory, tier):
    user = await _session(client, session_factory, tier, f"0803125{len(tier):04d}", f"po-{tier}@example.ng")
    refused = await client.get(PAYOUT, headers=headers(user["access_token"]))
    assert _refused_for_step_up(refused), (tier, refused.status_code, refused.text)

    await step_up_session(client, user["access_token"])
    allowed = await client.get(PAYOUT, headers=headers(user["access_token"]))
    assert not _refused_for_step_up(allowed), (tier, allowed.status_code)


async def test_stepped_up_session_passes_the_payout_gate(client, session_factory):
    user = await _session(client, session_factory, "stepped_up", "08031250400", "po-stepped@example.ng")
    resp = await client.get(PAYOUT, headers=headers(user["access_token"]))
    assert not _refused_for_step_up(resp)


async def test_visual_and_accessible_sessions_behave_the_same_on_payouts(client, session_factory):
    """Same gate, same refusal: the only difference is the admin tier below."""
    visual = await _session(client, session_factory, "visual", "08031250401", "par-visual@example.ng")
    accessible = await _session(client, session_factory, "accessible", "08031250402", "par-acc@example.ng")
    v = await client.get(PAYOUT, headers=headers(visual["access_token"]))
    a = await client.get(PAYOUT, headers=headers(accessible["access_token"]))
    assert (v.status_code, v.headers.get("X-Step-Up-Required")) == (a.status_code, a.headers.get("X-Step-Up-Required"))


async def test_oauth_delegated_reaches_admin_without_step_up(client, session_factory):
    user = await _session(client, session_factory, "oauth_delegated", "08031250403", "oauth-admin@example.ng")
    resp = await client.get(ADMIN, headers=headers(user["access_token"]))
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("X-Step-Up-Required") is None


async def test_visual_session_reaches_admin_without_step_up(client, session_factory):
    user = await _session(client, session_factory, "visual", "08031250404", "vis-admin@example.ng")
    resp = await client.get(ADMIN, headers=headers(user["access_token"]))
    assert resp.status_code == 200, resp.text


async def test_accessible_session_is_refused_admin_until_step_up(client, session_factory):
    user = await _session(client, session_factory, "accessible", "08031250405", "acc-admin@example.ng")
    refused = await client.get(ADMIN, headers=headers(user["access_token"]))
    assert _refused_for_step_up(refused)
    await step_up_session(client, user["access_token"])
    assert (await client.get(ADMIN, headers=headers(user["access_token"]))).status_code == 200
