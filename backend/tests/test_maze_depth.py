"""Layer 5: adaptive maze depth, split by what each depth protects.

IP depth -> short delays only. Account depth -> puzzle (3+), tarpit (6+), and an
account ban (10+). A success clears only that account. An IP ban needs many
DISTINCT accounts failing from one address (credential stuffing).
"""

import pytest
from httpx import AsyncClient

from app.core import maze_depth
from app.core.config import get_settings
from app.core.maze_depth import MemoryDepthStore, account_action_for, ip_delay, reset_depth_store
from tests.test_auth import PASSWORD, _register

LOGIN = "/api/v1/auth/login"
WRONG = "wrong-password-1"
IP = "127.0.0.1"  # the test transport's client address


@pytest.fixture(autouse=True)
def fresh_depth_store(monkeypatch):
    reset_depth_store(MemoryDepthStore())
    s = get_settings()
    monkeypatch.setattr(s, "MAZE_DEPTH_DELAY_PER_LEVEL", 0.0)
    monkeypatch.setattr(s, "MAZE_DEPTH_TARPIT_SECONDS", 0.0)
    monkeypatch.setattr(s, "LOGIN_MAX_FAILED_ATTEMPTS", 1000)  # isolate depth from the old lockout
    yield
    reset_depth_store(None)


def _rate_key(identifier: str) -> str:
    return f"email:{identifier.lower()}"


def test_account_policy_thresholds_match_the_spec(monkeypatch):
    monkeypatch.setattr(get_settings(), "MAZE_DEPTH_DELAY_PER_LEVEL", 0.5)
    assert account_action_for(0).require_puzzle is False
    assert account_action_for(1).delay_seconds > 0
    assert account_action_for(3).require_puzzle is True and account_action_for(3).tarpit is False
    assert account_action_for(6).tarpit is True and account_action_for(6).ban is False
    assert account_action_for(9).ban is False
    assert account_action_for(10).ban is True
    assert ip_delay(4) > ip_delay(1)


@pytest.mark.asyncio
async def test_window_forgets_old_failures_and_counts_distinct_members():
    store = MemoryDepthStore()
    await store.add_event("k", "a", now=0.0, window=900)
    await store.add_event("k", "b", now=100.0, window=900)
    assert await store.count("k", now=500.0, window=900) == 2
    assert await store.count("k", now=950.0, window=900) == 1  # the t=0 entry has aged out
    await store.add_event("d", "same", now=0.0, window=900)
    await store.add_event("d", "same", now=1.0, window=900)
    assert await store.count("d", now=2.0, window=900) == 1  # one account, counted once


@pytest.mark.asyncio
async def test_success_resets_only_that_account(client: AsyncClient):
    await _register(client, phone="08031234511", email="depth-a@example.com")
    for _ in range(2):
        r = await client.post(LOGIN, json={"phone_or_email": "depth-a@example.com", "password": WRONG})
        assert r.status_code == 401
    assert await maze_depth.account_depth(_rate_key("depth-a@example.com")) == 2
    ok = await client.post(LOGIN, json={"phone_or_email": "depth-a@example.com", "password": PASSWORD})
    assert ok.status_code == 200, ok.text
    assert await maze_depth.account_depth(_rate_key("depth-a@example.com")) == 0
    # The IP's own depth is not wiped by one account's success.
    assert await maze_depth.ip_depth(IP) == 2


@pytest.mark.asyncio
async def test_depth_three_puzzles_only_the_attacked_account(client: AsyncClient):
    await _register(client, phone="08031234512", email="depth-b@example.com")
    await _register(client, phone="08031234513", email="other@example.com")
    for _ in range(3):
        await client.post(LOGIN, json={"phone_or_email": "depth-b@example.com", "password": WRONG})
    # Attacked account now needs a puzzle, even with the right password.
    attacked = await client.post(LOGIN, json={"phone_or_email": "depth-b@example.com", "password": PASSWORD})
    assert attacked.status_code != 200 and "access_token" not in attacked.text
    # A different account from the same IP is untouched by that depth.
    other = await client.post(LOGIN, json={"phone_or_email": "other@example.com", "password": PASSWORD})
    assert other.status_code == 200, other.text


@pytest.mark.asyncio
async def test_ten_failures_ban_that_account_not_the_ip(client: AsyncClient):
    await _register(client, phone="08031234514", email="depth-c@example.com")
    await _register(client, phone="08031234515", email="bystander@example.com")
    for _ in range(12):
        await client.post(LOGIN, json={"phone_or_email": "depth-c@example.com", "password": WRONG})
    assert await maze_depth.is_account_banned(_rate_key("depth-c@example.com"))
    banned = await client.post(LOGIN, json={"phone_or_email": "depth-c@example.com", "password": PASSWORD})
    assert banned.status_code == 429
    # Same IP, different account: still works.
    other = await client.post(LOGIN, json={"phone_or_email": "bystander@example.com", "password": PASSWORD})
    assert other.status_code == 200, other.text
    assert not await maze_depth.is_ip_banned(IP)


@pytest.mark.asyncio
async def test_many_distinct_accounts_from_one_ip_ban_the_ip(client: AsyncClient):
    await _register(client, phone="08031234516", email="victim@example.com")
    limit = get_settings().MAZE_IP_BAN_DISTINCT_ACCOUNTS
    for i in range(limit):  # credential stuffing: one failure against each of many accounts
        await maze_depth.record_failure(IP, f"email:user{i}@example.com")
    r = await client.post(LOGIN, json={"phone_or_email": "victim@example.com", "password": PASSWORD})
    assert r.status_code == 429
    assert await maze_depth.is_ip_banned(IP)


@pytest.mark.asyncio
async def test_redis_store_matches_memory_semantics():
    import fakeredis

    from app.core.maze_depth import RedisDepthStore

    store = RedisDepthStore(fakeredis.FakeAsyncRedis(decode_responses=True))
    await store.add_event("ip:b", "m1", now=0.0, window=900)
    await store.add_event("ip:b", "m2", now=100.0, window=900)
    assert await store.count("ip:b", now=500.0, window=900) == 2
    assert await store.count("ip:b", now=950.0, window=900) == 1
    await store.clear("ip:b")
    assert await store.count("ip:b", now=950.0, window=900) == 0
    await store.ban("ban:ip:b", 60)
    assert await store.is_banned("ban:ip:b") is True
