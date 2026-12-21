#!/usr/bin/env python
"""Reference data the app cannot work without: markets, partners, perks.

    python scripts/seed.py                      # markets only (safe anywhere)
    python scripts/seed.py --sample-content     # + partners/perks, for a demo or a new device
    python scripts/seed.py --demo-prices        # + price reports for Lagos markets (see below)
    python scripts/seed.py --dry-run            # report what would change, write nothing

Why a script and not an alembic data migration: this data will be corrected as the team learns
more, and a data migration bakes the wrong values into everyone's history permanently.

Why the provenance comments are load-bearing rather than decorative:
- A market's coordinates are shown to traders as a distance (`markets/service.py` haversine x
  ROAD_FACTOR). A remembered coordinate that is a few kilometres off produces a confidently wrong
  number on screen, so every row below is an OpenStreetMap feature, listed with its OSM id.
- A partner row is the platform claiming an integration exists, and a perk row is the platform
  advertising a commercial offer. Neither is true yet: fees are zero placeholders, and every
  partner and perk is written INACTIVE unless `--sample-content` is passed, which is for local
  demos only. Activating them is a human decision with the partner's signed terms in front of them.
- `--demo-prices` fabricates `market_price_reports` rows, and that table is a trust signal: the
  API returns `reports: <count>` and a `confidence` derived from it. Seeded rows therefore carry
  `reporter_id = NULL` and are never written by default. The magnitudes come from a published
  source rather than imagination, which makes a screenshot believable; it does not make them
  trader reports, and this flag must never be run against a real deployment.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/

from sqlalchemy import func, select  # noqa: E402

from app.db.session import AsyncSessionLocal, engine  # noqa: E402
from app.modules.markets.models import Market, PriceReport  # noqa: E402
from app.modules.markets.service import product_key  # noqa: E402
from app.modules.partners.models import Partner  # noqa: E402
from app.modules.perks.models import Perk  # noqa: E402

# The app's own state vocabulary (frontend/src/constants/business-data.ts). A market in a state the
# signup screen cannot select is reachable only by listing everything, so spelling matters: "Abuja",
# not "FCT" or "Federal Capital Territory".
SUPPORTED_STATES = {"Lagos", "Abuja", "Kano", "Rivers", "Oyo", "Kaduna", "Ogun", "Anambra", "Delta", "Edo"}


@dataclass(frozen=True)
class MarketSeed:
    name: str
    city: str
    state: str
    latitude: float
    longitude: float
    osm: str  # the OpenStreetMap feature this came from

    def __post_init__(self) -> None:
        # Raise at import time, not at some later run against a real database.
        if self.state not in SUPPORTED_STATES:
            raise ValueError(f"{self.name}: state {self.state!r} is not selectable in the app")
        if not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
            raise ValueError(f"{self.name}: coordinates out of range")
        # Nigeria's neighbourhood; a typo that lands in the Atlantic would look fine in a list.
        if not (4.0 <= self.latitude <= 14.0 and 2.5 <= self.longitude <= 15.0):
            raise ValueError(f"{self.name}: coordinates are outside Nigeria")


# Coordinates: OpenStreetMap `amenity=marketplace` features in Nigeria, read from overpass-api.de on
# 2026-12-22. Data (c) OpenStreetMap contributors, ODbL 1.0 - https://osm.org/copyright
#
# Deliberately absent: Onitsha (Anambra) and Abeokuta (Ogun). Neither has a named marketplace feature
# in OSM, and the nearest hits from a place search are *city centroids*, which would silently mislabel
# a town centre as a market. Those two states stay empty until someone with local knowledge enters the
# real markets through the admin route. An empty list is honest; a confident wrong pin is not.
MARKETS: tuple[MarketSeed, ...] = (
    # Lagos
    MarketSeed("Mile 12 Market", "Lagos", "Lagos", 6.608956, 3.393260, "way/707733146"),
    MarketSeed("Ebute Ero Market", "Lagos", "Lagos", 6.462674, 3.384591, "way/247241474"),
    MarketSeed("Owode Oniri Market", "Lagos", "Lagos", 6.609835, 3.410750, "node/12281469935"),
    MarketSeed("Sabo Market", "Ikorodu", "Lagos", 6.626033, 3.508258, "way/707767054"),
    MarketSeed("Iyana-Iba Market", "Lagos", "Lagos", 6.461342, 3.204204, "node/13943367359"),
    # Oyo
    MarketSeed("Bodija Market", "Ibadan", "Oyo", 7.437187, 3.915774, "node/2453679849"),
    MarketSeed("Oja Oba Market", "Ibadan", "Oyo", 7.374258, 3.895131, "node/3084824648"),
    MarketSeed("Mapo Market", "Ibadan", "Oyo", 7.376282, 3.895719, "node/3084974661"),
    # Abuja (Federal Capital Territory - listed as the app labels it)
    MarketSeed("Wuse Market", "Abuja", "Abuja", 9.068620, 7.466011, "way/299203155"),
    MarketSeed("Utako Market", "Abuja", "Abuja", 9.065459, 7.445966, "node/4549849151"),
    # Kano
    MarketSeed("Central Market", "Kano", "Kano", 12.005009, 8.545088, "node/2877344411"),
    MarketSeed("Janguza Market", "Kano", "Kano", 11.967059, 8.400742, "node/2949153417"),
    # Rivers
    MarketSeed("Oil Mill Market", "Port Harcourt", "Rivers", 4.857722, 7.065391, "node/11569747509"),
    # Delta
    MarketSeed("Warri Main Market", "Warri", "Delta", 5.513182, 5.745414, "way/669346510"),
    # Kaduna
    MarketSeed("Chechinya Market", "Kaduna", "Kaduna", 10.520562, 7.425938, "way/38977423"),
    MarketSeed("Unguwan Rimi Market", "Kaduna", "Kaduna", 10.527547, 7.463751, "way/487208406"),
    # Edo
    MarketSeed("Oko Market", "Benin City", "Edo", 6.297245, 5.590941, "node/2161071882"),
    MarketSeed("Ogida Barrack's Market", "Benin City", "Edo", 6.363992, 5.588674, "node/1995055421"),
)


@dataclass(frozen=True)
class PartnerSeed:
    slug: str
    name: str
    kind: str  # delivery | bank
    note: str


# Real Nigerian companies, each domain confirmed to resolve over HTTPS on 2026-12-22. Seeding a row
# is NOT a claim that Tradefair has an agreement with them: fee_flat_minor and fee_bps are written as
# zero (the model default) precisely so nobody mistakes a placeholder for negotiated terms, and the
# rows stay inactive unless --sample-content is passed.
PARTNERS: tuple[PartnerSeed, ...] = (
    PartnerSeed("gokada", "Gokada", "delivery", "Intra-city bike and van delivery, Lagos."),
    PartnerSeed("kwik", "Kwik", "delivery", "Same-day logistics, Lagos and Abuja."),
    PartnerSeed("kuda", "Kuda Bank", "bank", "Business accounts and transfers."),
    PartnerSeed("wema", "Wema Bank", "bank", "Microfinance and business banking."),
    PartnerSeed("opay", "OPay", "bank", "Merchant payments and collections."),
)


@dataclass(frozen=True)
class PerkSeed:
    title: str
    description: str
    partner_name: str
    category: str  # payments | banking | loans | logistics | tools
    url: str
    cta: str


# Copy deliberately describes the partner's own product and points at their homepage; it promises no
# rate, no limit and no decision. Every URL returned HTTP 200 to a direct check on 2026-12-22.
PERKS: tuple[PerkSeed, ...] = (
    PerkSeed("Merchant payments with OPay", "Collect payments and settle to a business account. Current "
             "fees and terms are on the partner's site.", "OPay", "payments", "https://www.opayweb.com", "See terms"),
    PerkSeed("Business accounts at Kuda", "Accounts, cards and transfers for registered businesses.",
             "Kuda Bank", "banking", "https://www.kuda.com", "Learn more"),
    PerkSeed("Business banking at Wema", "Account opening and business lending products.",
             "Wema Bank", "banking", "https://www.wemabank.com", "Learn more"),
    PerkSeed("Working capital from Renmoney", "Consumer and small-business loans. Eligibility and pricing "
             "are the partner's decision, not Tradefair's.", "Renmoney", "loans", "https://renmoney.com", "Check eligibility"),
    PerkSeed("Deliver with Gokada", "Book intra-city deliveries for completed orders.",
             "Gokada", "logistics", "https://www.gokada.com", "Learn more"),
    PerkSeed("Same-day logistics with Kwik", "Pickup and last-mile delivery options for retailers.",
             "Kwik", "logistics", "https://kwik.delivery", "Learn more"),
    PerkSeed("Inventory and sales tracking with Bumpa", "Third-party app some traders use alongside Tradefair.",
             "Bumpa", "tools", "https://bumpa.com", "Learn more"),
    PerkSeed("Accept card payments with Monnify", "Payment links and virtual accounts for businesses.",
             "Monnify", "payments", "https://monnify.com", "Learn more"),
    PerkSeed("Customer loyalty with Loyal", "Loyalty and referral tooling for growing stores.",
             "Loyal", "tools", "https://www.loyal.agency", "Learn more"),
)


# Lagos State Ministry of Agriculture food price tracker, December 2026 (lagosagric.com/price-tracker).
# Used only by --demo-prices: these are published Lagos benchmark prices, not reports from traders, and
# they are written for Lagos markets so the label matches the source. Small per-market spread is
# derived from the market name (deterministic, no randomness) so the comparison UI is exercised.
PRICE_ANCHOR: tuple[tuple[str, str, int], ...] = (
    ("Rice 50kg", "bag", 7500000),          # imported long grain, N75,000
    ("Rice 50kg Local", "bag", 8500000),    # N80,000-90,000 range reported by NAN, Dec 2026
    ("Garri White 1 paint", "paint", 140000),
    ("Garri Ijebu 1 paint", "paint", 160000),
    ("Eggs 1 crate", "crate", 550000),
    ("Tomatoes 1kg", "kg", 120000),
    ("Pepper Rodo 1kg", "kg", 370000),
    ("Onions White 1kg", "kg", 170000),
    ("Yam Tuber Medium", "tuber", 300000),
)

# +-8%, deterministic in the market name so re-running the seed gives the same numbers.
def _spread(market_name: str) -> float:
    h = sum(ord(c) for c in market_name) % 17
    return 0.92 + h * 0.01


def is_local_dsn(dsn: str) -> bool:
    """A file-backed SQLite database, or a database on this machine."""
    if dsn.startswith("sqlite"):
        return True
    host = urlparse(dsn.replace("+aiosqlite", "").replace("+psycopg", "")).hostname or ""
    return host in {"", "localhost", "127.0.0.1", "::1", "0.0.0.0"}


async def seed_markets(session, *, active: bool = True, dry_run: bool = False) -> dict[str, int]:
    """Insert markets that are not already listed. Existing rows are never edited."""
    created = kept = 0
    for m in MARKETS:
        existing = await session.scalar(select(Market).where(
            func.lower(Market.name) == m.name.lower(), func.lower(Market.city) == m.city.lower()))
        if existing is not None:
            kept += 1
            continue
        if not dry_run:
            session.add(Market(name=m.name, city=m.city, state=m.state, latitude=m.latitude,
                               longitude=m.longitude, is_active=active))
        created += 1
    if not dry_run:
        await session.flush()  # autoflush is off in app/db/session.py; without this, later steps read an empty table
    return {"created": created, "kept": kept}


async def seed_partners(session, *, activate: bool = False, dry_run: bool = False) -> dict[str, int]:
    created = kept = 0
    for p in PARTNERS:
        existing = await session.scalar(select(Partner).where(Partner.slug == p.slug))
        if existing is not None:
            kept += 1
            continue
        if not dry_run:
            # A generated secret, never printed: the column is NOT NULL and a shared placeholder value
            # would let anyone who reads this file sign callbacks for that partner.
            session.add(Partner(slug=p.slug, name=p.name, kind=p.kind, is_active=activate,
                                fee_flat_minor=0, fee_bps=0, webhook_secret=secrets.token_urlsafe(32)))
        created += 1
    if not dry_run:
        await session.flush()
    return {"created": created, "kept": kept}


async def seed_perks(session, *, activate: bool = False, dry_run: bool = False) -> dict[str, int]:
    created = kept = 0
    for idx, k in enumerate(PERKS):
        existing = await session.scalar(select(Perk).where(
            func.lower(Perk.title) == k.title.lower(), func.lower(Perk.partner_name) == k.partner_name.lower()))
        if existing is not None:
            kept += 1
            continue
        if not dry_run:
            session.add(Perk(title=k.title, description=k.description, partner_name=k.partner_name,
                             category=k.category, url=k.url, cta=k.cta, sort_order=(idx + 1) * 10,
                             is_active=activate))
        created += 1
    if not dry_run:
        await session.flush()
    return {"created": created, "kept": kept}


async def seed_demo_prices(session, *, dry_run: bool = False) -> dict[str, int]:
    """Lagos benchmark prices as price reports. Off by default - see the module docstring."""
    lagos = list(await session.scalars(select(Market).where(
        func.lower(Market.state) == "lagos", Market.is_active.is_(True)).order_by(Market.name)))
    if not lagos:
        return {"created": 0, "skipped": 0, "markets": 0}
    created = skipped = 0
    for market in lagos:
        factor = _spread(market.name)
        for name, unit, minor in PRICE_ANCHOR:
            key = product_key(name)
            already = await session.scalar(select(func.count(PriceReport.id)).where(
                PriceReport.market_id == market.id, PriceReport.product_key == key))
            if already:
                skipped += 1
                continue
            if not dry_run:
                session.add(PriceReport(market_id=market.id, product_key=key, product_name=name,
                                        unit=unit, price_minor=int(minor * factor) // 100 * 100,
                                        reporter_id=None))
            created += 1
    if not dry_run:
        await session.flush()
    return {"created": created, "skipped": skipped, "markets": len(lagos)}


async def run(args: argparse.Namespace) -> int:
    dsn = str(engine.url)
    if not is_local_dsn(dsn) and not args.allow_remote:
        print(f"Refusing to write to a non-local database: {re.sub(r'//[^@/]*@', '//***@', dsn)}\n"
              f"Pass --allow-remote if you really mean this database.", file=sys.stderr)
        return 2

    async with AsyncSessionLocal() as session:
        report: dict[str, object] = {}
        report["markets"] = await seed_markets(session, dry_run=args.dry_run)
        if args.sample_content:
            report["partners"] = await seed_partners(session, activate=True, dry_run=args.dry_run)
            report["perks"] = await seed_perks(session, activate=True, dry_run=args.dry_run)
        else:
            report["partners"] = await seed_partners(session, dry_run=args.dry_run)
            report["perks"] = await seed_perks(session, dry_run=args.dry_run)
        if args.demo_prices:
            report["price_reports"] = await seed_demo_prices(session, dry_run=args.dry_run)

        if args.dry_run:
            await session.rollback()
            print("dry run - nothing written")
        else:
            await session.commit()

    for name, counts in report.items():
        print(f"  {name:14} {counts}")
    if not args.sample_content:
        print("\nPartners and perks were created INACTIVE: the app lists only active rows, so nothing "
              "here is offered to a trader until an admin confirms the commercial terms. Use "
              "--sample-content on a local database to demo the screens with them switched on.")
    if args.demo_prices:
        print("WARNING: seeded price reports are Lagos State published benchmarks with reporter_id "
              "NULL, not trader reports. The API's `reports` count and `confidence` label will include "
              "them. Never run this against a real deployment.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sample-content", action="store_true",
                    help="activate partners and perks so the screens are populated (local databases only in spirit; "
                         "the guard below is what enforces it)")
    ap.add_argument("--demo-prices", action="store_true", help="write benchmark price reports for Lagos markets")
    ap.add_argument("--dry-run", action="store_true", help="report changes without writing")
    ap.add_argument("--allow-remote", action="store_true", help="permit writing to a non-local database")
    return asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
