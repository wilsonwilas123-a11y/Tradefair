# TradeFair — Project Audit

**Audited:** 2026-12-15 (updated after the security and auth stages) · **Commit:** `981bfa6` on `main`
**Method:** read the working tree and executed the suite; nothing below is inferred from filenames.

Backend: `backend/` (FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2, pytest).
Frontend: `frontend/` (Expo + React Native + TypeScript, axios, React Navigation).

---

## 1. What already works (verified by execution, not by reading)

| Area | Evidence from this audit run |
| --- | --- |
| App boots and serves traffic | `create_app()` builds 27 routes; `GET /health` → 200 `{"status":"ok", ...}` with `Africa/Lagos` time. |
| Registration | `POST /api/v1/auth/register` → 201 with `access_token`, `refresh_token`, `session_id`, `access_scope`, `user`. |
| Token validation | `GET /api/v1/auth/me` → 200 for a real token, 401 for a garbage token. |
| Business creation / onboarding | `POST /api/v1/businesses` → 201 (`name`, `category`, `operating_type` echoed); `GET /api/v1/businesses` → 200 with the created row; `POST /api/v1/businesses/{id}/branches` → 201. |
| Tenant isolation | A second, unrelated owner `GET /api/v1/businesses/{other_id}` → **404 Business not found.** (not 403 — no existence leak). |
| Auth test suite | `tests/test_auth.py` 9 tests, `tests/test_phone_linking.py` 8, `tests/test_businesses_isolation.py` 1, `tests/test_rate_limit.py` 3 → **21 tests, all passing** before the foundations work. |
| Rate limiting | 130 rapid requests to a non-health path → 429 with `Retry-After`. |
| SQL injection / XSS filtering | `SecurityMiddleware._is_suspicious_request` blocks patterns in query strings on API paths (verified: `union select …` → 400 on a normal path). |
| Migrations | `alembic upgrade head` runs both revisions on SQLite **and** on a live Postgres 18.6; `alembic check` → "No new upgrade operations detected" (models and migrations agree). |
| Money/time conventions | Amounts are integer kobo / `NUMERIC(14,2)`, timestamps UTC with `Africa/Lagos` helpers. No float money. |

**Frontend:** five screens exist (`RoleSelection`, `Onboarding`, `BusinessSetup`,
`HomeWorkspace`, `RecordSale`) plus `src/auth` screens. Every API path the app
references (`/auth/login`, `/auth/register`, `/auth/me`, `/auth/refresh`,
`/auth/oauth/login`, `/auth/password/reset`, `/auth/phone/request-otp`,
`/auth/phone/verify-otp`, `/auth/sessions/{id}`, `/businesses/setup`) exists in the
backend route table. `RecordSaleScreen` calls no API — it is UI only, so no fake
endpoint is being consumed. Not executed here: no `node_modules` in this sandbox, so
`npm test` / `type-check` were not run.

## 2. Partially implemented

- **Auth**: password + phone/PIN paths and session tracking are real; `oauth/login`
  depends on Google verification code that needs network at runtime. Tokens are
  **HS256 with a shared `SECRET_KEY`** — fine for one deployable, insufficient once a
  service runs on another cloud.
- **Businesses**: create/read/update, branches, roles, memberships, onboarding status
  and `seller_code` exist. **No** products, stock, sales, expenses, customers,
  suppliers, debts, receipts, employees-as-users, or activity log exist yet.
- **Multi-cloud foundations** (this session's plan): registry, internal channel,
  `/health/services`, five schemas, roles script, migration guide — all implemented,
  tested, and committed. The channel's only consumer is the health endpoint; no
  business call site uses it yet.
- **Config**: five `*_SERVICE_URL` slots exist and drive behaviour, but no gateway
  deployable exists to consume a routing table.

## 3. What is missing (mapped to the product brief)

Backend: dashboard analytics, sales/sale items, expenses, products/inventory,
customers/CRM, suppliers, debts & payments, employees & permissions beyond roles,
branch stock transfers, receipts (PDF/WhatsApp), AI assistant, offline sync endpoints,
marketplace (storefronts, listings, search, reviews, verification), chat,
notifications, social/ads integrations, OCR/voice ingestion, audit logging.
Infrastructure: Dockerfiles per service, `docker-compose.yml`, CI, backup/restore
scripts, `deploy/gateway`. Docs still absent: `API_DOCUMENTATION.md`, `DEPLOYMENT.md`,
`OFFLINE_SYNC.md`, `DATABASE_ARCHITECTURE.md` (listed in the brief, not yet written —
deliberately not stubbed with invented content). Written since the audit:
`SECURITY.md`, `THREAT_MODEL.md`, `KEY_MANAGEMENT.md`, `ENTITLEMENTS.md`,
`ARCHITECTURE.md`, `MULTICLOUD_MIGRATION.md`, `IMPLEMENTATION_STATUS.md`.

## 4. Defects found while auditing (with status)

Items 1–2 and 5 are still open (5 is by design until Phase A); item 0 and items 3, 4, 6
were found and fixed in this session's commits.

0. **The XSS half of `SecurityMiddleware._is_suspicious_request` never fired on
   encoded input — FIXED (`security` commit below).** It pattern-matched
   `str(request.query_params)`, and Starlette's `QueryParams.__str__` re-applies
   percent-encoding, so `<script>` reached the regexes as `%3Cscript%3E`. Verified
   against the method before the change:

   | query string | old result | now |
   | --- | --- | --- |
   | `q=%3Cscript%3Ealert%281%29%3C%2Fscript%3E` | `False` | `400 Suspicious request detected` |
   | `q=%3Ciframe%20src%3Da%3E` | `False` | `400` |
   | `q=javascript%3Aalert%281%29` | `False` | `400` |
   | `search=onerror%3Dalert%281%29` | `False` | `400` |
   | `q=union%20select%20*%20from%20users` | `True` | `400` (unchanged) |

   Decoding the input also exposed **three false positives that were rejecting
   legitimate traffic**: `?on_sale=true` and `?online=1` matched the
   `on\w+\s*=` attribute rule, and `?search=ACME--co` / `?search=rice;beans`
   matched the bare `(--|;)` rule. Those patterns were narrowed (`on[a-z]{3,}=`
   only when a script call follows; `--` only at a word end; a lone `;` only when
   a SQL keyword follows), and `test_no_regression_against_previous_pattern_set`
   plus `test_ordinary_input_is_not_flagged` now pin both directions against a
   reproduced copy of the old pattern list. Coverage also improved on
   `x' or '1'='1`, `sleep(5)`, `benchmark(...)`, `information_schema`,
   `exec(sp_...)`, `grant select`, `alter table`, `truncate table`.

   Still true: **request bodies and headers are not pattern-scanned** — only the
   path and query string. Bodies are validated by Pydantic, and the durable XSS
   control is output encoding wherever stored text is rendered.

   Related fix in the same commit: a throttled response never reached
   `SecurityMiddleware` (the limiter sits outside it), so 429s left without
   `X-Content-Type-Options` / `X-Frame-Options` / HSTS. They now share one
   `apply_security_headers()` helper.

1. **`BUILD_COMPLETE.md` is misleading.** Titled "Complete Build Summary" with a
   "What Works Right Now" section, while its own Next Steps admit sales, inventory,
   marketplace and receipts are unbuilt. Keep it as a frontend history; treat
   `docs/IMPLEMENTATION_STATUS.md` as the authority.
2. **`TRADEFAIR_PROGRESS.md` is stale** (dated 2026-12-09): it lists "generate initial
   Alembic migration" and "run pytest" as in progress. Both have since been done.
3. **Settings cache leaks across tests** (fixed this session: autouse
   `reset_settings_cache`), and the module-level rate limiter had no reset either
   (fixed: `RateLimiter.reset()` + autouse call).
4. **`requirements.txt` had no Postgres driver** although `.env.prod.example` uses a
   `postgresql+psycopg://` URL (fixed: `psycopg[binary]`).
5. **Cross-module coupling in auth** — `auth/service.py::_find_user_by_business_name`
   joins `Business`, and `businesses.owner_id` / `business_memberships.user_id` have
   real FKs to `users`. Auth and businesses must stay in one database until Phase A.
6. **`init_roles.sql` as sketched in the plan was broken** — psql does not substitute
   variables inside `DO $$ … $$`, so every role would have received the literal
   password `:password`. Fixed via a custom GUC; verified over `scram-sha-256`.

## 5. What must remain unchanged

- Authentication and onboarding flows, their response shapes, and the 21 existing
  tests (all still green; they were not edited to pass).
- Public API paths under `/api/v1` and the `TF-XXXXXXXX` `seller_code` scheme.
- Alembic history: baseline `20261211_00` untouched, new work appended as
  `20261215_02` only. No table moves, no FK drops.
- Modular-monolith layout (`app/core`, `app/db`, `app/modules/<service>`), integer
  kobo money, UTC storage with `Africa/Lagos` presentation, SQLite for dev/tests.
- The frontend design system and existing screens.

## 6. Safest implementation sequence

1. **Business core APIs** (products → inventory → sales → expenses → customers →
   debts/payments), one migration + one router + one test file per slice, tenant scoping
   via the existing `require_business_access`.
2. **Offline sync** on top of those tables (client-generated UUIDs, idempotent
   `POST /businesses/{id}/sync`, outbox + conflict queue).
3. **Dashboard/analytics** reading the tables built in step 1 — no invented numbers.
4. **Marketplace + chat** as new modules; they have no existing data to migrate.
5. **Phase A database separation** (move tables into schemas, break the two cross
   references, remove the auth join) — only once auth no longer needs `Business`.
6. **RS256 + JWKS, then the gateway**, then first real service extraction.
7. **AI assistant last**, on top of real analytics.

Each step is independently shippable and reversible; nothing in 1–4 requires new
infrastructure or a second cloud. Step 6 changed on 2026-12-15: RS256 + JWKS is now
done (`981bfa6`), so what remains there is the gateway and the first extraction.

---

## Section map (the eight items the brief asks for)

| Required item | Where |
| --- | --- |
| 1 what works | §1 |
| 2 partially implemented | §2 |
| 3 missing | §3 |
| 4 needs fixing | §4 |
| 5 keep unchanged | §5 |
| 6 security weaknesses | §7 |
| 7 architectural risks | §8 |
| 8 implementation order | §6, and `docs/IMPLEMENTATION_STATUS.md` |

## 7. Existing security weaknesses

Full detail with control status lives in `docs/SECURITY.md` §3 and
`docs/THREAT_MODEL.md` §3. Ranked by what I would actually worry about first:

1. **G1 — closed in the eligibility stage.** Registration no longer marks a number as
   verified; it records it as self-declared and the account stays limited until the OTP
   challenge completes. You chose that stricter option explicitly, which is why the
   pre-existing tests asserting full access right after `register` were corrected rather
   than left alone (`docs/ENTITLEMENTS.md` §1, `docs/IMPLEMENTATION_STATUS.md`).
2. **G2 — closed.** `app/core/entitlements.py::evaluate()` is the single evaluator;
   `to_user_out` requires a decision and fails closed to limited, and
   `require_full_access` re-evaluates per request instead of trusting the token claim.
3. **G3 — closed except for a live payment adapter.** Plans, features, subscriptions,
   overrides and a verified-webhook path exist and are tested; no Paystack/Flutterwave/
   Stripe adapter is written, because guessing a signature scheme is worse than saying the
   integration is missing. No prices are invented — `plans` is empty until an operator
   fills it.
4. **Stolen access token valid for up to 30 minutes** — there is no `jti` denylist, only
   session-row revocation.
5. **Device integrity absent** — no device keypairs, request signatures, nonce/replay
   protection or revocation (threat model §3.6). Nothing that requires them is built yet.
6. **Rate limiting is per-process** — with more than one instance the 100/60 s limit is
   per instance until `REDIS_URL` points at real Redis.
7. **Bulk read/export unbounded** on list endpoints (no pagination caps everywhere).
8. **No audit log table** — security and financial actions are not attributable yet.
9. **Email reset cannot deliver** — no SMTP/email provider is configured; the gap is
   logged, not faked. SMS works.

## 8. Architectural risks

1. **The auth ↔ businesses coupling is load-bearing.** `join(Business, owner_id)` in the
   login path plus two real FKs mean those two "services" cannot be separated today. Any
   split that ignores this produces a login outage. (Mitigation planned: spec §13 Phase A.)
2. **One database role for the whole app.** The per-service roles exist as SQL but the
   app still connects as one user, so the schema isolation is theoretical until tables
   move.
3. **Co-location hides cross-boundary bugs.** No business call site goes through
   `InternalServiceChannel`, so retries, timeouts, partial failure and idempotency are
   unexercised. The first real service-to-service call will be the first tested one.
4. **HS256 legacy window is a live second trust path.** While
   `JWT_ALLOW_HS256_LEGACY=true`, the shared secret still authenticates requests. It must
   be turned off deliberately (documented in `docs/KEY_MANAGEMENT.md` §4).
   *Closed in `b701aee`: the flag now defaults to false, production refuses to boot with it
   open, and outside local environments HS256 is refused while `SECRET_KEY` is still the value
   committed to this repository. This audit finding came from reading the code; the window was
   only confirmed exploitable by minting an HS256 token against the running server.*
5. **SQLite is the only routinely-tested engine in CI today.** Postgres-specific behaviour
   (schemas, `search_path`, role grants, `NUMERIC`, upsert semantics) has local proof but
   no automated pipeline. Priority 7 in the brief.
6. **No gateway, yet the mobile app hardcodes `api.tradefair.com`.** When a gateway lands,
   its routing must not become the new place where tenant checks can be forgotten.
7. **Offline sync is a design promise with no implementation.** Sales/expense recording is
   the core value proposition; the sync/conflict model must be designed *before* the
   business tables exist, or those tables will be shaped wrong (client-generated UUIDs and
   idempotency keys have to be in the schema from the first migration).
8. **Zero-budget infrastructure limits redundancy.** A single free-tier instance means no
   HA and backups are the only recovery story; that is accepted for now, not ignored.
