# TradeFair — Implementation Status

**As of:** 2026-12-17 · **Branch:** `main` · **Stage 5 code:** `343b09c`, repaired by the
defect pass `99e7ddb`, completed by the staff/role endpoints `00f5b60`, then attacked live and
repaired in `b701aee` (stage 5c), then F3–F7 closed in `41211da` (stage 5d below).
**Stage reached:** Stage 5 of the execution sequence (business management APIs) — **complete**,
including branch-scoped access control, which is now enforced on every branch-bound route and
probed on a live server. What remains of it is publishing `branch_id` on expense responses and
moving the IP block tracker off process memory (see "Named gaps"). Both engines green:
241 passed + 2 skipped on SQLite, 243 passed on Postgres 18.6.
Supersedes `TRADEFAIR_PROGRESS.md` (2026-12-09) and the "What Works Right Now"
section of `BUILD_COMPLETE.md`, both of which are stale; both now carry a banner pointing here
instead of being deleted.

Rules applied throughout: nothing is marked done unless it was executed here;
no deployments, no paid infrastructure, no cloud accounts were created.

---

## Stage status

| # | Stage | Status |
| --- | --- | --- |
| 1 | Repository audit | ✅ done → `docs/PROJECT_AUDIT.md` |
| 2 | Architecture & implementation plan | ✅ done → this file, `docs/ARCHITECTURE.md`, `docs/superpowers/` |
| 3 | Backend foundation (config, migrations, auth preserved, tests) | ✅ done |
| 3b | Security hardening pass (injection filter + throttled-response headers) | ✅ **done this session** |
| 3c | Auth modernization: HS256 → RS256, kid/rotation/revocation, JWKS; password reset made real | ✅ **done this session** |
| 3d | International eligibility: entitlement engine, plans/subscriptions/overrides, verified payment callbacks, audit trail | ✅ **done this session** → `docs/ENTITLEMENTS.md` |
| 4 | Five-service preparation (registry, channel, health, schemas, roles, guide) | ✅ **done and verified this session** |
| 5 | Business management APIs (products, sales, expenses, customers, debts, employees, branches) | ✅ **done this session** — catalogue, stock, sales/payments, expenses, bills, dashboard, debts, audit (27 routes) landed as `343b09c`, read back and repaired in a defect pass (`99e7ddb`, 17 bugs), then completed by employee and role management (`00f5b60`, 10 operations). **Caveat retired in `41211da`:** `membership.branch_id` is now enforced on every branch-bound route (sales, stock movements, products, expenses, dashboard, branch and staff lists, hire/move) — the residual gaps are response-shape and per-process-tracker ones, listed under Named gaps |
| 5d | Closing the five remaining findings, and testing the guards that only exist in production | ✅ **done this session** — F3/F4/F5/F6/F7 fixed with 29 new tests, all five reproduced against the running server before and after, 10/10 fix mutations caught, plus `APP_ENV=production` measured on a real `uvicorn` process (docs surface, HSTS/CSP, reset-token suppression, OAuth 503, HS256 forgery with the live session, three boot refusals) |
| 5c | Live infiltration of the running server | ✅ **done this session** — the real uvicorn process attacked over a socket (78 operations, 63 paths): 2 exploitable findings fixed in `b701aee` (attacker-chosen rate-limit key, HS256 window open by default), and the remaining three (F3 branch scoping, F4 client-erasable derived signals, F5 per-process limiter) plus the two 500/leak findings (F6 OAuth, F7 reset token) closed in `41211da` |
| 6 | Offline synchronization | ❌ not started |
| 7 | Marketplace & communication | ❌ not started |
| 8 | Analytics & AI | ❌ not started |
| 9 | Frontend integration onto real APIs | ⚠️ partially: auth + business setup wired; other screens have no backend yet |
| 10 | Deployment readiness | ❌ not started (no Dockerfiles, no CI, nothing deployed) |

## The multi-cloud foundations plan — all six tasks

`docs/superpowers/plans/2026-12-15-multicloud-foundations.md` (checkboxes ticked,
deviations recorded in its "Execution notes" section).

| Task | Deliverable | Commit | Tests |
| --- | --- | --- | --- |
| 1 | Five `*_SERVICE_URL` settings + `.env.staging.example` / `.env.prod.example` | `1b86ec5` | via task 2 |
| 2 | `app/core/service_registry.py` (names, prefixes, env mapping, routing table) | `7a515a6` | `test_service_registry.py` (3) |
| 3 | `app/core/service_channel.py` (`InternalServiceChannel`, `ServiceColocatedError`) | `2d31057` | `test_service_channel.py` (2) |
| 4 | `app/modules/system/router.py` → `GET /health/services` + `/health` exemptions | `5e3bcfe`, `71ada8f` | `test_service_health.py` (15) |
| 5 | Alembic `20261215_02` (five schemas, Postgres-only) + `deploy/infra/` roles script | `8a4cc46` | `test_service_schemas_migration.py` (4) |
| 6 | `docs/ops/service-migration-guide.md` | `a752c63` | doc reviewed against code |

## Commits

| Commit | What |
| --- | --- |
| `1b86ec5` | feat(config): per-service URL settings |
| `7a515a6` | feat(core): service registry and prefixes |
| `2d31057` | feat(core): internal service channel |
| `5e3bcfe` | feat(system): `/health/services` + health-path exemptions |
| `8a4cc46` | feat(db): five-service schemas (Postgres-only) + roles script |
| `a752c63` | docs(ops): per-service cloud migration guide |
| `5aab4c4` | docs(plan): execution notes and deviations |
| `71ada8f` | refactor(security): one shared, boundary-checked health-path rule |
| `ac71b8b` | fix(security): decode before pattern matching; narrow patterns; 429 headers |
| `8611c18` | fix(security): (security pass follow-up) |
| `be318cd` | docs(security): security and audit records |
| `981bfa6` | feat(auth): RS256 signing, key rotation/JWKS, real password reset |
| `f313251` | docs(security): threat model and key management |

| `fe2a563` | feat(billing): entitlement engine, subscription model and verified payment path |
| `343b09c` | feat(trade): business management APIs — catalogue, sales, expenses, bills, reporting |
| `99e7ddb` | fix(trade): seventeen defects found by reading the stage 5 code back |
| `00f5b60` | feat(staff): employee and role endpoints, plus the permission tests they unblocked |
| `b701aee` | fix(security): rate-limit buckets keyed on what the caller cannot choose; HS256 window closed by default — both found by attacking the running server, each mutation-verified |
| `a720794` | docs(status): stage 5b results, the six attack findings, and the branch gap left open |
| `8eb5748` | docs(status): the live infiltration pass, how the harness was wrong 14 times before it was right, and the two fixes it forced |
| `41211da` | fix(backend): branch-bound data scoped to the caller's branch (F3), derived signals no longer writable by clients (F4), shared rate-limit window (F5), OAuth 500→503 (F6), reset token no longer echoed outside local environments (F7), and the production-only guards finally under test — 29 new tests, all ten fix mutations caught |

## Stage 5 defect pass

After the trade module was green, it was read back line by line and every suspicion was
tested against the running app before being called a bug. 17 were real — every one
of them reproduced against the live endpoints first, and all 17 now have a named test in
`tests/test_trade_defects.py` (19 tests: one per defect, plus the two checks that belong at the
pattern builder and the query-count level rather than at the HTTP edge).

| Defect | What a trader would have seen | Fix |
| --- | --- | --- |
| Stock checked per line, not per product | The same item keyed twice (4 + 4 against 5 on hand) sold, and the count went to **−3** | demand is summed across the basket; the refusal says "8.0 requested across these lines" |
| `branch_id` on a bill never resolved | Stock of **another business's branch** could be increased by your supplier bill (the id went straight from the body into the movement) | `resolve_branch` like every other route → 404 |
| `branch_id` on an expense never validated | SQLite stored an arbitrary string; Postgres raised `IntegrityError` → **500** from a form field | resolved → 404 |
| `POST /bills` did not catch the idempotency collision | A phone retrying a dropped upload got a **500** and no bill number — the exact case `client_reference` exists for | 409 carrying the existing `bill_id`, matching sales and expenses |
| Both constraints blamed the basket | A receipt-number race answered "This sale was already recorded" with `sale_id: null`, sending the trader hunting for an invoice that was never written | the two constraints are distinguished; a numbering race says so |
| Bill lines truncated with `int()` | 1.5 × ₦5,000.01 booked as 750,001 on the bill and 750,002 on the invoice for the same goods | one shared rounding function for money, and the ±1 kobo fudge removed |
| Bill lines reconciled only when they restocked | A plain bill could state any total against any lines | reconciled whenever lines are supplied |
| Bill `receive_into_stock` on a service line | Phantom stock on a product declared untracked, while `/stock/receive` refused the same thing | refused with the same 422 |
| `top_products` ignored discounts | The per-product table summed to **more than** `revenue_minor` on the same screen | the discount is shared pro rata, so the breakdown adds up |
| `average_sale_minor` used `int()` | Every "average basket" figure read slightly low | half-up rounding |
| `max()` on a string column for document numbers | The **millionth** invoice of a busy shop would have failed forever: `-999999` sorts above `-1000000`, so the number re-collided on every retry and then 503'd | ordered by length then value, and a collision walks the number up |
| Weighted-average cost blended against one branch's stock | A delivery into a second, empty branch **replaced** the product's cost instead of averaging with head office | averaged business-wide, because the column is product-level |
| `avg_cost_minor` ignored a corrected stated cost | Editing the cost of an out-of-stock item left COGS on the old figure, so gross profit overstates | follows the stated cost while nothing is on hand |
| `/debts` ran a query per customer, supplier and invoice | One call with 12 invoices measured **38 SELECTs**; the report degrades as the shop grows — worst for the trader who needs it | grouped SQL; the test asserts the count is the same at 4 and 16 invoices |
| A void wrote the stock reversal before checking the money | The refusal relied on the session being rolled back to undo it | the money check happens before any row is written; the test proves the trail is untouched after a refusal |
| `{"name": null}` on PATCH | 500 from a NOT NULL column (and a customer edit blamed a duplicate phone) | 422 "needs a name; use deactivate instead" |
| Unescaped `LIKE` patterns in search | Searching "100%" matched "1000 bags of cement" | `%`, `_` and the escape character are escaped; tested directly and over HTTP |

Nothing here was found by a test that was already written — the original 40 trade tests
passed with all of these present, which is the point of the pass.

## Stage 5b — employees, roles, and the tests that needed them

`00f5b60`. Stage 5 was marked "code done except employee/role endpoints", and that exception
mattered more than it sounded: it was the reason the permission tests were weak. This section
records what was found when the endpoints were built, because two of the six findings were
invisible to the suite that was already passing.

| Finding | How it showed up | Fix |
| --- | --- | --- |
| No employee or role surface existed | `businesses/router.py` had business CRUD, onboarding and branches only — roles could be created by nothing except `create_business()` or a test writing rows | `app/modules/businesses/staff.py` + 10 operations: list/add/get/patch staff, deactivate/restore, list/create/update/delete roles |
| Built-in roles were mutable | `tests/trade_support.add_member()` reused the role named `Cashier` and **overwrote its permissions**, because `roles` is unique on `(business_id, name)`. Two tests did this, so the "cashier cannot read the books" cases were asserting against a role the test had just edited — green either way, proving nothing | `is_system` rows refuse rename, re-permission and deletion (409, with the reason). The helper now raises instead of rewriting; the two tests use a custom role or the shipped one, unchanged assertions |
| `list_roles` would 500 in production | Membership counts were computed with a LEFT JOIN + `GROUP BY roles.permissions`. **Runs on SQLite, fails on Postgres**: `json` has no equality operator so it cannot be a grouping key — `could not identify an equality operator for type json` | Correlated scalar subqueries in one statement (`held_now` / `held_ever`). Locked by `tests/test_staff_postgres.py`: verified to fail when the join form is put back, while the SQLite suite stays green |
| Money records never said who made them | `created_by` / `actor_id` were written on every sale, expense, bill and movement, and returned by no response model — "who sold this?" had no answer over HTTP | Exposed on `SaleOut`, `ExpenseOut`, `BillOut`, `MovementOut`. Plain columns, so no join, no extra query, and the `/debts` query-count bound is untouched |
| The generic PATCH field routed around the reason guard | `PATCH /employees/{id} {"is_active": false}` performs the same change the guarded `/deactivate` route does, but has no reason field | Deactivation through PATCH is refused (422) with a pointer to the route that records why; restoring stays allowed |
| An audit row pointed at nothing | `employee.add` stored `entity_id="pending"`: a new membership has no id until flush, and `write_audit` evaluates its argument before it runs | Explicit `flush()` before the audit call. The test asserting `entity_id == membership_id` fails when the flush is removed |

Each of the last four was checked by **reverting the fix and re-running the test**, not by
reading the diff: escalation check off → `test_a_manager_cannot_grant_permissions_they_do_not_hold`
fails; built-in immutability off → `test_owner_role_holds_every_permission_and_cannot_be_diluted`
fails; owner-deactivation guard off → `test_the_owner_cannot_be_demoted_or_removed` fails; join+group
back → the Postgres test fails and the SQLite suite does not.

The rules the endpoints enforce, with the reason each exists (all four are in the module
docstring too):

- **Grant only what you hold.** `_assert_no_escalation` runs on role creation, role editing
  *and* role assignment — an existing over-privileged role is as good a ladder as a new one.
  Without it, `roles:manage` is a skeleton key: add `financials:read` to your own role, read
  the P&L you were hired to be kept from, hand that role to a friend.
- **System roles are immutable.** Owner and Cashier are the shape every business starts with.
  A manager who could re-permission Cashier could demote (or widen) every cashier at once.
- **Ownership is a column on the membership, never a role.** No route here writes `is_owner`,
  so role editing cannot mint an owner and an owner cannot be demoted, deactivated or removed
  through the API — the refusal names the reason instead of pretending it is supported.
- **People are deactivated, not deleted.** Invoices, payments and stock movements point at
  them; `audit_events.actor_label` snapshots the name at the time of the action.

Also new: `employees:read` and `roles:manage` in `ALL_PERMISSIONS` (18 keys), so seeing the
staff list is separable from editing it; and alembic `20261215_06`, which backfills those two
keys into existing built-in Owner rows so `GET /roles` stops understating an owner's access.
That migration duplicates the registry rather than importing it — a migration has to mean the
same thing in five years — and `test_owner_backfill_matches_the_live_registry` fails if the two
lists drift apart. It leaves hand-edited rows, the Cashier role, and non-system roles that
happen to be called "Owner" untouched, which the roundtrip test seeds and asserts.

## Stage 5c — attacking the running server (`b701aee`)

Until this pass, every security claim in these docs came from in-process tests using the ASGI
transport. This pass ran the real thing — `uvicorn app.main:app` on `0.0.0.0:8000`, SQLite at
`tf_live.db`, the dev RS256 keyset, and a throwaway SMS webhook on `:8099` so the harness can
read an OTP the way a phone would — and drove it over a real socket. The surface was taken from
the running app's own `/openapi.json`: **78 operations across 63 paths**.

Two findings were real enough to fix, and both were fixed in `b701aee`.

| Finding | Evidence on the live server | Status |
| --- | --- | --- |
| **F1 — the rate limiter's bucket key was chosen by the attacker.** `get_client_identifier()` mixed `sha256(User-Agent)` into the key, so the 100 req/60 s budget was per header value, not per client. | 130 requests, fixed UA → **30 throttled**; 130 requests, fresh UA each → **0 throttled**. Consequence: credential stuffing, OTP flood and registration abuse were effectively unlimited. | fixed: key is now the verified token subject, or the observed origin; `X-Forwarded-For` only under `TRUST_PROXY_HEADERS` (off). After: rotating-UA → **30/130 throttled**, and 12 rotating-UA login guesses throttled from the 6th. |
| **F2 — the HS256 migration window shipped open.** `JWT_ALLOW_HS256_LEGACY` defaulted to `true` and that branch verifies against `SECRET_KEY`, whose value is committed to this repo. | Re-signing claims with the repo secret returned **200**. It is *not* blanket impersonation: a forged `sub` with an invented or foreign `sid` is refused (`401 Session has been revoked or does not exist.`), because `sid` is bound to its user. What it does buy is a second signing key that survives RS256 rotation, usable forever against any session row an attacker obtains. | fixed: default `false`; production refuses to boot with it on; outside local environments HS256 is refused while `SECRET_KEY` is the repo default. After: HS256 with the repo secret → **401**. |

IP-only keying would have been the obvious fix for F1 and the wrong one: traders reach us
through carrier-grade NAT, so one exit address can be a whole market. Signed-in traffic is
therefore bounded per account at the normal budget, with the shared-origin bucket widened by
`RATE_LIMIT_SHARED_ORIGIN_FACTOR` (5) — verified on the wire: with the origin budget exhausted,
a signed-in request still returned **200**.

What held, measured rather than assumed:

| Control | Probe | Result |
| --- | --- | --- |
| Tenant isolation | 31 authenticated probes of tenant A's business with tenant B's session — read, PATCH, void A's sale, pay into A's bill, hire B into A, rewrite/delete A's Cashier, add branch to A | **0 / 31 leaked**; every answer `404`; afterwards A's name unchanged, `planted_products=[]`, `sale_voided=None` |
| Foreign ids *inside* payloads | product/supplier/role/branch ids belonging to another tenant | refused |
| Auth | `alg=none`, tampered payload, refresh-as-access, access-as-refresh, replay after `logout-all`, unknown vs malicious `kid` | all refused; no 500 anywhere in the 78-operation sweep |
| Enumeration | unknown account vs wrong password; `+234803…` vs `0803…`; email case | identical answers; phone normalised to one account (`409`); email folded |
| Mass assignment | `PATCH /businesses/{id}` with `is_active`, `verification_status`, `owner_id`, `seller_code`, `id`, `created_at`, `currency`, `timezone`, compared stored-before vs stored-after | the first six **held**; `currency` and `timezone` do change — both are in `BusinessUpdate` deliberately, though a timezone edit silently moves every report boundary |
| RBAC / entitlements | clerk listing roles, widening its own role, `financials:read` via `roles:manage`, built-in role rewrite, owner deactivation without reason, admin-only billing, plan override | `403` / refused; built-in roles immutable; subset rule holds |
| Webhooks | forged, mis-signed, unsigned | refused (`503` when no provider is configured) |
| Money invariants | negative qty, absurd amount, oversell, `client_reference` replay, 12 concurrent sales against 5 units | `422`/`409`; `409` on replay; 5 created, on-hand never negative |
| Input abuse | `%`/`_%` wildcards, SQL-shaped search, null name, 100k-char name, reversed date range, `limit=-1`, `limit=1e9` | all refused; every protected operation answers `401`/`404` **before** validating input |

**How this pass was wrong first, recorded because it matters.** The initial run reported 18
"breaches"; 14 were the harness's fault, and trusting them would have produced a fix for
nothing: (1) a helper used raw `httpx` without the `Authorization` header, so an authenticated
sweep was measuring anonymous 401s; (2) the cross-tenant target list pointed tenant B at **B's
own** business, so B read its own data and the script still called it a breach; (3) a
mass-assignment check that printed only the HTTP status, where `404; stored is_active=1` means
*held*, not breached — the correct check compares stored-before with stored-after; (4) every
login was `422` because the field is `phone_or_email`, not `identifier`, which silently
invalidated the throttle and enumeration results. The pass was rewritten and re-run until the
numbers came from probes that could actually fail.

**Still open from this pass.** F3 (branch scoping) and F4 (client-erasable derived onboarding
signals) are recorded under "Named gaps"; neither was fixed here. The attack scripts live
outside the repository — `/home/user/infil*.py`, `verify_fixes.py` and their reports — so
nothing unreviewed was committed, which also means none of this runs in CI yet.

---

## Stage 5d — closing F3–F7, and pinning the guards nobody could test (`41211da`)

Five defects plus one class of untested guard. Each was reproduced against the running server
first, then fixed, then verified three ways: a unit test that fails before the fix and passes
after, a probe against a live `uvicorn` process, and a mutation of the fix to confirm the test
can actually fail.

| Item | Before, measured | After, measured on the wire | Test |
| --- | --- | --- | --- |
| **F3 — no branch scoping** | Cashier pinned to stall A sold against stall B → `201`; `GET /sales?branch_id=B` → `200` | `POST /sales` with `branch_id=B` → **403**; same call with the param omitted → `201` landing on **A**; `GET /sales?branch_id=B`, `/dashboard?branch_id=B`, `/stock/movements?branch_id=B` → **403**; A read of B's sale id → **404**; owner reads the same id → `200`; `GET /branches` → only A; `GET /employees` → only A; expense list excludes B's row while the owner's still holds both; dashboard `units_sold` A=2.0 vs owner=7.0 | `tests/test_branch_scoping.py` (12) |
| **F4 — client-erasable derived signals** | `PATCH` all three `false` on a business with a hired cashier and 2 branches → `(0,0,0)` | `PATCH has_employees / employees_have_phones / has_multiple_branches` → **422** each naming the field, rows untouched; control `PATCH description` → `200`; `POST /businesses` with the flags still `201` | `tests/test_staff.py` +5 |
| **F5 — per-process rate-limit window** | first 429 at request **154** on a 2-worker instance vs **101** on one | `RedisGlobalWindow` behind `get_window_limiter()`: with `REDIS_URL` set the middleware consults it; two limiter instances share one budget against a single fakeredis server (2/1/0 then `429`) | `tests/test_rate_limit.py` +4 |
| **F6 — OAuth 500** | `POST /auth/oauth/login` → **500** (and it tripped the alert threshold during 5c) | → **503** `Google sign-in is not configured on this deployment.` on both the dev box and a real `APP_ENV=production` process; a short `id_token` is still a `422`, never a 5xx | `tests/test_environment_guards.py` |
| **F7 — reset token echoed outside production** | staging returned `reset_token` in the response body | `reset_token` is returned only when `APP_ENV` ∈ `LOCAL_ENVIRONMENTS` (`development`, `local`, `test`). Production process: `202 … "reset_token": null`; staging process: also `null`; development control: a real token | same file |
| **Unpinned production guards** | no test booted the app as production, so "docs are off in prod" was a claim with nothing behind it | real production process: `/docs`, `/redoc`, `/openapi.json` → **404** (development control → `200`), HSTS `max-age=31536000; includeSubDomains` and CSP present (development: absent); boot refused with an empty `SECRET_KEY`, refused with the checked-in dev default, refused with `JWT_ALLOW_HS256_LEGACY=true` | same file (8) |

**F2 re-proved against a live process, non-vacuously.** An HS256 token re-signed with the
production process's *own* `SECRET_KEY`, carrying that user's real `sub` **and a live `sid`**,
returns `401 Invalid or expired access token.` (a forged `sid` would 401 for the wrong reason,
so the session has to be genuine). The same attack against the development box, signed with the
secret committed to this repo and a live dev session, is also `401`.

**Two of my own expectations in this pass were wrong, and saying which is the point:**

1. The first branch-scoping probe hired the pinned member into the built-in **Cashier** role,
   which deliberately lacks `expenses:manage`, `employees:read` and `reports:read`. Those three
   endpoints answered `403 Missing required permission` — a *correct* answer that made my
   scoping assertions vacuous. Re-hired into a custom role holding 17 of the 18 permissions — everything but
   `roles:manage`, which is what `tests/test_branch_scoping.py` uses — the same assertions became real
   ones and passed.
2. I probed the docs surface and HSTS expecting them to be hardened in **staging**, and reported
   five "failures". They are not defects: `main.py:105-107` and `security_middleware.py:211` key
   those guards to `APP_ENV == "production"` specifically, while the reset-token gate uses the
   stricter `LOCAL_ENVIRONMENTS` rule. Staging serving `/openapi.json` is a boundary the code
   chooses. It is worth a decision before any real staging environment holds plausible data —
   recorded under Named gaps rather than changed unilaterally.

Also corrected during this pass: `isinstance(units_sold, int)` failed on a value the API returns
as a float (`2.0 < 7.0` was *passing* the actual property); an `id_token` of `"junk"` was
rejected by `min_length=10` at validation, which had the probe testing Pydantic instead of the
OAuth path; three runs of the auth section returned `429` because I re-barraged the same limiter
window inside 60 s; and the production-boot probe crashed at import on `sqlite://` instead of
`sqlite+aiosqlite://`, which never reached the guard at all.

**Mutation check.** `python3 /home/user/mutation_check2.py` reverted each fix in place — pin
ignored, sale loader unfiltered, sales list unscoped, dashboard unscoped, branch list
unconfined, hire ignoring the pin, derived signals writable again, middleware back on the
process-local store, OAuth at 500, reset token echoed again — and **10/10 were CAUGHT** by the
suite; all ten source anchors verified restored afterwards, and the suite still green on both
engines after the run. The unused `guard_branch()` helper added mid-pass was removed rather than
shipped as dead code (grep: zero call sites).

---

## Named gaps this stage did not close

- **Branch scoping does not exist.** *(closed by `41211da` — kept here as the record of what was
  broken; see Stage 5d for the after-state)*
  `business_memberships.branch_id` is stored and returned,
  and nothing reads it for enforcement: `grep -rn "\.membership\b" app/modules/` returns one
  hit, the `is_owner` check in `staff.py`. `resolve_branch()` validates that a branch belongs to
  the *business*, never to the caller. So an employee pinned to one stall can still write against
  another in the same business, and `GET /sales?branch_id=` returns any branch's records. The
  field is therefore honest only as assignment metadata, and the staff endpoints should not be
  read as having implemented per-branch permissions.
  **Measured live (`b701aee` era, `infil3.py`):** a Cashier pinned to Main Branch sold against a
  second stall → `201` with `branch_id` of the *other* branch; `GET /sales?branch_id=<other>` →
  `200`, 1 row; `GET /stock/movements?branch_id=<other>` → `200`, 2 rows. The one thing that did
  hold is stock receiving into another branch (`403`). So this was a cross-branch **write of
  money records**, not merely a read problem, and it was the worst remaining gap in the backend.
- **No invitations.** `POST /employees` needs an existing account and says so in the 404
  ("Ask them to register first — invitations are not supported yet").
- **No ownership transfer, and no way to remove an owner.** Deliberate: `roles.role_id` is
  `RESTRICT`, so deleting the owner's row would strand the business rather than hand it over.
- `employees_have_phones` is now set to `true` by inference when the first hired person has a
  phone number, which overwrites a "no" the owner gave in the survey with a fact about the
  staff they then hired. Defensible, but it is a silent change of meaning for that column.
- **F4 — a client can erase what the server observed.** *(closed by `41211da`: `BusinessUpdate`
  now rejects the three fields; the create path still accepts them as declared intent — see
  Stage 5d)*
  `has_employees`, `employees_have_phones`
  and `has_multiple_branches` are derived from real events (`staff.py:305-308`,
  `service.py:162-163`) but `BusinessUpdate` also accepts all three, so they can be overwritten
  from either direction. Proven live: hire a cashier → `(1,1,0)`, add a branch → `(1,1,1)`, then
  `PATCH` all three `false` → `(0,0,0)` while the cashier membership and the second branch are
  still in the database. The signal does not self-heal: adding a *third* branch set
  `has_multiple_branches` back to 1 but `has_employees` stayed 0 with a Cashier employed.
  Nothing authorises on these columns today (grep finds no consumer outside the businesses
  module), so this is a data-integrity and future-footgun defect, not a privilege escalation —
  and the frontend pull `3da954b` started sending them again from the onboarding form, which is
  how it surfaced. Fix direction: make them server-derived-only in the update path (accept them
  on create as declared intent, refuse on patch, and re-derive on read).

- **What F5 actually closed is narrower than "the limiter is now shared".** Only the request
  window moved to Redis (`RedisGlobalWindow`, reached through `get_window_limiter()` when
  `REDIS_URL` is set). The `ip_blocker` failed-attempt tracker is still an in-process dict keyed
  by IP (`security_middleware.py:536-545`, `self._failed_attempts`), so a 4-worker deployment
  still tolerates 4× the intended bad-password count before an address is blocked. This sandbox
  has no Redis, so the shared window is proven against `fakeredis` (two instances, one budget)
  and not against a real server — the round-trip latency and the `REDIS_URL`-unreachable failure
  mode are unmeasured.
- **Branch scoping is enforced but not published.** `ExpenseOut` carries no `branch_id`, so a
  pinned client can no longer *read* another branch's expenses but still cannot tell which branch
  a returned expense belongs to. The scoping is proven through the dashboard and the exclusion of
  foreign rows instead. Adding the field to `ExpenseOut` is additive and non-breaking; it was not
  done here because it changes a published response shape.
- **Some surfaces are business-wide by decision, not by oversight.** `supplier_bills`,
  `customers`, `suppliers` and the product catalogue have no `branch_id` column, so they stay
  visible to every member with the matching permission. `dashboard.summarize()` therefore does
  not scope supplier bills. If a trader needs per-branch payables, that is a migration, not a
  filter.
- **Production-mode hardening is keyed to `APP_ENV == "production"`, so staging is not covered.**
  A live staging process still serves `/docs`, `/redoc` and `/openapi.json` and sends no HSTS or
  CSP (measured on `:8011`). The reset-token gate is the stricter one — `LOCAL_ENVIRONMENTS` — so
  staging already behaves like production there. Whether staging should also lose the API
  explorer is a deployment decision, recorded rather than made here.
- **No email provider means no usable password reset in production.** Measured on the live
  production process: `POST /auth/password/reset` with `identifier_type=email` returns `202` and
  logs *"password reset requested for user … but no email provider is configured; the token is
  stored and will expire unused"* (`auth/service.py:578-581`). The response is enumeration-safe
  and the code is correct; the deployment simply cannot deliver the token until an email provider
  is configured, and nothing surfaces that to the operator except the log.

## Test inventory — 243 collected

| File | Tests | Nature |
| --- | --- | --- |
| `test_auth.py` | 9 | **pre-existing**; 2 assertions changed this stage (see below) |
| `test_phone_linking.py` | 8 | **pre-existing**; scope string + 1 verify step changed this stage |
| `test_rate_limit.py` | 7 | 3 **pre-existing**, unmodified; **+4 in `41211da`** for the shared window — two limiter instances spend one budget on a single fakeredis server, the `X-RateLimit-*` headers survive the store swap, the store follows `REDIS_URL`, and the middleware consults the factory rather than the process dict |
| `test_businesses_isolation.py` | 1 | **pre-existing**; helper completes the OTP step this stage |
| `test_service_registry.py` | 3 | new (task 2) |
| `test_service_channel.py` | 2 | new (task 3) |
| `test_service_health.py` | 15 | new (task 4) |
| `test_service_schemas_migration.py` | 6 | new (task 5), 2 added by `00f5b60` (the Owner-role backfill: registry-match guard + a seeded-database roundtrip); 2 need a live Postgres |
| `test_staff.py` | 24 | new (`00f5b60`), **+5 in `41211da`** so a derived signal cannot be un-set through the PATCH path (one case per field, rows verified untouched, ordinary PATCH still 200, create still 201): built-in roles immutable, owner role = registry, hire/validate/reinstate, real cashier gating, immediate role effect, deactivate keeps history, owner cannot be demoted, escalation refused, unknown keys refused, deletion guards, outsider 404s, migration roundtrip |
| `test_staff_postgres.py` | 1 | new (`00f5b60`): the staff queries against a migrated Postgres 18.6 schema — skipped without `TF_TEST_PG_ADMIN_URL` |
| `test_security_middleware.py` | 35 | new (security pass): blocked vs. allowed corpus, throttled-response headers, regression guard vs. the old pattern list; **+6 in `b701aee`** for the limiter key — header rotation buys nothing, `X-Forwarded-For` untrusted by default and honoured when opted in, principal taken only from a verified token, per-account isolation, anonymous origin budget |
| `test_auth_keys.py` | 24 | new (auth stage): RS256 + kid, JWKS has no private material, algorithm-confusion forgery, `alg:none`, unknown kid, rotation, revocation, HS256 window on/off, prod refuses to boot, tampered payload; **+6 in `b701aee`** — window closed by default, repo `SECRET_KEY` cannot authorise HS256 outside local, local still works, a rotated secret still opens the hatch, production refuses to boot with the window open, and the `.env` examples are pinned to `false` |
| `test_password_reset.py` | 9 | new (auth stage): full reset flow, single use, attempt burn, sessions revoked, hashed at rest, token unusable for API access |
| `test_trade_catalogue.py` | 9 | new (stage 5): derived on-hand, weighted-average cost, count-based adjustment, negative-stock refusal, untracked products, duplicate SKU, cross-tenant id, permission gate |
| `test_trade_sales.py` | 15 | new (stage 5): price/cost snapshotting, partial → settled, overpayment refusal with nothing half-written, refund caps, void restores stock exactly, idempotent retry, no-edit route probe, audit trail, unverified tier |
| `test_trade_reporting.py` | 16 | new (stage 5): a hand-computed month for every dashboard figure, Lagos day boundaries, reversed-range refusal, debts, purchases ≠ expenses, cashier vs owner gating, tenancy |
| `test_trade_defects.py` | 19 | new (stage 5 defect pass): the 17 rows above, one test each |
| `test_service_schemas_migration.py` | 4 | five assertion sites updated across three tests this stage: expected head `20261215_05`, the trade table set enumerated by name, `public_tables == 23`, `fks == 52`; the eight baseline FKs are still pinned separately so a dropped one cannot hide inside a larger total |
| `test_branch_scoping.py` | 12 | new (`41211da`): one staging fixture — owner + HQ + stall + two members on the same role, one pinned, one free — then the pin honoured or refused on sales create/list/by-id, stock movements, expenses, dashboard, branch list, staff list, hire and move; the unpinned member is the control that keeps every assertion from being a permission artefact |
| `test_environment_guards.py` | 8 | new (`41211da`): the guards that only exist when `APP_ENV` is not local — OAuth 503, reset token not echoed, `create_app()` publishes no `/docs`/`/redoc`/`/openapi.json` in production, HSTS and CSP present in production and absent in development, SMS fail-closed, and the checked-in dev secret refused at boot |
| `test_entitlements.py` | 20 | new (eligibility stage): the brief's ten mandatory cases plus override/deny-all precedence, admin-only surfaces, self-grant refusal, unsigned, mis-signed, replayed and cross-account payment callbacks, plan-carried full access, expiry and cancellation, inactive account, phone-change recalculation + audit + rate cap, provider-absent 503, empty free-feature set |

**79 stage-5 tests** are new (9 + 15 + 16 + 19 + 19 + 1), counting `00f5b60`; no pre-existing
test was deleted to make room for them. The suite grew 100 → 120 → 180 → 202 → 214 → **243** across the
session (12 in `b701aee`, 29 in `41211da`), and the two skips are the opt-in Postgres tier.
One **vacuous** test written earlier in this stage (`test_dashboard_period_is_lagos_days`,
whose body was `x = (...) if False else None`) was removed and replaced by a real
`test_dashboard_days_are_lagos_days` that asserts a 00:30 Lagos sale lands on the 14th and
not the 13th. A stub that passes without asserting is worse than no test, so it is recorded
here rather than quietly deleted.

**Baseline was 21 tests** (9 + 8 + 3 + 1), matching the plan's expectation. Those 21
were never edited to accommodate the security or RS256 stages.

They **were** edited in the eligibility stage, deliberately and with your approval: the
old expectations encoded the behaviour G1 called a vulnerability (`register` →
`access_tier == "full"` with no OTP challenge, scope string `link_phone_only`). Four
assertion sites changed, in three files:

| File | Change | Why it is legitimate rather than a green-making edit |
| --- | --- | --- |
| `test_auth.py` | `_register` now completes the OTP step (new `verified=True` default, `verified=False` available); asserts `is_phone_verified is True` before `access_tier == "full"` | The rule being asserted changed: full access follows a *verified* number. A registration-only assertion would now be asserting the vulnerability |
| `test_auth.py` | `test_non_nigerian_number_is_limited` additionally asserts the account is verified **and** still limited | Strengthens the test: it now proves a verified foreign number is limited, not merely an unverified one |
| `test_phone_linking.py` | restricted-scope expectation `link_phone_only` → `verify_phone_or_subscribe`; one test verifies before creating a business | The scope now covers two restriction reasons (unverified, or outside the free region); the business creation needs an entitled session |
| `test_businesses_isolation.py` | `_register` helper verifies the phone before the tenant creates a business | The test's subject is cross-tenant isolation, which is unchanged and still asserted at 404/403; only the setup had to follow the new onboarding rule |

No test was deleted, skipped, or weakened. 21 → 21 pre-existing tests still run; total
went 100 → 120.

```
$ cd backend && python -m pytest -q
100 passed, 1 skipped in 20.39s        # no Postgres: the opt-in tier skips

$ TF_TEST_PG_ADMIN_URL=postgresql+psycopg://tf@127.0.0.1:55432/postgres python -m pytest -q
101 passed in 19.88s                   # with a throwaway local Postgres 18.6
```

## Engine-separated results (as required)

| Engine | Command | Result |
| --- | --- | --- |
| SQLite (dev/CI default) | `python -m pytest -q` | **241 passed, 2 skipped** (146.87s) — as of `41211da`, re-confirmed after removing the unused `guard_branch()` helper (149.51s). Before it: **212 passed, 2 skipped** (111.53s) — as of `b701aee`. Before it: 200 passed + 2 skipped (120s) at `00f5b60`, and 179 passed + 1 skipped in stage 5's defect pass |
| PostgreSQL 18.6 (local, throwaway) | `DATABASE_URL=postgresql+psycopg://tf@127.0.0.1:55432/tf_infil TF_TEST_PG_ADMIN_URL=postgresql+psycopg://tf@127.0.0.1:55432/tf_infil python -m pytest -q` on a freshly created `tf_infil` | **243 passed, 0 skipped** (150.44s) — as of `41211da`. Before it: **214 passed, 0 skipped** (111.96s) — as of `b701aee`. Before it: 202 passed, 0 skipped (123s) at `00f5b60`, 180 passed in the defect pass |
| Migrations on Postgres (as of the eligibility stage) | `alembic upgrade head` on a fresh `tf_ent` DB | 4 revisions applied; `schemas=5 public_tables=13 fks=15 head=20261215_04`; the six entitlement tables present (`plans` 11 cols … `eligibility_audit_logs` 7). Superseded for the current head by the trade-migration row below |
| Migration rollback on Postgres | `alembic downgrade 20261215_03` → `upgrade head` **with a pre-existing user row** | tables and `users.is_admin` dropped then recreated; the seed row survived and came back with `is_admin = false` (server default) |
| Staff migration on Postgres (`00f5b60`) | fresh `tf_staff` DB, `alembic upgrade head` | 6 revisions; `head = 20261215_06`; data-only revision applies cleanly and `GET /roles` reports 18 permissions for Owner |
| Trade migration on Postgres (as of `343b09c`) | fresh `tf_trade` DB, `alembic upgrade head` | `schemas=5 app_tables=23 fks=52 head=20261215_05 tables_in_schemas=0`; money columns are `bigint`, quantities `numeric(14,3)`, timestamps `timestamptz`; enum columns are `varchar` (no native Postgres enum, so no type-change migration later) |
| Trade migration is reversible with data present | insert user/business/branch/products/movement, `downgrade 20261215_04`, `upgrade head` | 23 → 12 → 23 tables; `users` and `businesses` rows survived both directions (1/1); trade rows are gone by definition — the tables they lived in were dropped |
| No accidental FK loss | baseline-only FK count on the migrated DB | still exactly 8, asserted in-test |
| Defect pass proof | each suspicion was reproduced against the running app before being fixed (`probe_bugs.py`, since removed — the findings survive as `test_trade_defects.py`) | 17 confirmed bugs, each failing before its fix and passing after; e.g. the duplicate-line sale returned **201 with on_hand −3.0**, and `/debts` with 12 invoices issued **38 SELECTs** |
| Route surface | `create_app()` + `/openapi.json` | **78 operations on 63 paths** (was 68 on 57). 34 of the paths are business-scoped and carry 48 operations: 38 trade + the **10 staff operations** on 6 paths added by `00f5b60`; `docs/API_DOCUMENTATION.md` tables are generated from this and a test fails if they drift |
| Stock cannot go negative | receive 4 yams, sell 6 | `409` whose detail names the available quantity (`4.0`); afterwards `count(Sale) == 0` and `count(StockMovement) == 1` — the receipt only, nothing half-written |
| A stock count cannot push below zero | 3 garri on hand, adjust by −5 | `409`, detail contains `below zero` |
| Payment state is derived | invoice total 400,000, pay 150,000, then 250,000 | after the first: `received_minor` 150,000, `balance_minor` 250,000, `status` `partial`; after the second: `settled`, `balance_minor` 0, payment rows `[150000, 250000]`. No request ever set `status` |
| Overpayment is refused, not banked as credit | 100,000 sale, `POST /payments` with 250,000 | `422` whose detail says it `overpays`; then `count(SalePayment) == 0` — the refusal wrote nothing |
| The customer balance is arithmetic, not a second ledger | the hand-built month: two invoices, one payment | `receivables_minor == (12,900,000 + 150,000) − 5,000,000` |
| Void restores stock precisely | receive 6 flour, sell 2 paid 360,000, void with `payment_handling=issue_refund` | `refunds_written == 1`, `stock_restored == [2.0]`, product `on_hand` back to `6.0`, payment rows `[360000, -360000]` both kept, `received_minor == 0`; a void without the refund flag is refused 422 first, and voiding twice is 409 |
| Offline retry cannot duplicate | same `client_reference` twice | second call `409` carrying the first `sale_id`; totals in DB: 1 sale, 2 movements |
| Invoices are immutable | every `PATCH`/`PUT`/`DELETE` combination probed against `/sales/{id}`, its payments, movements and products | each probe lands on 405, 404 or 400 — no mutating route exists; the only correction paths are refund, void and stock-adjust, and voiding needs `sales:delete` |
| Purchases are not expenses | ₦1,500,000 supplier bill, ₦500,000 paid, 5 bags of garri received into stock the same month | `expenses_minor` is 850,000 (transport + rent only — the bill is absent), `cash_paid_out_minor` 750,000 (transport 250,000 + bill payment 500,000), `payables_minor` 1,000,000, and `cogs_minor` is 2×3,800,000 + 3×900,000 from sold units only, so the purchase did not enter cost of sales |
| Accrual and cash are separate | record ₦600,000 rent unpaid, then `POST /expenses/{id}/pay` | before: `expenses_minor` 600,000, `cash_paid_out_minor` 0; after: `expenses_minor` still 600,000, `cash_paid_out_minor` 600,000, `cash_flow_minor` −600,000 |
| Lagos day boundaries | sale at `2026-12-14T00:30+01:00` | stored `2026-12-13T23:30Z`; the 14th's report contains it (60,000), the 13th's does not |
| Reversed report range | `date_from=2026-12-20&date_to=2026-12-01` | `422` "date_from … is after date_to" — previously `200` with all-zero figures |
| Cashier cannot reach the P&L | second verified user added with `sales:create`, `sales:read`, `inventory:read` only | `POST /sales` → 201 and `GET /sales` → 200 (1 row); `GET /dashboard`, `/debts`, `/audit-events`, `/expenses` → 403 each naming `financials:read`; `POST /expenses` → 403 naming `expenses:manage`; the owner's dashboard then reports `revenue_minor == 4500000` |
| Reads are gated too | user with `sales:create` only | `GET /products` → 403 naming `inventory:read` — the check is not write-only |
| Unverified account is refused | register (no OTP) → `POST /businesses` → `GET /businesses/{id}/sales` | both `403`, and the trade route's detail carries `tier: "limited"` — entitlement is evaluated before tenancy, so an unverified caller is not redirected into a 404 leak |
| Deployment integration | — | **not run**: nothing is deployed, no compose/gateway exists. Not claimed |

## Verification matrix

Every row below was executed; the result column is the literal outcome.

| Requirement | How it was verified | Result |
| --- | --- | --- |
| Existing auth still works | `POST /auth/register` → `GET /auth/me` on a migrated SQLite DB | `201` then `200`, `full_name` returned |
| Existing login still works | `POST /auth/login` with `phone_or_email` = email | `200` → `access_token`, `refresh_token`, `session_id`, `access_scope`, `token_type`, `user` |
| Phone login still works | same endpoint with `+2348031112223` | `200` |
| Bad credentials stay generic | wrong password on a real business name | `401 Invalid credentials.` |
| Refresh rejects junk | `POST /auth/refresh` with `refresh_token="x"` | `422` (validation), never a 500 |
| Onboarding still works | `POST /businesses` → `GET /businesses` → `POST /businesses/{id}/branches` | `201`, `200` (count 1), `201` |
| Business-name login (the cross-module join) | `POST /auth/login` with `identifier_type=business_name` and a real business name | `200` — the `join(Business, …)` path in `auth/service.py` is intact and was not rerouted |
| Tenant isolation | second owner reads another business's id | `404 Business not found.` |
| SQLite dev/test still functional | full suite on `sqlite+aiosqlite:///:memory:`; `alembic upgrade head` on a clean file | 44 passed; tables `users, user_sessions, businesses, branches, roles, business_memberships` + `alembic_version` |
| Postgres schema migration works | fresh `tf_final` database on a local Postgres 18.6, `alembic upgrade head` | `schemas: analytics, auth, biz, comm, market` · `tables in public: 7, tables in the 5 schemas: 0, FKs: 8, revision: 20261215_02` |
| Migration is a no-op on SQLite | same revision chain on SQLite | recorded `20261215_02`, no `CREATE SCHEMA` attempted |
| No accidental relationship change | FK dump before/after the new revision, both engines; `alembic check` | 8 FKs on SQLite, 8 on Postgres, identical set · `No new upgrade operations detected` |
| Roles script works and is idempotent | `init_roles.sql` twice against a live server | first run 0 errors; rerun → 5 × `role svc_x already exists, skipping` |
| Roles are actually restricted | login as `svc_biz` under `scram-sha-256` | `search_path=biz`; `CREATE TABLE biz.probe` ok; `CREATE TABLE comm.nope` → `permission denied for schema comm`; `SELECT public.users` → `permission denied for table users` |
| Downgrade is safe | `alembic downgrade 20261211_00` | ran; the five schemas intentionally retained (documented no-op) |
| Registry config works | env-driven URLs read through `get_routing_table()` | blank → `base_url: null`; set → value surfaces verbatim |
| Health monitoring works | live local HTTP server for one service, dead port for another | `marketplace → remote`, `analytics → unreachable`, others `colocated` |
| `/health/*` exempt, nothing else | 150 probes with a SQLi-shaped query; 130 calls to `/healthz` | health: all `200`, limiter never engaged; `/healthz`: `429` appears (not exempted) |
| Security controls still active elsewhere | 130 rapid API calls; SQLi-shaped query on an API path | `429` rate limit; `400 Suspicious request detected` |
| Throttling cannot be opted out of | 130 requests to a protected path, each with a fresh `User-Agent`, on the live server | **30 throttled** after `b701aee` (was **0/130** before it — the key mixed in a hash of that header) |
| Legacy HS256 refused on the wire | HS256 access token minted with the `SECRET_KEY` committed to this repo, sent to a live server | `401 Invalid or expired access token.` (was `200`) |
| NAT neighbours not starved | burn the shared origin budget, then send one authenticated request from the same address | `200` — the per-account bucket binds, the origin bucket is 5× |
| Cross-tenant isolation, real sockets | 31 probes of tenant A's resources with tenant B's session, including void/pay/hire/role-rewrite | 0 leaked, every answer `404`, no side effects found when A's rows were read back |
| Branch scoping on a live server | `POST /businesses/{id}/sales` as a member pinned to the stall, with and without `branch_id`; `GET` sales/dashboard/stock-movements with a foreign `branch_id`; foreign sale read by id | writes to the other branch **403**, omitted param lands on the caller's branch **201**, foreign list reads **403**, foreign row by id **404** while the owner still gets **200** |
| Derived signals on a live server | three `PATCH`es naming `has_employees` / `employees_have_phones` / `has_multiple_branches`, plus a control `PATCH description` | **422 / 422 / 422** and the control still `200` |
| Production guards on a real process | `uvicorn` booted with `APP_ENV=production` on :8012, probed over HTTP with the development box as control | `/docs`, `/redoc`, `/openapi.json` → **404** (dev: `200`); HSTS `max-age=31536000; includeSubDomains` and CSP present (dev: absent); `reset_token` → `null` (dev: a token); OAuth → `503`; HS256 forged with that process's own secret and a live `sid` → `401` |
| Production refuses an unsafe boot | `create_app()` three ways: empty `SECRET_KEY`, the checked-in dev default, `JWT_ALLOW_HS256_LEGACY=true` | `RuntimeError` each time — "SECRET_KEY must be set to a strong random value in production.", same refusal for the literal default, and the HS256-window message |
| Middleware nesting is what we think it is | read `app.user_middleware` | outermost → innermost: `GZip, CORS, timing, rate_limit, Security` — so a 429 short-circuits before security headers (verified: 429 has `Retry-After`, no `X-Content-Type-Options`) |
| XSS filter fires after decoding | `<script>alert(1)</script>`, `<iframe src=x>`, `javascript:alert(1)`, `onerror=alert(1)` as percent-encoded query values | all → `400 Suspicious request detected` (they were silently passing before the fix) |
| Legitimate filters not blocked | `?on_sale=true`, `?online=1`, `?search=ACME--co`, `?search=rice;beans`, `?search=frozen+chicken+5kg` | all reach the route (`401 Authentication required`) instead of `400` — previously `on_sale`, `online`, `ACME--co`, `rice;beans` were rejected |
| No lost SQLi coverage | old pattern list reproduced in-test and diffed over a 25-payload attack corpus | `missed == []`; `sleep(5)`, `benchmark(...)`, `information_schema`, `exec(sp_...)`, `grant select`, `alter table`, `truncate table`, `x' or '1'='1` now caught in addition |
| Throttled responses hardened | 110 rapid calls → `429` | now carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Retry-After: 60` (previously none) |
| RS256 tokens issued and verified | live `register` → decode header → `decode_token` | `alg=RS256`, `kid` matches keyset, claims round-trip |
| JWKS safe to publish | `GET /.well-known/jwks.json` | keys carry only `kty/use/alg/kid/n/e`; no `d/p/q/dp/dq/qi`; private PEMs stay on disk at mode `0600` |
| Sessions survive a cutover **if one is ever staged** | HS256 token minted "before" migration with a rotated secret and `JWT_ALLOW_HS256_LEGACY=true` | still verifies; rejected the moment the flag goes false, rejected outright in production (`create_app()` refuses to boot), and rejected outside local environments while `SECRET_KEY` is the repo default |
| Key rotation is safe | `scripts/jwt_keys.py rotate` then verify an old token | old kid still trusted, new kid signs; both listed in JWKS |
| Revocation is immediate | `revoke --kid` then verify | `InvalidKeyError` |
| Production cannot self-mint keys | `APP_ENV=production` + empty keyset dir → `create_app()` | `RuntimeError` with instructions |
| Password reset end-to-end | register → request → confirm → login | old password 401, new 200, sessions revoked, replay 400, 5 bad guesses burn the token |
| No secrets in git | `git ls-files` for env/key files | only `.env.example`, `.env.staging.example`, `.env.prod.example` tracked |
| Nothing deployed | no cloud CLI, no container registry, no DNS changes | confirmed — only a sandbox-local Postgres, torn down after use |

## Honest limitations

0. **Stage 5's employee/role gap is closed (`00f5b60`), and so is the branch half (`41211da`).** The
   limitation recorded here until that commit was exactly right: `roles` and
   `business_memberships` were written only by `create_business()` and by direct database
   access in tests, and `tests/trade_support.add_member()` **overwrote the permissions on the
   existing Cashier role** because `roles(business_id, name)` is unique. There are now ten
   staff operations, the helper refuses to rewrite a role, and the two tests that relied on the
   rewrite assert the same outcomes against roles they did not edit. What remains is item 7:
   branch assignment exists as data, and no query enforces it.

1. **Co-located by design.** All five services still run in one FastAPI process; no
   service was extracted and no deployment exists. The plan delivered seams, not splits.
1b. **Only the path and query string are pattern-scanned.** Request bodies are validated
   by Pydantic but not injection-filtered, and stored text is not encoded at write time —
   the durable XSS control has to be output encoding when a web surface exists.
2. **`InternalServiceChannel` has one consumer** (`/health/services`). No business call
   site uses it yet, so its retry/idempotency behaviour is untested under load.
3. **Tables are still in `public`.** The five schemas are empty; per-service roles have
   privileges on objects that do not exist yet.
4. **HS256 with a shared secret.** A service on another cloud could not verify user
   tokens today; RS256 + JWKS is a prerequisite for the first real split.
5. **The gateway does not exist.** `/health/services` is the routing table of record;
   there is no router enforcing it.
6. **Postgres tier of the test suite is opt-in** (`TF_TEST_PG_ADMIN_URL`), so a CI run
   without a database validates the SQLite path only. That is not cosmetic: the `GROUP BY`
   on a `json` column in the new roles query was a Postgres-only 500, and only the opt-in
   tier sees it. Two tests now depend on that tier, so a green CI run without a database is
   a weaker claim than a green run with one.
7. **Branch access control exists but is not published.** `41211da` made the pin enforced on every
   branch-bound route; `ExpenseOut` still carries no `branch_id`, so a client can no longer read across
   branches but cannot tell which branch an expense it *can* see belongs to.
8. **The stage-5b suite runs against in-memory SQLite for the HTTP cases.** The Postgres test
   exercises the same service functions through a session, not through the ASGI app, so an
   engine-specific problem in a *request path* (dependency caching, JSON response encoding)
   would still only be caught by SQLite.
9. **Frontend checks not run** here — no `node_modules` in the sandbox; no frontend file
   was modified by any of the six tasks.

## Next stage

Stage 5 delivered the ledger: eleven tables, twenty-seven business-scoped routes, the
five financial invariants, the dashboard's accrual-vs-cash split, and an audit trail that
records who moved money and why (`audit_events` closes gap G6; the 404-not-403 tenancy rule
closes G10; `client_reference` uniqueness is the guard G4/P10 will build on).

Recommended order from here:

0. **F1 and F2 are done** (`b701aee`): the limiter key no longer contains anything the caller
   chooses, and the HS256 window ships closed. Rotating the deployment `SECRET_KEY` is still an
   operator action, not a code change — see `docs/KEY_MANAGEMENT.md`.
1. ~~Branch-scoped access control~~ **done in `41211da`** — `BusinessContext.branch_pin` and
   `scope_branch()` now carry the membership branch into the trade, ledger, dashboard and staff
   queries, and `BusinessUpdate` refuses the three derived signals (F4). What is left of that item is
   narrower and listed under Named gaps: `ExpenseOut` publishing `branch_id`, and the `ip_blocker`
   tracker still being per-process while only the request window went shared.
1b. **Put the infiltration pass in CI — still true a stage later, and the pile grew.** The stage 5c
   probes found what 214 in-process tests did not, because they talk to a real socket with a real
   keyset and a real SMS outbox. The scripts are `/home/user/infil*.py` (5c),
   `remaining4.py` (the F3/F4/F6/F7 wire re-probe, 20 assertions) and `prod_probe.py` (the
   production-mode process probe, 18 checks) — none of them run in CI, and the repository still has
   no `.github/workflows` and no Dockerfile. They should become a `tests/security_probe/` tier that
   boots a server, waits for it, and runs with the same cooldown discipline the probes had to learn
   (three of this stage's false alarms were my own rate-limit barrage).
2. **Offline synchronization (stage 6)** — the client is built for it and the server is not.
   `client_reference` uniqueness on sales/expenses/bills is the idempotency handle it needs
   (`409` carrying the existing id on retry), and `audit_events.created_at` plus
   `stock_movements` append-only rows give a change feed to sync against.
3. **Invitations** — `POST /employees` currently requires the employee to have registered.
4. Frontend integration onto these endpoints, then deployment readiness (nothing is deployed;
   no CI runs the Postgres tier today).

The employee and role work that used to head this list is done: `00f5b60`
(`GET|POST /businesses/{id}/employees`, `GET|PATCH /businesses/{id}/employees/{membership_id}`,
`POST .../{membership_id}/deactivate|restore`, `GET|POST /businesses/{id}/roles`,
`PATCH|DELETE /businesses/{id}/roles/{role_id}`), with 19 HTTP tests and 1 Postgres test.
