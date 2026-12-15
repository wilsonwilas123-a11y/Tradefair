# TradeFair 5-Service Backend Split — Design

## Intent

Split TradeFair's monolithic FastAPI backend into 5 services hosted across free-tier platforms to maximize compute resources (Oracle's 4 CPU/24GB RAM, etc.) while keeping performance high.

## Goals

- **Zero hosting cost** — all services on free tiers
- **High performance** — Oracle Cloud handles auth + payments (high-traffic)
- **Simple ops** — one PostgreSQL database, not five
- **Fast responses** — sub-200ms on Nigerian networks

## Non-goals

- Microservices at scale (this is 5 services, not 50)
- Multi-region redundancy (not needed for MVP)
- Event-driven architecture (adds complexity without traffic)

## Anti-goals

- Splitting the database (sync hell, inconsistent reads)
- Over-engineering inter-service communication (HTTP is fine)
- Premature optimization (start monolith-ish, split when pain appears)

## Constraints

| Platform | Free Tier | TradeFair Use |
|----------|-----------|---------------|
| Oracle Cloud | 4 ARM CPU, 24GB RAM, 200GB disk | Auth + Payments + PostgreSQL |
| Cloudflare Workers | 100K req/day, 10ms CPU | Marketplace search (edge caching) |
| Render | 750 hrs/mo, 512MB RAM | Businesses CRUD |
| Fly.io | 3× 256MB VMs | Notifications (async) |
| Railway | $5 credit/mo | Backup for Fly.io or Render |

## Service Split

| # | Service | Endpoints | Hosting |
|---|---------|-----------|---------|
| 1 | Auth | `/auth/*` (register, login, OAuth, OTP, PIN, sessions, reset) | Oracle Cloud (2 CPU, 6GB) |
| 2 | Payments | `/payments/*`, `/sales/*`, `/records/*` | Oracle Cloud (2 CPU, 6GB) + Cloudflare cache |
| 3 | Businesses | `/businesses/*`, `/branches/*`, `/rbac/*` | Render (512MB free) |
| 4 | Marketplace | `/marketplace/*`, `/listings/*`, `/search/*` | Cloudflare Workers + D1/KV |
| 5 | Notifications | `/notify/*` (SMS, email, OTP, push) | Fly.io (3× 256MB) |

## Database Strategy (Option A)

**Single PostgreSQL on Oracle Cloud** — all services connect:
- PostgreSQL runs on Oracle (same VPC as Auth + Payments)
- Render, Cloudflare, Fly.io connect over public internet (TLS)
- Connection pooling via PgBouncer on Oracle

Why: no data sync, simpler transactions, consistent reads.

## Inter-Service Communication

| Pattern | Example |
|---------|---------|
| Direct HTTP | Businesses → Auth (verify token) |
| Shared JWT | All services validate same PyJWT tokens |
| Cloudflare cache | Marketplace GETs cached at edge |

No message queue. Use FastAPI `BackgroundTasks` for async work.