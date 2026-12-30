"""Register proof-of-work: enforced by default, adaptive per device, decays, and fast enough.

The bulk suite pins POW_REQUIRED_REGISTER off (tests/conftest.py). These tests turn it on.
"""

import hashlib
import time

import pytest
from sqlalchemy import select

from app.core import kv as kv_module
from app.core import proof_of_work as powmod
from app.core.config import get_settings
from app.core.kv import get_kv, reset_kv
from app.modules.auth.models import User
from tests.trade_support import PASSWORD

API = "/api/v1"
DEVICE = "tf-device-" + "a1b2c3d4" * 2


@pytest.fixture
def pow_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "POW_REQUIRED_REGISTER", True)
    # Sign-up is one request per test; the issuance throttle is not what these tests measure.
    monkeypatch.setattr(get_settings(), "POW_ISSUE_LIMIT", 1000)
    reset_kv()
    yield
    reset_kv()


def _solve(nonce: str, bits: int) -> str:
    counter = 0
    while True:
        digest = hashlib.sha256(f"{nonce}:{counter}".encode()).digest()
        if powmod.leading_zero_bits(digest) >= bits:
            return str(counter)
        counter += 1


def _claim(challenge: dict) -> str:
    counter = _solve(challenge["nonce"], challenge["difficulty"])
    return ":".join([
        str(challenge["nonce"]), counter, str(challenge["difficulty"]),
        str(challenge["expires_at"]), str(challenge["mac"]),
    ])


async def _challenge(client, *, purpose="register", device_id=DEVICE) -> dict:
    body = {"purpose": purpose, "country_code": "NG"}
    if device_id is not None:
        body["device_id"] = device_id
    resp = await client.post(f"{API}/auth/pow-challenge", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _payload(phone: str, email: str) -> dict:
    return {
        "phone": phone, "email": email, "full_name": "Pow Tester", "password": PASSWORD,
        "country_code": "NG", "date_of_birth": "1990-01-01",
        "terms_accepted": True, "privacy_accepted": True,
    }


async def test_register_refuses_a_request_without_pow(client, pow_on):
    resp = await client.post(f"{API}/auth/register", json=_payload("08031260001", "nopow@example.ng"))
    assert resp.status_code == 401, resp.text
    assert resp.json()["code"] == "request_signature_invalid"


async def test_register_refuses_a_bad_claim(client, pow_on):
    ch = await _challenge(client)
    bad = f"{ch['nonce']}:0:{ch['difficulty']}:{ch['expires_at']}:{ch['mac']}"
    resp = await client.post(f"{API}/auth/register", json=_payload("08031260002", "bad@example.ng"),
                             headers={"X-TF-PoW": bad})
    assert resp.status_code == 401, resp.text


async def test_register_refuses_a_login_claim_replayed_at_register(client, pow_on):
    """A claim minted for the bootstrap purpose must not verify at register (purpose is in the MAC)."""
    login_ch = await _challenge(client, purpose="bootstrap")
    resp = await client.post(f"{API}/auth/register", json=_payload("08031260003", "replay@example.ng"),
                             headers={"X-TF-PoW": _claim(login_ch)})
    assert resp.status_code == 401, resp.text


async def test_register_accepts_a_valid_claim_and_creates_the_account(client, session_factory, pow_on):
    ch = await _challenge(client)
    resp = await client.post(f"{API}/auth/register", json=_payload("08031260004", "good@example.ng"),
                             headers={"X-TF-PoW": _claim(ch)})
    assert resp.status_code == 201, resp.text
    async with session_factory() as db:
        assert await db.scalar(select(User).where(User.email == "good@example.ng")) is not None


async def test_register_floor_is_18_bits_even_for_a_clean_first_request(client, pow_on):
    ch = await _challenge(client)
    assert ch["difficulty"] == get_settings().POW_BITS_REGISTER == 18


async def test_difficulty_climbs_per_device_and_is_capped(client, pow_on):
    """Repeated-request simulation: one device hammers the challenge endpoint."""
    seen = []
    for _ in range(25):
        seen.append((await _challenge(client, device_id="tf-climb-device-1"))["difficulty"])
    assert seen[0] == 18 and seen[3] == 18          # requests 1-4: no climb (count // 5 == 0)
    assert seen[4] == 19                             # request 5: +1 bit
    assert seen[9] == 20                             # request 10: +2 bits, at the ceiling
    assert max(seen) == get_settings().POW_CLIMB_CAP_BITS == 20   # never above the cap
    assert seen == sorted(seen)                      # monotone while the window is open


async def test_a_second_device_is_not_climbed_by_the_first(client, pow_on):
    for _ in range(12):
        await _challenge(client, device_id="tf-noisy-device-x")
    fresh = await _challenge(client, device_id="tf-quiet-device-y")
    assert fresh["difficulty"] == 18


async def test_climb_decays_when_the_window_passes(client, pow_on, monkeypatch):
    for _ in range(12):
        await _challenge(client, device_id="tf-decay-device-z")
    assert (await _challenge(client, device_id="tf-decay-device-z"))["difficulty"] == 20

    real = kv_module.time.time

    class _Later:
        @staticmethod
        def time():
            return real() + 61  # past the 60 s window

    monkeypatch.setattr(kv_module, "time", _Later)
    assert (await _challenge(client, device_id="tf-decay-device-z"))["difficulty"] == 18


async def test_shared_ip_with_many_honest_devices_does_not_climb_everyone(client, pow_on):
    """IP signal counts DISTINCT devices, so a carrier NAT with a few phones is unaffected."""
    for i in range(5):
        await _challenge(client, device_id=f"tf-nat-device-{i:04d}")
    fresh = await _challenge(client, device_id="tf-nat-device-new")
    assert fresh["difficulty"] == 18


async def test_register_end_to_end_is_under_ten_seconds_on_a_first_attempt(client, pow_on):
    """First attempt, clean device: challenge + solve + register must finish in under 10 s."""
    start = time.perf_counter()
    ch = await _challenge(client, device_id="tf-timing-device-1")
    claim = _claim(ch)
    resp = await client.post(f"{API}/auth/register", json=_payload("08031260005", "timing@example.ng"),
                             headers={"X-TF-PoW": claim})
    elapsed = time.perf_counter() - start
    assert resp.status_code == 201, resp.text
    assert elapsed < 10.0, f"register took {elapsed:.2f}s"
