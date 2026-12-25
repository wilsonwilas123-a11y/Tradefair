# TradeFair Frontend ⇄ Backend Plugs

How the frontend screens connect to the backend, and how to add a new
connection (“plug”) the same way. Written for any developer or AI picking this
project up cold.

- **Design source:** `design/stitch_tradefair_platform_ui_ux_system/`
  (white variants). The `..._latest` export is intentionally **not** used.
- **Frontend:** Expo / React Native in `frontend/`.
- **Backend:** FastAPI in `backend/`, mounted under `/api/v1`.
- **Rule zero:** a screen may only show figures and actions the backend
  actually returns. If an endpoint does not exist, the screen either derives
  its content from endpoints that do (and says so on screen), or the feature
  is left out and listed under [Not plugged yet](#not-plugged-yet--what-to-build-first).

---

## 1. The plug architecture (frontend)

There is exactly **one** HTTP client. Every backend connection goes through it.

```
Screen (frontend/src/screens/…)
   │  calls a typed method, receives APIResponse<T>
   ▼
APIService  (frontend/src/services/api.ts)
   │  this.call<T>(() => this.client.get/post/…(path, { params }))
   ▼
axios instance ── baseURL + Bearer-token interceptor ──►  Backend /api/v1/…
```

Supporting local plugs (no HTTP) sit beside it and follow the same shape —
a small typed module screens call without knowing the storage:

| Module | Role |
|---|---|
| `frontend/src/services/watchlist.ts` | On-device saved-items store (AsyncStorage via `services/storage.ts`) |
| `frontend/src/utils/notifications.ts` | Pure builders that derive notices from fetched data |
| `frontend/src/services/cache.ts` | Read-through cache: live answer, else last answer + its age |
| `frontend/src/services/outbox.ts` | Offline queue for money writes (sales, orders, expenses, bills) |
| `frontend/src/theme/ThemePreference.tsx` | Persisted theme preference (white default), same storage seam |

### Connection facts (already wired — do not re-invent)

- **Base URL:** `EXPO_PUBLIC_API_URL` env wins; dev defaults to
  `http://10.0.2.2:8000/api/v1` (Android emulator), prod to
  `https://api.tradefair.com/api/v1`. See top of `services/api.ts`.
  A physical device needs `EXPO_PUBLIC_API_URL=http://<LAN-IP>:8000/api/v1`.
- **Auth:** the axios request interceptor reads the access token
  (`SecureStore` key `tradefair_access_token`, cached in memory) and sends
  `Authorization: Bearer …` on every call. Screens never touch tokens.
- **Responses:** every plug returns `APIResponse<T>` =
  `{ success: boolean, data?: T, error?: string, status?: number, detail?: unknown }`.
  HTTP errors are converted by `handleError`; screens branch on `success`.
  `detail` preserves structured backend errors (e.g. a `409` carrying an id).
- **Money:** all amounts travel as integer minor units (`*_minor`, kobo).
  Convert only for display (`formatNaira(minor / 100)` in `utils/format.ts`).
- **AI:** the app only ever calls the backend's `/ai/chat`, `/ai/ask` and `/ai/voice-ask` (recording → local transcription in the AI service → same answer pipeline; the audio is never stored by either service).
  Provider keys live in the AI service's env, never in the app. `/ai/chat` is
  consent-gated and returns which `provider`/`model` answered.

### Offline behaviour (keep it)

- **Reads that must survive no-signal** (dashboard, debts, products,
  market-intel) go through `cached*` wrappers using `readThrough` in
  `cache.ts`. A cached value is only shown when the network fails, always
  with its age (`staleness`), and never after a 403/404 refusal.
- **Money writes** (POS sale, marketplace order, expense, bill payment) go
  through the outbox (`submitOrder`, `createSale`, …): queued on the device
  when offline, replayed once, de-duplicated by client reference. A screen
  must tell the user when a write was queued vs synced vs rejected —
  `recordOfflineFirst`/`submitOrder` return that state.
- Everything else is live-only and must fail honestly in the UI
  (“Could not load…”, retry button). Never fake a success.

---

## 2. How to create a new plug (recipe)

Use this exact sequence. It is how every screen plug in the app was built.

### Step 1 — Confirm the backend endpoint exists

Find the route in the backend module and read its response shape:

- Marketplace (public/buyer/seller): `backend/app/modules/marketplace/router.py`
- Trade (products, stock, sales, debts, reports, insights):
  `backend/app/modules/trade/router.py` + `reports.py` / `dashboard.py` / `insights.py`
- Auth & profile: `backend/app/modules/auth/`
- Chat: `backend/app/modules/communication/` (REST + WebSocket `/chat/ws`)
- AI: `backend/app/modules/ai/` (`/ai/chat`, `/ai/ask`, `/ai/voice-ask`, `/ai/settings`)
- Markets & prices: `backend/app/modules/markets/`
- Delivery partners/jobs: `backend/app/modules/partners/`
- Payments/perks/billing/invitations: matching modules under `backend/app/modules/`

If the endpoint does **not** exist, stop and choose one of:
(a) derive from existing endpoints and label it on screen (Notifications,
Order Tracking pattern), (b) local-device plug with a documented swap path
(Watchlist pattern), or (c) build the backend endpoint first (see
[Not plugged yet](#not-plugged-yet--what-to-build-first)). Never mock data.

### Step 2 — Type the response next to the other API types

In `frontend/src/services/api.ts`, add an exported interface mirroring the
backend response field-for-field (including `*_minor` integers). Example
already in the file: `ReceivablesAging`, `PayablesAging`, `SalesReportRow`,
`SupplierPayable`.

### Step 3 — Add the plug method using `call<T>`

```ts
// In APIService, near the other methods of the same backend module:
salesReport(businessId: string, params: { group_by?: 'day' | 'branch'; date_from?: string } = {}) {
  return this.call<SalesReportRow[]>(() =>
    this.client.get(`/businesses/${businessId}/reports/sales`, { params }));
}
```

Notes:

- Business-scoped trade routes always hang under `/businesses/{id}/…` — the
  id is in the path, never a body field. The backend resolves tenancy from it.
- Buyer routes hang under `/marketplace/…` and `/me/…`.
- Add a `cached*` wrapper with `readThrough` **only** for reads that are safe
  to show stale (dashboard-style summaries), following `cachedDashboard`.
- Methods that queue offline (money writes) follow `submitOrder`, not `call<T>`.

### Step 4 — Build the screen against the plug

- New screens live in `frontend/src/screens/market/` (marketplace/business)
  or `frontend/src/screens/` (workspace-wide).
- Use `useTradeFairColors()` + a local `makeStyles(c)` (see
  `SavedItemsPanel.tsx`); never import the static `colors` alias — a
  ratchet test (`src/theme/__tests__/static-colors.test.ts`) fails if you do.
- White/light is the default theme; screens must work in it first.
- Money/SKU text uses `typography.monoSm` (Fira Code) with tabular numbers.
- Every screen needs: loading state, error state with retry, empty state,
  and pull-to-refresh where it reads live data.
- Copy that claims a backend fact must be traceable to a returned field.
  If the design mockup shows a fact the API lacks (ETA, PIN, wallet balance,
  views), omit it and, where useful, say on screen that it is not measured yet.

### Step 5 — Register the route and add entry points

- Register `<Stack.Screen name="…">` in `frontend/App.tsx` in the correct
  stage (`marketScreens()` for buyer+workspace shared screens; the workspace
  stage block for business-only screens that need `businessId`;
  the buyer stage block for buyer-only routes).
- Add a door: a HomeWorkspace quick-action tile (must match the
  `{ title: '…', icon: '…', route: '…' }` one-line format — a navigation
  test asserts every tile route is registered), a header link, or a panel
  embedded in the parent screen (e.g. OrderDetail embeds OrderTrackingPanel;
  the Debt Ledger embeds SuppliersPanel). Keep the number of screens small,
  like a normal app: important screens only, the rest as shortcuts/panels.
- Verify every `navigation.navigate('…')` you added targets a route
  registered in **that** stage's stack.

### Step 6 — Local plugs (when there is no endpoint yet)

Copy the Watchlist pattern (`frontend/src/services/watchlist.ts`):

1. Define the stored type and a defensive `parse…` function (junk in storage
   becomes an empty list, never a crash).
2. Persist through `services/storage.ts` (`readJson`/`writeJson`) — never
   AsyncStorage directly from a screen.
3. Keep comparisons honest: a “price drop” is live price vs the snapshot
   taken at save time, computed by a pure function with unit tests.
4. Document the swap path in the file header: when the backend endpoint
   exists, only the load/save bodies change; screens keep the same types.
5. Scope local data per actor where it matters (see `buyerScopeFor` in
   `api.ts` for the outbox pattern).

### Step 7 — Test and gate

```bash
cd frontend
npx tsc --noEmit        # types clean
npx jest                # all suites pass (add tests for pure logic)
npx eslint .            # 0 errors (warnings tolerated, matching repo baseline)
```

- Pure derivations (watchlist parsing/drops, notification builders, pricing)
  get unit tests under `src/**/__tests__/`. Note: this project's jest types
  lack `toHaveLength` — assert `.length` with `toBe` instead.
- Run the backend suite too if you touched it:
  `backend/.venv/bin/python -m pytest backend/tests` (461 passed baseline).

---

## 3. Plug catalogue — screen ⇄ endpoint

### Marketplace / buyer

| Screen (Stitch) | Plug(s) in `api.ts` | Backend |
|---|---|---|
| Marketplace Home #2, Discover #3 | `searchListings`, `searchSellers`, `listCategories` | `GET /marketplace/listings|sellers|categories` |
| Product Details #4 | `getListing`, `startChat`, `submitOrder` (outbox), `toggleSaved` (local) | `GET /marketplace/listings/{id}`, `POST /chat/conversations`, `POST /marketplace/orders` |
| Buyer Profile #16 | `restoreSession`, `updateProfile` | `GET/PATCH /auth/me` |
| Buyer Profile settings sections #17 (merged into Profile — no separate screen) | theme plug (local), `getAISettings`, language (local) | `GET/PUT /ai/settings` |
| Checkout/Payment #20 | `placeOrder`, `listPaymentChannels`, `payOrder`, `orderPayments`, `verifyPayment` | `POST /marketplace/orders`, `GET …/payment-channels`, `POST …/pay`, `POST /marketplace/payments/{ref}/verify` |
| Order Tracking panel #21 (component inside Order Detail) | `myOrder` / `sellerOrder`, `listDeliveries` (seller) | `GET /marketplace/orders/{id}`, `GET /businesses/{id}/orders/{id}`, `GET /businesses/{id}/deliveries` |
| Seller Orders #22 | `sellerOrders`, `sellerOrderAction` | `GET /businesses/{id}/orders`, `POST …/orders/{id}/{approve|reject|ship|complete|cancel}` |
| Notifications panel #25 (component in Home + Profile) | derived: `myOrders`/`sellerOrders` + `listProducts` + watchlist drops | no endpoint yet — see §4 |
| Saved & Watchlist panel #26 (component inside Buyer Profile) | `getListing` (live re-read) + local watchlist plug | no endpoint yet — see §4 |
| Chat #6 | `listConversations`, `listMessages`, `sendMessage`, `uploadVoiceNote`, `openChatSocket` | `/chat/…` REST + WS `/chat/ws` (token auth frame) |
| My Orders | `myOrders`, `buyerOrderAction` | `GET /marketplace/orders`, `POST …/{cancel|received}` |

### Business workspace

| Screen (Stitch) | Plug(s) | Backend |
|---|---|---|
| Dashboard #5 | `cachedDashboard` | `GET /businesses/{id}/dashboard` |
| Inventory & Stock #12 | `listProducts`, `createProduct`, `updateProduct` (incl. category/barcode), `adjustStock`, `receiveStock`, `listStockMovements` (History modal per product), `stockReportCsv` | `GET/POST/PATCH /businesses/{id}/products[/{id}]`, `POST …/stock/adjust`, `POST …/stock/receive`, `GET …/stock/movements`, `GET …/reports/stock?format=csv` |
| POS / Sales #13 | `createSale`/`recordSale` (outbox), `quickSell`, Recent sales panel (above) | `POST /businesses/{id}/sales`, `GET …/sales` |
| Ask AI #14 | `chatAI`, `askAI`, `voiceAsk` (consent-gated, backend-only keys); voice-first screen (no chat thread): resting orb in the middle, hold-to-talk mic docked bottom-right, animated `VoiceOrb` states for listening/thinking/speaking, replies shown under the orb and spoken via `expo-speech` | `POST /ai/chat`, `POST /ai/ask`, `POST /ai/voice-ask` (multipart `audio`, ≤25s in-app; backend caps reads at 4 MB and relays to the AI service's `/voice-ask`) |
| Employee Join #15 | `previewInvitationCode`, `acceptInvitationCode`, `declineInvitationCode` | `/me/invitations/code/…` |
| Storefront #18 | `getStorefront`, `updateStorefront`, Branches panel (foot of the edit screen): `listBranches`, `createBranch` | `/businesses/{id}/storefront`, `GET/POST /businesses/{id}/branches` |
| Team Access #19 | `createInvitation`, `listInvitations`, `listRoles`, … | `/businesses/{id}/invitations`, `/roles` |
| Add Product & Tiers #24 | `myListings`, `publishListing`, `unpublishListing` | `/businesses/{id}/listings` |
| Debt Ledger #27 | `getDebts`, `getReceivablesAging` | `GET /businesses/{id}/debts`, `GET …/reports/receivables-aging` |
| Suppliers panel #28 (component inside Debt Ledger, Suppliers segment) | `listSuppliers`, `createSupplier`, `updateSupplier`, `supplierPayable`, `payablesAging`, `getDebts` (payables) | `GET/POST/PATCH /businesses/{id}/suppliers[/{id}]`, `GET …/suppliers/{id}/payable`, `GET …/reports/payables-aging` |
| Customers panel (component inside Debt Ledger, Owed-to-me segment) | `listCustomers`, `createCustomer`, `updateCustomer`, `customerBalance`, `customerStatement`, `listSales` (customer's outstanding sales) + `recordSalePayment` (collect from the ledger) | `GET/POST/PATCH /businesses/{id}/customers[/{id}]`, `GET …/customers/{id}/balance`, `GET …/customers/{id}/statement`, `GET …/sales?customer_id=`, `POST …/sales/{id}/payments` |
| Expenses & bills panel (component inside Debt Ledger, Expenses segment) | `listExpenses`, `recordExpense` (outbox), `payExpense`, `voidExpense`, `listBills`, `recordBill` (outbox), `payBill`, `voidBill`, `expensesReportCsv` | `GET/POST /businesses/{id}/expenses[/{id}/pay|/{id}/void]`, `GET/POST …/bills`, `POST …/bills/{id}/payments`, `POST …/bills/{id}/void`, `GET …/reports/expenses?format=csv` |
| Recent sales panel (component at foot of POS) | `listSales`, `getSale`, `recordSalePayment`, `refundSalePayment`, `voidSale` | `GET /businesses/{id}/sales[/{id}]`, `POST …/sales/{id}/payments`, `POST …/sales/{id}/payments/{payment_id}/refund`, `POST …/sales/{id}/void` |
| Sales Analytics panel #29 (component inside Home) | `salesReport` (× day/branch/product), `salesReportCsv` | `GET /businesses/{id}/reports/sales?group_by=&date_from=`, `…?format=csv` (shared as a file) |
| Business Insights | `demandTrends`, `stockForecast`, `profitInsights`, `purchaseRecommendations` | `GET /businesses/{id}/insights/…` (consent-gated) |
| Market Intel | `cachedMarketIntel`, `marketPrices`, `reportMarketPrice`, `suggestLocations` | `/businesses/{id}/market-intel/…`, `/markets/…`, `/locations/suggest` |
| Delivery #32 (booking half) | `listDeliveryPartners`, `setDeliveryPartner`, `requestDelivery`, `listDeliveries` | `/businesses/{id}/partners`, `/businesses/{id}/deliveries` |
| Payout Account #23 (partial) | `getPayoutAccount`, `setPayoutAccount`, `listBanks` | `/businesses/{id}/payout-account`, `/payments/banks` |
| Perks | `listPerks`, `clickPerk` | `GET /perks`, `POST /perks/{id}/click` |
| Billing & plans (panel inside Buyer Profile; consent sheet at app root) | `getPlans`, `startCheckout`, `getEntitlements`, `setTrackingConsent` | `GET /billing/plans`, `POST /billing/checkout`, `GET /billing/entitlements`, `POST /auth/me/tracking-consent`; Paystack webhook `POST /billing/webhook` |
| Ads (AdMob native, gated by `ads:none`) | `useFeedAd`, `AdBox` | local SDK (UMP consent); production unit IDs in `src/ads/adConfig.ts` |

### Onboarding / account

Splash #1 (`AppLaunchIntroScreen`, local), Sign-in #7, Account Type #8,
Profile/Location #9, All Set #10, Business Setup #11 — auth plugs
(`login`, `signup`, OAuth, phone OTP), `createBusinessProfile`,
`getBusinessProfile`, `suggestLocations`, settings plugs
(`getConsents`/`setConsent`, `getEntitlements`, `getPlans`, `startCheckout`).

---

## 4. Not plugged yet — what to build first

These Stitch screens exist as designs but the backend cannot honour them.
Do not fake them in the UI; build the endpoint, then follow §2.

| Screen | Missing backend | Suggested first endpoint |
|---|---|---|
| Notifications & Price Alerts #25 (full) | Push + notification inbox | `GET /me/notifications`, `POST /me/notifications/read`; write plugs in `api.ts` (`listNotifications`, `markNotificationsRead`) replacing the derivation in `NotificationsPanel` |
| Saved & Watchlist #26 (sync) | Per-account watchlist | `GET/POST/DELETE /me/watchlist`; replace bodies in `services/watchlist.ts` only |
| Escrow Wallet & Payouts #23 (full) | Wallet, escrow hold/release, payout history | wallet endpoints under payments module; payout-account plugs already exist for the bank-account half |
| Supplier Quotes / RFQ #28 (quotes half) | RFQ + quote lifecycle | `POST /businesses/{id}/rfqs`, `POST …/rfqs/{id}/quotes`, accept → purchase |
| Branch Analytics #29 (views half) | Storefront view events | `POST /storefront/{code}/views` beacons + a views aggregate in reports |
| Order Tracking #21 (rider half) | Rider GPS/ETA/PIN | delivery events with rider location + handover PIN on the partners module; tracking panel already renders partner/tracking-code/history when present |
| Logistics Rider Tracking #32 | Same as above | Same as above |
| Flash Deals #31 | Time-boxed promotions | `promotions` table/endpoint with starts/ends; until then promos must not be labelled “flash” |
| Returns & Disputes #33 | Returns workflow | `POST /marketplace/orders/{id}/returns` + seller resolution endpoints |
| Business Verification KYC #30 | KYC submission/review | businesses-module KYC endpoints + admin review |

The derived/local screens (Notifications, Watchlist, Order Tracking) are
built so each swap above is a plug-body change, not a screen rewrite.

---

### Frontend wiring backlog (backend exists, plug not yet built)

In priority order — each is a §2 recipe cycle, as a panel/shortcut inside an
existing screen:

Done: branches panel (Storefront settings foot), collect payment from the
Debt Ledger, stock movements history (Inventory), edit customer/supplier
forms, product category/barcode in Edit; void/refund with reason forms
(recent sales, expenses, bills — backend permissions decide who may);
CSV exports shared as files from the system share sheet (sales-by-day,
expenses-by-category, stock); the guest marketplace now browses the real
public listings instead of labelled samples; the `unlimitedAccess` copy
now states the real 25-questions-a-day limit in all 13 locales.

1. **Audit events** — `GET /businesses/{id}/audit-events`; a read-only panel
   (who did what) fits Team Access.
2. **Admin endpoints** — backend admin router intentionally has no app UI.
3. **Saved page on the legacy marketplace** — no longer renders the sample
   listings (guests are prompted to sign in; buyers are pointed at their
   buyer profile). The underlying preview indices code is now unreachable
   from this page; a later pass can key saved items to real listing ids
   (the real market screens already have `SavedItemsPanel`).
4. **Self-serve seller ads (₦100/day)** — campaign buying + creative sharing
   to WhatsApp status/socials; see `docs/MONETIZATION.md` (Planned).
5. **Maps key for production** — the location picker and shop/shipment maps
   run on Google's demo key (degrades to manual address entry where the demo
   key refuses). Before launch: Standard key + billing, restricted to Maps
   JS + Places (New) + Geocoding, `EXPO_PUBLIC_GOOGLE_MAPS_API_KEY`.
6. **Logistics provider booking** — regional API adapters are in (Shipbubble NG,
   Bob Go ZA, Sendcloud EU, Easyship US/fallback; regional service fees
   ₦200/R20/€2/$2), but the app needs a courier-picker on the delivery
   screen once keys are configured — `GET .../partners/{id}/rates` already
   returns live options. Manual partner booking keeps working meanwhile.
6. **Interswitch/Stripe checkout adapters** — same `PaymentProvider`
   interface as Paystack; keys are operator env.

## 5. Standing guardrails

- **Secrets:** no AI/payment provider keys in `frontend/` or the backend
  app — they live only in the relevant service's env. The app calls
  `/api/v1/ai/chat` and nothing else AI. `/ai/chat` is consent-gated per
  user and the response names the `provider`/`model` that wrote it.
- **AI limits (backend-enforced):** chat is limited to 25 messages per
  rolling 24h per user. UI copy must not promise otherwise.
- **Stock/cost privacy:** never send stock counts or cost prices to the AI
  service; marketplace reads expose only the `in_stock` boolean.
- **Money integrity:** sales/orders/expenses/bills are immutable where the
  backend says so; the outbox replays each write once, keyed by client
  reference, and surfaces queued/synced/rejected states honestly.
- **Theme:** white default. New screens use `useTradeFairColors()`; the
  static `colors` alias is ratchet-tested to zero imports.
- **Design source:** `design/stitch_tradefair_platform_ui_ux_system/`
  white variants only — not the `_latest` export.
