"""Adversarial suite, Stage 5: device attestation attacks.

With ATTESTATION_REQUIRED flipped on for the run, the adversary tries to
spend money-adjacent actions without a genuine-device grant, with an
expired one, with another action's grant, another user's grant, or a
replayed/forged App Attest assertion — and tries the payout-account
change, whose action class exists but whose endpoint must enforce it too.

Genuine-device tokens are crafted with the same fake-Apple machinery as
test_attestation_signing_v2 (real EC chain + CBOR, test root CA), so the
verification path under attack is the production one.
"""

import base64
import itertools
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.auth.models import AttestationGrant, User
from tests.test_attestation_signing_v2 import _FakeApple, _configure_app_attest
from tests.trade_support import headers, new_business, register_verified

pytestmark = pytest.mark.asyncio

CHECKOUT = "/api/v1/billing/checkout"
DEVICE_DETAIL = "Device verification is required for this action. Update the app and try again."


async def _checkout(client, token: str):
    return await client.post(CHECKOUT, headers=headers(token), json={"plan_key": "starter"})


class _Minter:
    """Challenge -> attest (once) / assert (afterwards) grant minting."""

    def __init__(self, client, auth_headers: dict, apple: _FakeApple) -> None:
        self.client = client
        self.h = auth_headers
        self.apple = apple
        self.key_id: str | None = None
        self._counter = itertools.count(8)

    async def mint(self, action: str) -> None:
        chal = await self.client.post(
            "/api/v1/auth/attestation/app-attest/challenge", headers=self.h,
            json={"action": action})
        assert chal.status_code == 200, chal.text
        nonce_b64 = chal.json()["nonce"]
        nonce = base64.b64decode(nonce_b64)
        if self.key_id is None:
            resp = await self.client.post(
                "/api/v1/auth/attestation/app-attest/attest", headers=self.h, json={
                    "attestation_object": base64.b64encode(
                        self.apple.attestation_object(nonce)).decode(),
                    "nonce": nonce_b64,
                    "action": action,
                })
            assert resp.status_code == 200, resp.text
            self.key_id = resp.json()["key_id"]
            return
        resp = await self.client.post(
            "/api/v1/auth/attestation/app-attest/assert", headers=self.h, json={
                "key_id": self.key_id,
                "assertion_object": base64.b64encode(
                    self.apple.assertion_object(action, nonce, counter=next(self._counter))).decode(),
                "nonce": nonce_b64,
                "action": action,
            })
        assert resp.status_code == 200, resp.text


def _enable(monkeypatch, on: bool = True) -> None:
    monkeypatch.setattr(get_settings(), "ATTESTATION_REQUIRED", on)


# --------------------------------------------------------------- checkout ----


async def test_checkout_without_grant_refused_when_enforced(client, monkeypatch) -> None:
    owner = await register_verified(client, phone="08039050001", email="s5-nogrant@e.ng")
    _enable(monkeypatch)
    resp = await _checkout(client, owner["access_token"])
    assert resp.status_code == 403, resp.text
    assert resp.json()["detail"] == DEVICE_DETAIL

    # Same call with enforcement off sails past this gate (control).
    _enable(monkeypatch, on=False)
    resp = await _checkout(client, owner["access_token"])
    assert "Device verification is required" not in resp.text


async def test_checkout_with_fresh_grant_passes_the_gate(client, monkeypatch, tmp_path) -> None:
    apple = _FakeApple()
    _configure_app_attest(monkeypatch, apple, tmp_path)
    owner = await register_verified(client, phone="08039050002", email="s5-fresh@e.ng")
    minter = _Minter(client, headers(owner["access_token"]), apple)
    await minter.mint("payment.checkout")

    _enable(monkeypatch)
    resp = await _checkout(client, owner["access_token"])
    assert resp.status_code != 403 or "Device verification" not in resp.text, resp.text


async def test_expired_grant_refused_and_boundary_grant_accepted(client, session_factory, monkeypatch, tmp_path) -> None:
    apple = _FakeApple()
    _configure_app_attest(monkeypatch, apple, tmp_path)
    owner = await register_verified(client, phone="08039050003", email="s5-expired@e.ng")
    await _Minter(client, headers(owner["access_token"]), apple).mint("payment.checkout")
    _enable(monkeypatch)

    async def _set_expiry(when) -> None:
        async with session_factory() as db:
            await db.execute(
                update(AttestationGrant)
                .where(AttestationGrant.user_id == owner["user"]["id"])
                .values(expires_at=when))
            await db.commit()

    await _set_expiry(utc_now() - timedelta(minutes=1))  # >10 min TTL long past
    resp = await _checkout(client, owner["access_token"])
    assert resp.status_code == 403 and resp.json()["detail"] == DEVICE_DETAIL, resp.text

    await _set_expiry(utc_now() + timedelta(minutes=5))  # inside the window again
    resp = await _checkout(client, owner["access_token"])
    assert "Device verification is required" not in resp.text, resp.text


async def test_other_actions_grant_does_not_authorize_checkout(client, monkeypatch, tmp_path) -> None:
    apple = _FakeApple()
    _configure_app_attest(monkeypatch, apple, tmp_path)
    owner = await register_verified(client, phone="08039050004", email="s5-wrongaction@e.ng")
    minter = _Minter(client, headers(owner["access_token"]), apple)

    await minter.mint("payout.account")  # genuine grant, wrong action class
    _enable(monkeypatch)
    resp = await _checkout(client, owner["access_token"])
    assert resp.status_code == 403 and resp.json()["detail"] == DEVICE_DETAIL, resp.text

    await minter.mint("payment.checkout")  # the right class opens the gate
    resp = await _checkout(client, owner["access_token"])
    assert "Device verification is required" not in resp.text, resp.text


async def test_grant_is_bound_to_the_attesting_user(client, monkeypatch, tmp_path) -> None:
    apple = _FakeApple()
    _configure_app_attest(monkeypatch, apple, tmp_path)
    owner = await register_verified(client, phone="08039050005", email="s5-owner@e.ng")
    other = await register_verified(client, phone="08039050006", email="s5-other@e.ng")
    await _Minter(client, headers(owner["access_token"]), apple).mint("payment.checkout")

    _enable(monkeypatch)
    resp = await _checkout(client, other["access_token"])
    assert resp.status_code == 403 and resp.json()["detail"] == DEVICE_DETAIL, resp.text


# --------------------------------------------------------- assertion abuse ----


async def test_assertion_replay_and_wrong_action_forgery_rejected(client, monkeypatch, tmp_path) -> None:
    apple = _FakeApple()
    _configure_app_attest(monkeypatch, apple, tmp_path)
    owner = await register_verified(client, phone="08039050007", email="s5-replay@e.ng")
    h = headers(owner["access_token"])
    minter = _Minter(client, h, apple)
    await minter.mint("payment.checkout")  # registers the credential

    def _challenge(action: str):
        return client.post("/api/v1/auth/attestation/app-attest/challenge",
                           headers=h, json={"action": action})

    # A captured assertion cannot be spent twice.
    chal = await _challenge("payment.checkout")
    nonce_b64 = chal.json()["nonce"]
    assertion_b64 = base64.b64encode(
        apple.assertion_object("payment.checkout", base64.b64decode(nonce_b64), counter=8)).decode()
    payload = {"key_id": minter.key_id, "assertion_object": assertion_b64,
               "nonce": nonce_b64, "action": "payment.checkout"}
    first = await client.post("/api/v1/auth/attestation/app-attest/assert", headers=h, json=payload)
    assert first.status_code == 200, first.text
    replay = await client.post("/api/v1/auth/attestation/app-attest/assert", headers=h, json=payload)
    assert replay.status_code == 403, replay.text

    # An assertion signed for a different action cannot mint this action's grant.
    chal = await _challenge("payment.checkout")
    nonce_b64 = chal.json()["nonce"]
    forged = await client.post("/api/v1/auth/attestation/app-attest/assert", headers=h, json={
        "key_id": minter.key_id,
        "assertion_object": base64.b64encode(
            apple.assertion_object("payout.account", base64.b64decode(nonce_b64), counter=9)).decode(),
        "nonce": nonce_b64,
        "action": "payment.checkout",
    })
    assert forged.status_code == 403, forged.text

    # Refusals are generic: no reason strings for the attacker to iterate against.
    assert replay.json()["detail"] == forged.json()["detail"]


# ------------------------------------------------------- payout-account gate ----


async def test_payout_account_change_requires_its_own_grant(client, monkeypatch, tmp_path) -> None:
    """payout.account is a defined action class: changing the payout
    destination under enforcement must demand a payout.account grant —
    a checkout grant (or none) must not suffice."""
    apple = _FakeApple()
    _configure_app_attest(monkeypatch, apple, tmp_path)
    owner = await register_verified(client, phone="08039050008", email="s5-payout@e.ng")
    tok = owner["access_token"]
    biz = await new_business(client, tok, "Payout Target Ltd")
    minter = _Minter(client, headers(tok), apple)
    _enable(monkeypatch)

    async def _put_payout():
        return await client.put(
            f"/api/v1/businesses/{biz['id']}/payout-account", headers=headers(tok),
            json={"bank_code": "058", "account_number": "0123456789"})

    # No grant at all.
    resp = await _put_payout()
    assert resp.status_code == 403 and resp.json()["detail"] == DEVICE_DETAIL, resp.text

    # A checkout grant does not transfer.
    await minter.mint("payment.checkout")
    resp = await _put_payout()
    assert resp.status_code == 403 and resp.json()["detail"] == DEVICE_DETAIL, resp.text

    # Its own action's grant passes the attestation gate (any later
    # failure is downstream bank validation, not attestation).
    await minter.mint("payout.account")
    resp = await _put_payout()
    assert "Device verification is required" not in resp.text, resp.text
