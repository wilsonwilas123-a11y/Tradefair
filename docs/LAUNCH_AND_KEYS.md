# Launch & API keys — the finish line

TradeFair's backend and frontend are complete. Everything below is
**configuration, not code**: obtain each key, paste it into the right
`.env`, restart. Until a key exists, the matching feature answers honestly
("not configured") instead of faking success — that behaviour is tested.

## 1. Run it locally (no keys needed)

Backend:

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # defaults work locally; change SECRET_KEY
.venv/bin/alembic upgrade head
.venv/bin/python scripts/seed_billing_catalog.py
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Frontend:

```bash
cd frontend
npm install
npx expo start              # set EXPO_PUBLIC_API_URL for a physical device
```

Tests: backend `.venv/bin/python -m pytest tests -q` ·
frontend `npx jest` + `npx tsc --noEmit`. Docker: `backend/Dockerfile`
(runs migrations separately — `alembic upgrade head` against your DB,
then start the container). Release builds: `eas build --profile
production` (see `frontend/eas.json`).

## 2. Keys to obtain, in order

### Payments — pick at least one rail (`backend/.env`)

| Rail | Env vars | Where | Notes |
|---|---|---|---|
| Paystack | `PAYSTACK_SECRET_KEY` | paystack.com dashboard → Settings → API keys | ₦ plans; test key first (`sk_test_…`) |
| Stripe | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | dashboard.stripe.com → Developers → API keys / Webhooks | Webhook endpoint: `POST /api/v1/billing/webhooks/stripe`; success/cancel URLs default to app deep links (`STRIPE_SUCCESS_URL`) |
| Interswitch | `INTERSWITCH_MERCHANT_CODE`, `INTERSWITCH_PAY_ITEM_ID`, `INTERSWITCH_SECRET_KEY` | Interswitch merchant portal | WebPay. **First verify field names + hash inputs against their sandbox with test keys** — the adapter follows the published contract and is unit-tested, but the callback hash/field order must be sandbox-confirmed before live. Callback URL: `POST /api/v1/billing/webhooks/interswitch` (or set `INTERSWITCH_CALLBACK_URL`) |

Checkout precedence when several are set: Paystack > Stripe > Interswitch.
Buyers choose the rail in the app when more than one is configured
(`GET /api/v1/billing/providers` lists what the server has). OPay already
powers marketplace **order** payments (`OPAY_*` in `.env.example`); it is
not wired into subscriptions.

### Google Maps (`frontend/.env.local` + `backend/.env`)

- Create a Cloud project; enable **only** Maps JavaScript API, Places API
  (New), Geocoding API. Set daily quota caps per API.
- Key: `EXPO_PUBLIC_GOOGLE_MAPS_API_KEY` in the app (restrict by Android
  package `com.wilson10k.tradefair` / iOS bundle ID) and
  `GOOGLE_MAPS_API_KEY` on the backend (same project).
- Until then the demo key is used; if Google refuses it in the WebView the
  picker falls back to manual address entry. The picker page must be
  served from a real https origin for referrer/app restrictions to pass —
  e.g. host the two map pages (`frontend/src/maps/html.ts`) or set the
  WebView origin accordingly at integration time.
- Billing account required before production volume.

### Shipping providers (`backend/.env`)

Create one **Partner** row per provider (slugs `shipbubble`, `bobgo`,
`sendcloud`, `easyship` — the slug is the wiring), then set keys:
`SHIPBUBBLE_API_KEY` (+ `SHIPBUBBLE_WEBHOOK_SECRET`), `BOBGO_API_KEY`,
`SENDCLOUD_PUBLIC_KEY`/`SENDCLOUD_SECRET_KEY` (real labels additionally
need `SENDCLOUD_LIVE_LABELS=true` — Sendcloud has no sandbox),
`EASYSHIP_API_KEY`. Start every rail on test/sandbox keys. Full behaviour
in `docs/LOGISTICS_PARTNERS.md`.

### AdMob (release blockers, currently test IDs / empty)

- `frontend/app.json`: replace Google **test** app IDs with your real
  AdMob app IDs (Android + iOS).
- `frontend/src/ads/adConfig.ts`: set production native unit IDs.
- Until then release builds simply show no production ads (seller ads fill
  the house slot — see `docs/MONETIZATION.md`).
- Teen-safe ad treatment is already coded (non-personalised ads +
  under-age consent tagging for teens and unknown-age viewers — see
  `docs/STORE_POLICIES_AGE_PAYMENTS.md` §2). Console side still applies:
  declare target audience/content ratings honestly in Play Console and
  App Store Connect; the app never serves personalised ads to under-18
  or unknown-age viewers either way.

### Age assurance + store billing (`backend/.env`) — see `docs/STORE_POLICIES_AGE_PAYMENTS.md`

- Yoti: `AGE_ASSURANCE_PROVIDER=yoti`, `YOTI_CLIENT_SDK_ID`, `YOTI_CLIENT_SECRET`.
  Until issued, verification endpoints answer an honest 503 and teen gates
  still enforce (parental consent has an admin manual-review path).
- Google Play: `GOOGLE_PLAY_PACKAGE_NAME`, `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON`
  (path to the service-account key with Android Publisher access), catalog
  products created in Play Console matching every plan key.
- Apple: `APPLE_BUNDLE_ID`, `APPLE_IAP_KEY_ID`, `APPLE_IAP_ISSUER_ID`,
  `APPLE_IAP_PRIVATE_KEY` (the .p8 contents), IAP products in App Store
  Connect matching every plan key.
- US exceptions only after program enrolment: `GOOGLE_PLAY_ALT_BILLING_US`,
  `APPLE_EXTERNAL_PURCHASE_US`.

### Platform basics

- `SECRET_KEY` (32+ random chars), JWT signing keys (see `.env.example`),
  `DATABASE_URL`, `APP_ENV=production`, `PUBLIC_BASE_URL`.
- SMS provider for OTP delivery in production (the dev console sender is
  local-only) and an email/transactional sender if password-reset mail is
  required at scale.

## 3. After keys: verify, then flip

1. Paystack/Stripe test-mode purchase → confirm entitlement lands via
   webhook (check `GET /billing/entitlements`).
2. Maps: drop a pin in buyer + business setup on a real device; confirm
   coordinates persist (`GET /auth/me`, business out).
3. Shipping: book one test shipment per region; confirm the courier rate +
   regional service fee on the delivery and in partner billing.
4. Seller ads: create a ₦100/day campaign, pay in test mode, confirm it
   serves in Feed and impressions count.
5. Switch test keys → live keys, quotas/restrictions on, `APP_ENV=production`.
6. Request signing: required by default (`REQUEST_SIGNING_REQUIRED=true`)
   now that the app signs every request — confirm signatures in the server
   security log after deploy (see `SECURITY_AND_SCALING.md` for the
   lock/checker design and the `deploy/docker-compose.prod.yml` production
   stack). Note: with the lock on, unsigned curl/Postman calls to
   authenticated endpoints get the generic 401 by design.

## 4. Deliberately not built (needs contracts/decisions, not keys)

- Auto-renewing subscriptions via provider subscription products
  (Paystack/Stripe plan objects — operator-created, then a scheduler).
- Direct Aramex/Bosta/Shippit adapters beyond the four aggregators.
- Admin UI for platform-admin endpoints (intentionally backend-only).
