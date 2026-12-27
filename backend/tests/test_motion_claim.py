"""Motion claim (X-TF-Motion): a device-motion sample folded into the signature.

The claim rides the last canonical line, so it cannot be stripped or altered
in transit without failing verification (both pinned below). Its enforcement
is deliberately *not* a gate: a sensitive write (checkout, payout change)
signed without a well-formed claim still succeeds and records a weak
``motion_absent``/``motion_malformed`` risk signal instead — accumulation
is what steps a headless client up, never a single resting phone.
"""

import json
import time
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.request_signing import compute_signature, decode_unverified_claims
from app.core.risk import risk_score
from app.modules.admin.models import SecurityEvent
from tests.trade_support import (
    new_business,
    receive,
    register_verified,
    seed_product,
)

SessionFactory = async_sessionmaker[AsyncSession]
CLAIM = "v1.0123456789abcdef.12.1"
OTHER_CLAIM = "v1.fedcba9876543210.12.1"


def _signed(token, key, method, path, body=b"", motion=None, **overrides):
    timestamp = overrides.get("timestamp", int(time.time()))
    nonce = overrides.get("nonce", uuid.uuid4().hex)
    signature = overrides.get(
        "signature",
        compute_signature(key, method, path, timestamp, nonce, body, motion=motion or ""),
    )
    out = {
        "Authorization": f"Bearer {token}",
        "X-TF-Timestamp": str(timestamp),
        "X-TF-Nonce": nonce,
        "X-TF-Signature": signature,
    }
    if motion is not None:
        out["X-TF-Motion"] = motion
    return out


async def _setup(client: AsyncClient):
    owner = await register_verified(
        client, phone="08031250001", email="motion@example.com", full_name="Motion Owner"
    )
    business = await new_business(client, owner["access_token"], "Motion Shop")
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
        "client_reference": f"motion-{uuid.uuid4().hex[:10]}",
    }
    return path, json.dumps(body).encode()


async def _event_count(session_factory: SessionFactory, reason: str) -> int:
    async with session_factory() as db:
        return int(await db.scalar(
            select(func.count()).select_from(SecurityEvent).where(SecurityEvent.reason == reason)
        ))


def _require(monkeypatch):
    """Flip enforcement on AFTER setup: the fixture helpers run unsigned,
    which required mode rightly refuses; the act under test is signed."""
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)


async def test_sensitive_write_with_motion_claim_accepted_and_clean(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path,
        content=body,
        headers={
            **_signed(owner["access_token"], owner["signing_key"], "POST", path, body, motion=CLAIM),
            "Content-Type": "application/json",
        },
    )
    assert resp.status_code == 201, resp.text
    assert await _event_count(session_factory, "motion_absent") == 0
    assert await _event_count(session_factory, "motion_malformed") == 0


async def test_sensitive_write_without_motion_is_accepted_but_recorded(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path,
        content=body,
        headers={
            **_signed(owner["access_token"], owner["signing_key"], "POST", path, body),
            "Content-Type": "application/json",
        },
    )
    # Never a refusal — absence accrues signal instead of breaking checkout.
    assert resp.status_code == 201, resp.text
    assert await _event_count(session_factory, "motion_absent") == 1
    subject = decode_unverified_claims(owner["access_token"])["sub"]
    async with session_factory() as db:
        assert await risk_score(db, subject) == 5


async def test_tampered_motion_claim_fails_verification(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    headers = _signed(
        owner["access_token"], owner["signing_key"], "POST", path, body, motion=CLAIM
    )
    headers["X-TF-Motion"] = OTHER_CLAIM  # altered after signing
    resp = await client.post(
        path, content=body, headers={**headers, "Content-Type": "application/json"}
    )
    assert resp.status_code == 401, resp.text
    assert resp.json()["code"] == "request_signature_invalid"


async def test_stripped_motion_claim_fails_verification(client: AsyncClient, monkeypatch) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    headers = _signed(
        owner["access_token"], owner["signing_key"], "POST", path, body, motion=CLAIM
    )
    del headers["X-TF-Motion"]  # stripped in transit: signature no longer matches
    resp = await client.post(
        path, content=body, headers={**headers, "Content-Type": "application/json"}
    )
    assert resp.status_code == 401, resp.text


async def test_malformed_motion_claim_is_recorded_not_refused(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path,
        content=body,
        headers={
            **_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                      motion="v1.not-a-claim"),
            "Content-Type": "application/json",
        },
    )
    assert resp.status_code == 201, resp.text
    assert await _event_count(session_factory, "motion_malformed") == 1
    assert await _event_count(session_factory, "motion_absent") == 0


async def test_oversized_motion_claim_is_flagged(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, product = await _setup(client)
    _require(monkeypatch)
    path, body = _sale(business_id, product["id"])
    resp = await client.post(
        path,
        content=body,
        headers={
            **_signed(owner["access_token"], owner["signing_key"], "POST", path, body,
                      motion="v1." + "a" * 200),
            "Content-Type": "application/json",
        },
    )
    assert resp.status_code == 401, resp.text
    assert await _event_count(session_factory, "malformed_motion_claim") == 1


async def test_nonsensitive_write_without_motion_records_nothing(
    client: AsyncClient, session_factory: SessionFactory, monkeypatch
) -> None:
    owner, business_id, _product = await _setup(client)
    _require(monkeypatch)
    path = f"/api/v1/businesses/{business_id}/customers"
    body = json.dumps({"name": "Mama Nkechi"}).encode()
    resp = await client.post(
        path,
        content=body,
        headers={
            **_signed(owner["access_token"], owner["signing_key"], "POST", path, body),
            "Content-Type": "application/json",
        },
    )
    assert resp.status_code == 201, resp.text
    assert await _event_count(session_factory, "motion_absent") == 0
    assert await _event_count(session_factory, "motion_malformed") == 0
