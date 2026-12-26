# Offline scope — what must work with no network, and what must not

Decision record. Every claim below was read from this tree, with `file:line`.

## The finding that shapes everything

The backend was already built for retried uploads on **four** money routes. `client_reference` is
unique-constrained at the database level, and a collision is answered with **409 plus the id of the
row that already exists**:

| Route | Constraint | Retry answered with |
| --- | --- | --- |
| `POST /businesses/{id}/sales` | `uq_sales_business_client_ref` (`trade/models.py:274`) | 409 + existing `sale_id` (`trade/sales.py:197-213`) |
| `POST /businesses/{id}/expenses` | `uq_expenses_business_client_ref` (`trade/models.py:405`) | 409 + `{"message", "expense_id"}` (`trade/ledger.py:102-116`) |
| `POST /businesses/{id}/bills` | `uq_bills_business_client_ref` (`trade/models.py:453`) | 409 + `{"message", "bill_id", "client_reference"}` (`trade/ledger.py:278-303`) |
| `POST /marketplace/orders` | `uq_orders_buyer_reference` (`marketplace/models.py:80`) | existing order looked up first (`marketplace/service.py:375-378`) |

`ledger.py:282` says the intent out loud: *"The unique constraint on (business_id, client_reference)
is the offline-retry guard."* And the sales case distinguishes a **duplicate basket** from a
**receipt-number collision** ("Two invoices were numbered at the same moment. Retry this sale.") —
which is precisely the difference a queue needs to know: one is success, the other is try again.

So the offline layer is not a new invention. It is the generalisation of what `RecordSaleScreen.tsx:114-126`
already does by hand: mint a reference, POST, and if the answer is 409 + /already|duplicate/i, treat
the sale as saved and mint a new reference. `ListingDetailScreen.tsx:57` repeats it for orders.

Three consequences I want on record:

1. **Only the four routes above are safe to queue today.** `StockReceive`, `StockAdjust`,
   `ProductCreate` and `CustomerCreate` carry **no** `client_reference` (verified against
   `trade/schemas.py`), so a phone that retries after a dropped connection **double-books stock or
   creates a duplicate product**. Those routes must not enter a queue until they get a reference.
2. **`handleError` throws away the reconciliation data.** `api.ts:1469-1477` keeps only
   `detail.message` when `detail` is an object — so the `expense_id` / `bill_id` the server kindly
   returns is discarded, and the app falls back to regex-matching prose. The queue needs the id.
   Small change: pass `detail` through alongside `error`.
3. **The 30 s axios timeout (`api.ts:619`) is the worst offline delay.** On a dead network a trader
   taps "Save" and watches a spinner for half a minute. Queued writes should fast-fail on a known
   offline signal and go straight into the outbox.

## Tier A — must work offline by queueing the write

A trader at a counter with no signal must still be able to sell. These are append-only (the repo has
deliberately no sale-edit route — `trade/router.py:15-16`: *"editing a sale, its lines, a payment or
a stock movement. Those operations do not exist here because they must not exist anywhere"*), which means **no update conflicts are possible** in
this tier. Only ordering and stock availability.

| Action | Route | Already retried-safe | Back-datable | Queue in v1 |
| --- | --- | --- | --- | --- |
| Record a sale (POS, cash/transfer) | `POST .../sales` | yes | `occurred_at` | **yes** |
| Record an expense | `POST .../expenses` | yes | `incurred_at` | **yes** |
| Record a supplier bill | `POST .../bills` | yes | `incurred_at` | **yes** |
| Place a marketplace order (buyer) | `POST /marketplace/orders` | yes | no | yes |
| Add a customer / supplier | `POST .../customers`, `.../suppliers` | **no** | no | after a migration |
| Goods received | `POST .../stock/receive` | **no** | `occurred_at` | after a migration |
| Stock count / write-off | `POST .../stock/adjust` | **no** | `occurred_at` | after a migration |
| New product | `POST .../products`, `PATCH .../products/{id}` | **no** | no | after a migration |
| Payment against an existing sale | `POST .../sales/{id}/payments` | **no** | `paid_at` | **no** — needs a server sale id the device does not have yet |

The one hard case in Tier A is **stock**. It is a signed delta ledger (`MovementKind`,
`trade/models.py:57-67`: `PURCHASE_IN`, `SALE_OUT`, `RETURN_IN`, and `ADJUSTMENT` as the only
two-way kind), so replaying two devices' sales is naturally additive. But a sale that would drive
stock negative is **refused at replay** (`409 "Not enough stock for Beans 100kg: 0.0 bag on hand"`,
proven in `test_payment_channels.py`-adjacent flow and `test_markets_partners.py`). The queue must
therefore surface a held item that a person resolves — not silently drop it. `stock/adjust` with
`counted_quantity` (`trade/schemas.py:143-146`) is an **absolute** write, so a queued stock-take
encodes a moment that has already passed: keep counts online-only.

## Tier B — must *read* offline (cache, and say how stale it is)

Highest value per unit of risk, and zero conflict exposure.

| Data | Read | Why it earns a cache |
| --- | --- | --- |
| Products, prices, units | `listProducts` | the sale the trader is recording right now cannot be typed without it |
| Dashboard / day summary | `getDashboard` | opens the app to "today" before the network returns |
| Debt book balances | `getDebts` | who owes what, asked at a doorway |
| Recent orders (both sides) | `myOrders`, `sellerOrders`, `sellerOrder` | "did my order go through" |
| Chat history | `listConversations`, `listMessages` | read old context; sending stays online |
| Delivery jobs | `listDeliveries` | tracking codes already seen |
| Insights (4) | `demandTrends`, `stockForecast`, `profitInsights`, `purchaseRecommendations` | server-computed; last answer is still useful |
| Business profile, roles, entitlements | `getBusinessProfile`, `listRoles`, `getEntitlements` | decides what the UI may offer |
| Consents | `getConsents` | must know the stored answer before offering anything |

Rules: every cached read carries `fetched_at`; the UI labels staleness rather than hiding it
("as of 14:20"). Never render a cached **stock number** as current next to a queued sale — that is
how a trader double-sells. Entitlements cached offline mean a limit change is noticed on next sync,
which is acceptable; money and audit rows are not.

## Tier C — deliberately online-only, failing fast with a reason

Queueing these would be worse than refusing them.

| Action | Why it cannot sit in an outbox |
| --- | --- |
| `payOrder`, `verifyPayment` | a third party moves the money; a stale retry can charge twice for one order, and OPay/Paystack confirmation arrives by webhook, not by queue |
| Order approve / reject / ship / complete / cancel | a server-side state machine that other people move (`partners/service.py:24-28` FLOW is the same shape). An approval that silently waits reads as "seller accepted" to a buyer |
| `requestDelivery`, `setDeliveryPartner` | a rider costs money the moment it is accepted; a 40-minute-old request is noise, not intent |
| `setConsent` | the record is *which wording the person agreed to, at that moment* (`perks` CONSENT_VERSION). Replaying it later destroys the meaning |
| `setPayoutAccount` | bank coordinates for settlement; wrong-by-retry is a payment to a wrong account |
| invitations, roles, employees | access grants must not replay — a revoked invite resurrected is a security bug |
| `clickPerk` | partner attribution is time-sensitive |
| auth: login, OTP, reset | needs the network by definition |
| marketplace search (`searchListings`, `searchSellers`) | live availability is the product. Cache the last results page, but never present a stale listing as available |
| `updateProfile`, `updateBusinessProfile`, `PATCH storefront` | last-write-wins on text a seller may have edited elsewhere; cheap to do online, expensive to reconcile |

## Storage and detection (what this repo can do today)

Installed: `@react-native-async-storage/async-storage@2.2.0` (already used for session restore).
**Not** installed: `@react-native-community/netinfo`, any SQLite binding, MMKV.

Recommendation:

1. **AsyncStorage for v1**, behind a one-file store interface — the same seam approach used for
   `services/bandwidth.ts`, so `expo-sqlite` can replace it later without touching callers. Do not
   claim SQLite benefits we cannot test here (whether `expo-sqlite` runs in Expo Go needs checking
   before it is a dependency; the app currently targets Expo Go — `package.json` scripts pass `--go`).
2. **Layout**: one key per queued op (`outbox/<op_id>`) + one index key (`outbox:index`). Never a
   single array blob — one corrupt write must not destroy a day of sales. Cap at ~300 pending ops
   (≈0.5–1 KB each) and refuse further writes with an honest message rather than evicting.
3. **Eviction order**: completed ops first, then read caches (oldest, largest first). **Pending
   writes are never evicted** — silently dropping a trader's sale is the one unrecoverable failure.
4. **Offline signal without NetInfo**: `handleError` already distinguishes transport failure
   (`axiosError.request && !axiosError.response`, `api.ts:1478-1482`) from a server response, and
   that branch is the only one with no `status` field. So `!success && !status` *is* the offline
   predicate, for free. Adding NetInfo buys a banner and avoids pointless 30 s waits; it must never
   be the authority on whether to queue — a fake-online state (captive portal, "No internet" Wi-Fi)
   is exactly what Nigerian mobile data hands you.
5. **Identity**: ops are scoped to `(business_id, branch_id, actor)`, and a queue entry whose
   business is not the signed-in one is not replayed against the current session.

## Conflict policy (the whole table)

| Situation | Server answer | Queue behaviour |
| --- | --- | --- |
| Already recorded (same `client_reference`) | 409 + `{"message", "<entity>_id"}` | **success**; adopt the returned id; drop from outbox |
| Receipt-number collision, not our row | 409 "Two invoices were numbered at the same moment. Retry this sale." | keep in queue, retry with **same** reference |
| Stock would go negative | 409 "Not enough stock…" | **hold for a person**: show unsynced, offer "reduce quantity" or "record the delivery first". Never auto-drop |
| Entitlement limit reached | 403 | hold, show the tier message; do not retry in a loop |
| Order state moved (Tier C, if ever queued) | 409 | fail with the server's words |
| Token expired | 401 | refresh, then retry the same op once; the outbox must outlive re-auth and even an app restart |
| Server unreachable | no response | keep; retry with exponential backoff + jitter (30 s → 2 min → 10 min → hourly, ceiling 24 h) |
| Order of entries | — | FIFO per business; a later "goods received" replaying before an earlier sale changes which one 409s, so **arrival order is the truth** and must be preserved |
| Clock skew | accepted (`occurred_at` is client-supplied) | clamp to [install time, now + 10 min]; a sale dated in the future is a device problem, not a server one |

## What I recommend building first

**v1 — reads, then the four safe writes.** Ordered by value per risk:

1. Store interface + `getConsents`/`listProducts`/`getDashboard`/`getDebts` cache with staleness labels.
   No conflicts possible; makes the app usable on a bad network immediately.
2. `client_reference` generator as a shared util (replacing the per-screen `newReference()` copies),
   and `handleError` passing `detail` through.
3. Outbox for sales and orders, with the reconciliation table above, a pending counter, and a
   "N saved on this device" strip. Replay on: app start, `AppState` → active, a 60 s timer while
   anything is pending, and the strip's own "Sync now".
4. Tests for the queue's pure logic (backoff, ordering, 409-with-id ⇒ success) the way
   `utils/delivery.ts` is tested, **plus** tests for the queue manager itself against a fake device
   store — that second half is what caught the two bugs listed below.

**v2 — widen Tier A.** Add `client_reference` (+ unique constraint) to `stock/receive`,
`stock/adjust`, `products`, `customers`, `suppliers` — a migration and schema change, then queue
them. Deferred deliberately, because queueing them **before** the constraint risks duplicate stock
movements, and a wrong stock number is worse than no offline stock entry.

**v3 — chat send queue and listing drafts.** Real value, but message ordering, attachment uploads
(`uploadVoiceNote`, needs a dev build) and read-receipts make it a separate decision.

## Open questions for you

1. How long can a sale sit unsynced before it must nag? (My default: nags at 10 minutes, blocks
   *new* sales at 200 pending.)
2. When a queued sale 409s on stock at replay — notify, or hold silently behind a badge? (My default:
   notify; an unnoticed stock failure means the books are wrong and nobody knows.)
3. Do sellers need to *read* the marketplace catalogue offline (last search results), or is Tier B
   ledger-only? More cache, more staleness to explain.
4. Is a second device (tablet at the counter + phone) expected at one business? If yes, the
   no-edit-append-only design is doing a lot of heavy lifting, and stock staleness becomes the main
   complaint.

## What v1 shipped, and two bugs the manager tests caught

Implemented in this chunk, all in `frontend/`:

| File | Role |
| --- | --- |
| `src/utils/outbox.ts` | the decision table, pure and RN-free: `classifyAttempt`, `dueOps`, `countUnsynced`, `nextDelayMs`, `canAcceptNewOp`, `clampOccurredAt`, `stalenessLabel`, `cacheIsUsable` |
| `src/services/storage.ts` | the `KeyValueStore` seam over AsyncStorage — the one file a later SQLite migration touches |
| `src/services/outbox.ts` | the queue itself: enqueue, replay, backoff, synced trail, per-business scoping, `resetOutbox` |
| `src/services/cache.ts` | read-through cache that returns `{ value, staleness, fromCache }` |
| `src/utils/reference.ts` | one `client_reference` generator, replacing the per-screen copies |
| `src/components/SyncStrip.tsx` | the only visible sign the device is holding money records |

Network **first**, queue only on failure. A live 409 ("not enough stock") is shown at the counter
while the stock is still fixable; a request that got no answer is queued. Offline is not a guess
either: `api.ts` records a transport failure only when `status === undefined` (the request never
reached the server), and a known-offline device skips the 30-second axios timeout entirely rather
than making a trader watch a spinner.

Pending entries are never dropped to make room. `enqueue` returns `ok: false` with a reason when the
device refuses to write, and the screen says "Sale not saved" instead of "Saved on this device" — a
queue that lies about storing a sale is worse than no queue.

Three bugs that only the manager tests (`src/services/__tests__/outbox.test.ts`) could have caught,
because both live in the wiring rather than in the decision table:

1. **`bumpAll()` was a silent no-op on a cold start.** It marked "everything due now" inside a
   mirror that had not been read off the device yet (`if (!memory) return`), so a trader pressing
   "Sync now" after a fresh launch got a spinner, then the same stale count. Fix: `bumpAll` awaits
   the load, and one `flush()` entry point keeps bump-then-send ordering everywhere it is called.
2. **`resetOutbox(businessId)` deleted the wrong business.** It cleared the mirror first and pruned
   after, so scoping one business's queue away destroyed another business's unsynced sales. Fix:
   prune, then persist what is kept.
3. **`readThrough`'s 403 guard was a no-op.** Both sides of `if (res.status !== undefined)` returned
   the same cached value, so the code did the opposite of its own comment: a trader whose access was
   revoked kept seeing yesterday's product list, and a 404 business looked alive. The file header even
   claimed "a cached value is only handed back when the network failed" — a claim nothing tested. Fix:
   a refusal now returns `refused: true` with the fallback, and `src/services/__tests__/cache.test.ts`
   holds seven assertions for it; reverting that one branch makes the suite fail, which is how I checked
   the test has teeth rather than merely passing.

Two outcome rules that are easy to get wrong and are covered by tests
(`src/services/__tests__/outbox.test.ts`):

- **A duplicate refusal is a success.** If the basket is already in the queue, `recordSale` returns
  `queued`, not an error. Telling a trader "Sale not saved" when the sale *is* on the device is how
  they end up recording it twice.
- **A live success supersedes the queue entry** for that reference (`supersede`). The reachable case:
  stock refused, trader fixes the basket, records successfully — the strip must stop saying
  "1 unsynced — needs you" about a sale that is already in the books. The unique constraint made the
  stale entry harmless to the money; it was only ever a lie on screen.

Cached reads are deliberately **not** wiped on sign-out: every key is scoped to a business id, and a
business id only reaches a screen after `listMyBusinesses()` (a live call) hands it out, so a cached
catalogue cannot be shown to someone the server would not list that business for. `clearBusiness()`
exists for the case where a trader chooses to leave a business, not for logout hygiene. If a later
build caches anything whose key is derivable without a server round-trip, that decision has to be
revisited — it is the only thing keeping this safe.

Sign-out now calls `resetOutbox()` (no argument): the **mirror** is dropped so the next account on
the handset cannot see or send the previous account's sales under a token that does not own them,
while the entries themselves stay on the device — an unsynced sale is somebody's book of money, and
signing out by accident must not destroy it. Reads are scoped the same way (`listOps(businessId)`,
`recentlySynced(businessId)`, `replay(businessId)`).

Not in v1, deliberately: **expenses and bills have no sender**, because this frontend has no screen
that posts either one — `grep` finds them only in comments and in `InsightsScreen.tsx:215`'s
read-model. `OpKind` allows them so the queue needs no change when they arrive, and a queued kind
with no sender is held with a visible reason rather than dropped.

## The open questions, answered as built

1. **How long before it nags?** No timer-based nag in v1: the strip is persistent and states the age
   ("2 saved on this device · oldest 14 min ago"), which is harder to tune wrong than a popup, and a
   popup over a queue the trader cannot push is noise. The hard stop is capacity: at 200 pending
   entries (`MAX_PENDING_OPS`) a new sale is refused with an explanation, because a queue that
   silently overflows loses money.
2. **Stock-refused replay: notify or badge?** Notify — but through the strip, not a push. A `held`
   entry changes the strip's wording to "N unsynced — needs you" and its colour to the error
   container, and `resolveHeld(id)` puts it back in the queue once the trader has fixed the stock.
   Unnoticed stock failures are exactly the drift this whole chunk exists to prevent.
3. **Offline marketplace catalogue?** Yes for the ledger (products, dashboard, debts) since an
   offline sale needs the product list; **no** for marketplace search — Tier C, because a stale
   catalogue of *other people's* prices and stock invites orders that cannot be filled.
4. **A second device at one business?** Assumed not yet. Every decision above holds for one device.
   The moment two devices record sales for one business, two unsynced queues can oversell the same
   stock and neither sees the other's ledger — that needs a server-side `client_reference` for the
   stock routes (v2) plus a per-business sync cursor, not a change to this queue.

## Bug sweep after v1

Re-audited the chunk with working code in hand. Five defects, all in the queue's reach rather than
its decision table, all now covered by tests:

1. **A queued buyer order could never be sent.** `submitOrder` stored `businessId: ''`, and every
   read, count and replay is scoped to an owner — so the order matched no scope, and the app had
   promised "sent automatically once you are back online". Orders are scoped to the **account**
   (`buyerScopeFor`, `src/services/api.ts`) and the app now drains both owner kinds. A queued order
   for a shop that is not signed in stays untouched, which is the point of scoping.
   *Tests: `src/services/__tests__/api-offline.test.ts` — "queues the order under the account that
   made it", "moves the order to the signed-in account".*
2. **The offline hint could stick.** Only error responses cleared `transportFailing` — a 200 OK did
   not. One dead-zone blip therefore made the app skip the network and queue every later sale, on a
   phone with three bars, until some *other* request happened to fail. Fixed at the seam that sees
   every response (the axios response interceptor) and bounded in time: `isLikelyOffline(windowMs)`
   is only true for 20 s after a failure, so the next Save probes the network again regardless.
3. **Corrupt storage silently destroyed records.** A queue entry whose JSON could not be read (a
   battery dying mid-write, in a shop, offline — exactly when the queue matters) was skipped by
   `load()`, and the next `persist()` rewrote the index without it. Worse, an unreadable *index*
   became `[]`, so the next write orphaned the entire queue. Now: a damaged entry is kept as a
   visible `held` placeholder and never deleted; a damaged index is recovered by scanning
   `tf:outbox:op:*` keys. The placeholder salvages `businessId`/`clientReference`/`label` from the
   surviving head of the JSON — `enqueue` stringifies in field order, so the large `body` is what gets
   truncated, not the identity fields — which is what lets the entry still appear on the right shop's
   strip instead of being unattributable.
   Also: `AsyncStorage.getAllKeys` is not named `listKeys`, so assigning AsyncStorage to the seam
   directly would have left recovery dead on every device and alive in every test. It is now adapted
   in `services/storage.ts`.
4. **Two React dependency lies** (flagged as eslint errors, not warnings): effects read `buyerUser`
   while declaring `buyerUser?.id`. Fixed by deriving a plain scope string in the render body, which
   is both honest and stable — depending on the object itself would re-subscribe the app-state
   listener on every render.
5. **An entry stored before the session id was known** could be stranded under `buyer:anonymous`. The
   flush drains that key alongside the real one while a buyer is signed in.

Checked and found **not** to be bugs, recorded so the next reader does not re-litigate them:

- The three `.data!` non-null assertions in `DeliveryScreen.tsx:40,78` and `MarketHomeScreen.tsx:57`
  are each guarded by a preceding `success && data` check. Loud, but safe.
- Seven duplicate interface declarations in `api.ts` (`Product`, `SaleBody`, `DashboardSummary`,
  `DebtsSummary`, `EntitlementView`, `PlanView`, `SignupData`) are **byte-identical**, so TypeScript
  declaration merging yields the same type. Duplication, not a defect; left alone rather than churn a
  1,600-line file.
- `buyerOrderAction` and `sellerOrderAction` interpolate `${action}` into a URL, which no static route
  match can confirm. Their parameter types (`'cancel' | 'received'`,
  `'approve' | 'reject' | 'ship' | 'complete' | 'cancel'`) are exactly the verbs the backend registers —
  checked against the live OpenAPI table (172 routes), not from memory.
- Every `navigation.navigate('X')` target in the app exists in the navigator tree, including the
  `MyOrders` redirect added for queued orders.

## Addendum — the server-side sync cursor (Stage 6, 2026-12-24)

The "per-business sync cursor" called for under open question 4 above now exists
server-side: `GET /businesses/{id}/sync/changes` (`trade/sync.py`), an opaque
`(created_at, id)`-per-stream cursor over `audit_events` + `stock_movements`,
gated on `financials:read` with branch-pinned movements. Protocol, applying
guidance and error table: `docs/OFFLINE_SYNC.md`. Two-device visibility is
therefore handled; two-device *oversell* is not — the second device's replayed
sale still 409s on stock and is held for a person, per the conflict table.
Not built, deliberately: frontend consumption of the feed, and the v2 widening
(`client_reference` on stock/products/customers/suppliers) — both recorded as
open items in `docs/OFFLINE_SYNC.md`.
