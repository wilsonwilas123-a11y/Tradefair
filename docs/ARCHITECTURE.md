# TradeFair — Architecture

**As of:** 2026-12-15 · Matches HEAD `71ada8f`. See
`docs/ops/service-migration-guide.md` for the operational procedure and
`docs/superpowers/specs/2026-12-15-multicloud-services-design.md` for the full design.

## 1. Shape today: modular monolith, service-ready

One deployable (`backend/app/main.py`) hosts all current logic. Modules are separated by
directory and by route prefix, and every cross-service reference goes through one config
lookup — so a module can be lifted out without touching business logic.

```
mobile (Expo / React Native, axios, SecureStore tokens)
      │  https://api.tradefair.com/api/v1/...   (today: one host)
      ▼
┌───────────────────────────────────────────────────────────┐
│ FastAPI app                                               │
│  middleware: GZip → CORS → timing → rate limit → security  │
│  ┌──────────────┐ ┌────────────────┐ ┌─────────────────┐  │
│  │ modules/auth │ │modules/businesses│ │ modules/system │  │
│  │ users        │ │ businesses       │ │ /health/services│ │
│  │ user_sessions│ │ branches         │ └─────────────────┘  │
│  └──────────────┘ │ roles, memberships│                      │
│                   └──────────────────┘                      │
│  core/config.py ─ core/service_registry.py ─ core/service_channel.py │
└───────────────────────┬─────────────────────────────────────┘
                        ▼
      SQLite (dev/tests)  ·  PostgreSQL (production target)
```

### Middleware order (read from `app.user_middleware`, not assumed)

`add_middleware` inserts at position 0, so the **last** registration is the
**outermost** layer. The live stack, outermost → innermost:

```
GZipMiddleware → CORSMiddleware → request-timing → rate_limit_middleware → SecurityMiddleware → router
```

Two consequences, both observed:

- A throttled response short-circuits **before** `SecurityMiddleware`, which is why the
  limiter calls `apply_security_headers()` itself: a 429 carries `Retry-After` **and**
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` (verified). The comment in
  `main.py` that SecurityMiddleware is "first to catch all requests" describes intent, not
  the actual nesting — registration order is what Starlette honours.
- Health probes are exempt from *both* middlewares through one shared predicate,
  `is_health_path()` (`/health` and `/health/<sub>`, never `/healthz`), so the two
  exemption lists cannot drift apart.

## 2. The five logical services

| Service | Prefix | Module today | Schema | Role | Env var |
| --- | --- | --- | --- | --- | --- |
| auth | `/auth` | `app/modules/auth` | `auth` | `svc_auth` | `AUTH_SERVICE_URL` |
| businesses | `/businesses` | `app/modules/businesses` | `biz` | `svc_biz` | `BUSINESSES_SERVICE_URL` |
| marketplace | `/marketplace` | not built | `market` | `svc_market` | `MARKETPLACE_SERVICE_URL` |
| communication | `/communication` | not built | `comm` | `svc_comm` | `COMMUNICATION_SERVICE_URL` |
| analytics | `/analytics` | not built | `analytics` | `svc_analytics` | `ANALYTICS_SERVICE_URL` |

`app/core/service_registry.py` is the single definition of that table
(`SERVICE_PREFIXES`, `_SERVICE_URL_FIELDS`, `get_service_url`, `get_service_info`,
`get_routing_table`). Nothing else may hardcode a service URL or prefix.

## 3. Portability seams

- **`*_SERVICE_URL` blank ⇒ co-located ⇒ zero HTTP.** The default, and today's reality.
- **`app/core/service_channel.py`** reaches a service by logical name
  (`channel.request("auth", "GET", "/internal/users/{id}")`). `base_url()` strips the
  trailing slash; calling a co-located service raises `ServiceColocatedError` instead of
  silently making a loopback request.
- **`GET /health/services`** is the placement report: `name`, `prefix`, `base_url`,
  `mode ∈ colocated | remote | unreachable`. It is the gateway's routing table before a
  gateway exists.
- **No provider names in `app/`.** Nothing under `app/core` or `app/modules` references a
  cloud vendor; placement is environment only.
- **Database**: one Postgres with five schemas now, five instances later — moving a service
  is a new `DATABASE_URL` plus `pg_dump --schema`, not a rewrite.

## 4. Data model today

Twelve tables, all in `public` (deliberately: the schemas are created empty in
`20261215_02` and nothing has been moved):

```
users ─┬─ user_sessions                    (device/session tracking, remote logout)
       ├─ businesses.owner_id (FK, RESTRICT) ── branches, roles, business_memberships
       ├─ subscriptions ── plans ── plan_features
       ├─ entitlement_overrides            (grant_full / deny_all, reason + actor)
       ├─ eligibility_audit_logs           (who got what access, when, why)
       └─ payment_events                   (verified provider callbacks; no FK by design)
```

`business_memberships` is the tenant-scoping table: it ties a user to a business with a
role, and `app/core/deps.py::require_business_access` is what every business-scoped
endpoint calls before touching data. 8 foreign keys on the original tables, verified
identical before and after every revision on both engines; 15 total since the
entitlements revision added 7 of its own.

`payment_events` is the idempotency boundary: unique on `(provider, provider_event_id)`, so
a redelivered webhook cannot extend a subscription twice.

Money is integer kobo or `NUMERIC(14,2)`; timestamps are stored UTC and presented in
`Africa/Lagos`; `Business.seller_code` is a unique `TF-XXXXXXXX` public identity.

## 5. Security model

Argon2 for passwords and PINs; **RS256** JWT access/refresh signed by the auth service
with a `kid`, verified by peers from a JWKS — no shared secret leaves that service — with
server-side session rows (so sessions can be revoked per device); Nigerian phone
normalisation; generic "Invalid credentials" on every auth failure; 404 (not 403) for
another tenant's ids.
In-flight: rate limiting keyed on the verified account subject (origin address when anonymous, never on a caller-chosen header), injection-pattern filtering on query
strings, security headers, HSTS/CSP in production.

**Known gaps, stated plainly (each verified, not assumed):**

- Signing is RS256 with rotation/revocation and a published JWKS
  (`docs/KEY_MANAGEMENT.md`). The pre-cutover HS256 window **starts closed**: nothing was
  ever deployed while HS256 was the only signer, so no live session carries an HS256 token,
  and an open window only turns `SECRET_KEY` into a second signing key that survives rotation.
  `create_app()` refuses to boot with it on in production, and `decode_token()` refuses HS256
  outside local environments while `SECRET_KEY` is still the repository default.
- Path and query strings are pattern-scanned **after percent-decoding**, and both
  directions are pinned by tests: `<script>`/`<iframe>`/`javascript:`/`onerror=alert(...)`
  and the SQLi set return `400 Suspicious request detected`, while ordinary filters
  (`?on_sale=true`, `?search=ACME--co`, `?search=rice;beans`) pass through to auth.
- Request bodies and headers are **not** pattern-scanned. Bodies are validated by Pydantic;
  the durable XSS control is output encoding wherever stored text is rendered. If a web
  dashboard is ever added, that is where the remaining XSS risk lives.
- Throttled responses now carry the same security headers as normal ones (shared
  `apply_security_headers()`), because the rate limiter short-circuits outside
  `SecurityMiddleware`.
- Tenant isolation is verified at the 404 level for `GET /businesses/{id}`; every *new*
  endpoint in Stage 5 must go through `require_business_access` — there is no global
  guard that fails closed if someone forgets. The same applies to entitlements:
  `require_full_access` and `require_feature(...)` are per-route, so a route that omits
  them is ungated by accident rather than by design.
- Eligibility is computed in exactly one place (`app/core/entitlements.py::evaluate`),
  from database state only, and the token's `scope` claim is never consulted for a
  decision — see `docs/ENTITLEMENTS.md`. Stale expectations in the pre-existing auth tests
  that assumed registration granted full access were corrected, not silently kept green.

## 6. Deliberately not built yet

No gateway deployable, no per-service Dockerfiles, no `docker-compose.yml`, no event bus
or outbox table, no offline-sync endpoint, no AI provider adapter, and **no live payment
provider adapter** — `app/core/payments.py` ships the contract plus a loopback development
provider, and `POST /billing/checkout` returns 503 until a real one is written against that
provider's documentation and tested in their sandbox. Each has a phase in
`docs/superpowers/specs/2026-12-15-multicloud-services-design.md` §13 and a row in
`docs/IMPLEMENTATION_STATUS.md`. Building them now would mean inventing the business
domain they are supposed to serve.
