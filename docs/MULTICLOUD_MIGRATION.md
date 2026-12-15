# TradeFair — Multi-Cloud Migration Strategy

**As of:** 2026-12-15. **Nothing is deployed anywhere.** This document records how a
service *would* move, and — critically — which prerequisites are not met yet.
Companion: `docs/ops/service-migration-guide.md` (the operational detail).

## 1. Current placement

All five logical services run in one FastAPI process on one machine. Every
`*_SERVICE_URL` is blank, which means *co-located*: the code never makes an internal HTTP
call, so today there is zero added latency and zero added failure surface from this
architecture. Verify with:

```bash
curl -s localhost:8000/health/services | jq '.[] | {name, mode}'   # all "colocated"
```

## 2. The portability checklist, honestly graded

| # | Requirement | State | Evidence |
| --- | --- | --- | --- |
| 1 | Independent Dockerfile per service | ❌ **missing** | no Dockerfiles exist in the repo |
| 2 | Independently deployable | ⚠️ **half** | one app factory hosts all modules; a service cannot be started alone yet |
| 3 | Env vars for service URLs/config | ✅ done | `app/core/config.py` + registry, `1b86ec5`/`7a515a6` |
| 4 | No cloud-specific code in business logic | ✅ done | no provider name appears under `app/` |
| 5 | Postgres-compatible operations | ⚠️ **half** | models are dialect-neutral and tested on SQLite + Postgres 18.6, but there is no Postgres CI job |
| 6 | Documented export/restore | ⚠️ **half** | procedure below, not yet rehearsed against a production-shaped dataset |
| 7 | Provider-independent object storage | ❌ missing | no storage layer exists (no product images yet) |
| 8 | Provider-independent auth verification | ⚠️ **half** | PyJWT + Argon2, no vendor SDK in the token path; but HS256 shared secret blocks cross-cloud verification |
| 9 | No proprietary services | ✅ done | no cloud SDK is installed |
| 10 | Infrastructure as code | ❌ missing | no compose/k8s/Terraform |
| 11 | DNS/networking documented | ⚠️ **half** | `api.tradefair.com` assumed by the frontend; internal host naming in the ops guide |
| 12 | Backup & DR procedures | ⚠️ half | §5 below |
| 13 | Deployment & rollback procedures | ⚠️ half | §4; rollback by blanking an env var is implemented and tested |
| 14 | Secrets out of source control | ✅ done | only `.env.example`, `.env.staging.example`, `.env.prod.example` are tracked; `.env` is ignored |
| 15 | Move one service without moving the others | ✅ **designed and config-tested** | registry + channel + `/health/services`; no service has actually moved |

## 3. Prerequisites before ANY real move (blocking)

1. **RS256 + JWKS in auth** (spec §13 Phase B). Until then a service on another cloud
   cannot validate a user's token without receiving the shared `SECRET_KEY`.
2. **Phase A database separation**: move tables into schemas, drop only
   `businesses.owner_id` and `business_memberships.user_id` FKs, and replace
   `auth/service.py::_find_user_by_business_name`'s `join(Business)` with a biz-internal
   call. Auth and businesses currently *require* the same database.
3. **A gateway deployable** (`deploy/gateway`) to consume the routing table, or an explicit
   decision that DNS/load-balancer rules do the routing instead.
4. **Per-service Dockerfiles + compose**, so "deploy the same image with different env" is
   a command and not a description.
5. **Retry/idempotency policy on `InternalServiceChannel`** (timeouts exist;
   `Idempotency-Key`, retries and the `X-Internal-Identity` header do not).

Skipping these is how a "config-only" migration turns into an outage. None of them are
done.

## 4. Migration procedure for one service (once §3 is satisfied)

For service `S`, destination cloud `D`:

1. Confirm cost and account eligibility at `D` — verify current free-tier terms, region
   capacity and age requirements *at that moment*; do not assume yesterday's numbers.
2. Provision compute + a Postgres reachable from it; no other service changes yet.
3. `pg_dump --schema=<S's schema>` from the source, restore at the destination, then
   `SELECT count(*)` per table and compare (row counts must match exactly).
4. Build the service's image; deploy to `D` with `DATABASE_URL` for the destination and
   every other `*_SERVICE_URL` pointed at the still-monolithic services.
5. Run that service's test suite against the deployment plus `GET /health`.
6. Update the registry on the *other* instances: set `<S>_SERVICE_URL=https://<host>`.
7. Watch `/health/services`: `S` must flip `colocated → remote`. `unreachable` means the
   URL, DNS, TLS or the service's own `/health` is wrong — nothing else to debug.
8. Monitor error rate and p95 for the agreed window.
9. **Rollback at any point = blank `<S>_SERVICE_URL`** on the other instances. Co-location
   resumes immediately; the destination keeps its copy of the data untouched.
10. Retire the source copy only after a verified window, and only after a fresh backup.

Steps 1–5 happen while the old path still serves traffic, which is what keeps the
migration reversible.

## 5. Backup and restore

- `pg_dump -Fc` per database nightly during any split phase; retain 7 daily + 4 weekly.
- Before every schema move: manual dump, recorded size and row counts, and one **test
  restore into a scratch database** — a backup that has never been restored is a hope.
- SQLite dev databases: `VACUUM INTO 'backup.db'`.
- Object storage for uploads, once uploads exist, behind a provider-independent interface
  (requirement 7 above) so images do not have to be re-plumbed when storage moves.

## 6. Zero-budget / eligibility reality

The immediate budget is zero and the account holder is a minor without a payment card, so:

- Development continues locally (SQLite + a throwaway Postgres in the sandbox), which is
  fully working today.
- Any provider that needs a card, an adult account holder, or identity verification is
  deferred, not worked around. Where a provider requires an adult, a parent or guardian
  must legitimately own the account under that provider's terms.
- The first deployment is **one service on one provider**, not five services on five
  providers. The registry makes later distribution a config edit, which is the whole point
  of the seams built in this phase.
- No provider eligibility, price, region capacity, or free-tier limit is asserted in this
  repository as fact — those are re-checked at migration time. Oracle's Always Free
  ARM capacity is the most promising future candidate precisely because it is compute, but
  it is unverified here.
- Nothing in this plan creates a resource that can bill without explicit approval.
