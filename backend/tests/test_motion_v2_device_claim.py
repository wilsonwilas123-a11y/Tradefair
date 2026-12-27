"""Motion claim v2 (gyro + on-device spectral bucket, D5) and the device
compromise claim (D3), both folded into the canonical signature.

Motion v2: ``v2.<digest>.<n>.<accel>.<gyro>.<spectral>`` — spectral bucket
2 (strongly periodic/mechanical) records a weak ``motion_periodic`` signal
and still proceeds; v1 claims keep working untouched.

Device claim: ``v1.<strong-count>`` from on-device JS heuristics. >= 2
strong signals on a sensitive write is refused with the generic 401
surface (detection never announced); exactly 1 records ``device_signal``
and proceeds; malformed records ``device_malformed`` and proceeds;
absent is the legacy path. Both claims are signature-bound: altering
either after signing fails verification like any canonical tamper.
"""

import json
import time
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.request_signing import (
    compute_signature,
    motion_claim_details,
    parse_device_claim,
    parse_motion_claim,
)
from app.modules.admin.models import SecurityEvent
from tests.trade_support import (
    new_business,
    receive,
    register_verified,
    seed_product,
)

SessionFactory = async_sessionmaker[AsyncSession]

V1_CLAIM = "v1.0123456789abcdef.12.1"
V2_CALM = "v2.0123456789abcdef.37.1.0.0"
V2_PERIODIC = "v2.0123456789abcdef.37.2.1.2"
V2_GAIT = "v2.0123456789abcdef.37.2.1.1"


def _signed(token, key, method, path, body=b"", motion=None, device=None, **overrides):
    timestamp = overrides.get("timestamp", int(time.time()))
    nonce = overrides.get("nonce", uuid.uuid4().hex)
    signature = overrides.get(
        "signature",
        compute_signature(
            key, method, path, timestamp, nonce, body,
            motion=motion or "", device=device or "",
        ),
    )
    out = {
        "Authorization": f"Bearer {token}",
        "X-TF-Timestamp": str(timestamp),
        "X-TF-Nonce": nonce,
        "X-TF-Signature": signature,
    }
    if motion is not None:
        out["X-TF-Motion"] = motion
    if device is not None:
        out["X-TF-Device"] = device
    return out


async def _setup(client: AsyncClient):
    owner = await register_verified(
        client, phone="08036660001", email="v2dev@example.com", full_name="V2 Dev"
    )
    business = await new_business(client, owner["access_token"], "V2 Shop")
    product = await seed_product(
        client, owner["access_token"], business["id"],
        name="Rice 50kg", price=4500000, cost=3800000,
    )
    await receive(client, owner["access_token"], business["id"], [
        {"product_id": product["id"], "quantity": 10, "unit_price_minor": 3800000}
    ])
    return owner, business["id"], product


def _sale(business_id: str, product_id: str):
    path = f"/api/v1/businesses/{business_id}/sales"
    body = {
        "lines": [{"product_id": product_id, "quantity": 1, "unit_price_minor": 4500000}],
        "payments": [{"amount_minor": 4500000, "method": "cash"}],
        "client_reference": f"v2-{uuid.uuid4().hex[:10]}",
    }
    return path, json.dumps(body).encode()


async def _event_count(session_factory: SessionFactory, reason: str) -> int:
    async with session_factory() as db:
        return int(await db.scalar(
            select(func.count()).select_from(SecurityEvent).where(SecurityEvent.reason == reason)
        ))


def _require(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)


# --- parsing units ----------------------------------------------------------

def test_motion_claim_parsing_versions() -> None:
    assert parse_motion_claim(V1_CLAIM) == ("0123456789abcdef", 12, 1)
    assert parse_motion_claim(V2_PERIODIC) == ("0123456789abcdef", 37, 2)
    assert parse_motion_claim("v2.0123456789abcdef.37.2.1.3") is None  # spectral 3 invalid
    assert parse_motion_claim("v9.0123456789abcdef.37.2") is None
    details = motion_claim_details(V2_PERIODIC)
    assert details["version"] == 2
    assert details["gyro_bucket"] == 1
    assert details["spectral_bucket"] == 2
    v1 = motion_claim_details(V1_CLAIM)
    assert v1["version"] == 1
    assert v1["gyro_bucket"] is None
    assert v1["spectral_bucket"] is None


def test_device_claim_parsing() -> None:
    assert parse_device_claim("v1.0") == 0
    assert parse_device_claim("v1.3") == 3
    assert parse_device_claim("v1.12") is None
    assert parse_device_claim("v2.2") is None
    assert parse_device_claim("") is None


# --- motion v2 behaviour ----------------------------------------------------

async def test_v2_periodic_claim_accepted_and_signals(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    before = await _event_count(session_factory, "motion_periodic")
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path, content=body,
        headers=_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                        motion=V2_PERIODIC),
    )
    assert resp.status_code == 201, resp.text
    assert await _event_count(session_factory, "motion_periodic") == before + 1


async def test_v2_calm_and_gaits_claims_proceed_without_signal(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    before = await _event_count(session_factory, "motion_periodic")
    for claim in (V2_CALM, V2_GAIT, V1_CLAIM):
        path, body = _sale(business_id, product["id"])
        resp = await client.post(
            path, content=body,
            headers=_signed(owner["access_token"], owner["signing_key"],
                            "POST", path, body, motion=claim),
        )
        assert resp.status_code == 201, (claim, resp.text)
    assert await _event_count(session_factory, "motion_periodic") == before


async def test_motion_claim_tamper_breaks_signature(
    client: AsyncClient, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    headers = _signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                      motion=V2_CALM)
    headers["X-TF-Motion"] = V2_PERIODIC  # spectral digit flipped post-signing
    resp = await client.post(path, content=body, headers=headers)
    assert resp.status_code == 401, resp.text


# --- device claim behaviour ---------------------------------------------------

async def test_two_strong_signals_refuse_sensitive_write(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    before = await _event_count(session_factory, "device_strong_signals")
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path, content=body,
        headers=_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                        motion=V1_CLAIM, device="v1.2"),
    )
    assert resp.status_code == 401, resp.text
    body_out = resp.json()
    assert body_out["code"] == "request_signature_invalid"
    assert "device" not in body_out["detail"].lower()
    assert await _event_count(session_factory, "device_strong_signals") == before + 1


async def test_one_strong_signal_proceeds_with_signal(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    before = await _event_count(session_factory, "device_signal")
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path, content=body,
        headers=_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                        motion=V1_CLAIM, device="v1.1"),
    )
    assert resp.status_code == 201, resp.text
    assert await _event_count(session_factory, "device_signal") == before + 1


async def test_zero_signals_and_absent_device_claim_proceed(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    counts_before = (
        await _event_count(session_factory, "device_signal"),
        await _event_count(session_factory, "device_malformed"),
    )
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path, content=body,
        headers=_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                        motion=V1_CLAIM, device="v1.0"),
    )
    assert resp.status_code == 201, resp.text
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path, content=body,
        headers=_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                        motion=V1_CLAIM),
    )
    assert resp.status_code == 201, resp.text
    counts_after = (
        await _event_count(session_factory, "device_signal"),
        await _event_count(session_factory, "device_malformed"),
    )
    assert counts_after == counts_before


async def test_malformed_device_claim_proceeds_with_signal(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    before = await _event_count(session_factory, "device_malformed")
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path, content=body,
        headers=_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                        motion=V1_CLAIM, device="v1.x"),
    )
    assert resp.status_code == 201, resp.text
    assert await _event_count(session_factory, "device_malformed") == before + 1


async def test_device_claim_tamper_breaks_signature(
    client: AsyncClient, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    headers = _signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                      motion=V1_CLAIM, device="v1.0")
    headers["X-TF-Device"] = "v1.2"  # count raised post-signing
    resp = await client.post(path, content=body, headers=headers)
    assert resp.status_code == 401, resp.text


async def test_strong_signals_on_readonly_request_proceed(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    """D3 refuses *sensitive* ops; reads still flow (signal recorded)."""
    owner, _business_id, _product = await _setup(client)
    _require(monkeypatch)
    before = await _event_count(session_factory, "device_strong_signals")
    path = "/api/v1/auth/me"
    resp = await client.get(
        path,
        headers=_signed(owner["access_token"], owner["signing_key"], "GET", path,
                        device="v1.3"),
    )
    assert resp.status_code == 200, resp.text
    assert await _event_count(session_factory, "device_strong_signals") == before + 1
