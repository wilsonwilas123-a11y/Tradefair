# TradeFair Multi-Cloud Service Architecture & Migration Plan

Date: 2026-12-15
Status: Proposed for review (not implemented)
Decision: Shape 1 — one PostgreSQL, five isolated schemas, five independently deployable services.

---

## 0. Summary

TradeFair's backend is today a single FastAPI monolith (two modules: `auth`,
`businesses`) on one shared schema, HS256 tokens, one `SECRET_KEY`.

We move to **five independently deployable Docker services** behind one API
gateway, backed by **one PostgreSQL with five schemas** (`auth`, `market`,
`biz`, `comm`, `analytics`). Each service owns one schema and one database role.
No cross-schema foreign keys, no cross-schema reads. Auth moves to RS256 with
a JWKS endpoint; the gateway validates tokens and issues short-lived signed
internal identity assertions downstream. Each service is portable, so any
service may later move to its own Postgres instance or its own cloud without a
rewrite.

This document covers: architecture, provider comparison + assignment, API
gateway, database architecture, ERD, ownership matrix, event-driven design,
offline sync, security, Docker, monitoring/backup, cost estimate, data flow,
and a step-by-step migration plan that preserves existing data.

---

## 1. Existing System — What Must Change

Read from `backend/app/`, `backend/alembic/versions/`, `frontend/src/services/api.ts`.

### 1.1 Foreign keys (from `alembic/versions/20261211_00_initial_schema.py`)

| Table.column | References | On delete | Service (new) |
|---|---|---|---|
| `businesses.owner_id` | `users.id` | RESTRICT | cross auth→biz |
| `user_sessions.user_id` | `users.id` | CASCADE | auth-internal |
| `branches.business_id` | `businesses.id` | CASCADE | biz-internal |
| `roles.business_id` | `businesses.id` | CASCADE | biz-internal |
| `business_memberships.business_id` | `businesses.id` | CASCADE | biz-internal |
| `business_memberships.user_id` | `users.id` | CASCADE | cross auth→biz |
| `business_memberships.branch_id` | `branches.id` | SET NULL | biz-internal |
| `business_memberships.role_id` | `roles.id` | RESTRICT | biz-internal |

**Cross-service FKs to break:** `businesses.owner_id` and
`business_memberships.user_id` — both point to `users`.

### 1.2 Code-level cross-module dependency (worse than a FK)

`auth/service.py::_find_user_by_business_name` runs
`select(User).join(Business, Business.owner_id == User.id)`. The auth module
imports the `Business` model to support "login by business name". Under
schema isolation the auth service cannot read `biz.businesses`. See §6.3.

### 1.3 Authentication assumptions to change

- `app/core/security.py` signs access and refresh tokens HS256 with one
  shared `SECRET_KEY`.
- `app/core/deps.py::get_current_user` hits the DB **every request** to check
  session revocation, loading `User`, `UserSession`, `Business`,
  `BusinessMembership`.
- Access token 30 min, refresh 30 days, refresh rotated by `jti`.

### 1.4 Existing API contract (frontend calls these)

From `frontend/src/services/api.ts`, base `https://api.tradefair.com/api/v1`:

`POST /auth/login`, `POST /auth/register`, `POST /auth/oauth/login`,
`POST /auth/refresh`, `POST /auth/phone/request-otp`,
`POST /auth/phone/verify-otp`, `POST /auth/password/reset`,
`GET /auth/me`, `DELETE /auth/sessions/{id}`, `POST /businesses/setup`,
plus `/businesses` CRUD, onboarding, branches.

**Contract rule:** the gateway keeps these public paths byte-for-byte
identical. The mobile app does not change its URLs. Only auth internals
(RS256, JWKS, gateway validation) change behind the same paths.

---

## 2. Overall System Architecture

```
Mobile app (Expo / React Native)
        │ HTTPS, Bearer access token
        ▼
┌───────────────────────────────┐
│  API Gateway (own service)     │  public TLS; validates access token via JWKS
│  route / rate-limit / log      │  issues signed internal identity assertion
└──────────────┬────────────────┘
        │      │  internal HTTPS + service mTLS + identity header (mTLS-only route)
   ┌────┴──────┴──────┬─────────┬───────────┐
   ▼                 ▼         ▼           ▼           ▼
┌──────┐   ┌───────┐ ┌──────┐ ┌──────┐ ┌──────────┐
│ auth │   │ market│ │ biz  │ │ comm │ │analytics │
└──┬───┘   └──┬────┘ └──┬───┘ └──┬───┘ └────┬─────┘
   │          │         │        │          │
   └──────────┴────┬────┴────────┴──────────┘
                   ▼
        PostgreSQL (one instance)
        schemas: auth | market | biz | comm | analytics
        one DB role per service, role sees own schema only
                   ▲
        ┌──────────┴───────────┐
        │  Redis (shared infra) │  rate-limit / cache / broker tokens
        └──────────────────────┘

Async: outbox tables per schema -> message broker (Redis Streams first,
        later NATS/Kafka) -> consumers in each service.
Object storage: S3-compatible (image/documents), per-service buckets.
```

Two traffic classes:
- **Public path** — mobile → gateway → service. Gateway validates the user's
  access token, then signs a fresh short-lived internal identity assertion
  (claims: `sub`, `sid`, `scope`, `exp`).
- **Internal path** — service → service. Not reachable from the public edge.
  Authed by mutual TLS plus the same identity assertion. Clients can never
  reach a service directly; the gateway is the only public listener.

---

## 3. Provider Comparison & Assignment

Data was gathered from vendor public docs where WebSearch worked; several
limits could not be re-verified this session and are marked **(verify)**.
Assigned providers are recommendations with freedom to swap any service.

| Provider | Genuine free tier | Docker service | Postgres free | Needs card |
|---|---|---|---|---|
| Oracle OCI | Ampere A1 4 OCPU / 24 GB RAM, 200 GB block | yes (VM) | self-host on VM | usually yes |
| Google Cloud | e2-micro always-free, Cloud Run 2M req/mo | yes (Run) | no free; Cloud SQL not free | yes |
| Render | web 512 MB, ~750 h/mo, sleeps on idle | yes | free db expires ~30 days (verify) | yes |
| Koyeb | 1 web service, small | yes | small free PG (verify) | sometimes optional |
| Fly.io | pay-as-you-go, no standing free (verify) | yes | no free | yes |
| Supabase | — (hosts DB, not your service) | no | 500 MB free / project | optional |
| Neon | — (hosts DB, not your service) | no | 0.5 GB free, autosuspend | optional |
| Cloudflare | Workers free (not Docker) | no | D1 (SQLite), not PG | no |
| Railway | $5 trial, then pay | yes | no longer free (verify) | yes |
| AWS | 12-mo free tier only | yes | RDS free ~12 mo | yes |

**Recommended placement (initial, low budget):**

| Service | Host | DB | Why |
|---|---|---|---|
| Gateway | Cloudflare DNS + small free edge/VM | none (stateless) | only TLS entry, cheap, redundant |
| auth | Oracle OCI A1 (primary) | `auth` schema on shared PG | biggest free compute, security-critical |
| market | Render or Koyeb | `market` schema | low steady traffic, public storefront |
| biz | Oracle OCI A1 (co-locate with auth) | `biz` schema | heaviest writes, wants the big box |
| comm | Koyeb (WebSocket-friendly) | `comm` schema | long-lived conns, cheap scale-to-zero |
| analytics | Google Cloud Run | `analytics` schema | bursty, scales to zero, CPU spike only |

**Portal rule:** no vendor-proprietary service is required. Every service is a
plain Docker image. Moving `biz` from OCI to Render is a redeploy of the same
image + new env, no code change. The one shared item is PostgreSQL, which
starts as one deployment and splits per §7.

**Honest constraint:** most full free VMs (OCI, GCP, AWS, Render, Fly) ask for
a card at signup even at $0. If a card is not available, the workable
card-free set shrinks to Koyeb, Supabase/Neon (for the DB only) and
Cloudflare (DNS/edge). This is accounted for in §3.1 recommendations, not in
the architecture: the architecture is portable either way.

---

## 4. API Gateway Architecture

Own service, stateless, horizontally deployable. Responsibilities:

1. TLS termination (HTTPS everywhere).
2. **Access-token validation** against auth's JWKS (RS256), cached with key
   rotation. No upstream auth call per request.
3. Route by path prefix → service (`/auth/*` → auth, `/market/*` → market).
4. Rate limiting (Redis-backed, replaces in-process limiter).
5. Issue **internal identity assertion** — a short-lived (≤ 60 s) signed JWT
   using the gateway's own keypair, sent as header `X-Internal-Identity` to
   services over a mutually-TLS channel.
6. Request validation, versioning (`/api/v1`), logging, timeouts, health
   checks, error normalization.
7. Reject any client-supplied `X-Internal-Identity` / `X-User-*` header
   (strip, then overwrite). Clients cannot forge identity.

**Gateway high availability (no single point of failure):** two gateway
instances behind Cloudflare DNS load balancing + health check. Gateway is
stateless, so any instance serves any request. Redis (or a managed cache) is
the only shared state. This is the "affordable" redundancy: keep the gateway
cheap and duplicated, because it is the one thing everything passes through.

**Gateway owns the secure signing keypair** shared only with services. Auth
owns the RS256 private key and exposes public JWKS. Two distinct key pairs,
two distinct trust directions.

---

## 5. Authentication & Security Architecture

1. **RS256.** Auth service holds the private key only; publishes public key at
   `/.well-known/jwks.json`. Gateway + services verify with the public key.
2. **Short-lived access token** (e.g. 5–15 min). Refresh token (rotated,
   `refresh_jti`, 30 days) stays a client↔auth concern only.
3. **Service-to-service.** Gateway signs identity assertions; services verify
   signature + `exp` + `aud`, and only accept them on the internal TLS
   listener. mTLS certs issued per service.
4. **Never trust client identity headers.** Stripped at gateway.
5. Secrets via environment only (`.env` / secret manager), never in images.
6. Continues existing: Argon2 password/PIN hashing, `+234` normalization,
   rate limiting, audit logging.

---

## 6. Database Architecture

### 6.1 One instance, five schemas, five roles

```
CREATE ROLE svc_auth/svc_market/svc_biz/svc_comm/svc_analytics
  WITH LOGIN + unique strong password;
CREATE SCHEMA auth;   GRANT ... ON SCHEMA auth   TO svc_auth;   -- ownership
CREATE SCHEMA market; GRANT ... ON SCHEMA market TO svc_market; ...
```

Each service's SQLAlchemy `Base` uses `schema="<name>"` and connects as its
own role. Postgres `search_path` is pinned to that role's schema. No role has
grants on another schema. No cross-schema FK is possible (PG requires FK
target to be in same schema with permission to it, so this enforces the rule).

### 6.2 Ownership matrix

| Table | Schema | Owner service | Other services may read? |
|---|---|---|---|
| users, user_sessions | auth | auth | write/read only via auth API |
| businesses, branches, roles, business_memberships | biz | biz | read via biz API (EMBEDDED user_id uuid only) |
| products, storefronts, categories, listings, reviews, orders | market | market | none direct |
| inventory, sales, expenses, customers, suppliers, debts, receipts, purchases | biz | biz | none direct |
| chat_messages, conversations, delivery_status, push_prefs | comm | comm | none direct |
| analytics_* (materialized/rollups) | analytics | analytics | none direct |
| outbox_* (per schema) | each | each | none direct |

**Rule enforced in code and DB:** services never join another service's
tables. When `biz` needs user display info, it stores the `user_id` UUID and
calls `auth`'s internal `/internal/users/{id}` (or reads an auth-published
projection) — never a cross-schema query.

### 6.3 Breaking the two cross-service references

- `businesses.owner_id` → keep the `owner_id` UUID column, **drop the DB FK**.
  Biz stores the UUID and verifies ownership through an auth-internal call at
  write time. Referential safety moves from "FK constraint" to "service call +
  event".
- `business_memberships.user_id` → same: keep UUID, drop FK, auth is the
  source of truth for "user exists / active".
- `auth/service.py::_find_user_by_business_name` → replace the join with a
  call to a biz-internal endpoint `GET /internal/businesses/by-name` (or move
  this login path to the gateway, which calls both). Reduces to an index
  lookup, no cross-schema join.

### 6.4 Eventual separation (per-service Postgres)

Because each service already:
- uses its own schema (movable with `pg_dump --schema`),
- accesses only its own tables (no cross-FKs),
- talks cross-service over APIs/events (not joins),

moving `biz` to its own instance later = point `biz` at a new `DATABASE_URL`,
run its schema migration there, replay its outbox, and shrink the shared
instance. No application rewrite.

---

## 7. Event-Driven Communication

Per-schema **transactional outbox** table: a write to `sales` and an insert to
`outbox` commit in the same DB transaction. A poller (or logical replication)
publishes outbox rows to a broker. Consumers are idempotent.

- **Broker:** Redis Streams first (free-ish, already a dependency for
  rate-limit). Move to NATS or Kafka only when throughput demands it.
- **Idempotency:** every event carries a unique `event_id`; consumers insert
  into a `processed` table with a unique key and skip duplicates.
- **At-least-once + retry:** publishing is within the DB transaction, so no
  "lost write". Consumers retry with backoff; failures go to a dead-letter
  stream for inspection.
- **Important finance rule:** a sale, expense, or inventory change is one
  in-DB transaction in `biz` that also writes its outbox row. The event is a
  *side effect* of the committed write, never the write itself. No important
  transaction depends on five synchronous cross-cloud hops.

Example events: `auth.user.registered`, `auth.user.phone_linked`,
`market.listing.to_verify` (analytics/compliance), `biz.sale.recorded`
(analytics), `comm.message.sent`.

---

## 8. Offline-First Architecture (biz service + mobile)

- Mobile keeps a local SQLite store for `biz` data (sales, expenses,
  inventory, customers, debts).
- Writes queue locally with `uuid` + `client_ts` + `version`.
- On reconnect, client pushes queued ops to `POST /biz/sync` (idempotent by
  client `uuid`). Server applies under a transaction, returns server state +
  change events to replay.
- **Conflict rule for financial records:** server wins on quantity/amount
  conflicts only with an explicit, logged merge marker; the business owner's
  last confirmed value is never silently overwritten. Offline-created records
  are marked `synced_from_offline=true` and retain original timestamps.
- No invented records are discarded: duplicates prevented by client `uuid`
  uniqueness, not by dropping.

---

## 9. Docker & Deployment Structure

```
deploy/
  gateway/Dockerfile            # FastAPI (or lightweight ASGI) proxy
  services/auth/Dockerfile
  services/market/Dockerfile
  services/biz/Dockerfile
  services/comm/Dockerfile      # uvicorn + websockets
  services/analytics/Dockerfile
  infra/docker-compose.yml      # local dev: postgres(+5 schemas/roles), redis, all services
  infra/*.env.example
```

Each image: `HEALTHCHECK`, restart policy, CPU/memory limits, structured JSON
logs to stdout, own env file. Produce identical images for dev/staging/prod;
only env + secrets differ. Each service deploys standalone — no rebuild of
others.

---

## 10. Monitoring & Backups

- **Central:** Prometheus metrics endpoint per service (CPU, RAM, latency,
  failure rate, queue depth); centralized log drain (one free-tier log store
  if possible, else per-service stdout + a lightweight aggregator on the OCI
  VM). Health page with per-service up/down and last-check.
- **Backups:** `pg_dump` of the whole instance nightly + WAL/PITR if host
  supports it. Critical: store backups in object storage on a **different
  provider** (e.g. Cloudflare R2 free 10 GB, or Backblaze B2) so losing one
  cloud does not delete all recovery copies. Do a restore test monthly.
- **Migration tracking:** Alembic per service (five `alembic/versions` trees,
  one per schema), versioned and applied by the service's own startup or a
  release step.

---

## 11. Cost Estimate (initial, all-free assumption)

| Item | Provider | Est. $/mo |
|---|---|---|
| auth + biz on OCI A1 | Oracle Always Free | 0 |
| market | Render or Koyeb free | 0 |
| comm | Koyeb free | 0 |
| analytics | GCP Cloud Run free | 0 |
| gateway ×2 + DNS | Cloudflare free | 0 |
| PostgreSQL | Neon/Supabase free **or** OCI VM | 0 |
| Redis | OCI VM **or** a free managed trial | 0 |
| Object storage | Cloudflare R2 free 10 GB | 0 |
| **Total** | — | **≈ $0** |

Risks to $0: free tiers change, idle sleep latency, provider may need a card
to verify, some Postgres free tiers expire. Tracked, not silently assumed.

---

## 12. Data Flow (mobile → gateway → services → DB)

1. User opens app, logs in → `POST /auth/login` → gateway → auth → `auth.users`.
2. Auth returns RS256 access + refresh. Mobile stores both.
3. Every later call hits gateway with `Authorization: Bearer <access>`.
4. Gateway fetches JWKS (cached), verifies token, strips client identity
   headers, signs `X-Internal-Identity`, forwards to the right service via mTLS.
5. Service verifies assertion, runs against its own schema only, returns.
6. If a write must notify another service, the service commits its data plus
   an outbox row in one transaction; the broker delivers the event; the
   consumer applies idempotently.

---

## 13. Migration Plan (preserves data)

Ordered, each step reversible and tested before the next. **No step drops a
table row.** Existing users, businesses, memberships, sessions survive.

**Phase A — schema split, no redeploy yet**
1. Create five schemas + five roles on the live Postgres.
2. Add migration `20261212_01_split_schemas`: `ALTER TABLE ... SET SCHEMA`
   (users/sessions→auth; businesses/branches/roles/memberships→biz).
3. Drop only the two cross-service FK constraints (`owner_id`, `memberships.user_id`).
   Keep the columns and indexes.
4. Fix ownership: each schema owned by its role; grants swapped; `search_path`
   per role.
5. Rewrite `auth/service.py::_find_user_by_business_name` to call biz-internal
   (or gateway), removing the cross-module `join(Business)`.
6. Run full test suite. Data integrity check: row counts before/after match.

**Phase B — auth RS256 + gateway**
7. Add keypair generation + JWKS endpoint to auth; keep HS256 verify as
   fallback for one release (dual-verify) so old tokens keep working.
8. Spin up gateway; cut `api.tradefair.com` DNS to gateway; app's base URL
   unchanged.
9. Flip to RS256-only after refresh tokens rotate out (≤ 30 days).

**Phase C — extract services**
10. Extract `market`, `comm`, `analytics` as new services/modules into their
    schemas (greenfield — no data migration, just new tables).
11. Introduce outbox + Redis Streams; wire events.
12. Add offline sync for biz (mobile SQLite + `POST /biz/sync`).

**Phase D — multi-cloud placement**
13. Deploy each service as Docker to its assigned provider; internal mTLS;
    gateway routing by service.
14. Monitoring + backups + restore test.
15. Later optional: move hottest schema to its own Postgres instance (§6.4).

Each phase is its own merge; the app keeps working end to end after every
phase.

---

## 14. Open Items for Your Review

1. **Provider card requirement** — do you have a card for OCI/GCP/Render
   signup, or should we commit to the card-free set (Koyeb + Neon/Supabase +
   Cloudflare)?
2. **Broker choice** — Redis Streams now vs NATS from day one?
3. **Access token lifetime** — confirm 5–15 min is acceptable (more re-auth,
   less stolen-token blast radius).
4. **Greenfield services order** — market first, or biz (sales/inventory)
   first, since those are the real product?