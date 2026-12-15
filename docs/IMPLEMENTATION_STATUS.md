# TradeFair — Implementation Status

**As of:** 2026-12-15 · **Branch:** `main` · **HEAD:** `981bfa6`
**Stage reached:** Stage 4 of the execution sequence (five-service preparation).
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
| 4 | Five-service preparation (registry, channel, health, schemas, roles, guide) | ✅ **done and verified this session** |
| 5 | Business management APIs (products, sales, expenses, customers, debts, employees, branches) | ❌ not started — next stage |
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

## Test inventory — 101 collected

| File | Tests | Nature |
| --- | --- | --- |
| `test_auth.py` | 9 | **pre-existing**, unmodified |
| `test_phone_linking.py` | 8 | **pre-existing**, unmodified |
| `test_rate_limit.py` | 3 | **pre-existing**, unmodified |
| `test_businesses_isolation.py` | 1 | **pre-existing**, unmodified |
| `test_service_registry.py` | 3 | new (task 2) |
| `test_service_channel.py` | 2 | new (task 3) |
| `test_service_health.py` | 15 | new (task 4) |
| `test_service_schemas_migration.py` | 4 | new (task 5); 1 needs a live Postgres |
| `test_security_middleware.py` | 29 | new (security pass): blocked vs. allowed corpus, throttled-response headers, regression guard vs. the old pattern list |
| `test_auth_keys.py` | 18 | new (auth stage): RS256 + kid, JWKS has no private material, algorithm-confusion forgery, `alg:none`, unknown kid, rotation, revocation, HS256 window on/off, prod refuses to boot, tampered payload |
| `test_password_reset.py` | 9 | new (auth stage): full reset flow, single use, attempt burn, sessions revoked, hashed at rest, token unusable for API access |

**Baseline was 21 tests** (9 + 8 + 3 + 1), matching the plan's expectation. The 21
were never edited to accommodate the new work.

```
$ cd backend && python -m pytest -q
100 passed, 1 skipped in 20.39s        # no Postgres: the opt-in tier skips

$ TF_TEST_PG_ADMIN_URL=postgresql+psycopg://tf@127.0.0.1:55432/postgres python -m pytest -q
101 passed in 19.88s                   # with a throwaway local Postgres 18.6
```

## Engine-separated results (as required)

| Engine | Command | Result |
| --- | --- | --- |
| SQLite (dev/CI default) | `python -m pytest -q` | **100 passed, 1 skipped** |
| PostgreSQL 18.6 (local, throwaway) | `TF_TEST_PG_ADMIN_URL=... python -m pytest -q` | **101 passed** |
| Migrations on Postgres | `alembic upgrade head` on a fresh `tf_rs` DB | 3 revisions applied; `users.password_reset_*` columns created; `schemas=5 public_tables=7 fks=8 head=20261215_03` |
| Migration rollback on Postgres | `alembic downgrade 20261215_02` → `upgrade head` | columns dropped then recreated cleanly |
| Deployment integration | — | **not run**: nothing is deployed, no compose/gateway exists. Not claimed. |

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

**Blocked on one product decision (G1).** `register_user` currently marks any `+234`
number as verified with no OTP challenge, so full access follows from *asserting* a
Nigerian number — which the international-eligibility rule explicitly forbids. Fixing it
means new users cannot reach the business endpoints until they complete `verify-otp`,
which changes onboarding and touches `test_auth.py` / `test_phone_linking.py`
expectations. That is your call, not mine to make silently.

Once decided, the sequence I recommend:

1. **Entitlements** (`app/core/entitlements.py`): one evaluator using
   verified phone + account status + policy + subscription state + admin override,
   enforced in `require_full_access`, plus the ten mandatory tests from the eligibility
   brief.
2. **Subscription scaffolding**: plans, feature gates, `service`-side payment adapters
   with server-verified webhooks — configurable, no prices invented.
3. Then either the brief's Priority 3–4 (per-service Dockerfiles + gateway) or Priority 9
   (business APIs). I would still argue the business APIs first, because the tables must
   be shaped for offline sync from day one.

Also queued from the brief: per-service Dockerfiles/compose (P3), gateway (P4), Phase A
schema separation (P5), `InternalServiceChannel` call sites with retries/tracing (P6),
Postgres in CI (P7), device signatures + replay protection (P8).

