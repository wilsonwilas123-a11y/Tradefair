# TradeFair — Implementation Status

**As of:** 2026-12-15 · **Branch:** `main` · **Stage 5 code:** `343b09c` (this file is
committed immediately after it, so the hash in the header is the code, not the docs).
**Stage reached:** Stage 5 of the execution sequence (business management APIs) — code done
except employee/role endpoints, both engines green.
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
| 5 | Business management APIs (products, sales, expenses, customers, debts, employees, branches) | ⚠️ **mostly done this session** — catalogue, stock, sales/payments, expenses, bills, dashboard, debts, audit (27 routes) landed as `343b09c`, then read back and repaired in a defect pass (see below); **employee and role management endpoints are not built**, roles are still created by onboarding and by operators |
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

## Test inventory — 180 collected

| File | Tests | Nature |
| --- | --- | --- |
| `test_auth.py` | 9 | **pre-existing**; 2 assertions changed this stage (see below) |
| `test_phone_linking.py` | 8 | **pre-existing**; scope string + 1 verify step changed this stage |
| `test_rate_limit.py` | 3 | **pre-existing**, unmodified |
| `test_businesses_isolation.py` | 1 | **pre-existing**; helper completes the OTP step this stage |
| `test_service_registry.py` | 3 | new (task 2) |
| `test_service_channel.py` | 2 | new (task 3) |
| `test_service_health.py` | 15 | new (task 4) |
| `test_service_schemas_migration.py` | 4 | new (task 5); 1 needs a live Postgres |
| `test_security_middleware.py` | 29 | new (security pass): blocked vs. allowed corpus, throttled-response headers, regression guard vs. the old pattern list |
| `test_auth_keys.py` | 18 | new (auth stage): RS256 + kid, JWKS has no private material, algorithm-confusion forgery, `alg:none`, unknown kid, rotation, revocation, HS256 window on/off, prod refuses to boot, tampered payload |
| `test_password_reset.py` | 9 | new (auth stage): full reset flow, single use, attempt burn, sessions revoked, hashed at rest, token unusable for API access |
| `test_trade_catalogue.py` | 9 | new (stage 5): derived on-hand, weighted-average cost, count-based adjustment, negative-stock refusal, untracked products, duplicate SKU, cross-tenant id, permission gate |
| `test_trade_sales.py` | 15 | new (stage 5): price/cost snapshotting, partial → settled, overpayment refusal with nothing half-written, refund caps, void restores stock exactly, idempotent retry, no-edit route probe, audit trail, unverified tier |
| `test_trade_reporting.py` | 16 | new (stage 5): a hand-computed month for every dashboard figure, Lagos day boundaries, reversed-range refusal, debts, purchases ≠ expenses, cashier vs owner gating, tenancy |
| `test_trade_defects.py` | 19 | new (stage 5 defect pass): the 17 rows above, one test each |
| `test_service_schemas_migration.py` | 4 | five assertion sites updated across three tests this stage: expected head `20261215_05`, the trade table set enumerated by name, `public_tables == 23`, `fks == 52`; the eight baseline FKs are still pinned separately so a dropped one cannot hide inside a larger total |
| `test_entitlements.py` | 20 | new (eligibility stage): the brief's ten mandatory cases plus override/deny-all precedence, admin-only surfaces, self-grant refusal, unsigned, mis-signed, replayed and cross-account payment callbacks, plan-carried full access, expiry and cancellation, inactive account, phone-change recalculation + audit + rate cap, provider-absent 503, empty free-feature set |

**59 stage-5 tests** are new (9 + 15 + 16 + 19); no pre-existing test was deleted to make
room for them.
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
| SQLite (dev/CI default) | `python -m pytest -q` | **179 passed, 1 skipped** (97s) |
| PostgreSQL 18.6 (local, throwaway) | `TF_TEST_PG_ADMIN_URL=postgresql+psycopg://... python -m pytest -q` | **180 passed, 0 skipped** (96s) |
| Migrations on Postgres (as of the eligibility stage) | `alembic upgrade head` on a fresh `tf_ent` DB | 4 revisions applied; `schemas=5 public_tables=13 fks=15 head=20261215_04`; the six entitlement tables present (`plans` 11 cols … `eligibility_audit_logs` 7). Superseded for the current head by the trade-migration row below |
| Migration rollback on Postgres | `alembic downgrade 20261215_03` → `upgrade head` **with a pre-existing user row** | tables and `users.is_admin` dropped then recreated; the seed row survived and came back with `is_admin = false` (server default) |
| Trade migration on Postgres | fresh `tf_trade` DB, `alembic upgrade head` | `schemas=5 app_tables=23 fks=52 head=20261215_05 tables_in_schemas=0`; money columns are `bigint`, quantities `numeric(14,3)`, timestamps `timestamptz`; enum columns are `varchar` (no native Postgres enum, so no type-change migration later) |
| Trade migration is reversible with data present | insert user/business/branch/products/movement, `downgrade 20261215_04`, `upgrade head` | 23 → 12 → 23 tables; `users` and `businesses` rows survived both directions (1/1); trade rows are gone by definition — the tables they lived in were dropped |
| No accidental FK loss | baseline-only FK count on the migrated DB | still exactly 8, asserted in-test |
| Defect pass proof | each suspicion was reproduced against the running app before being fixed (`probe_bugs.py`, since removed — the findings survive as `test_trade_defects.py`) | 17 confirmed bugs, each failing before its fix and passing after; e.g. the duplicate-line sale returned **201 with on_hand −3.0**, and `/debts` with 12 invoices issued **38 SELECTs** |
| Route surface | `create_app()` + `/openapi.json` | **68 operations on 57 paths**, of which 27 are business-scoped trade routes; `docs/API_DOCUMENTATION.md` tables are generated from this and a test fails if they drift |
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
| Middleware nesting is what we think it is | read `app.user_middleware` | outermost → innermost: `GZip, CORS, timing, rate_limit, Security` — so a 429 short-circuits before security headers (verified: 429 has `Retry-After`, no `X-Content-Type-Options`) |
| XSS filter fires after decoding | `<script>alert(1)</script>`, `<iframe src=x>`, `javascript:alert(1)`, `onerror=alert(1)` as percent-encoded query values | all → `400 Suspicious request detected` (they were silently passing before the fix) |
| Legitimate filters not blocked | `?on_sale=true`, `?online=1`, `?search=ACME--co`, `?search=rice;beans`, `?search=frozen+chicken+5kg` | all reach the route (`401 Authentication required`) instead of `400` — previously `on_sale`, `online`, `ACME--co`, `rice;beans` were rejected |
| No lost SQLi coverage | old pattern list reproduced in-test and diffed over a 25-payload attack corpus | `missed == []`; `sleep(5)`, `benchmark(...)`, `information_schema`, `exec(sp_...)`, `grant select`, `alter table`, `truncate table`, `x' or '1'='1` now caught in addition |
| Throttled responses hardened | 110 rapid calls → `429` | now carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Retry-After: 60` (previously none) |
| RS256 tokens issued and verified | live `register` → decode header → `decode_token` | `alg=RS256`, `kid` matches keyset, claims round-trip |
| JWKS safe to publish | `GET /.well-known/jwks.json` | keys carry only `kty/use/alg/kid/n/e`; no `d/p/q/dp/dq/qi`; private PEMs stay on disk at mode `0600` |
| Sessions survive cutover | HS256 token minted "before" migration, then rotate | still verifies while `JWT_ALLOW_HS256_LEGACY=true`; rejected when set false |
| Key rotation is safe | `scripts/jwt_keys.py rotate` then verify an old token | old kid still trusted, new kid signs; both listed in JWKS |
| Revocation is immediate | `revoke --kid` then verify | `InvalidKeyError` |
| Production cannot self-mint keys | `APP_ENV=production` + empty keyset dir → `create_app()` | `RuntimeError` with instructions |
| Password reset end-to-end | register → request → confirm → login | old password 401, new 200, sessions revoked, replay 400, 5 bad guesses burn the token |
| No secrets in git | `git ls-files` for env/key files | only `.env.example`, `.env.staging.example`, `.env.prod.example` tracked |
| Nothing deployed | no cloud CLI, no container registry, no DNS changes | confirmed — only a sandbox-local Postgres, torn down after use |

## Honest limitations

0. **Stage 5 is not finished.** Employee and role management has no HTTP API: `roles` and
   `business_memberships` are written only by `create_business()` (Owner + Cashier) and by
   direct database access in tests. Until that exists, a seller cannot add a cashier at all.
   Because `roles(business_id, name)` is unique and every business already owns a Cashier
   role, `tests/trade_support.add_member()` **overwrites the permissions on that existing
   role** instead of creating one. That is a test-support shortcut, not product behaviour, and
   it is one reason the role API should come next: permission tests cannot currently hold two
   different cashier roles in one business.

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
   without a database validates the SQLite path only.
7. **Frontend checks not run** here — no `node_modules` in the sandbox; no frontend file
   was modified by any of the six tasks.

## Next stage

Stage 5 delivered the ledger: eleven tables, twenty-seven business-scoped routes, the
five financial invariants, the dashboard's accrual-vs-cash split, and an audit trail that
records who moved money and why (`audit_events` closes gap G6; the 404-not-403 tenancy rule
closes G10; `client_reference` uniqueness is the guard G4/P10 will build on).

Recommended order from here:

1. **Employee and role management (the rest of Priority 9)** — `POST /businesses/{id}/employees`,
   role CRUD and permission editing. Everything downstream of it (a cashier who cannot see the
   P&L) is already gated and tested, but today only onboarding's two built-in roles exist and a
   seller cannot hire anyone. Tests also need this: `add_member` currently overwrites the
   built-in Cashier role's permissions because `(business_id, name)` is unique.
2. **Offline synchronization (Priority 10, gaps G4/G5)** — the tables are already shaped for it
   (`client_reference`, `business_id` on every row, void-instead-of-delete, derived stock).
   What is missing is the sync protocol itself: a device identity, an `updated_at`-based
   delta endpoint per table, conflict rules, and a queue drain on the client.
3. **Per-service Dockerfiles + independent startup, then the gateway (P3, P4)** — evidence
   in `docs/MULTICLOUD_MIGRATION.md` currently shows RS256/JWKS as the only satisfied
   portability prerequisite.
4. **Phase A schema separation + Postgres in CI (P5, P7)** — the trade tables joined the
   entitlement ones in `public` and use the same `String(36)` id convention, so the move stays
   mechanical once CI can run Postgres.
2. **Per-service Dockerfiles + independent startup, then the gateway (P3, P4)** — evidence
   in `docs/MULTICLOUD_MIGRATION.md` currently shows RS256/JWKS as the only satisfied
   portability prerequisite.
3. **Phase A schema separation + Postgres in CI (P5, P7)** — the entitlement tables are in
   `public` like the rest and carry the same `String(36)` id convention, so the move is
   mechanical once CI can run Postgres.

Also queued from the brief: `InternalServiceChannel` call sites with retries/tracing (P6),
device signatures + replay protection (P8, gap G4), marketplace/chat (P11), analytics/AI
(P12), frontend screens against real APIs (P13), deployment (P14). Still-absent documents
from the eleven required: `DATABASE_ARCHITECTURE.md`, `DEPLOYMENT.md`, `OFFLINE_SYNC.md`.
`API_DOCUMENTATION.md` was written this stage and is generated from the app's own OpenAPI
document (`backend/scripts/dump_api_docs.py`), with a test that fails if it drifts.

Open items I created this stage, deliberately left undone rather than faked:

- No live payment provider adapter (no account, and guessing signature schemes is worse
  than admitting the gap). `POST /billing/checkout` answers 503 until one exists.
- No admin UI; `is_admin` is set with SQL by an operator, on purpose.
- No email delivery for number-change notification (gap G7 still applies).
- The 30-day phone-change cap counts audit rows, so clearing that log would reset it —
  the log is append-only from the app's side but has no DB-level protection yet.
