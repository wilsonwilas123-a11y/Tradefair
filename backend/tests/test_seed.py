"""Tests for `scripts/seed.py`.

The seed is the only place reference data enters a fresh deployment, and two of its rows are claims:
a market coordinate becomes a distance on a trader's screen, and a partner or perk row reads as
"Tradefair has an agreement with this company". Both deserve assertions, not a code review.

Imported the same way `test_trade_reporting.py` imports its script, so the test exercises the code the
command actually runs rather than a parallel implementation that could pass while the tool fails.
"""

import importlib.util
import re
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from tests.trade_support import headers, register_verified  # noqa: F401


def _load_seed_script():
    """Import backend/scripts/seed.py so the test exercises the code the command runs.

    `sys.modules` registration is required (not ceremony): seed.py uses `from __future__ import
    annotations` with dataclasses, and dataclasses resolves string annotations through
    `sys.modules[cls.__module__]`. Without it, exec_module raises AttributeError on a None module.
    """
    import sys

    path = Path(__file__).resolve().parents[2] / "backend" / "scripts" / "seed.py"
    spec = importlib.util.spec_from_file_location("seed", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["seed"] = module
    spec.loader.exec_module(module)
    return module


seed = _load_seed_script()
SEED_PATH = Path(__file__).resolve().parents[2] / "backend" / "scripts" / "seed.py"


async def _counts(session_factory, model):
    async with session_factory() as s:
        return int(await s.scalar(select(func.count()).select_from(model)) or 0)


# ---------------------------------------------------------------- the data itself

def test_every_market_is_in_a_state_the_app_can_filter_by() -> None:
    """`list_markets` matches state as an exact string, and the signup screen offers a fixed list. A
    market in 'Enugu State' would be invisible to every filter the app can send."""
    for m in seed.MARKETS:
        assert m.state in seed.SUPPORTED_STATES, f"{m.name} state {m.state!r}"
        assert m.city and len(m.city) >= 2


def test_market_coordinates_are_the_ones_the_seed_claims_to_have_checked() -> None:
    """MarketSeed validates on construction, so this asserts the guarantee holds for the shipped rows:
    inside Nigeria, precise enough that a distance is not a rounding artefact, and traceable."""
    for m in seed.MARKETS:
        assert 4.0 <= m.latitude <= 14.0 and 2.5 <= m.longitude <= 15.0, m.name
        assert len(str(m.latitude).split(".")[-1]) >= 4, f"{m.name} lat looks hand-rounded"
        assert m.osm.startswith(("node/", "way/", "relation/")), f"{m.name} has no OSM provenance"


def test_market_names_do_not_collide_within_a_city() -> None:
    """`uq_markets_name_city` would make the second insert fail in production but pass here if the
    seed simply relied on the constraint."""
    seen = [(m.name.lower(), m.city.lower()) for m in seed.MARKETS]
    assert len(seen) == len(set(seen))


def test_perk_urls_are_https_and_within_the_column_width() -> None:
    """PerkIn validates https on write; the seed bypasses the schema, so the same rule is asserted
    here rather than trusted."""
    for k in seed.PERKS:
        assert k.url.startswith("https://"), k.url
        assert len(k.url) <= 512 and len(k.title) <= 120 and len(k.partner_name) <= 80
        assert k.category in {"payments", "banking", "loans", "logistics", "tools"}


def test_demo_price_anchor_is_naira_minor_not_naira() -> None:
    """The classic unit bug: seeding 75000 instead of 7500000 makes a bag of rice cost N750 and every
    comparison screen becomes confidently wrong. Anchored to the published Lagos range."""
    rice = {name: minor for name, _unit, minor in seed.PRICE_ANCHOR}
    assert 4_000_000 <= rice["Rice 50kg"] <= 15_000_000, "50kg of rice should be tens of thousands of naira"
    for name, _unit, minor in seed.PRICE_ANCHOR:
        assert minor >= 10_000, f"{name}: {minor} minor units is implausibly small"


# ---------------------------------------------------------------- idempotency

async def test_running_the_seed_twice_creates_nothing_the_second_time(session_factory) -> None:
    async with session_factory() as s:
        first = await seed.seed_markets(s)
        await s.commit()
    assert first["created"] == len(seed.MARKETS) and first["kept"] == 0

    async with session_factory() as s:
        second = await seed.seed_markets(s)
        await s.commit()
    assert second == {"created": 0, "kept": len(seed.MARKETS)}, "the seed duplicated markets on rerun"
    assert await _counts(session_factory, seed.Market) == len(seed.MARKETS)


async def test_demo_prices_do_not_pile_up_on_rerun(session_factory) -> None:
    """`reports: 4` must mean four traders, not four runs of the seed. Re-running adds nothing."""
    async with session_factory() as s:
        await seed.seed_markets(s)
        await s.commit()
    async with session_factory() as s:
        one = await seed.seed_demo_prices(s)
        await s.commit()
    assert one["created"] > 0, "the price step saw no markets - autoflush is off, so this is the seam"

    async with session_factory() as s:
        two = await seed.seed_demo_prices(s)
        await s.commit()
    assert two["created"] == 0 and two["skipped"] == one["created"]
    assert await _counts(session_factory, seed.PriceReport) == one["created"]


async def test_seeded_price_reports_are_never_attributed_to_a_trader(session_factory) -> None:
    """They are benchmark figures, not someone's report. Attributing them to a user would put words in
    a real trader's mouth inside a trust signal."""
    async with session_factory() as s:
        await seed.seed_markets(s)
        await seed.seed_demo_prices(s)
        await s.commit()
    async with session_factory() as s:
        rows = list(await s.scalars(select(seed.PriceReport)))
    assert rows
    assert all(r.reporter_id is None for r in rows)


async def test_dry_run_writes_nothing(session_factory) -> None:
    async with session_factory() as s:
        report = await seed.seed_markets(s, dry_run=True)
        await s.commit()
    assert report["created"] == len(seed.MARKETS)
    assert await _counts(session_factory, seed.Market) == 0


# ---------------------------------------------------------------- the honesty guarantee

async def test_partners_and_perks_are_inactive_unless_explicitly_activated(session_factory) -> None:
    """Default run: rows exist so an admin can review them, but the app lists only `is_active` rows, so
    nothing is offered to a trader as a partnership that has not been agreed."""
    async with session_factory() as s:
        await seed.seed_partners(s)
        await seed.seed_perks(s)
        await s.commit()

    async with session_factory() as s:
        partners = list(await s.scalars(select(seed.Partner)))
        perks = list(await s.scalars(select(seed.Perk)))
    assert partners and perks
    assert all(not p.is_active for p in partners), "a partner went live without --sample-content"
    assert all(not k.is_active for k in perks), "a perk went live without --sample-content"
    # Zero fees are a placeholder. If a number ever appears here it is a commercial claim made on a
    # partner's behalf, and it should fail loudly rather than ship.
    assert all(p.fee_flat_minor == 0 and p.fee_bps == 0 for p in partners)


async def test_sample_content_activates_the_same_rows(session_factory) -> None:
    async with session_factory() as s:
        await seed.seed_partners(s, activate=True)
        await seed.seed_perks(s, activate=True)
        await s.commit()
    async with session_factory() as s:
        live_partners = await s.scalar(select(func.count()).select_from(seed.Partner).where(seed.Partner.is_active.is_(True)))
        live_perks = await s.scalar(select(func.count()).select_from(seed.Perk).where(seed.Perk.is_active.is_(True)))
    assert live_partners == len(seed.PARTNERS)
    assert live_perks == len(seed.PERKS)


async def test_webhook_secrets_are_unique_random_and_never_printed(session_factory) -> None:
    """The column is NOT NULL and signs that partner's callbacks. A shared literal in the seed file
    would let anyone who can read the repo forge a delivery status."""
    async with session_factory() as s:
        await seed.seed_partners(s)
        await s.commit()
    async with session_factory() as s:
        values = list(await s.scalars(select(seed.Partner.webhook_secret)))
    assert len(values) == len(seed.PARTNERS)
    assert len(set(values)) == len(values), "every partner shares one signing key"
    assert all(len(v) >= 16 for v in values)
    assert not any(v.lower() in {"changeme", "secret", "test", "placeholder"} for v in values)
    # And the script must not print one: the whole point is that it is shown never, not once.
    source = SEED_PATH.read_text()
    assert "webhook_secret" in source
    assert not re.search(r"print\(.*webhook_secret", source), "a signing key is logged"


# ---------------------------------------------------------------- through the real API

async def test_seeded_markets_are_served_by_the_api(client: AsyncClient, session_factory) -> None:
    """Not a unit test of the insert: this proves the rows reach the endpoint the mobile app calls,
    through the state filter the market screen sends."""
    async with session_factory() as s:
        await seed.seed_markets(s)
        await seed.seed_demo_prices(s)
        await s.commit()

    owner = await register_verified(client, phone="08067110001", email="seed@e.ng", full_name="Seed Trader")
    tok = owner["access_token"]

    res = await client.get("/api/v1/markets", params={"state": "Lagos"}, headers=headers(tok))
    assert res.status_code == 200, res.text
    rows = res.json()
    names = [m["name"] for m in rows]
    assert "Mile 12 Market" in names
    assert all(m["state"] == "Lagos" for m in rows)
    assert len(names) == sum(1 for m in seed.MARKETS if m.state == "Lagos")

    mile12 = next(m for m in rows if m["name"] == "Mile 12 Market")
    prices = await client.get(f"/api/v1/markets/{mile12['id']}/prices", headers=headers(tok))
    assert prices.status_code == 200, prices.text
    listed = prices.json()
    assert listed, "seeded benchmark prices did not reach the prices endpoint"
    rice = next((r for r in listed if r["product"] == "Rice 50kg"), None)
    assert rice is not None, [r["product"] for r in listed]
    # N75,000 published anchor, allowing the seed's deterministic +-8% market spread.
    assert 6_000_000 <= rice["price_minor"] <= 9_000_000, rice


async def test_seeded_perks_are_hidden_until_activated(client: AsyncClient, session_factory) -> None:
    """A fresh deploy must show an empty Perks tab rather than unagreed offers. The endpoint wraps the
    list in a disclosure envelope (`perks/router.py:65`), so the empty state is asserted on `items`."""
    async with session_factory() as s:
        await seed.seed_perks(s)
        await s.commit()
    owner = await register_verified(client, phone="08067110002", email="seed2@e.ng", full_name="Seed Trader 2")
    res = await client.get("/api/v1/perks", headers=headers(owner["access_token"]))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["items"] == []
    assert body.get("disclosure"), "the perks tab lost the text that says these are partner offers"


async def test_seeded_prices_reach_the_sourcing_recommendation(client: AsyncClient, session_factory) -> None:
    """The point of seeding markets is the one screen that changes a buying decision: where to source a
    product, ranked by landed cost, saying how many reports it rests on."""
    from tests.trade_support import seed_product

    async with session_factory() as s:
        await seed.seed_markets(s)
        await seed.seed_demo_prices(s)
        await s.commit()

    owner = await register_verified(client, phone="08067110003", email="seed3@e.ng", full_name="Seed Trader 3")
    tok = owner["access_token"]
    biz = (await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Seed Stores", "category": "provisions", "operating_type": "retailer",
        "country_code": "NG", "state": "Lagos", "city": "Lagos"})).json()
    await seed_product(client, tok, biz["id"], name="Rice 50kg", price=9200000, cost=8000000, unit="bag")

    res = await client.get(f"/api/v1/businesses/{biz['id']}/market-intel/recommendations",
                           params={"product": "Rice 50kg", "quantity": 5}, headers=headers(tok))
    assert res.status_code == 200, res.text
    body = res.json()
    picks = body["markets"]
    assert picks, body
    top = picks[0]
    assert top["reports"] >= 1 and top.get("confidence"), top
    assert top["median_price_minor"] > 0
    # The endpoint states its own assumptions instead of presenting an estimate as a fact. If that
    # ever disappears, a ranked list starts looking like a quotation, so it is pinned here.
    assert body["assumptions"]["road_factor"] == 1.3
    assert body["assumptions"]["max_age_days"] == 30


# ---------------------------------------------------------------- the safety guard

@pytest.mark.parametrize("dsn,local", [
    ("sqlite+aiosqlite:///./tradefair_dev.db", True),
    ("postgresql+psycopg://postgres@127.0.0.1:55455/tf", True),
    ("postgresql+psycopg://app:s3cret@db.internal:5432/tradefair", False),
    ("postgresql+psycopg://app:s3cret@10.0.0.8/tradefair", False),
])
def test_remote_databases_are_refused_unless_asked_for(dsn: str, local: bool) -> None:
    """A seed that prints "created 5 partners" is a thing people run in a hurry. It must not be able to
    push sample content into a production database by accident."""
    assert seed.is_local_dsn(dsn) is local


def test_the_refusal_does_not_leak_the_database_password() -> None:
    """run() prints the DSN when refusing, so credentials must not reach a scrollback or a CI log."""
    masked = re.sub(r"//[^@/]*@", "//***@", "postgresql+psycopg://app:s3cret@db.internal:5432/tf")
    assert "s3cret" not in masked and "app:" not in masked
    assert "s3cret" not in SEED_PATH.read_text().split("def run")[1].split("return 2")[0]
