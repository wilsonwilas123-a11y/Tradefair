"""Proof-of-work gate on bootstrap auth (login/register/password-reset).

Two layers pinned here: the stateless challenge protocol itself
(solve → verify fast, tamper/expiry/replay all classified) and the
optional-mode rollout semantics — a missing claim proceeds but records
``pow_absent``, a present-but-bad claim is refused with the same generic
401 surface as the signing checker in BOTH modes, and difficulty tiers
by the identified account's risk score with the PDP taking over (429 at
issuance) past the cap instead of an absurd puzzle.
"""

import hashlib
import time

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import proof_of_work as powmod
from app.core.config import get_settings
from app.core.risk import record_risk_signal
from app.modules.admin.models import SecurityEvent
from tests.trade_support import PASSWORD, register_verified

SessionFactory = async_sessionmaker[AsyncSession]
API = "/api/v1"


@pytest.fixture(autouse=True)
def _fast_bits(monkeypatch):
    """Keep the solve loops snappy; tiering logic is what's under test."""
    settings = get_settings()
    monkeypatch.setattr(settings, "POW_BITS_LOW", 8)
    monkeypatch.setattr(settings, "POW_BITS_MID", 10)
    monkeypatch.setattr(settings, "POW_BITS_HIGH", 12)


def _solve(nonce: str, bits: int) -> str:
    counter = 0
    while True:
        digest = hashlib.sha256(f"{nonce}:{counter}".encode()).digest()
        if powmod.leading_zero_bits(digest) >= bits:
            return str(counter)
        counter += 1


async def _challenge(client: AsyncClient, **payload) -> dict:
    resp = await client.post(f"{API}/auth/pow-challenge", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _claim_header(challenge: dict) -> dict:
    counter = _solve(challenge["nonce"], challenge["difficulty"])
    value = ":".join([
        str(challenge["nonce"]), counter, str(challenge["difficulty"]),
        str(challenge["expires_at"]), str(challenge["mac"]),
    ])
    return {"X-TF-PoW": value}


async def _event_count(session_factory: SessionFactory, reason: str) -> int:
    async with session_factory() as db:
        return int(await db.scalar(
            select(func.count()).select_from(SecurityEvent).where(SecurityEvent.reason == reason)
        ))


async def _user_id(client: AsyncClient, token: str) -> str:
    resp = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["id"])


def _login_body(phone: str) -> dict:
    return {"phone_or_email": phone, "password": PASSWORD,
            "country_code": "NG", "identifier_type": "phone"}


# --- protocol units ---------------------------------------------------------

def test_leading_zero_bits() -> None:
    assert powmod.leading_zero_bits(b"\xff\x00") == 0
    assert powmod.leading_zero_bits(b"\x0f\xff") == 4
    assert powmod.leading_zero_bits(b"\x00\x10") == 11
    assert powmod.leading_zero_bits(b"\x00\x00\x80") == 16


async def test_verify_pow_classification() -> None:
    import secrets as _secrets

    nonce = _secrets.token_hex(16)
    bits = 8
    expires = int(time.time()) + 120
    good = f"{nonce}:{_solve(nonce, bits)}:{bits}:{expires}:{powmod._mac(nonce, bits, expires)}"

    assert await powmod.verify_pow("") == "absent"
    assert await powmod.verify_pow("garbage") == "invalid"
    assert await powmod.verify_pow(good) == "ok"
    # Single-use: the same claim again is a replay.
    assert await powmod.verify_pow(good) == "replayed"
    # Tampered mac.
    bad_mac = good[:-1] + ("0" if good[-1] != "0" else "1")
    assert await powmod.verify_pow(bad_mac) == "invalid"
    # Wrong counter (work does not meet the claimed difficulty).
    nonce2 = _secrets.token_hex(16)
    wrong = f"{nonce2}:0:{bits}:{expires}:{powmod._mac(nonce2, bits, expires)}"
    if powmod.leading_zero_bits(hashlib.sha256(f"{nonce2}:0".encode()).digest()) < bits:
        assert await powmod.verify_pow(wrong) == "invalid"
    # Expired (mac still valid, clock past expiry).
    nonce3 = _secrets.token_hex(16)
    past = int(time.time()) - 10
    counter3 = _solve(nonce3, bits)
    expired = f"{nonce3}:{counter3}:{bits}:{past}:{powmod._mac(nonce3, bits, past)}"
    assert await powmod.verify_pow(expired) == "expired"


# --- endpoints --------------------------------------------------------------

async def test_challenge_for_unknown_identifier_is_base_tier(
    client: AsyncClient,
) -> None:
    challenge = await _challenge(
        client, identifier="08039998888", identifier_type="phone", country_code="NG"
    )
    assert challenge["difficulty"] == get_settings().POW_BITS_LOW
    assert len(challenge["nonce"]) == 32
    assert challenge["mac"]


async def test_login_with_valid_pow_accepted(
    client: AsyncClient,
) -> None:
    await register_verified(
        client, phone="08035550001", email="powok@example.com", full_name="Pow Ok"
    )
    challenge = await _challenge(client, identifier="08035550001", identifier_type="phone")
    resp = await client.post(
        f"{API}/auth/login", json=_login_body("08035550001"), headers=_claim_header(challenge)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["access_token"]


async def test_login_missing_pow_optional_mode_records_pow_absent(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    await register_verified(
        client, phone="08035550002", email="powabsent@example.com", full_name="Pow Absent"
    )
    before = await _event_count(session_factory, "pow_absent")
    resp = await client.post(f"{API}/auth/login", json=_login_body("08035550002"))
    assert resp.status_code == 200, resp.text
    assert await _event_count(session_factory, "pow_absent") == before + 1


async def test_login_invalid_pow_refused_generic_401(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    await register_verified(
        client, phone="08035550003", email="powbad@example.com", full_name="Pow Bad"
    )
    before = await _event_count(session_factory, "pow_failed")
    resp = await client.post(
        f"{API}/auth/login", json=_login_body("08035550003"),
        headers={"X-TF-PoW": "deadbeef:0:8:9999999999:00"},
    )
    assert resp.status_code == 401, resp.text
    body = resp.json()
    assert body["code"] == "request_signature_invalid"
    assert "verified" in body["detail"]
    assert await _event_count(session_factory, "pow_failed") == before + 1


async def test_login_missing_pow_required_mode_refused(
    client: AsyncClient, monkeypatch
) -> None:
    await register_verified(
        client, phone="08035550004", email="powreq@example.com", full_name="Pow Req"
    )
    monkeypatch.setattr(get_settings(), "POW_REQUIRED", True)
    resp = await client.post(f"{API}/auth/login", json=_login_body("08035550004"))
    assert resp.status_code == 401, resp.text
    assert resp.json()["code"] == "request_signature_invalid"


async def test_pow_claim_is_single_use(
    client: AsyncClient,
) -> None:
    await register_verified(
        client, phone="08035550005", email="powreplay@example.com", full_name="Pow Replay"
    )
    challenge = await _challenge(client, identifier="08035550005", identifier_type="phone")
    headers = _claim_header(challenge)
    first = await client.post(
        f"{API}/auth/login", json=_login_body("08035550005"), headers=headers
    )
    assert first.status_code == 200, first.text
    second = await client.post(
        f"{API}/auth/login", json=_login_body("08035550005"), headers=headers
    )
    assert second.status_code == 401, second.text


# --- difficulty tiering -----------------------------------------------------

async def _inject(session_factory: SessionFactory, user: str, reason: str, times: int = 1) -> None:
    async with session_factory() as db:
        for _ in range(times):
            await record_risk_signal(db, reason=reason, user_id=user)
        await db.commit()


async def test_difficulty_tiers_by_risk_and_block_caps(
    client: AsyncClient, session_factory: SessionFactory
) -> None:
    owner = await register_verified(
        client, phone="08035550006", email="powtier@example.com", full_name="Pow Tier"
    )
    uid = await _user_id(client, owner["access_token"])
    settings = get_settings()

    # Clean account: base tier (identical to unknown identifiers).
    challenge = await _challenge(client, identifier="08035550006", identifier_type="phone")
    assert challenge["difficulty"] == settings.POW_BITS_LOW

    # ai_output_filtered (35) -> mid tier.
    await _inject(session_factory, uid, "ai_output_filtered")
    challenge = await _challenge(client, identifier="08035550006", identifier_type="phone")
    assert challenge["difficulty"] == settings.POW_BITS_MID

    # + behavioral_scraping (50) -> 85 -> high tier.
    await _inject(session_factory, uid, "behavioral_scraping")
    challenge = await _challenge(client, identifier="08035550006", identifier_type="phone")
    assert challenge["difficulty"] == settings.POW_BITS_HIGH

    # + behavioral_scraping again -> 135 -> block tier: issuance refused (PDP cap).
    await _inject(session_factory, uid, "behavioral_scraping")
    resp = await client.post(
        f"{API}/auth/pow-challenge",
        json={"identifier": "08035550006", "identifier_type": "phone"},
    )
    assert resp.status_code == 429, resp.text
