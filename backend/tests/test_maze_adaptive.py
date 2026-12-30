"""Maze Steps 2+4: adaptive data-decoy payloads in per-caller universes.

Every data decoy regenerates its payload per request (never
byte-identical twice), while shapes stay stable - same keys and types.
Step 4 adds identity stability: within one caller's fake universe the
entity ids/names are consistent across hits (representations still
jitter); different callers inhabit different universes. Twin decoys
are exempt by design and stay byte-identical to the live twin response
(asserted in Stage 4).
"""

import base64
import json

import pytest

from app.core.maze import DECOYS
from tests.trade_support import headers, register_verified

pytestmark = pytest.mark.asyncio

DATA_DECOYS = [d for d in DECOYS.values() if d.kind == "data"]


async def _member(client, phone: str, email: str) -> dict[str, str]:
    """A signed-in account's headers: account-data decoys answer those, as the real routes do."""
    user = await register_verified(client, phone=phone, email=email)
    return headers(user["access_token"])


async def _hit(client, decoy, auth: dict[str, str] | None = None):
    extra = auth if (decoy.needs_auth and auth) else None
    if decoy.method == "POST":
        return await client.post(decoy.path, json={"username": "admin", "password": "x"}, headers=extra)
    return await client.get(decoy.path, headers=extra)


async def test_every_data_decoy_regenerates_per_hit(client) -> None:
    assert len(DATA_DECOYS) == 8  # the registry this property must cover
    auth = await _member(client, "08066600001", "adaptive-regen@example.com")
    for decoy in DATA_DECOYS:
        first = await _hit(client, decoy, auth)
        second = await _hit(client, decoy, auth)
        assert first.status_code == 200, decoy.path
        assert second.status_code == 200, decoy.path
        assert first.content != second.content, f"{decoy.method} {decoy.path} served identical bytes twice"


async def test_regeneration_keeps_shapes_stable(client) -> None:
    auth = await _member(client, "08066600002", "adaptive-shape@example.com")
    for decoy in DATA_DECOYS:
        a = (await _hit(client, decoy, auth)).json()
        b = (await _hit(client, decoy, auth)).json()
        assert type(a) is type(b), decoy.path
        if isinstance(a, dict):
            assert set(a) == set(b), decoy.path
            for key in a:
                assert type(a[key]) is type(b[key]), (decoy.path, key)

    users = (await client.get("/api/v1/admin/users", headers=auth)).json()
    again = (await client.get("/api/v1/admin/users", headers=auth)).json()
    assert set(users["items"][0]) == set(again["items"][0])
    # Step 4: identities are STABLE within the caller's universe...
    assert users["items"][0]["id"] == again["items"][0]["id"]
    assert users["items"][0]["email"] == again["items"][0]["email"]
    assert users["items"][0]["full_name"] == again["items"][0]["full_name"]


async def test_fake_universes_differ_across_callers(client, client_at) -> None:
    # ...but a different caller (different network subject) inhabits a
    # different universe: no shared fake identities to leak across.
    mine_auth = await _member(client, "08066600003", "adaptive-mine@example.com")
    mine = (await client.get("/api/v1/admin/users", headers=mine_auth)).json()["items"][0]
    bizes_mine = (await client.get("/api/v1/admin/businesses", headers=mine_auth)).json()["items"]
    async with client_at("127.0.0.2") as other:
        theirs_auth = await _member(other, "08066600004", "adaptive-theirs@example.com")
        theirs = (await other.get("/api/v1/admin/users", headers=theirs_auth)).json()["items"][0]
        bizes_theirs = (await other.get("/api/v1/admin/businesses", headers=theirs_auth)).json()["items"]
    assert mine["id"] != theirs["id"]
    assert {b["id"] for b in bizes_mine} != {b["id"] for b in bizes_theirs}
    # Hitting the decoys again from the second network stays in ITS universe.
    async with client_at("127.0.0.2") as other:
        again = (await other.get("/api/v1/admin/users", headers=theirs_auth)).json()["items"][0]
    assert again["id"] == theirs["id"]


async def test_metrics_drift_like_a_live_service(client) -> None:
    auth = await _member(client, "08066600005", "adaptive-metrics@example.com")
    first = (await client.get("/api/v1/internal/metrics", headers=auth)).json()
    second = (await client.get("/api/v1/internal/metrics", headers=auth)).json()
    assert set(first) == {"uptime_s", "requests_per_min", "error_rate"}
    assert second["uptime_s"] > first["uptime_s"]  # time actually passes
    assert 0 < first["error_rate"] < 0.01
    assert 100 < second["requests_per_min"] < 1000


async def test_admin_login_mints_a_fresh_token_per_hit(client) -> None:
    tokens = []
    for _ in range(2):
        resp = await client.post("/api/v1/auth/admin/login",
                                 json={"username": "admin", "password": "x"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["token_type"] == "bearer" and body["role"] == "admin"
        tokens.append(body["access_token"])
    assert tokens[0] != tokens[1]

    def decode(segment: str) -> dict:
        return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))

    for token in tokens:
        header_b64, payload_b64, signature = token.split(".")
        assert decode(header_b64) == {"alg": "RS256", "typ": "JWT"}
        payload = decode(payload_b64)
        assert payload["sub"] and payload["role"] == "admin"
        assert payload["exp"] - payload["iat"] == 3600
        assert payload["jti"]
        # An RSA-2048 signature segment is 342 base64url chars; the fake
        # is right-sized, not the old fixed "…​.fake".
        assert len(signature) == 342
