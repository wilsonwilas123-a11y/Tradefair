"""Layer 4 (signed route tokens) and layer 7 (signing) on /api/r/*."""

import time

import pytest
from httpx import AsyncClient

from app.core import route_tokens
from app.core.config import get_settings
from tests.test_auth import _register

ADMIN_LOGIN = "/api/v1/auth/admin/login"


async def _token_for(client: AsyncClient, access: str, method: str, path: str) -> str:
    manifest = (await client.get(
        "/api/v1/auth/me/route-manifest", headers={"Authorization": f"Bearer {access}"})).json()
    match = [r for r in manifest["routes"] if r["method"] == method and r["path"] == path]
    assert match, f"no token for {method} {path}"
    return match[0]["token"]


@pytest.fixture
async def signed_in(client: AsyncClient) -> str:
    reg = await _register(client, phone="08031234701", email="tokens@example.com")
    return reg["access_token"]


def test_registry_covers_authenticated_routes_only():
    from app.main import create_app

    registry = route_tokens.build_registry(create_app())
    templates = {(e.method, e.template) for e in registry.values()}
    assert ("GET", "/auth/me") in templates
    assert ("POST", "/auth/login") not in templates      # pre-login: no token
    assert ("POST", "/auth/register") not in templates
    assert len(registry) > 50


def test_token_round_trip_and_rejections():
    from app.main import create_app

    registry = route_tokens.build_registry(create_app())
    entry = next(e for e in registry.values() if e.method == "GET" and e.template == "/auth/me")
    token, exp = route_tokens.mint(entry.route_id)
    assert route_tokens.verify(token, registry) is entry
    assert route_tokens.verify(token[:-1] + ("0" if token[-1] != "0" else "1"), registry) is None
    assert route_tokens.verify(token, registry, now=exp + 1) is None          # expired
    assert route_tokens.verify("junk", registry) is None


def test_template_matching_respects_path_parameters():
    regex = route_tokens._template_regex("/listings/{listing_id}")
    assert regex.match("/listings/abc123")
    assert not regex.match("/listings/abc/extra")
    assert not regex.match("/other/abc")


@pytest.mark.asyncio
async def test_tokenised_request_reaches_the_real_route(client: AsyncClient, signed_in):
    token = await _token_for(client, signed_in, "GET", "/auth/me")
    via_token = await client.get(f"/api/r/{token}/auth/me",
                                 headers={"Authorization": f"Bearer {signed_in}"})
    direct = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {signed_in}"})
    assert via_token.status_code == 200
    assert via_token.json() == direct.json()


@pytest.mark.asyncio
async def test_bad_tokens_get_the_generic_404(client: AsyncClient, signed_in):
    token = await _token_for(client, signed_in, "GET", "/auth/me")
    headers = {"Authorization": f"Bearer {signed_in}"}
    # unknown token
    assert (await client.get("/api/r/notatoken/auth/me", headers=headers)).status_code == 404
    # wrong method for the token's route
    assert (await client.post(f"/api/r/{token}/auth/me", headers=headers)).status_code == 404
    # tail that does not match the route's template
    assert (await client.get(f"/api/r/{token}/auth/other", headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_pre_login_routes_have_no_manifest_entry(client: AsyncClient, signed_in):
    manifest = (await client.get(
        "/api/v1/auth/me/route-manifest", headers={"Authorization": f"Bearer {signed_in}"})).json()
    paths = {r["path"] for r in manifest["routes"]}
    assert "/auth/login" not in paths
    assert "/auth/register" not in paths


@pytest.mark.asyncio
async def test_manifest_needs_a_session(client: AsyncClient):
    assert (await client.get("/api/v1/auth/me/route-manifest")).status_code == 401


@pytest.mark.asyncio
async def test_unsigned_tokenised_request_is_refused_when_signing_is_required(
        client: AsyncClient, signed_in, monkeypatch):
    token = await _token_for(client, signed_in, "GET", "/auth/me")
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)
    resp = await client.get(f"/api/r/{token}/auth/me", headers={"Authorization": f"Bearer {signed_in}"})
    assert resp.status_code == 401
    assert resp.json().get("code") == "request_signature_invalid"


@pytest.mark.asyncio
async def test_blocked_caller_sees_the_same_refusal_on_both_paths(client: AsyncClient, signed_in):
    token = await _token_for(client, signed_in, "GET", "/auth/me")  # fetched before the block
    # Trip the honeytoken enough times to block this network address.
    for _ in range(get_settings().MAZE_IP_BLOCK_THRESHOLD):
        await client.post(ADMIN_LOGIN, json={"username": "a", "password": "b"})
    headers = {"Authorization": f"Bearer {signed_in}"}
    via_v1 = await client.get("/api/v1/auth/me", headers=headers)
    via_r = await client.get(f"/api/r/{token}/auth/me", headers=headers)
    assert via_r.status_code == via_v1.status_code
    assert via_r.json() == via_v1.json()


@pytest.mark.asyncio
async def test_enforced_mode_hides_direct_paths_but_keeps_tokens(client: AsyncClient, signed_in, monkeypatch):
    token = await _token_for(client, signed_in, "GET", "/auth/me")
    headers = {"Authorization": f"Bearer {signed_in}"}
    monkeypatch.setattr(get_settings(), "ROUTE_TOKENS_REQUIRED", True)
    direct = await client.get("/api/v1/auth/me", headers=headers)
    assert direct.status_code == 404 and direct.json() == {"detail": "Not Found"}
    via_token = await client.get(f"/api/r/{token}/auth/me", headers=headers)
    assert via_token.status_code == 200
    # Pre-login routes are not tokenised, so they keep their paths.
    login = await client.post("/api/v1/auth/login", json={"phone_or_email": "x@example.com", "password": "x"})
    assert login.status_code != 404
