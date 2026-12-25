#!/usr/bin/env python
"""Seed/update the purchasable plan catalog (see billing.service.CATALOG).

    python scripts/seed_billing_catalog.py

Idempotent: plans are matched by key and their price/features refreshed, so
re-running after a price change is the supported way to publish it. Run after
migrations on every deployment. Nothing here charges anyone — plans only
become purchasable once PAYSTACK_SECRET_KEY is set in the server env.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/

from app.db.session import AsyncSessionLocal  # noqa: E402
from app.modules.billing.service import seed_catalog  # noqa: E402


async def main() -> int:
    async with AsyncSessionLocal() as db:
        plans = await seed_catalog(db)
        await db.commit()
        for plan in plans:
            price = "free" if plan.price_minor_units is None else f"{plan.currency} {plan.price_minor_units / 100:,.0f} / {plan.billing_interval}"
            print(f"{plan.key:18} {price}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
