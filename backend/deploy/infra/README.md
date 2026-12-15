# deploy/infra

Operator-run database setup for the five-service split. Nothing here is
deployed automatically; the commands are run once, by hand, against a
Postgres instance you have already provisioned.

## Files

| File | What it does |
| --- | --- |
| `init_roles.sql` | Creates one login role per logical service (`svc_auth`, `svc_market`, `svc_biz`, `svc_comm`, `svc_analytics`), grants `USAGE, CREATE` on that service's schema, and pins `search_path` to it. |

The schemas themselves are created by Alembic, not here — revision
`20261215_02_service_schemas.py` creates `auth`, `market`, `biz`, `comm`,
`analytics` on Postgres and is a no-op on SQLite.

## Service → schema → role

| Logical service | Path prefix | Schema | Role | Env var for its base URL |
| --- | --- | --- | --- | --- |
| auth | `/auth` | `auth` | `svc_auth` | `AUTH_SERVICE_URL` |
| businesses | `/businesses` | `biz` | `svc_biz` | `BUSINESSES_SERVICE_URL` |
| marketplace | `/marketplace` | `market` | `svc_market` | `MARKETPLACE_SERVICE_URL` |
| communication | `/communication` | `comm` | `svc_comm` | `COMMUNICATION_SERVICE_URL` |
| analytics | `/analytics` | `analytics` | `svc_analytics` | `ANALYTICS_SERVICE_URL` |

An empty base-URL env var means the service runs co-located in this process and
no HTTP call is made to it.

## One-time setup

```bash
# 1. Migrations (creates the five schemas on Postgres; skips on SQLite)
cd backend && alembic upgrade head

# 2. Roles — run as a superuser. Passwords come from your secret manager and
#    are passed in as psql variables; never commit real credentials.
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 \
  -v svc_auth_password="$SVC_AUTH_PASSWORD" \
  -v svc_market_password="$SVC_MARKET_PASSWORD" \
  -v svc_biz_password="$SVC_BIZ_PASSWORD" \
  -v svc_comm_password="$SVC_COMM_PASSWORD" \
  -v svc_analytics_password="$SVC_ANALYTICS_PASSWORD" \
  -f deploy/infra/init_roles.sql
```

`CREATE ROLE` is not transactional and roles are cluster-scoped, which is why
this is a psql script rather than an Alembic revision. The script is idempotent:
re-running it notices `role svc_<x> already exists, skipping` instead of failing.

**Why passwords are psql variables and not `:password` in the SQL body.** psql
does not substitute variables inside dollar-quoted `DO $$ ... $$` blocks, so a
literal placeholder there would create every role with the password `:password`
and fail silently. The script therefore does `SET tf.svc_password = :'x_password'`
(outside the block) and reads it back with `current_setting()` inside.

## Verified behaviour

Run against a local Postgres 18.6 during development (nothing in this repo
provisions cloud resources):

- `alembic upgrade head` created `auth`, `market`, `biz`, `comm`, `analytics`;
  all 7 application tables stayed in `public` and all 8 foreign keys stayed intact.
- `alembic downgrade 20261211_00` left the five schemas in place (intentional),
  and re-running `upgrade head` was a no-op thanks to `IF NOT EXISTS`.
- `init_roles.sql` created the five roles with `rolcanlogin = true`,
  `rolsuper = false`, and `search_path` pinned to their own schema; a second run
  skipped cleanly.
- With `scram-sha-256` auth, the role logged in with the password passed via
  `-v`, and the literal string `:password` was rejected.
- As `svc_biz`: `CREATE TABLE biz.probe` succeeded; `CREATE TABLE comm.nope`
  failed with `permission denied for schema comm`; `SELECT FROM public.users`
  failed with `permission denied for table users`.

## Driver

`requirements.txt` carries `psycopg[binary]` because `.env.prod.example` uses a
`postgresql+psycopg://` URL. Dev and tests keep using `aiosqlite`; installing the
Postgres driver does not change which database is used unless `DATABASE_URL` says
so.

## What this does *not* do (yet)

- It does **not** move any existing table into a schema. Today every table still
  lives where the initial migration (`20261211_00`) put it, and every foreign
  key — including the businesses → users cross-module join — is intact. Table
  moves happen in a later migration phase, once a service is actually scheduled
  onto its own cloud.
- It does **not** create the schemas' owner roles or set row-level security;
  those come with the phase that splits write traffic.
- It does **not** provision infrastructure. No cloud resources are created by
  anything in this directory.
