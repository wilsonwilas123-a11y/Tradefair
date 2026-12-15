# Moving one TradeFair service to another cloud

Last updated: 2026-12-15. Scope: the foundations slice (env config, service
registry, internal channel, `/health/services`, Postgres schemas + roles, this
guide). **No service is deployed off the monolith yet** — everything below is
what has been built so that the first move is a config change, not a rewrite.

## 1. The five logical services

| Service | `ServiceName` | Path prefix | Env var (its base URL) | Postgres schema | Role |
| --- | --- | --- | --- | --- | --- |
| Auth | `auth` | `/auth` | `AUTH_SERVICE_URL` | `auth` | `svc_auth` |
| Businesses | `businesses` | `/businesses` | `BUSINESSES_SERVICE_URL` | `biz` | `svc_biz` |
| Marketplace | `marketplace` | `/marketplace` | `MARKETPLACE_SERVICE_URL` | `market` | `svc_market` |
| Communication | `communication` | `/communication` | `COMMUNICATION_SERVICE_URL` | `comm` | `svc_comm` |
| Analytics | `analytics` | `/analytics` | `ANALYTICS_SERVICE_URL` | `analytics` | `svc_analytics` |

Single source of truth: `backend/app/core/service_registry.py`
(`SERVICE_PREFIXES`, `_SERVICE_URL_FIELDS`, `get_service_url()`,
`get_routing_table()`).

## 2. Blank URL means co-located — and that is the default

`get_service_url(name)` returns `None` when the env var is unset **or empty or
whitespace**. `None` means "this service runs inside this process".

Consequences, by design:

- No HTTP call is ever made for a co-located service. In-process code paths are
  used instead, so today's single-cloud deployment pays zero network latency and
  has no extra failure modes.
- `InternalServiceChannel.base_url(name)` / `.request(name, ...)` raise
  `ServiceColocatedError` if you try to HTTP a co-located service. That is a bug
  signal, not a fallback: it means a caller chose the network path when the local
  path was available.
- `GET /health/services` reports `mode: "colocated"` with `base_url: null`.

```bash
# all co-located (today's behaviour)
AUTH_SERVICE_URL=
BUSINESSES_SERVICE_URL=

# businesses lives elsewhere; everything else stays local
BUSINESSES_SERVICE_URL=https://biz.internal.example.com
```

## 3. Reading the routing table

```bash
curl -s localhost:8000/health/services | jq '.[] | {name, prefix, base_url, mode}'
```

| `mode` | Meaning | Action |
| --- | --- | --- |
| `colocated` | blank URL, runs in this process | none |
| `remote` | URL set, `GET {url}/health` returned 2xx | none |
| `unreachable` | URL set, probe failed or timed out (2 s) | check the deployment, DNS, or clear the URL to fall back |

The endpoint is unauthenticated (like `/health`) and never rate limited; it
always answers 200 so an orchestrator can use it as a liveness probe. One
response = the whole placement table. `backend/app/modules/system/router.py`.

## 4. Steps to move one service (worked example: `businesses`)

Today a move is *prepared*, not *green* — see §6 for the blockers. When those are
cleared, the sequence is:

1. **Deploy the same image again**, with that service's routers enabled and its
   own environment. Cloud A or cloud B does not matter: nothing in
   `app/core/` references a provider.
   - `DATABASE_URL` → the Postgres it should use, role `svc_biz`
     (`search_path` already pinned to the `biz` schema by
     `backend/deploy/infra/init_roles.sql`).
   - `BUSINESSES_SERVICE_URL` stays blank **on that instance** — it is the one
     that *is* businesses.
   - `AUTH_SERVICE_URL` → the URL of the instance that serves auth.
2. **Point the old (now gateway-facing) instances at the new one** by setting
   `BUSINESSES_SERVICE_URL=https://<biz-host>` there. Every internal call from
   that process now goes over HTTP; the in-process call sites stop being used.
3. **Verify with the health table**: `businesses` flips from `colocated` to
   `remote`. If it reads `unreachable`, the URL, DNS, or the service's own
   `/health` is wrong — nothing else has to be debugged.
4. **Update the routing row.** When `deploy/gateway` exists, that table is the
   gateway's route map. Until then the table served by `/health/services` *is*
   the routing table of record and step 4 is a no-op, because clients still talk
   to a single deployable.
5. **Roll back** by blanking the env var. Co-location resumes immediately; no
   migration, no redeploy of code.

No file under `app/modules/` changes in any of these steps.

## 5. What is wired up right now

- `app/core/config.py` — the five `*_SERVICE_URL` fields (default `None`), plus
  `.env.example`, `.env.staging.example`, `.env.prod.example`.
- `app/core/service_registry.py` — names, prefixes, env mapping,
  `get_routing_table()`.
- `app/core/service_channel.py` — `InternalServiceChannel`,
  `ServiceColocatedError`, trailing-slash normalisation, `aclose()`.
- `app/modules/system/router.py` — `GET /health/services`.
- `app/core/security_middleware.py` — `/health*` exempt from rate limiting and
  from the security-path checks, by prefix rather than by exact path.
- `alembic/versions/20261215_02_service_schemas.py` — creates the five schemas on
  Postgres; no-op on SQLite. **It moves no tables and drops no foreign keys.**
- `backend/deploy/infra/` — `init_roles.sql` + README for the per-service roles.

## 6. Known gaps before a real split (do not skip these)

These are deliberate phase boundaries, not oversights:

1. **Cross-module join still exists.** `app/modules/auth/service.py` joins
   `Business` (`join(Business, Business.owner_id == User.id)`), and
   `businesses.owner_id` / `business_memberships.user_id` still have real DB
   foreign keys to `users`. Auth and businesses therefore must still share one
   database. Removing them is Phase A in
   `docs/superpowers/specs/2026-12-15-multicloud-services-design.md` §6.3.
2. **Tables are still in `public`.** The five schemas are empty containers. Phase A
   step 2 of the spec (`ALTER TABLE ... SET SCHEMA`, migration
   `20261212_01_split_schemas`) is what actually moves them; that is also when the
   per-service roles in `init_roles.sql` start mattering.
3. **No gateway deployable yet.** `deploy/gateway` is the next slice. Until it
   exists there is no public routing table to update — §4 step 4.
4. **Auth is still HS256.** `config.py` signs with a shared `SECRET_KEY`. A
   service on another cloud cannot verify tokens without the same secret, so
   RS256 + JWKS (spec §5, Phase B) is a prerequisite for any cross-cloud hop that
   carries a user token. Internal calls today rely on the shared secret being
   distributed, which is acceptable only while everything is co-located.
5. **`InternalServiceChannel` has exactly one consumer today: `/health/services`.**
   No business code path calls another service through it yet. It is the transport
   contract; call sites move onto it in Phase A/B, alongside retries, idempotency
   keys, and the signed internal-identity header (`X-Internal-Identity`, spec §5)
   — none of which exist yet. Adding a call site is the moment
   `ServiceColocatedError` starts paying for itself.

## 7. Costs and provider notes

Nothing in this plan provisions cloud resources or spends money. The
one-provider rule still holds: today's deployment stays a single deployable on a
single provider, with the five `*_SERVICE_URL` slots blank. Preparing
multi-cloud is configuration only; the actual placement decisions happen later,
when an international payment card exists and a second provider is genuinely
worth its cost.
