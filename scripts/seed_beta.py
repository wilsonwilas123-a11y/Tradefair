#!/usr/bin/env python3
"""Seed the BETA database with 7 fake accounts + demo businesses/products.

Beta-only tool: it WIPES the target database (drop/create all tables), so it
refuses to run unless the DATABASE_URL looks beta-shaped or
TF_SEED_ALLOW_WIPE=1 is set (scripts/run_beta.sh sets it). Never point this
at a real database.

Accounts (password for every account: BetaTest123!):
  08099990001 beta-seller-1@tradefair.test  seller  — Mama Put Wholesale (Beta)
  08099990002 beta-seller-2@tradefair.test  seller  — Lagos Fashion Hub (Beta)
  08099990003 beta-seller-3@tradefair.test  seller  — Beta Phone Arena
  08099990004 beta-buyer-1@tradefair.test   buyer
  08099990005 beta-buyer-2@tradefair.test   buyer
  08099990006 beta-both@tradefair.test      seller+buyer — Beta Provision Store
  08099990007 beta-admin@tradefair.test     admin (is_admin, no mandatory role)

Run via scripts/run_beta.sh (loads testing.env) or directly:
  cd backend && TF_SEED_ALLOW_WIPE=1 ../backend/.venv/bin/python ../scripts/seed_beta.py
"""

import asyncio
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)  # the beta DATABASE_URL is relative to backend/


def _load_testing_env() -> None:
    """Fill missing env vars from the repo-root testing.env (fake beta keys)."""
    path = ROOT / "testing.env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_testing_env()

PASSWORD = "BetaTest123!"

SELLERS = [
    # phone, email, full_name, business name, category, city, [(product, price, cost, unit)]
    ("08099990001", "beta-seller-1@tradefair.test", "Adaeze Beta", "Mama Put Wholesale (Beta)", "grains", "Ikeja",
     [("Rice 50kg bag", 5_000_000, 4_000_000, "bag"), ("Garri 25kg bag", 1_800_000, 1_400_000, "bag")]),
    ("08099990002", "beta-seller-2@tradefair.test", "Femi Fashion", "Lagos Fashion Hub (Beta)", "fashion", "Lekki",
     [("Ankara fabric — 6 yards", 2_500_000, 1_800_000, "pc"), ("Leather handbag", 4_500_000, 3_000_000, "pc")]),
    ("08099990003", "beta-seller-3@tradefair.test", "Chidi Gadgets", "Beta Phone Arena", "electronics", "Ikeja",
     [("Smartphone X2", 18_000_000, 15_000_000, "pc"), ("Wireless earbuds", 3_500_000, 2_200_000, "pc")]),
    ("08099990006", "beta-both@tradefair.test", "Tunde Trader", "Beta Provision Store", "provisions", "Surulere",
     [("Milk powder 900g", 1_250_000, 950_000, "pc")]),
]
BUYERS = [
    ("08099990004", "beta-buyer-1@tradefair.test", "Buyer One"),
    ("08099990005", "beta-buyer-2@tradefair.test", "Buyer Two"),
]
ADMIN = ("08099990007", "beta-admin@tradefair.test", "Beta Admin")


async def _main() -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import get_settings
    from app.core.security import hash_secret
    from app.db.base import Base
    from app.modules.auth.models import User
    from app.modules.auth.schemas import normalize_phone

    # Register every model module BEFORE create_all, or only auth tables exist.
    import app.modules.admin.models  # noqa: F401
    import app.modules.billing.models  # noqa: F401
    import app.modules.businesses.models  # noqa: F401
    import app.modules.communication.models  # noqa: F401
    import app.modules.marketplace.models  # noqa: F401
    import app.modules.markets.models  # noqa: F401
    import app.modules.partners.models  # noqa: F401
    import app.modules.payments.models  # noqa: F401
    import app.modules.perks.models  # noqa: F401
    import app.modules.recommendations.models  # noqa: F401
    import app.modules.seller_ads.models  # noqa: F401
    import app.modules.trade.models  # noqa: F401

    url = os.environ.get("DATABASE_URL") or get_settings().DATABASE_URL
    if "beta" not in url and os.environ.get("TF_SEED_ALLOW_WIPE") != "1":
        raise SystemExit(
            "Refusing to wipe: DATABASE_URL does not look like the beta DB.\n"
            f"  DATABASE_URL={url}\n"
            "Set TF_SEED_ALLOW_WIPE=1 (scripts/run_beta.sh does) if this really is a throwaway DB."
        )
    print(f"Seeding beta DB: {url}")
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)

    from app.modules.businesses import service as businesses_service
    from app.modules.businesses.schemas import BusinessCreate, OperatingType
    from app.modules.marketplace.models import Listing
    from app.modules.trade import catalogue

    async def make_user(phone: str, email: str, name: str, *, admin: bool = False) -> User:
        # Login resolves the identifier through normalize_phone(), so the
        # stored phone must be in that canonical form (the raw 0809... form
        # is what you TYPE at login).
        user = User(phone=normalize_phone(phone), email=email, full_name=name,
                    date_of_birth=date(1990, 1, 1),
                    password_hash=hash_secret(PASSWORD),
                    is_phone_verified=True, phone_verified_at=now,
                    tracking_consent_at=now, is_admin=admin)
        async with factory() as db:
            db.add(user)
            await db.commit()
            await db.refresh(user)
        return user

    seeded: list[tuple[User, str]] = []
    for phone, email, name, biz_name, category, city, products in SELLERS:
        owner = await make_user(phone, email, name)
        async with factory() as db:
            business = await businesses_service.create_business(
                db, owner,
                BusinessCreate(name=biz_name, category=category,
                               operating_type=OperatingType.BOTH, state="Lagos", city=city))
            business.is_discoverable = True  # listings stay hidden until the shop is discoverable
            lines = []
            for prod_name, price, cost, unit in products:
                created = await catalogue.create_product(db, business.id, owner, {
                    "name": prod_name, "unit": unit, "sale_price_minor": price,
                    "cost_price_minor": cost, "track_stock": True,
                })
                lines.append({"product_id": created["id"], "quantity": 50, "unit_price_minor": cost})
                db.add(Listing(business_id=business.id, product_id=created["id"],
                               description=f"{prod_name} — beta listing, payment on delivery arrangements in-app.",
                               min_order_quantity=1, is_published=True))
            await catalogue.receive_stock(db, business.id, owner,
                                          {"lines": lines, "note": "beta seed stock"})
            await db.commit()
        seeded.append((owner, biz_name))
        print(f"  seller {phone}  {biz_name}  ({len(products)} listings published)")

    for phone, email, name in BUYERS:
        user = await make_user(phone, email, name)
        seeded.append((user, "buyer"))
        print(f"  buyer  {phone}  {name}")

    admin = await make_user(*ADMIN, admin=True)
    seeded.append((admin, "admin"))
    print(f"  admin  {ADMIN[0]}  {ADMIN[2]}")

    await engine.dispose()
    print("\nBeta accounts ready. Password for ALL accounts:", PASSWORD)
    for user, label in seeded:
        print(f"  {user.phone}  {user.email}  ({label})")


if __name__ == "__main__":
    asyncio.run(_main())
