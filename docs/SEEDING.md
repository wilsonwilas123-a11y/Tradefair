# Seeding reference data — what is safe to put in a database, and what is a claim

Command: `backend/scripts/seed.py`. Tests: `backend/tests/test_seed.py` (20 assertions).

```
python scripts/seed.py                      # markets only — safe against any environment
python scripts/seed.py --sample-content     # + partners and perks, switched on for a demo
python scripts/seed.py --demo-prices        # + benchmark price reports (Lagos only)
python scripts/seed.py --dry-run            # report, write nothing
```

## The rule this file exists for

Three kinds of row in this app are not neutral data — they are assertions the platform makes:

| Row | What it asserts | Seed default |
| --- | --- | --- |
| `markets` with coordinates | "this market is here", rendered to a trader as a distance | written, active — every coordinate is a mapped feature, see provenance |
| `partners` | "Tradefair has an integration with this company", at these fees | written **inactive**, `fee_flat_minor = 0`, `fee_bps = 0` |
| `perks` | "this partner is offering you this", on Tradefair's authority | written **inactive** |
| `market_price_reports` | "a trader reported this price here" — the source of `reports` and `confidence` | **never** written without `--demo-prices`, and always with `reporter_id = NULL` |

`--sample-content` flips the first two to active. It is for a local database or a demo device: it puts
unagreed offers in front of a real user if run against production. Activation of a real partner is an
admin decision made with signed terms in hand, through `POST /api/v1/admin/partners` and
`POST /api/v1/admin/perks` — the routes the app itself uses.

The seed refuses non-local `DATABASE_URL`s unless `--allow-remote` is passed, because "created 5
partners" is the kind of output someone runs again in a hurry, against the wrong host.

## Provenance of the markets

Coordinates are OpenStreetMap `amenity=marketplace` features in Nigeria, read from the Overpass API
(`overpass-api.de`) on 2026-12-22. Each row carries its OSM id (`node/…`, `way/…`) so it can be
re-checked. Data © OpenStreetMap contributors, ODbL 1.0 — <https://osm.org/copyright>.

States are spelled the way the app filters them: `markets/service.py` matches `state` as an exact
case-insensitive string, and the signup list (`frontend/src/constants/business-data.ts`) offers
Lagos, Abuja, Kano, Rivers, Oyo, Kaduna, Ogun, Anambra, Delta, Edo. So the FCT rows say **Abuja**, not
"Federal Capital Territory".

### Deliberately absent: Onitsha and Abeokuta

Anambra and Ogun are states the app supports, and Onitsha Main Market is among the largest markets in
West Africa. Neither has a named marketplace feature in OSM, and a place search returns the **city
centroid** instead — which would put a confident wrong pin on a screen that computes distances from it.
Those markets stay out until someone with local knowledge enters them through the admin route. An
empty list is honest; a wrong pin is not.

Missing states are visible: `SELECT state, count(*) FROM markets GROUP BY state` should show them as
absent rather than as guesses.

## Where the price numbers come from

`--demo-prices` uses the Lagos State Ministry of Agriculture food price tracker, December 2026
(<https://lagosagric.com/price-tracker/>): imported long-grain rice 50 kg ₦75,000, local rice 50 kg
₦80,000–90,000 (NAN, December 2026), garri ₦1,400–1,600 per paint, eggs ₦5,500 per crate, tomatoes
₦1,200/kg, and so on. A deterministic ±8% spread keyed on the market name exercises the ranking code.

These are **published benchmark figures, not trader reports.** The API's `reports` count and
`confidence` label do not distinguish them, which is exactly why this flag is off by default and why
`reporter_id` stays NULL. Do not run it against a deployment real traders use.

## Current frontend coverage

Re-checked on 2026-12-22 after the market-intelligence screen landed (`frontend/src/screens/market/MarketIntelScreen.tsx`,
routes `MarketIntel` and `Calculator` in `App.tsx`):

- **`markets`** — consumed. `GET /markets` fills the area filter and the "N markets listed" line;
  `GET /businesses/{id}/market-intel/recommendations` fills the ranked list. Reached from the dashboard's
  **Where to buy** tile.
- **`market_price_reports`** — consumed, two ways: the ranking's median and `reports` count, and the
  per-market **See reported prices** expansion (`GET /markets/{id}/prices`).
- **`perks`** — consumed. `listPerks` / `clickPerk` → `screens/market/PerksAndPayoutScreens.tsx`.
- **`partners`** — consumed. `listDeliveryPartners` → `screens/market/DeliveryScreen.tsx`.

Two consequences for whoever edits the seed:

1. **A market with no price reports is invisible on the ranked list.** `recommend()` groups by
   `product_key`, so a market appears only if someone reported that product. Seeding 18 markets without
   `--demo-prices` therefore shows an empty screen and the empty-state copy says why ("No trader has
   reported … Be the first").
2. **`state` must be spelled the way `frontend/src/constants/business-data.ts` lists it.** The area filter
   chips are built from the markets the API returns, so an unusual spelling ("Enugu State") surfaces as a
   chip that no business profile can match. `MarketSeed` rejects off-vocabulary states at import for this
   reason.

The endpoints themselves are unchanged by the screen; `dump_api_docs.py --check` still passes.

## Undoing sample content

```sql
UPDATE perks SET is_active = 0 WHERE is_active = 1;
UPDATE partners SET is_active = 0 WHERE is_active = 1;
DELETE FROM market_price_reports WHERE reporter_id IS NULL;
```

The seed never edits or deletes an existing row — it skips anything whose natural key is already
present (`uq_markets_name_city` for markets, `slug` for partners, title + partner for perks) and reports
it as `kept`, so running it twice creates nothing the second time. That is asserted in
`test_running_the_seed_twice_creates_nothing_the_second_time`, because a seed that duplicates price
reports quietly inflates the trust signal it is meant to be testing.

## What the seed does not do

It does not create users, businesses, products or orders — those are the trader's, and a demo needs a
real signup flow to show what the app actually looks like. It does not invent fee schedules, referral
commissions, or partner deep links: every perk URL returned HTTP 200 to a direct check on 2026-12-22 and
points at a homepage, not a campaign.
