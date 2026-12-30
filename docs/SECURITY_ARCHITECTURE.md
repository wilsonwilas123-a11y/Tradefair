# Security architecture: inventory and status

This is the map of every security control the TradeFair backend uses, where it lives, and what
state it is in. Each row names the module that implements it. Anything not verified in code is
listed under **Open items**, not counted as done.

Related: `SECURITY_AND_SCALING.md` (rationale and measurements), `MAZE_TRIP_POLICY.md`,
`ACCESSIBILITY_CHALLENGE.md`, `MOVEMENT_CALIBRATION.md`, `KEY_MANAGEMENT.md`.

## 1. Request path (outermost first, as wired in `app/main.py`)

| Layer | Module | What it does | Default state |
|---|---|---|---|
| Maze (decoys, honeytokens, canary, tarpit) | `core/maze.py` | Serves decoy responses to probes, records trips, feeds IP blocking | On (`MAZE_ENABLED`) |
| Behavioral detection | `core/behavioral.py` | Flags authenticated 404 probing into the risk feed. Never alters responses | On |
| Request signing ("the lock") | `core/request_signing.py` | HMAC-SHA256 over method, path, query, timestamp, nonce and body, with a per-user derived key. Replay nonces, 300 s skew | **On** (`REQUEST_SIGNING_REQUIRED`) |
| Route tokens (Layer 4) | `core/route_tokens.py` | `/api/r/{token}/…` rewrites to real routes, HMAC-bound, 900 s TTL | **Off** (`ROUTE_TOKENS_REQUIRED=False`) |
| CORS | `main.py` | Origins from `CORS_ALLOWED_ORIGINS`. Localhost only by default | Dev origins only |
| Rate limiting | `core/rate_limit.py` | Global per-subject and per-IP budget (`RATE_LIMIT_*`), shared-origin factor | On |
| Security headers and IP blocker | `core/security_middleware.py` | `nosniff`, `X-Frame-Options: DENY`, referrer policy, HSTS and CSP in production, IP block list, suspicious-pattern check | On |

## 2. Authentication and sessions

| Control | Module | Notes |
|---|---|---|
| Password hashing | `core/security.py` | Argon2 (`argon2-cffi`) |
| Access tokens | `core/security.py`, `core/keys.py` | RS256 with a `kid`-selected keyset. Algorithm pinned per call. Issuer and audience checked |
| Legacy HS256 | `core/config.py` | `JWT_ALLOW_HS256_LEGACY` must be false in production (enforced at startup) |
| Keyset | `core/keys.py` | Production must load a mounted keyset (enforced). Rotated keys kept 30 days |
| Sessions | `modules/auth/models.py` | Idle logout after 20 days. Server-side session rows carry trust tier and step-up state |
| Login lockout | `core/maze_depth.py`, `core/rate_limit.py` | Per-account depth: puzzle at 3, 5 s tarpit at 6, 1 h ban at 10. Account-level only |
| Login puzzle | `core/maze_puzzle.py`, `modules/auth/challenge_router.py` | Canvas puzzle on every login |
| Device attestation | `core/attestation.py` | Required (`ATTESTATION_REQUIRED=True`) |
| Proof of work, register | `core/proof_of_work.py`, `core/hashcash.py` | Required (`POW_REQUIRED_REGISTER=True`). 18-bit floor, per-device climb capped at 20 bits, claims bound to purpose |
| Proof of work, login | same | **Off** (`POW_REQUIRED=False`). Login relies on the puzzle, by design |
| Password reset | `modules/auth/service.py` | Tokens valid 30 minutes |

## 3. Trust tiers and step-up

| Tier | Source | Admin routes | Payout and fund-moving routes |
|---|---|---|---|
| `visual` | canvas maze challenge | pass | step-up required |
| `oauth_delegated` | OAuth provider (maze-exempt, the provider does identity and anti-bot) | pass | step-up required |
| `accessible` | accessible challenge (lower trust) | step-up required | step-up required |
| `stepped_up` | SMS code verified | pass | pass |

- Step-up codes are stored as SHA-256 hashes with an expiry and an attempt counter
  (`modules/auth/session_stepup.py`).
- Gates: `core/deps.py` (`require_trusted_session`, `require_payout_step_up`).
- Admin routes: every `/api/v1/admin/*` route, plus the payment summary admin route.
- Payout routes: payout-account, withdrawals and balance. The four payout-adjacent routes are each
  decided on its own (table below). None uses a blanket rule.

### 3a. Payout-adjacent routes (decided one by one)

| Route | Kind | Gate | Why |
|---|---|---|---|
| `GET /payments/banks` | read-only reference data (Paystack bank list) | authenticated user, no step-up | Nothing is changed and no money moves. A step-up here would only add friction. Anonymous calls get 401 (`tests/test_payout_adjacent_routes.py`) |
| `POST payout-account/step-up` | issues an SMS code | business owner, verified phone, service-age check, plus the limits below | It is the only way a limited session lifts its step-up, so it must stay open to limited sessions. It is therefore the most protected route in the set |
| `POST payout-account/cancel-pending` | state change, moves no money | business owner (`owner_only`) and service-age check. Open to limited sessions | Cancelling a pending change only reduces risk. Blocking it under a limited session would stop a real owner from undoing an attacker's change |
| `POST payout-account/report-compromise` | state change: freezes payouts, clears pending changes, revokes other sessions | business owner, **plus `require_payout_step_up`** | A stolen limited session could otherwise lock the real owner out of their business. The owner can still use it after one SMS code |

Step-up issuing protections (`modules/payments/service.py`, `request_payout_stepup`):

- Verified phone required.
- Resend cooldown of `OTP_RESEND_SECONDS` (60 s) per user and purpose, with `Retry-After`.
- At most `OTP_REQUESTS_PER_WINDOW` (3) requests per `OTP_REQUEST_WINDOW_SECONDS` (900 s) per user and purpose.
  The counter is Redis-backed when `REDIS_URL` is set. Production requires it, so the limit holds across all
  app replicas. It is keyed by user and purpose, not by business, which is the stricter choice.
- Codes expire after `OTP_TTL_SECONDS` (600 s). Each code allows `OTP_MAX_ATTEMPTS` (5) tries, after which
  it is burned. Codes are single-use and bound to one purpose, so a payout-change code cannot authorise a
  withdrawal.

IDOR coverage (`tests/test_payout_adjacent_routes.py`): a caller who is not an owner of the target business
gets 404 on step-up, cancel-pending, report-compromise and the payout PUT. A staff member with a non-owner role
gets refused on cancel-pending. A limited session gets the step-up response on report-compromise, and the
owner can complete the route after one code. Removing the gate makes the limited-session test fail (checked by
mutation).

## 4. Anti-abuse and depth scoring (Layer 5)

- IP depth adds a short delay only (0.5 s per failure).
- Account depth drives the puzzle (3+), tarpit (6+) and ban (10+).
- An IP is banned only after 50 or more failed attempts against distinct accounts within 900 s.
- A successful login resets only that account's depth.
- Honeytoken, canary and challenge-replay trips count toward IP blocking at threshold 3.
  Fingerprint-flag and heuristic signals are watch-only (`docs/MAZE_TRIP_POLICY.md`).
- Movement scoring is **log-only**. It cannot be enforced until a calibration pass is documented
  (`MOVEMENT_SCORING_CALIBRATED=False`, enforced at startup in production).

## 5. Data protection

| Control | Module | Notes |
|---|---|---|
| Audit log | `core/audit_log.py`, `core/audit_crypto.py` | Encrypted to a public key (SealedBox, `AUDIT_LOG_MODE=asymmetric`). Public API holds only the public key. Production requires `AUDIT_LOG_PUBLIC_KEY` (enforced) |
| Uploads | `core/uploads.py` | 5 MB cap. Content type checked against magic bytes |
| Log hygiene | `core/log_retention.py`, `logs.py` (AI service) | Access log has method, path, status and latency only. AI service log redacts tokens, amounts and contact details |
| Migrations | `alembic/env.py` | `disable_existing_loggers=False`. Every migration path goes through this file |

## 6. Payments

| Provider | Webhook verification | When the secret is missing |
|---|---|---|
| Paystack | HMAC-SHA512 over the raw body | Refuses to start |
| Stripe | Signed timestamp and `v1` HMAC-SHA256 | Webhooks refused |
| Interswitch | Callback hash, constant-time compare | Refuses to start |
| Local dev | HMAC-SHA256 | Random per-process key. Refused in every environment except local, dev and test. Refused in production (enforced) |

All verification uses constant-time comparison.

## 7. Internal services

- **AI service** (`ai_service/main.py`): every route except `/health` requires
  `X-TradeFair-Service-Key`, compared in constant time. The shared secret is required at startup
  and an empty value is rejected.
- **Network isolation** (`deploy/docker-compose.prod.yml`, `ai_service/Dockerfile`):
  - The `ai` service has **no `ports:`, no `expose:`, and no `EXPOSE` in its Dockerfile**. Nothing on the
    host or the public edge can reach it.
  - It joins only a private bridge network named `ai`. The only other member is `app`, which reaches the
    service at `http://ai:8100`. `nginx` stays on the default network and cannot resolve or reach the AI service.
  - The service key stays required on the internal network. Isolation is the primary control and the key is
    defence in depth, so a compromised neighbour still cannot call the service freely.
  - Verification: `deploy/verify_ai_isolation.sh` runs on the Docker host. From a container on the default
    network it attempts a TCP connect to `ai:8100` by name and by IP. Both must fail at connect, before any HTTP
    or key check. A positive control from the `ai` network must succeed, so a stopped service cannot pass by
    accident. The static guards in `tests/test_ai_service_isolation.py` run in CI and stop the port
    from being published again.

## 8. Production startup guards (`create_app`)

The app refuses to start in production unless:

1. `SECRET_KEY` is not the development default.
2. `REQUEST_SIGNING_SECRET` is not the development default (when signing is required).
3. `JWT_ALLOW_HS256_LEGACY` is false.
4. A JWT keyset is mounted.
5. `REDIS_URL` is set (shared state across workers).
6. `AUDIT_LOG_PUBLIC_KEY` is set (asymmetric audit mode).
7. `PAYMENTS_DEV_PROVIDER` is false.
8. `CORS_ALLOWED_ORIGINS` lists real origins with no localhost entry.
9. `MOVEMENT_SCORING_CALIBRATED` is false, or a complete calibration record exists.

Each guard is pinned by a test (`tests/test_security_startup_hardening.py`,
`tests/test_environment_guards.py`).

## 9. Dependency status

Checked with `pip-audit` against `backend/requirements.txt`.

| Package | Before | Now | Notes |
|---|---|---|---|
| `pyjwt` | 2.10.1 (22 advisories) | 2.15.0 (0) | JWT verification |
| `python-multipart` | 0.0.20 (12) | 0.0.31 (0) | form parsing |
| `cryptography` | 45.0.7 (13) | 50.0.0 (0) | audit-log and key handling |
| `pillow` | 11.3.0 (77) | 13.0.0 (1, no fixed release yet) | maze image rendering and upload checks |
| `starlette` | 0.41.3 (14) | unchanged | pinned by `fastapi` 0.115.6 |
| `pytest` | 8.3.4 (2) | unchanged | dev-only |

Total: 140 advisories before, 17 now. Each upgrade was applied by regenerating the hash-pinned
file with pip-compile against the existing pins, so the diff contains only the packages listed
above. The full backend suite passes on the upgraded set (931 passed, 6 skipped).

## Open items (not complete)

These are known and not fixed. Each needs a decision or a larger change.

1. **Route tokens are off.** `ROUTE_TOKENS_REQUIRED=False` and no client calls `/api/r/` yet.
2. **Movement scoring is uncalibrated** and runs log-only, by design.
3. **Vulnerable dependencies remain** (17 advisories):
   - `starlette` 0.41.3 (14 advisories), fix is 1.x. Starlette is pinned by `fastapi` 0.115.6, so
     this needs a FastAPI upgrade and its own full test pass.
   - `pillow` 13.0.0 (1 advisory), no fixed release available yet. Re-check on each audit.
   - `pytest` 8.3.4 (2 advisories), fix is 9.x. Dev-only, not deployed.
4. **Payout routes:** decided and gated as in section 3a. Remaining work is an operator check that the
   step-up request limiter is on Redis in the deployed environment (production startup already requires
   `REDIS_URL`).
5. **AI service network isolation:** the configuration is in place (section 7). It is **not yet verified
   live**. Docker was not available in the environment where this was written, so
   `deploy/verify_ai_isolation.sh` has not been run. Run it on the Docker host before relying on it.
   Also not decided: `internal: true` on the `ai` network is not set, because it would also cut the AI
   service's outbound route to any model server it reaches on the host. Decide whether that route is needed.
6. **AI service `/health` is unauthenticated.** It returns provider state (cooldowns, key counts) and is
   used by the Docker healthcheck. It is no longer reachable from outside the private network, which limits
   the exposure. Still open: either trim the response to `status` only, or require the service key for detail.
7. **Not verified live:** cross-origin reads of `X-TF-Server-Time` and `X-Step-Up-Required`,
   real-device WebView behaviour, admin cross-origin behaviour, and a screen-reader pass.
8. **Operational setup:** `REDIS_URL`, `AUDIT_LOG_PUBLIC_KEY`, `CORS_ALLOWED_ORIGINS` and a
   mounted keyset must be provisioned before the production guards let the app start.
