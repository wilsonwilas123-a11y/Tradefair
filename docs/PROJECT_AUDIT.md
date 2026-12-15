# TradeFair — Project Audit

**Audited:** 2026-12-15 · **Commit at audit:** `71ada8f` on `main` · **Method:** read the
working tree and executed the suite; nothing below is inferred from filenames.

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
scripts, `deploy/gateway`. Docs: `API_DOCUMENTATION.md`, `DEPLOYMENT.md`,
`OFFLINE_SYNC.md`, `SECURITY.md` (listed in the brief, not yet written — deliberately
not stubbed with invented content).

## 4. Defects found while auditing (with status)

Items 1–2 and 5 are still open (5 is by design until Phase A); items 3, 4 and 6 were
found and fixed in this session's commits.

0. **The XSS half of `SecurityMiddleware._is_suspicious_request` never fires on
   encoded input — OPEN, needs your go-ahead.** It pattern-matches
   `str(request.query_params)`, and Starlette renders that with the values still
   percent-encoded, so `<`, `>` and `=` stay invisible to the regexes. Verified
   directly against the method:

   | query string | `_is_suspicious_request` |
   | --- | --- |
   | `q=%3Cscript%3Ealert%281%29%3C%2Fscript%3E` (`<script>alert(1)</script>`) | `False` |
   | `q=%3Ciframe%20src%3Da%3E` | `False` |
   | `q=javascript%3Aalert%281%29` | `False` |
   | `q=onerror%3Dalert%281%29` | `False` |
   | `q=union%20select%20*%20from%20users` | `True` (SQLi patterns survive encoding) |

   Not exploited by anything today — request bodies go through Pydantic validation
   and the mobile app does not render server HTML — but the blocklist is giving
   false assurance. The fix is one line (`unquote_plus(str(request.query_params))`
   before matching, plus decoding the path), and it deliberately belongs in a
   security pass of its own: changing which requests get rejected is a behavioural
   change that deserves its own tests and its own commit, not a side effect of the
   multi-cloud tasks. Bodies and headers are also unchecked today.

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
infrastructure or a second cloud.
