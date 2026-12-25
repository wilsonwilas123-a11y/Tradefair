# Monetization — how TradeFair makes money

The money rules live server-side. The app renders the catalog (`GET /billing/plans`)
and starts checkouts; it never decides prices or access. Purchases are **additive**:
each plan is its own subscription row and entitlements union the features of every
live one, so an account can hold an AI tier, Chat Saver, Remove Ads and Verified
Seller simultaneously.

## Revenue lines

| Line | Price | Where it lands |
|---|---|---|
| **AdMob ads** in feeds (native ads) | AdMob revenue share | `MarketHomeScreen` (after 4 items), legacy Feed/Discover (under the category chips). Hidden for `ads:none`. |
| **AI tiers** | see catalog | Daily AI allowance enforced on `/ai/chat`, `/ai/ask`, `/ai/voice-ask` |
| **Chat Saver** | ₦4,000/month | `chat:persist` — free chats clear after 5 hours; paid chats stay saved |
| **Remove Ads** | ₦500/month | `ads:none` — ad slots stop requesting |
| **Verified Seller** | ₦1,000 one-time | `seller:verified` — badge on listings + verified sellers sort first in default browse |
| **Order platform fee** | 1% (min ₦50, max ₦1,000) | Marketplace orders paid in-app (`payments` module, config `PLATFORM_FEE_*`) |
| **Delivery booking fee** | ₦200 (NG) / R20 (ZA) / €2 (EU) / $2 (US+fallback) | Flat TradeFair service fee added to every delivery booking on top of the real courier rate, priced per seller country at the same local "don't-think-about-it" position — deliberately *not* FX-converted from ₦200 (`DELIVERY_FEE_*_MINOR`). Recorded per booking and reported in partner billing as `platform_fees_minor` |
| **Logistics partner commission** | per partner contract | Partner fees exist (`fee_flat_minor` + `fee_bps`); the commission *to* TradeFair is a commercial term with each partner — see Logistics below |
| **Perks referrals** | partner commission | Offers with disclosure + click tracking (`/perks`) |

## Plan catalog (source: `billing/service.py` CATALOG)

Seeded idempotently; re-running publishes price/feature changes:

```
python backend/scripts/seed_billing_catalog.py
```

| Key | Price | Interval | Features |
|---|---|---|---|
| `free` (default) | — | one-time | `ai:daily:20` |
| `ai-lite` | ₦500 | month | `ai:daily:200` |
| `ai-max` | ₦1,000 | month | `ai:daily:1000` |
| `ai-unlimited` | ₦3,000 | month | `ai:daily:unlimited` |
| `chat-persist` | ₦4,000 | month | `chat:persist` |
| `remove-ads` | ₦500 | month | `ads:none` |
| `verified-seller` | ₦1,000 | one-time | `seller:verified` |

## Access model

- **Tracking consent unlocks full access.** `POST /auth/me/tracking-consent`
  records/withdraws consent; entitlements recompute per request. Without it the
  account is `limited` and feature routes answer 403 ("Accept tracking consent
  or upgrade to continue."). The app shows the "I consent" sheet once per session
  (`TrackingConsentGate`).
- The old verified-+234 rule is **removed** (it handed a paid-tier benefit to one
  country's users for free and proved nothing about consent). Phone verification
  still matters for account security; it just isn't an entitlement anymore.
- Plan feature `platform:full_access` or an admin override can still grant full
  access without consent. Admin `deny_all` overrides beat consent.

## AI quotas

Free: **20 questions/day** (rolling 24h). Tiers raise it to 200 / 1,000 /
unlimited. The 4-per-minute burst limit applies to everyone, including unlimited.
The allowance is read from entitlements (`ai:daily:*` features) at request time —
there is no client-side counter to game.

## Chat clearing

Messages older than **5 hours** are cleared for accounts without `chat:persist`:
reads filter them out (including inbox previews/unread), and a read purges the
rows when *neither* side (buyer, business owner) pays for persistence. If either
side pays, history is kept for both.

## Payments

- **Paystack is live behind config**: `PaystackProvider` initializes hosted
  checkout and verifies webhooks (HMAC-SHA512, `x-paystack-signature`). Set
  `PAYSTACK_SECRET_KEY` (and optionally `PAYSTACK_BASE_URL`) in the server env.
  Without it (and without `PAYMENTS_DEV_PROVIDER=true` for local work) checkout
  answers **503** — never a fake success.
- Access changes only from the *verified webhook* (`apply_verified_event`,
  idempotent per provider event). The app returning from payment just re-reads
  entitlements.
- **Stripe and Interswitch (Verve)** adapters are built on the same
  `PaymentProvider` interface (Checkout Sessions + `stripe-signature`
  verification; WebPay form-post + SHA512 callback hash). Checkout takes an
  optional `provider` rail; `GET /billing/providers` lists configured rails
  (names only). OPay already powers *order* payments in the payments module;
  it is not wired into subscriptions.
- Renewals are manual re-checkout for now (the app shows Active state per plan);
  Paystack Subscriptions can automate this later.

## Ads

AdMob native ads via `react-native-google-mobile-ads` (UMP consent handled in
`useFeedAd`). **Before release the operator must**: create a real AdMob app +
Native Advanced ad units, put the real app IDs in `app.json`
(`androidAppId`/`iosAppId` — currently Google's test IDs) and the unit IDs in
`frontend/src/ads/adConfig.ts` (`PRODUCTION_NATIVE_UNIT_ID`, currently empty so
release builds show no ad). Debug builds always serve test ads.

**Self-serve seller ads (₦100/day)** are built alongside AdMob: businesses
draft campaigns (`/businesses/{id}/seller-ads`), pay days × the flat rate
through the same billing checkout rails, and a verified webhook opens the
flight window (`seller_ads` module; pause/resume free inside the window,
expiry computed from `ends_at`). Live campaigns serve at `GET /ads/feed`
into the Feed slot whenever AdMob has no production ad to show, with
server-counted impressions/clicks. Rate is operator-tunable via
`SELLER_AD_DAILY_RATE_MINOR` (default ₦100/day).

## Logistics partners

Delivery companies are admin-registered (`Partner`, kind=`delivery`) with a
`region` label for the area they dominate, their own flat/bps fee, and a
`webhook_secret` for signed status callbacks. Businesses enable partners;
booking records the regional TradeFair service fee on top. Regional API
adapters now sit behind that same booking/callback flow — one
`ShippingProvider` interface (`get_rates` / `create_shipment` / `track`) with
Shipbubble (Nigeria), Bob Go (South Africa), Sendcloud (Europe) and Easyship
(US + global fallback), routed by seller country. Keys come from env only;
an unconfigured provider never fakes a booking — sellers fall back to the
manual partner flow with an explanatory event note. Sendcloud's real-label
calls additionally require `SENDCLOUD_LIVE_LABELS=true`. Setup, keys and
guards: see the implementation section in `docs/LOGISTICS_PARTNERS.md`.

## Planned (not built yet)

- **Auto-renewing subscriptions** via provider subscription products
  (operator-created plan objects on the rail, then a renewal scheduler).
- Direct per-partner adapters beyond the four regional aggregators (Aramex/Bosta MENA, Shippit APAC) — see `docs/LOGISTICS_PARTNERS.md`.

## Operator checklist to start charging

1. Run migrations (`alembic upgrade head`) — revision `20261224_18` adds
   `users.tracking_consent_at`, `delivery_requests.platform_fee_minor`,
   `partners.region`.
2. `python scripts/seed_billing_catalog.py` (creates the plans above).
3. Set `PAYSTACK_SECRET_KEY` in the server env; configure the same webhook URL
   (`POST /api/v1/billing/webhook`) in the Paystack dashboard.
4. Fill real AdMob IDs (app IDs + `PRODUCTION_NATIVE_UNIT_ID`) before release.
5. Register logistics partners (`POST /admin/partners`) with their region/fees
   once contracts exist.
