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
| Login lockout | `modules/auth/router.py`, `modules/auth/service.py`, `alembic 20261229_35` | **Real accounts:** the 5th wrong password locks the account until a completed password reset. Wrong passwords before that report tries left. Per-account depth still sets short tarpit delays. Unknown identifiers keep the generic throttle |
| Login puzzle | `core/maze_puzzle.py`, `modules/auth/router.py` | Canvas maze only for requests that look automated: a missing or tool user agent (curl, python-requests, headless browsers and similar), or an address with `LOGIN_PUZZLE_IP_FAILURES` failed sign-ins. A person never sees it. The server refuses an automated sign-in without a solved maze (`challenge_required`), and that refusal is not counted as a password try |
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
- Account depth 3+ asks sign-in for a silent proof-of-work claim (the app solves it in the background; a person does not see it).
  Depth drives tarpit delays (6+) and the account ban (10+) for identifiers that are not locked. The visible maze is not driven by depth.
- Real accounts lock at the 5th wrong password. The lock clears only on a completed password reset.
- An IP is banned only after 50 or more failed attempts against distinct accounts within 900 s.
- A successful login resets only that account's depth.
- Honeytoken, canary and challenge-replay trips count toward IP blocking at threshold 3.
  Fingerprint-flag and heuristic signals are watch-only (`docs/MAZE_TRIP_POLICY.md`).
- Movement scoring is **log-only**. It cannot be enforced until a calibration pass is documented
  (`MOVEMENT_SCORING_CALIBRATED=False`, enforced at startup in production).

## 4a. Login lock and maze gating

Two rules for sign-in, decided by the product owner:

- **Lock until reset, not a timer.** A real account (identifier matches a user) is locked at the 5th wrong password
  (`LOGIN_MAX_FAILED_ATTEMPTS = 5`). The lock is stored on the user row (`login_locked_at`) and clears only when a
  password reset completes. While locked, the server answers 423 `account_locked` without checking the password, so
  a correct password does not open it. Wrong passwords before the lock answer 401 `invalid_password` with
  "N tries left". Unknown identifiers keep the generic 15-minute throttle and the generic "Invalid credentials." text.
  That is a known trade-off: the remaining-tries message reveals that a real account exists.
- **The maze only for automated requests.** The maze (`challenge_required`, 403) is raised only when the request
  looks automated: an empty or tool user agent, or the address already has at least `LOGIN_PUZZLE_IP_FAILURES`
  (20) account failures. A person's first sign-in carries no maze. The app shows the maze only after a
  `challenge_required` answer, then retries once with the solved token. A refused maze check does not count as a
  password failure.

Code: `modules/auth/router.py` (`_looks_automated`, `_account_locked`, `_challenge_required`),
`modules/auth/service.py` (`lookup_login_user`, `record_failed_password`, `clear_login_failures`),
`frontend/src/services/api.ts` (`login`, `isChallengeRequired`), `frontend/src/screens/auth/LoginScreen.tsx`.
Tests: `backend/tests/test_login_lock.py`, `frontend/src/services/__tests__/login-maze.test.ts`.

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
  - `GET /health` is unauthenticated and returns only `{"status":"ok"}`. It calls no other service.
  - `GET /health/details` returns provider cooldowns, key counts and voice stats. It requires the service key
    and returns 403 `service_auth_required` without it. No caller depends on the detail: the Dockerfile
    healthcheck only needs a 200, and `setup.sh` and the README are updated.
  - Provider keys reach the service through `deploy/ai.env` (git-ignored). The service refuses to start
    without `TRADEFAIR_API_BASE_URL`, `LM_STUDIO_BASE_URL`, `LM_STUDIO_MODEL` and `OLLAMA_BASE_URL`.
    `ai_service/.env.example` lists them.
  - Outbound: the service calls cloud model APIs over HTTPS, Google Gemini among them
    (`generativelanguage.googleapis.com`), and a model server on the Docker host. That traffic goes only
    through `ai-egress`, the non-internal network. See the topology below and open item 5.
- **Network isolation** (`deploy/docker-compose.prod.yml`, `ai_service/Dockerfile`). The AI service is on two
  networks, and only one of them is internal:

  | Network | `internal` | Members | Subnet | Purpose |
  |---|---|---|---|---|
  | `default` | no | `nginx`, `app`, `postgres`, `redis`, `migrate` | Docker default | Public edge and data stores |
  | `ai` | **yes** | `app` (backend), `ai` at `172.28.250.10` | `172.28.250.0/24` | Backend-to-AI calls only. No route to the host or the internet |
  | `ai-egress` | no | `ai` only | Docker default | The AI service's outbound route: cloud model APIs and the host model server |

  - The `ai` service has **no `ports:`, no `expose:`, and no `EXPOSE` in its Dockerfile**. Nothing published
    reaches it.
  - It listens only on its `ai` address (`AI_HOST=172.28.250.10`), not on `0.0.0.0`. A connection to its
    `ai-egress` address on port 8100 is therefore refused at connect, even though that address is on a
    network the host can reach.
  - `nginx` is on `default` only and cannot resolve or reach the AI service. The backend reaches it at
    `http://ai:8100` over `ai`, which is internal.
  - The service key stays required. Isolation is the primary control. The key is defence in depth, so a
    compromised neighbour still cannot call the service freely.
  - **Model server on the host.** The `ai` service maps `host.docker.internal` to the bridge gateway
    (`extra_hosts: host-gateway`). The model server must listen on that gateway address (for example
    `172.17.0.1`), not only on `127.0.0.1`, and its firewall should admit only the Docker bridge subnets.
    `ai.env` must then set `LM_STUDIO_BASE_URL` or `OLLAMA_BASE_URL` to `http://host.docker.internal:<port>`.
    `127.0.0.1` inside the container is the container itself.
  - **Limit of the topology.** Bridge addresses are reachable from the Docker host itself, so a process with root
    on the host may be able to connect to the `ai` address. With the default Docker setup, nothing published
    and no forwarding rule, traffic from outside the host does not reach these addresses. The service key is
    what protects against a process on the host. The live check reports whether the host connects.

### Live verification (run on the Docker host)

```bash
cd /path/to/Tradefair
docker compose -f deploy/docker-compose.prod.yml up -d --build
bash deploy/verify_ai_isolation.sh
```

**Upgrading a stack that ran before this change:** Docker does not change an existing network's `internal`
setting or subnet in place. Run `docker compose -f deploy/docker-compose.prod.yml down` first (without `-v`, so
volumes survive), then `up -d --build`. Otherwise Compose refuses the changed `deploy_ai` network.

The script checks the following. Container names are `deploy-ai-1`, `deploy-app-1` and so on, unless
`COMPOSE_PROJECT_NAME` is set. Network names are `deploy_ai` (internal) and `deploy_ai-egress`.

| Check | What it does | Expected |
|---|---|---|
| A. Compose topology | Reads `docker compose config` | `ai` has no ports or expose; `ai` is internal; `ai-egress` is not; `ai` is on `app` and `ai` only; `ai-egress` on `ai` only |
| B. No host port | Connect to `127.0.0.1:8100` on the host | refused |
| B. Host to AI addresses | Connect from the host to the `ai-egress` address and to the `ai` address | both refused at connect |
| C. Default network | Connect from a container on `default` to `ai:8100` and to the `ai` IP | both refused at connect |
| C. Positive control | Connect from a container on `ai` to `ai:8100` | connects |
| C. Internal has no internet | Connect from a container on `ai` alone to `1.1.1.1:443` | refused (no route) |
| D. Liveness | `GET /health` on the `ai` address, inside the container | `{"status":"ok"}` only |
| D. Details without key | `GET /health/details` without the key | `403` |
| D. Details with key | `GET /health/details` with `X-TradeFair-Service-Key` | `200` |
| E. Gemini outbound | HTTPS to `generativelanguage.googleapis.com` from the container | any HTTP answer. `401` or `403` without a key is a pass. `000` is a failure |
| F. Host model server | HTTP to `LM_STUDIO_BASE_URL` or `OLLAMA_BASE_URL` when it names `host.docker.internal` | any HTTP answer. Skipped when neither points there |

The script never prints the service key. It reads it inside the container.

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
5. **AI service network isolation:** the configuration is in place (section 7). The `ai` network is now
   `internal: true`, and the service's outbound traffic moved to a separate non-internal network, `ai-egress`.
   This replaces the earlier decision to leave `internal` off. The outbound path is kept, and the backend-facing
   network has no route out. **Not yet verified live.** Docker was not available in the environment where this
   was written, so `deploy/verify_ai_isolation.sh` has not been run on a Docker host. Run it before relying on
   the isolation. Host-side connects to the `ai` address depend on Docker host routing, so the script reports
   that result as observed, not as assumed.
   What was run instead: the AI service app under uvicorn on localhost, which confirmed the `/health` and
   `/health/details` behaviour in code, and the AI service test suite (262 passed). Outbound Gemini HTTPS could
   not be tested from the sandbox, which allows only GitHub, npm and PyPI.
6. **AI service `/health` is trimmed (fixed in code).** `/health` returns only `{"status":"ok"}`. Provider state
   moved to `/health/details`, which requires the service key. Still open: the `ai` container's `ai.env` must
   set `TRADEFAIR_API_BASE_URL` to a reachable backend. The config refuses plain HTTP to any non-loopback host
   unless `AI_ALLOW_INSECURE_HTTP=true`. Reaching the backend as `http://app:8000/api/v1` on the private network
   needs that flag. Setting it is an operator decision, not a default.
7. **Not verified live:** cross-origin reads of `X-TF-Server-Time` and `X-Step-Up-Required`,
   real-device WebView behaviour, admin cross-origin behaviour, and a screen-reader pass.
8. **Operational setup:** `REDIS_URL`, `AUDIT_LOG_PUBLIC_KEY`, `CORS_ALLOWED_ORIGINS` and a
   mounted keyset must be provisioned before the production guards let the app start.
