# Offline sync protocol (Stages 6 and 6b)

**Date:** 2026-12-24 · **Status:** shipped — server feed, frontend wiring, and the Stage 6b widening (nine queueable write kinds)
**Companion:** `docs/OFFLINE_SCOPE.md` — the decision record for *what* may queue or read
offline, and why. This document is the wire protocol both halves speak. Where they
differ, OFFLINE_SCOPE's reasoning wins; this doc records what was built.

## The recommendation: what goes offline

**Push (queued writes) — only the reference-idempotent routes.** A write may sit in
the device outbox if and only if replaying it is safe, which today means exactly:

| Write | Route | Idempotency key | Replay answer |
|---|---|---|---|
| Record a sale | `POST /businesses/{id}/sales` | `(business_id, client_reference)` | 409 + `{message, sale_id, client_reference}` → adopt id, drop op |
| Record an expense | `POST /businesses/{id}/expenses` | `(business_id, client_reference)` | 409 + `{message, expense_id}` → adopt id, drop op |
| Record a supplier bill | `POST /businesses/{id}/bills` | `(business_id, client_reference)` | 409 + `{message, bill_id, client_reference}` → adopt id, drop op |
| Place a marketplace order | `POST /marketplace/orders` | `(buyer_id, client_reference)` | existing order returned → adopt id, drop op |
| Add a product | `POST /businesses/{id}/products` | `(business_id, client_reference)` unique | 409 + `{message, product_id, client_reference}` → adopt id, drop op |
| Add a customer | `POST /businesses/{id}/customers` | `(business_id, client_reference)` unique | 409 + `{message, customer_id, client_reference}` → adopt id, drop op |
| Add a supplier | `POST /businesses/{id}/suppliers` | `(business_id, client_reference)` unique | 409 + `{message, supplier_id, client_reference}` → adopt id, drop op |
| Receive stock | `POST /businesses/{id}/stock/receive` | `(business_id, client_reference)` **indexed, not unique** — one op writes one movement per line | 409 + `{message, movement_ids, client_reference}` → adopt ids, drop op |
| Adjust stock | `POST /businesses/{id}/stock/adjust` | `(business_id, client_reference)` indexed, check-then-write | 409 + `{message, movement_id, client_reference}` → adopt id, drop op |

Everything else stays **online-only**, for the reasons in OFFLINE_SCOPE Tier C
(payments move third-party money, order-state actions are a multi-party state
machine, consent/attribution are moment-bound, access grants must not replay).

**Stage 6b widening (shipped).** Products, customers and suppliers carry the
same unique `(business_id, client_reference)` guard as sales (migration
`_28`), so a retried create answers 409 with the existing row's id — told
apart from the table's *other* unique clash (SKU, phone), which stays a plain
refusal (and is worded without "already" so the client classifier can never
adopt a clash as our replay). Stock movements carry an *indexed* reference
with no unique constraint — one receive writes many movements under one
reference — so dedup there is check-then-write in the service, checked
**before any delta maths**: a counted-quantity replay adopts the first
movement instead of recomputing. Counted adjusts therefore do queue (the
stock-take screen is the only adjust surface), with this recorded caveat:
the *absolute* counted figure is enforced whenever the op applies, so a
stale count still lands the shelf on the counted number, but intervening
movements between counting and syncing are reclassified into the adjustment
— shrinkage attribution blurs, the shelf total does not. Very stale counts
remain a trader-judgement call, exactly as a late-booked relative adjust is.

**Pull (reads)** — Tier B of OFFLINE_SCOPE (products, dashboard, debts, recent
orders, chat history, delivery jobs, insights, profile/roles/entitlements/
consents) from the device cache, plus the change feed below to know when that
cache is stale. The feed is not itself the book of record: it tells the device
*what changed*; the device refetches the affected entities/lists through the
existing read endpoints and replaces its cached copies.

## The change feed: `GET /businesses/{business_id}/sync/changes`

One cursor-paginated page over the two append-only ledgers that record every
money or stock mutation: `audit_events` and `stock_movements`. Service:
`app/modules/trade/sync.py`; route: `app/modules/trade/router.py` (`list_sync_changes`).

**Gate:** `financials:read` (the `/audit-events` key). Non-members get the usual
tenancy 404; members without the permission (e.g. the built-in Cashier role)
get 403. **Branch pin:** stock movements are filtered to the caller's pin
(`BusinessContext.scope_branch`); audit events carry no branch column and are
business-wide, exactly like the existing `/audit-events` route — flagged here
so a future branch-scoped audit view is a deliberate change, not a surprise.

**Parameters**

| Param | Notes |
|---|---|
| `cursor` | Opaque string from a previous response's `next_cursor`. Omit for a from-scratch-shaped first pull (returns the oldest page — see "bootstrap" below). Malformed → `422`; discard the stored cursor and re-pull without one. Never guess-edit it. |
| `limit` | Per stream, default 100, max 500. |

**Response** (`SyncChangesOut`)

| Field | Meaning |
|---|---|
| `audit_events[]` | `AuditEventOut` rows: `entity_type`, `entity_id`, `action`, `reason`, `actor_label`, `detail`, `created_at` |
| `stock_movements[]` | `SyncMovementOut` rows (the movements page shape plus `created_at` — when the server learned of the movement, which is the apply order) |
| `next_cursor` | Opaque position after this page, per stream. Store verbatim. |
| `has_more` | True when either stream filled its page and more follows. Pull until false. |

**Ordering & cursor semantics.** Each stream is ordered `(created_at ASC, id ASC)`
and the cursor stores one such position per stream, so rows sharing a
microsecond are never skipped (pinned by
`test_rows_sharing_one_timestamp_are_not_skipped`). The stream key is
`created_at` — when the server wrote the row — never `occurred_at`: a queued
sale back-dates `occurred_at`, and a cursor over it would deliver the row late
or never. Arrival order is the truth, per OFFLINE_SCOPE's conflict table.
Cursors do not expire server-side (both ledgers are append-only books; unlike
security events they are not swept). Growth of those tables is an operations
concern, recorded as an open item below — not something a cursor can fix.

**Bootstrap.** "No cursor" returns the *oldest* page, not the latest. A brand-new
device therefore pages forward (limit 500) until `has_more` is false to reach
the head, or — cheaper for Tier B — loads the current lists directly and then
starts the feed from a fresh cursor taken after load. Either way the stored
cursor, not wall-clock time, is the resume point. Store the cursor scoped like
the outbox entries themselves: per business, per account, and per branch pin,
because the movements stream's meaning changes with the pin.

**Applying changes (client guidance).** For each audit event, refetch the
entity (`entity_type`/`entity_id`: `sale` has a single-get route; expenses and
bills are list endpoints — refetch the list) and replace the cached copy,
including removing it if the refetch 404s (voids arrive as `action` values on
the same stream). For movements, refetch the affected product rather than
doing arithmetic on a cached stock number — OFFLINE_SCOPE is explicit that a
cached stock figure must never be rendered as current next to a queued sale.
A `403` on the feed itself means access was revoked: stop trusting the cached
reads for that business (the frontend cache already has this refusal path).

**Worked sequence.** Device records a sale offline → outbox holds it with its
`client_reference`. Reconnect: replay → `409 {sale_id}` → adopt id, drop op.
Foreground refresh: pull feed with stored cursor, page until `has_more` false →
apply (refetch sale/product) → store `next_cursor`. A second device's sales
arrive the same way on the next pull; if replaying our queued sale now 409s on
stock, the OFFLINE_SCOPE conflict table already says what happens: hold for a
person, never auto-drop.

## Errors

| Status | Meaning |
|---|---|
| 401 | Not signed in (or expired; refresh and retry the same pull) |
| 404 | Stranger to this business (existence not confirmed) |
| 403 | Member without `financials:read`, or naming a branch outside the pin |
| 422 | Malformed cursor — discard it and re-pull from no cursor |

## Open items (deliberately not this stage)

1. ~~**Frontend wiring**~~ — **done**: `syncFeed.ts` consumes the feed from
   SyncStrip's Sync now and Home pull-to-refresh; cursor scoped per business
   + account + branch pin on the storage seam.
2. ~~**Stage 6b widening**~~ — **done**: `client_reference` on products,
   customers, suppliers (unique per business) and stock receive/adjust
   (indexed, check-then-write dedup), migration `_28`, 409 contracts pinned
   in `test_offline_refs.py`; frontend kinds `product`, `customer`,
   `supplier`, `stock_receive`, `stock_adjust` queue from the inventory,
   debt-ledger and quick-add-product surfaces.
3. **Ledger growth** — audit/movement retention or archival policy is an
   operations decision; the feed is correct at any size but pages grow.
4. **Two-device oversell** — the feed makes the second device *visible*; it
   does not prevent two queued sales claiming the same last unit. Replay
   still refuses the second with 409-not-enough-stock, held for a person.
