# TradeFair — Threat Model

**As of:** 2026-12-15 (commit `981bfa6`). Status labels are deliberately blunt:
`mitigated` = implemented **and** covered by a test executed here; `partial` = some
control exists; `open` = not built. Nothing deployed means several threats are
currently out of scope rather than solved.

## 1. Assets

1. User credentials (passwords, PINs) and live sessions (access/refresh tokens).
2. Business financial records — sales, expenses, debts, inventory valuation.
3. Customer and supplier personal data (names, phone numbers, balances) — the most
   sensitive data in the system, and the one a trader cannot afford to leak.
4. Tenant boundary itself (business A must never see business B).
5. Seller verification identity (`TF-XXXXXXXX`, future QR) — trust currency for the
   marketplace.
6. Entitlement/subscription state (revenue + the +234 full-access arrangement).
7. Signing keys (JWT private key; future device and payload-encryption keys).
8. Availability of offline record capture (a trader losing today's sales is a real-world
   harm, not just an uptime metric).

## 2. Actors and trust boundaries

| Actor | Trust |
| --- | --- |
| Business owner (mobile app) | Untrusted input, authenticated principal |
| Employee/cashier (mobile app) | Untrusted, **restricted** by role |
| Buyer (marketplace) | Untrusted, mostly unauthenticated today |
| Backend monolith | Trusted compute |
| Future per-service instances | Semi-trusted: each owns its schema, not the others' |
| Gateway | Trusted router; must not be a single point of failure |
| SMS provider (Termii) | Third party that can spoof delivery and sees OTP/reset codes |
| Cloud provider / DBA | Can read stored data → hence Argon2 hashing and per-service roles |
| Attacker on the network | Sees traffic; TLS is the only protection today |

Boundaries: app ↔ TLS ↔ gateway ↔ service ↔ role-scoped Postgres ↔ object storage ↔
event broker. Each boundary needs its own authentication; crossing one must not imply
trust at the next.

## 3. Threats

### 3.1 Authentication and sessions

| Threat | Status | Control / evidence |
| --- | --- | --- |
| Stolen token replay | **partial** | `sid` bound to a `user_sessions` row; remote logout and logout-all exist; `exp` enforced. No `jti` denylist yet, so a stolen access token is valid for up to 30 min |
| Refresh token reuse | **mitigated** | new `jti` per refresh; old session row invalidated (test) |
| Forged token (`alg: none`, wrong kid, tampered claims) | **mitigated** | `tests/test_auth_keys.py` |
| **Algorithm confusion** (public key used as HMAC secret) | **mitigated** | split verification; attack token assembled by hand with `hmac` and rejected |
| Token minted for another audience accepted | **mitigated** | `iss`/`aud` required on RS256 path |
| Shared-secret leakage compromises every service | **mitigated going forward** | RS256: only auth holds the private key; HS256 accepted only during the migration window |
| Session survives a password reset | **mitigated** | reset revokes all sessions (verified: old access token → 401, old password → 401) |
| Account enumeration via login / reset | **mitigated** | identical generic responses + dummy Argon2 verify |
| Credential brute force | **mitigated** | Argon2 + login attempt limiter + IP blocker + OTP attempt caps |

### 3.2 Authorization and tenancy

| Threat | Status | Control |
| --- | --- | --- |
| IDOR across businesses (`GET /businesses/{other_id}`) | **mitigated** | 404 via `require_business_access` |
| Employee escalating beyond role | **partial** | `BusinessMembership` + `Role` + permission checks exist; no sensitive-financials exclusion has been built yet because there are no financial endpoints |
| Client-supplied identity/business header trusted | **mitigated by absence** | nothing reads such headers today; the gateway must strip them when it exists (planned) |
| Service reading another service's tables | **partial** | roles + `search_path` verified (`svc_biz` denied on `comm`, `public.users`), but all tables are still in `public` and the app connects as one role |
| Cross-module join keeps auth and businesses welded together | **open (by design)** | documented prerequisite; Phase A of the spec |

### 3.3 Eligibility and entitlements (the +234 arrangement)

The product rule is that full access is granted **only** from a verified Nigerian
number, evaluated server-side. Implemented in `app/core/entitlements.py`; the
control column names the test that pins it.

| Threat | Status | Control |
| --- | --- | --- |
| Unverified `+234` number grants full access | **closed** | `register_user` no longer sets `is_phone_verified` from a prefix — it records the number as self-declared and the account stays limited until the OTP challenge completes. `test_unverified_234_does_not_grant_full_access` |
| `access_tier` derived from phone prefix only | **closed** | one evaluator (`evaluate()`), consulted by `require_full_access`, `/auth/me`, `/billing/entitlements` and token issue; `to_user_out` fails closed to limited when no decision is passed |
| Client claims eligibility in a request field | **closed** | no request schema accepts a tier, feature or `is_admin`; the token's `scope` claim is display metadata and `require_full_access` ignores it — `test_tampered_scope_claim_grants_nothing` mints a genuinely server-signed token claiming `scope=full` for an unentitled account and asserts 403 |
| Country selected at signup grants access | **closed** | `users.country_code` is used for normalization and defaults only; flipping it in the database after verification changes nothing. `test_selecting_nigeria_in_the_form_does_not_grant_full_access` |
| Number that merely starts with the digits `234` | **closed** | `matches_full_access()` matches on digits, longest prefix, and rejects a remainder beginning with a trunk `0` or shorter than 8 digits — so `+2340244123456` (a Ghanaian national number normalized with `country_code=NG`) does not qualify. `test_full_access_prefix_rule_is_not_a_plain_startswith` |
| Payment event from a client unlocks premium | **closed for the built path** | there is no endpoint that accepts a payment claim; a subscription moves only through `POST /billing/webhook` after an HMAC check over the **raw body** in constant time. Unsigned and mis-signed bodies return 400 and change nothing, and a signed event cannot be pointed at another account (`test_subscription_is_created_only_by_a_verified_webhook`) |
| Webhook replay extends a period repeatedly | **closed** | `payment_events` has a unique `(provider, provider_event_id)`; the second delivery returns `applied=false` and `current_period_end` is unchanged |
| Expired subscription keeps premium access | **closed** | the decision is computed per request from `current_period_end`; `test_expired_subscription_loses_premium_access` also asserts `require_feature` raises 403 for the same token that worked a moment earlier |
| Admin surface abused by an ordinary user | **closed** | `require_admin` reads `users.is_admin`, which no payload can set (the register request silently drops the field — asserted), and the admin routes return 403 otherwise |
| SIM swap / number-porting fraud to buy full access | **open — G9, mitigated** | changes go through OTP on the new number, keep the old number active until proven, are capped at `PHONE_CHANGE_LIMIT_30_DAYS` counted from the audit trail, revoke the session, and are recorded (`phone.changed` with previous/new number and resulting tier). Residual: whoever receives the SMS is treated as the owner. Needs a second channel on changes; ties into G4 |
| Fabricated `grant_full` override stacking | **closed by design** | `set_override` deactivates the account's previous active overrides, requires a reason, records the actor, and every grant/deny/revoke writes the audit log |
| Entitlements wrongly denied after a schema/incident fault | **mitigated, by policy** | `ENTITLEMENTS_ENABLED=false` is an explicit escape hatch reported as `source="disabled"`; it widens access, so it is a break-glass switch, not a default |

### 3.4 Data and injection

| Threat | Status | Control |
| --- | --- | --- |
| SQL injection | **mitigated** | SQLAlchemy bound parameters everywhere; tripwire patterns on decoded path+query return 400 (`tests/test_security_middleware.py`) |
| Stored XSS reaching a web surface | **partial** | inputs sanitized and length-capped; the durable control is render-time encoding, and no web surface exists yet |
| Mass assignment (`id`, `owner_id`, `access_scope` from body) | **mitigated** | separate `Create`/`Update`/`Out` schemas; outputs via `response_model` |
| Sensitive data in logs | **partial** | no secrets are logged (SMS content is logged only in development via the console sender); there is no structured log scrubbing yet |
| Bulk export by scraping | **open** | no pagination caps on some list endpoints; no per-tenant export throttling |
| DB leak exposes passwords | **mitigated** | Argon2id; reset tokens are hashed, not stored in the clear (test asserts it) |

### 3.5 Availability and abuse

| Threat | Status | Control |
| --- | --- | --- |
| API flooding | **partial** | the limiter's bucket key is now derived only from the verified token subject and the observed origin address — rotating `User-Agent` used to buy a fresh budget, which made the limit opt-out (measured: 0 throttled in 130 requests) — but storage is still in-process at 100/60 s; the Redis-backed limiter exists (`core/rate_limit.py`) and is unused by this middleware, so with `REDIS_URL` blank, or more than one worker, the effective limit multiplies per process |
| Signup farming | **mitigated** | `SIGNUP_MAX_PER_IP` window |
| SMS pumping (OTP costs money) | **mitigated** | per-window OTP request cap + resend cooldown — this is also a *cost* control, relevant to a zero budget |
| Probe endpoints blocked by own security | **mitigated** | health subtree and `/.well-known/*` exempt from throttling and pattern scanning; `/healthz` still limited |
| Gateway single point of failure | **open** | no gateway yet; two instances + DNS is the design |
| Backup/restore untested | **open** | procedures documented, never rehearsed against a production-shaped dataset |

### 3.6 Mobile transport and device integrity (spec §9)

| Threat | Status | Plan |
| --- | --- | --- |
| TLS stripped / invalid cert accepted | **open** | enforce HTTPS at the edge; the RN client must never disable validation (`rejectUnauthorized`), and base URL is `https://` in production |
| Tampered request body | **open** | per-device keypair; signature over method + path + body hash + timestamp + nonce + device id |
| Replay of a valid signed request | **open** | server-side nonce store with TTL + clock-skew window |
| Compromised device keeps authenticating | **open** | device revocation tied to `user_sessions` + registered public key disabled |
| Sensitive payload sniffed *despite* TLS (loggers, MITM proxies on rooted devices) | **open, evaluated not default** | selective authenticated public-key encryption for the few high-sensitivity endpoints, versioned with a key id; not blanket response encryption |
| Certificate pinning lockout | **open, cautious** | only with backup pins + documented rotation + safe recovery; never pin in a way that bricks installs |
| Local offline data theft | **open** | SQLite in app-private storage, keys in Keystore/Secure Enclave (SecureStore already used for tokens), queued ops validated and idempotent at sync |

## 4. Testing posture

Executed here: **120 SQLite tests passed, 1 skipped** (the Postgres-tier case); with
`TF_TEST_PG_ADMIN_URL` pointed at a live Postgres 18.6 the same suite is **121 passed,
0 skipped**. Coverage includes the algorithm-confusion forgery, JWKS private-material
absence, reset single-use and attempt burn, cross-tenant 404, throttled-response
headers, encoded attack payloads vs ordinary trader queries, and — new in the
entitlements stage — the full matrix from spec §10: verified +234 → full, unverified
→ not, country selection → never, forged `scope` claim → never, expired/canceled
subscription → premium lost, verified number change → recalculated and audited,
unsigned/mis-signed/replayed/cross-account payment callbacks → no effect, admin routes
→ 403, self-granting `is_admin` → impossible.

Not yet done, and required before claiming this model is enforced: device
signature/replay/revocation tests, HTTPS enforcement tests, a restore rehearsal, and
any test of a real payment provider (none is integrated).

## 5. Assumptions worth challenging

1. SMS is a weak second factor — SIM swaps are real for this user base. OTP over SMS is
   acceptable for phone linking; it should not be the sole gate for high-value actions.
2. A server that "is always co-located today" hides cross-boundary bugs. Every control
   above that depends on a shared secret or shared database must be re-examined at the
   moment a service moves to another cloud.
3. Free-tier constraints shape security: aggressive rate limiting is as much a billing
   defence as an abuse defence.
