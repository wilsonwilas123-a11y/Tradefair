# Security & scaling — audit results, the request lock, and the fast stack

Last audited against commit `bb4e1b4` + the signing changeset that follows it.

## 1. Frontend audit: what an attacker can extract from the app binary

**Nothing that unlocks the backend.** Verified by inspection:

- **No backend secrets in the bundle.** No payment keys, no signing secrets,
  no passwords — the only keys present are the public Google Maps demo key
  (Google's own sample key, by design) and whatever you set in
  `EXPO_PUBLIC_GOOGLE_MAPS_API_KEY`. All `EXPO_PUBLIC_*` values are compiled
  into the app and readable by anyone, so they must only ever hold *public*
  values: `EXPO_PUBLIC_API_URL`, the Maps key (restrict it — API +
  Android/iOS app restrictions + quota caps, per `LAUNCH_AND_KEYS.md`), and
  the Google *web* client ID (a public identifier, not a secret). Backend
  secrets live only in `backend/.env` / host env.
- **Tokens are in SecureStore, not AsyncStorage.** Access token, refresh
  token, session id, the session-lock verifier, and now the request-signing
  key all use `expo-secure-store` (hardware-backed keystore/keychain where
  available). AsyncStorage holds only non-secret data: language choice,
  cached catalogues/summaries, buyer preferences, and the offline outbox
  (queued sale/expense records awaiting sync — business data the user
  created, protected by device encryption, never credentials).
- **The device log stays silent.** The API error interceptor used to
  `console.error` the full error response; FastAPI validation errors echo
  submitted input, so a failed login could write the password to the device
  log. It now logs nothing at all, in any build — a regression test
  (`signing.test.ts`) asserts the signing and HTTP layers contain no
  `console.` calls. Flagged requests exist only in server-side logs.

Route-level: deep links and share URLs carry invite codes by design (they
are bearer invitations, single-purpose and expiring); no route puts tokens
or passwords in a URL.

## 2. Backend audit: leaks checked

Already in place before this changeset:

- **JWT signing is RS256 with a rotating keyset** (`app/core/keys.py`,
  `docs/KEY_MANAGEMENT.md`): only the auth signer holds private keys;
  production *refuses to boot* on the checked-in dev secret, on legacy HS256,
  or without a mounted keyset.
- **API docs are off in production** (`/docs`, `/redoc`, `/openapi.json`
  disabled when `APP_ENV=production`).
- **Security headers** on every response (nosniff, frame denial, referrer
  policy, HSTS + CSP in production).
- **Global rate limiting** per verified account + per origin, shared across
  workers via Redis when `REDIS_URL` is set; login lockout and signup abuse
  caps on top.
- **Injection-pattern screening** of path/query in
  `app/core/security_middleware.py`.
- **CORS** is restricted to local dev origins (the mobile app needs no CORS).
- **`.gitignore`** now covers `.env.*` (except the tracked `*.example`
  templates), `deploy/app.env`, certificates and the JWT keyset — a real
  env file cannot be committed by accident.
- **`/health/services` no longer discloses internal topology**: it stays an
  unauthenticated liveness probe (always 200, modes reported), but remote
  service `base_url`s are redacted outside local environments unless the
  caller is a platform admin.
- **Admin logs clear every 24 hours.** The platform admin audit
  (`platform_admin_audit`) and the signing checker's security flags
  (`security_events`, listed at `GET /admin/security-events` for admins)
  are swept by a retention loop at boot and hourly
  (`app/core/log_retention.py`): rows older than
  `ADMIN_LOG_RETENTION_HOURS` (24 by default, `0` disables) are deleted.
  Business audit trails are *not* swept — they belong to traders.

## 3. The request lock + checker (request signing)

Every API message from the app now carries a lock the server checks before
anything else runs (`backend/app/core/request_signing.py`,
`frontend/src/utils/signing.ts`):

```
X-TF-Timestamp  unix seconds (5-minute validity window)
X-TF-Nonce      unique per request — a replayed nonce is rejected
X-TF-Signature  HMAC-SHA256(key, METHOD\nPATH\nTIMESTAMP\nNONCE\nSHA256(body))
```

- **The server holds the master key** (`REQUEST_SIGNING_SECRET`, falling
  back to `SECRET_KEY`). Each user's key is *derived* from it
  (`HMAC(master, "tf-signing:v1:<user_id>")`) and handed to that user's
  device once at login/register/refresh as `signing_key`, stored in
  SecureStore. The server stores **no** per-user keys — it recomputes the
  derived key to verify, so a database leak alone cannot forge signatures.
  A key extracted from one phone only ever compromises that one account.
- **The checker** is middleware on the server: it verifies signature,
  timestamp window and nonce freshness (replay cache in Redis when
  `REDIS_URL` is set, in-process otherwise). Failures return a generic
  `401 {"code": "request_signature_invalid"}` — which check failed is logged
  server-side (`tradefair.security`) as the flag trail, never returned to
  the caller as an oracle.
- **Always exempt:** `/health*`, provider webhooks (Paystack/Stripe/
  Interswitch/Shipbubble carry their own signatures), CORS preflights, and
  bootstrap auth (`register`, `login`, `oauth/login`, `refresh`,
  `password/reset*`) which run before any key exists.
- **Rollout switch:** `REQUEST_SIGNING_REQUIRED` (default **`true`**).
  On = every authenticated request and every mutating request must be
  signed; guest GET browsing stays open. Off = verify-if-present, for local
  debugging with unsigned clients only — never in production. The app has
  signed every request (uploads included, via the multipart marker) since
  the signing build, so the lock is on by default; any client that cannot
  sign (curl/Postman/scripts) must either sign or explicitly opt out with
  `REQUEST_SIGNING_REQUIRED=false` on a non-production deployment.
- **Rotate:** signing masters are versioned by key id
  (`REQUEST_SIGNING_MASTER_SECRETS` JSON + `REQUEST_SIGNING_CURRENT_KID`;
  `scripts/rotate_signing_master.py` generates the next random master).
  Under v2+ masters the lock itself is a fresh random secret at every
  login/refresh (stored server-side only AES-GCM-encrypted under the
  master kid), so a lock extracted from a device — the app binary itself
  contains no master and no other user's lock, and nothing from which
  new locks can be created — dies within a refresh or two, while the
  server keeps verifying through rotation (previous generation overlaps
  one refresh) and dropping a kid (kill-switch) self-heals via one
  refresh-and-retry. See `docs/ATTESTATION_AND_SIGNING.md` §2. Treat a
  master leak exactly like a `SECRET_KEY` leak.
- Honest limits: signing proves the request was assembled by a holder of
  that user's key and wasn't altered or replayed — it sits *inside* TLS,
  not instead of it. The chat WebSocket authenticates with the access token
  in its first message (HTTP middleware does not cover sockets). Device
  attestation (Play Integrity / App Attest) is implemented server-side and
  gates checkout/payout actions behind short-lived grants; enforcement
  (`ATTESTATION_REQUIRED`) flips on once store keys and the native
  dev-client modules are live — design, diagrams and launch checklist in
  `docs/ATTESTATION_AND_SIGNING.md`.

- **Motion claim (`X-TF-Motion`):** on sensitive writes (sale checkout,
  marketplace order, payout-account change) the app captures a ~600ms
  accelerometer burst at signing time and folds a claim
  (`v1.<digest16>.<n>.<bucket>` — derived features only, never raw traces)
  into the canonical string as a final line, in both canonical versions.
  Stripping or altering it fails verification. Enforcement is a signal,
  not a gate: a sensitive write with no claim (or an unparseable one)
  still succeeds and records `motion_absent`/`motion_malformed` at risk
  weight 5 — a headless client doing sensitive work steps up after ~10
  ops in the risk window, while a phone at rest captures a still sample
  and passes clean, and capture failure (no sensor, no native module,
  denied iOS motion permission) never blocks checkout. Login carries no
  claim (bootstrap: no key exists yet to bind one to). Honest scope,
  matching the module docstring: the server cannot verify where motion
  bytes came from, so the claim is tamper-evidence plus an accumulation
  signal against clients that never capture — proof of a genuine app
  remains attestation, and proof of a present person remains the
  biometric step-up. Privacy: features, not traces, cross the wire;
  nothing is retained beyond the security-event reason. **Motion v2**
  adds a gyroscope stream and an on-device spectral bucket
  (`v2.<digest>.<n>.<accel>.<gyro>.<spectral>`; v1 when no gyro answers):
  spectral 2 (near-machine-perfect periodicity from zero-crossing
  regularity) records a weak `motion_periodic` signal — synthetic
  waveforms and emulator injection land there, and so do car mounts,
  which is why it only ever accrues weight.

- **Device claim (`X-TF-Device`):** on the same sensitive writes the app
  folds `v1.<count>` of strong JS-heuristic compromise signals (emulator
  model, Frida/Xposed traces, tampered `Function.toString`, attached
  debugger — `utils/deviceSignals.ts`) into the canonical string after
  motion. ≥ 2 strong signals refuses the sensitive write with the same
  generic 401 as every other refusal — detection is never announced and
  there is no fake UI (v1); exactly 1 records `device_signal` (weight 5)
  and proceeds; malformed records `device_malformed`; absence is the
  legacy path (old clients). Honest limit: claiming is voluntary, so a
  determined RE client omits the header and signs the legacy canonical —
  this catches stock hooked/emulator setups and feeds the PDP; it is not
  proof of integrity. Backend must deploy before a client build that
  asserts the claim (an old server cannot verify the extra line).

- **Proof-of-work on bootstrap auth (login/register/password-reset):**
  `POST /auth/pow-challenge` issues a stateless HMAC-bound challenge;
  the client grinds a SHA-256 counter to a tiered difficulty (12/15/18
  leading zero bits by account risk; block-tier accounts are refused
  issuance so the PDP takes over past the ~2–3s cap) and presents
  `X-TF-PoW` on the attempt. Verification is one HMAC + one hash +
  single-use nonce claim — fast-verify by design, since a memory-hard
  puzzle's verify costs what solving costs and would make login the
  cheapest DoS amplifier on the platform. Rollout is optional mode
  (`POW_REQUIRED=true` flips enforcement for login and password reset
  after the solver-bearing build is fully out). Register is enforced on
  its own flag, `POW_REQUIRED_REGISTER` (default on): it has an 18-bit
  floor, climbs per device (the app sends a stable device id) to a
  20-bit ceiling, and decays after 60 s. The IP signal counts distinct
  devices, so a shared carrier IP is not climbed for everyone. Register
  claims are bound to the `register` purpose, so a login claim cannot be
  replayed there. Absent claim proceeds with a weak `pow_absent` signal
  on optional paths; present-but-invalid/expired/replayed is refused
  generically in both modes.

**Client solve budget and the timeout path.** The app solves with a 30 s wall-clock budget
(`POW_SOLVE_BUDGET_MS`, `frontend/src/utils/proofOfWork.ts`). The 30 s figure is set above the
requested 20 s minimum. Measured with the app's own solver at the 18-bit register floor, in
headless Chromium with CPU throttling (40 fresh nonces per rate, `/tmp/powbench/results_d18_n40.json`):

| Throttle | Median | p90 | p95 | Max | Over 30 s |
|---|---|---|---|---|---|
| 4x | 3.1 s | 13.6 s | 15.4 s | 41.0 s | 1 / 40 |
| 6x | 4.6 s | 13.9 s | 19.2 s | 32.4 s | 1 / 40 |

What this means for the "under about 10 s on a normal first attempt" target: the **median** meets it
at both throttles. The **p90** does not (about 14 s). Some first attempts will therefore take longer than
10 s, and a small share will run past 30 s. The solve time is geometric, so no finite budget removes the
tail, and the 18-bit floor is not lowered to meet a time target. The sample is small (40 per rate), so the
tail figures are estimates. A 20 s budget would have timed out about 2.5% of these runs at each throttle.

The longer wait is covered by an interim "still verifying" message under the submit button at
`POW_SLOW_HINT_MS` (15 s). That message is the only UI change before the full budget runs out.

When the budget runs out, the app does not send a claim. It shows "This is taking longer than
expected on this device. Try again?" with a Try again action (sign-in and sign-up), and the
stored password verifier is kept, because the password was never judged. The solve-timeout event
is logged under the `[tradefair.pow]` tag on the device and reported to `POST /auth/pow-client-event`,
which logs it under the `tradefair.pow` logger (device id hashed; per-IP limit; always 204).
Filter `event=pow_solve_timeout` to count real timeouts separately from other auth failures. Unknown identifiers get the base tier (no existence leak);
  issuance is IP-rate-limited. Honest limit: SHA-256 grinding favours
  GPUs, so asymmetry against an equipped attacker is small — the value
  is the per-attempt tax on compliant clients, issuance friction, and
  PDP escalation; lockout/IP-blocking/maze remain load-bearing.

## 4. The fast stack (load balancer, Redis, replicas)

WhatsApp-scale is Erlang clusters and planet-wide sharding; TradeFair needs
the same *shape* at a fraction of the scale: stateless app tier behind a
balancer, shared Redis for the distributed state (rate limits + signing
nonces), one Postgres primary. That is `deploy/docker-compose.prod.yml`:

```
internet ──► nginx :443 (TLS, least_conn, auth-zone throttling)
                │
        ┌───────┼───────┐
        ▼       ▼       ▼
      app:2w  app:2w  app:2w        (3 replicas × WEB_CONCURRENCY workers)
        │       │       │
        └───────┼───────┘
           Redis  Postgres
```

- `deploy/nginx.conf` — TLS termination (certs in `deploy/certs/`), HSTS via
  the app, `least_conn` balancing, overwrites `X-Forwarded-For` (which is
  what makes `TRUST_PROXY_HEADERS=true` safe), generous timeouts for AI
  endpoints, and an access log with upstream latency.
- One automatic `alembic upgrade head` run (`migrate` service completes
  before any app replica starts).
- **Analytics-lite:** every request already emits `X-Process-Time`; the app
  now also writes one structured access-log line (`METHOD path status ms`,
  no headers/bodies), and nginx logs upstream times — feed either into your
  log viewer to see slow endpoints and error rates per route. The in-product
  audit trail (business audit events) is unchanged. A separate analytics
  service is deliberately *not* built until there's volume to justify it.
- **To scale:** raise `deploy.replicas` and/or `WEB_CONCURRENCY`, then
  recreate nginx (it resolves the app hostname at startup).
  `docker compose -f deploy/docker-compose.prod.yml up -d`

Host env the stack requires: `POSTGRES_PASSWORD`, `SECRET_KEY`,
`JWT_KEYSET_DIR` (the mounted RS256 keyset, see `docs/KEY_MANAGEMENT.md`);
optional: `CERT_DIR`, `REQUEST_SIGNING_SECRET`, `REQUEST_SIGNING_REQUIRED`,
and provider keys via an untracked `deploy/app.env`.

Watch-first bottlenecks as you grow: the single Postgres primary (add a read
replica / PgBouncer when write load demands), then splitting services along
the existing `*_SERVICE_URL` seams (`docs/KEY_MANAGEMENT.md` describes the
multi-service direction already prepared in the code).


## 5. Supply-chain scanning (CI)

`.github/workflows/security.yml` runs on every push/PR plus a weekly sweep:
gitleaks over full history (a secret committed long ago still counts),
pip-audit against the backend, `ai_service` and `translation_service`
requirement sets (environment-mode: install what would deploy, audit what
got installed; pip-audit has no severity flag, so `.github/scripts/
pip_audit_gate.py` resolves each finding's severity via OSV — GHSA bucket
or CVSS v3.1 — and gates on HIGH/CRITICAL only, listing unrated findings
without failing), and `npm audit --audit-level=high` for the frontend.
Dependabot (`.github/dependabot.yml`) opens weekly update PRs.

Baseline findings from the first local audits (Dec 2026, sandbox advisory
data): frontend carries 2 high-severity transitives (`css-select`,
`domutils`, 23 moderates besides); the backend environment has published
advisories against `cryptography`, `pillow`, `pyjwt`, `python-multipart`
and `starlette` among others. These are triage input for the first CI runs,
not yet fixed — the gates exist so *new* findings surface immediately.

Known limits and flagged follow-ups: audits are only as fresh as the
advisory databases; `backend/requirements.txt` is now fully pinned with hashes
(pip-compile; verified fresh-venv install + smoke tests with zero version
drift vs the previous ranges file — `ai_service`/`translation_service`
remain plain pins by their own policies);
`frontend/` currently carries both `package-lock.json` and `pnpm-lock.yaml`
(npm is canonical for EAS builds; the dual lockfile invites drift — pick
one). Gitleaks findings need an allowlist policy once the first run shows
what history contains (example keys in docs/tests are the usual noise).

Local gate verification (2026-12-24, pre-landing): running the workflow's
steps locally found and fixed two defects — the pip gate forwarded
`--disable-pip` into env-mode pip-audit (exit 2; now ignored, and OSV lookup
failures exit 2 cleanly instead of a traceback), and the npm tree carried 4
highs (minimatch chains; css-select/domutils) fixed via targeted `overrides`
in `frontend/package.json` (audit now exits 0 at `--audit-level=high`; 19
moderates remain, below gate). A hardcoded Google Maps demo key was removed
from `frontend/src/maps` (env-only now) with an exact-value allowlist in
`/.gitleaks.toml` for the historical blob. The workflow file itself still
needs a token with `workflows` permission to land, plus branch protection
requiring the three checks on `main` — until then enforcement is local only,
and no grade in `docs/SECURITY_AUDIT.md` moves on this basis.

## 6. Release JS obfuscation (`TF_OBFUSCATE=1`)

Release bundles are obfuscated with `javascript-obfuscator` at the
assembled-bundle stage — after Metro/terser minification, before Hermes
compilation (`frontend/metro/obfuscate-bundle.js`, wired in
`frontend/metro.config.js`, enabled by the production profile in
`frontend/eas.json`). Unsetting `TF_OBFUSCATE` restores the stock pipeline
byte-for-byte; that is the kill switch.

Why bundle-level and not per-module: obfuscating in the transform worker
was tried first and corrupts Metro's serializer. Expo's optimize path
defers module wrapping to the serializer (reconcile plugin); code-only
transform output skips that wrapping, so the serializer's define-call
parameter insertion lands inside the obfuscator's string-array machinery
(`return _0x5d0c(,832,[833,...])` — invalid JS in both V8 and hermesc,
reproduced with terser compress fully disabled). The shipped integration
uses the two exits of Expo's pipeline instead: a require-cache wrapper
around `exportHermes.buildHermesBundleAsync` for bytecode exports, and a
`customSerializer` wrapper for plain-JS artifacts (Buffer `.hbc` sources
pass through there — no double obfuscation).

Measured deltas (this repo's Android bundle; hermesc `-O`):

| variant | JS bytes | `.hbc` bytes | Δ `.hbc` | hermesc | hermesc warnings* |
|---|---|---|---|---|---|
| stock | 3,250,212 | 4,723,190 | — | 11s | 33 |
| strings only (rc4, pretty) | 11,633,654 | 8,132,400 | +73% | 14s | 33 |
| **shipped: strings + CFF 0.25** | 13,464,189 | **10,010,483** | **+112%** | — (CLI export 86s vs ~45s stock) | 33 |
| CFF 0.5 + dead-code 0.2 (rejected) | 18,823,373 | 13,716,797 | +192% | 23s | 16,861 |

* "Variable was not declared" — legitimate globals (`Promise`, `Intl`,
`XMLHttpRequest`, …); stock has the same 33. Dead-code injection is OFF in
the shipped config: at threshold 0.2 (with CFF 0.5) hermesc reported
16,861 undeclared-variable warnings, which is not a safe profile under
Hermes. `compact: false` is deliberate — compact output makes hermesc
re-print megabyte source lines per warning (132MB stderr per build,
buffered by the CLI); non-compact keeps the log at ~0 and compiles faster.
Obfuscation itself adds ~30–50s of build time. Verification performed:
hermesc `-O` accepts every variant; `node --check` passes; shipped `.hbc`
contains zero plaintext hits for `api.tradefair.com` / `X-TF-Signature`
(stock: greppable). Source maps are dropped for obfuscated bytecode
builds (positions no longer correspond) — crash symbolication degrades
accordingly.

Startup cost is **not** measured — there is no device/emulator in CI.
Runtime pays a string-array rotation pass, lazy RC4 decode on first use
per string, and CFF dispatch on ~25% of functions. Before keeping this in
a release, run `frontend/scripts/benchmark-cold-start.sh` on a low-end
device for stock vs obfuscated medians. Decision levers, in order: if the
median cold-start delta is unacceptable, first turn CFF off (strings-only,
still +73% size), then drop `TF_OBFUSCATE` entirely. Honest framing:
obfuscation raises the cost of static bundle analysis (strings are
ciphertext at rest in the `.hbc`); it protects nothing at runtime — the
decoder ships in the bundle. The clone-resistance story remains
server-side attestation (docs/ATTESTATION_AND_SIGNING.md); this is a
friction layer, not a secrecy boundary.

---

## Item 2 addendum (2026-12-27): payout-account change lifecycle

Implemented and tested locally (branch `arena/9d185bdb-tradefair`):

- **Step-up OTP:** payout-account changes require a one-time 6-digit SMS code
  sent to the owner's *verified* phone (`POST .../payout-account/step-up`);
  only its SHA-256 hash is stored (`payout_stepups`), codes are single-use
  with attempt caps and resend/window throttles, and failures are one generic
  403. Unverified phone → step-up and change refused (403).
- **48h uniform hold:** the new destination (validated with Paystack at
  request time) is stored *pending*; payouts keep routing to the current
  subaccount until `hold_until`, then promote lazily (`effective_payout` in
  `payments/service.py`, used by checkout and GET). First account included.
  A repeat change replaces the pending destination and restarts the hold.
- **Notification:** immediate SMS on change/cancel/report/promotion plus a
  pre-expiry reminder (armed lazily on payout reads — no scheduler exists).
  **Gap:** push/email notification infra does not exist in this repo; SMS is
  the only working channel today. The owner decision asked for push/SMS/email
  "where available" — push and email are not available yet.
- **Cancel / report:** owner can cancel a pending change. "Report problem"
  freezes payouts (`payouts_frozen_at`), drops any pending destination,
  revokes every *other* session (`revoke_other_sessions`), and is audit-logged
  (`SecurityEvent`); payments against a frozen business are refused (409).
- **Recent-change tightening:** inside 72h of a password reset
  (`users.password_changed_at`) or phone change (`users.phone_changed_at`),
  the step-up additionally demands the account password.
- **Support exception:** `POST /admin/businesses/{id}/payout-unfreeze`
  (full admin incl. 2FA) clears a freeze; activating a pending destination
  inside its hold additionally requires `override_hold` plus a logged,
  approved `exception_reference` — written to the platform audit log either
  way. There is no silent shortcut.
- **Migration:** `_29` (pending/freeze columns, `payout_stepups`,
  sensitive-change timestamps); verified up/down/up on a scratch database.
- **Evidence:** `backend/tests/test_payout_change_lifecycle.py` (8 tests:
  stolen-session refusal, code replay, unverified phone, old-account routing
  during hold and new-account routing after, recent-reset password demand,
  cancel/report-freeze/session-revoke, admin exception rules, 10-way
  concurrent changes, duplicate webhook ×5 → one success). Full backend
  suite **747 passed, 6 skipped**; frontend Jest **370/370**.

Unverified: production SMS delivery (provider must be configured; step-up
fails closed with 503 when unavailable in non-local envs), push/email
channels (not built), reminder delivery timing beyond the lazy check,
behaviour against a real Paystack account.

---

## Remaining-features addendum (2026-12-27): deletion, withdrawals, notifications, scheduler, admin MFA

The five backend items identified as decided-but-unbuilt are now implemented
(owner decisions taken in-session: remit-only withdrawals; deletion =
transfer ownership / anonymized shell):

- **Account deletion** (`DELETE /auth/me`, password-confirmed): personal data
  hard-deleted (sessions, tokens, grants, OTPs, consents, ads, reads...);
  payment records (payments, orders, withdrawals, sale ledger) and the
  platform audit trail retained with user references moved to a shared
  tombstone identity (`deleted@tradefair.invalid`) and buyer free-text notes
  scrubbed. Owned businesses transfer to the longest-standing active member;
  with no successor they become an anonymized, deactivated shell when they
  have order/payment history, otherwise they are deleted with their subtree.
  Administrator accounts refuse self-deletion (409). The sweep is driven by
  live FK metadata, so it behaves identically on Postgres (FK-enforced) and
  SQLite. Known limits: uploaded files on disk and data held by external
  processors (e.g. the Stripe customer object) are not reached.
- **Seller withdrawals** (remit_by_tradefair balances only): balance =
  successful remit-rail payments net of fee, minus requested/processing/
  succeeded withdrawals (reservations, so concurrent withdrawals cannot
  double-spend). Purpose-bound step-up OTP (`purpose=withdrawal` — a
  payout-change code does not authorize money-out), attestation-gated,
  pays the *effective* payout account via Paystack Transfers with a cached
  recipient; provider failure releases the reservation (502, nothing sent);
  `transfer.success`/`transfer.failed` webhooks settle the row idempotently.
  At-source Paystack settlements are already in the seller's bank and are
  deliberately not withdrawable here. Legacy payout accounts without a
  stored bank code (pre-`_31`) must be re-saved once. Migration backfill
  marks historical OPay payments remit (by provider), everything else
  at_source.
- **Notifications**: `core/email.py` (SMTP, same dev/prod contract as SMS),
  `core/push.py` (Expo push with DeviceNotRegistered pruning),
  `core/notify.py` fan-out (SMS+email+push, each leg fail-soft; one-time
  codes stay SMS-only). Push token registry endpoints
  (`PUT`/`DELETE /auth/me/push-tokens`). All payout lifecycle notices now
  ride every configured channel. The mobile client still needs the small
  follow-up of registering its Expo token at sign-in.
- **Scheduler**: payout-reminder sweep in the app lifespan loop
  (`PAYOUT_REMINDER_SWEEP_INTERVAL_SECONDS`, default 300s) arms the
  pre-expiry reminder on time; the lazy read-path check remains a backstop.
- **Mandatory admin MFA by role**: `users.admin_role` (operator-set);
  `superadmin`/`finance` holders are refused (403) until TOTP is enrolled —
  the gate precedes the challenge shortcut, enrollment endpoints stay
  reachable for the unenrolled (and still demand the second factor once
  enrolled), and disabling MFA is refused for mandatory roles.

Evidence: `test_account_deletion.py` (6), `test_withdrawals.py` (6),
`test_notifications.py` (4), `test_admin_mfa_mandatory.py` (5), reminder
sweep test (1). Full backend suite **769 passed, 6 skipped**; frontend Jest
unchanged **370/370**; migrations `_30`/`_31` verified up/down/up on a
scratch database; `docs/API_DOCUMENTATION.md` regenerated.

Unverified: live SMTP delivery, live Expo push delivery (no device/emulator
run here), a real Paystack transfer (sandbox-faked), reminder timing under
production load, deletion against production data shapes (FK-graph tested,
not rehearsed on a production copy).
