# Tradefair Security Architecture — context prompt

Copy everything below the line and hand it to whoever needs it (a security
engineer, an AI reviewer, an auditor). It describes the system as implemented
today, including honest limits.

---

You are a Principal Application Security Engineer. Below is the current
security architecture of **Tradefair**, a live marketplace platform (FastAPI
modular monolith + PostgreSQL + Redis backend; React Native/Expo mobile app;
Paystack and app-store billing). Use it as accurate context for security
review: flag weak assumptions, missing controls, or anything that sounds
inconsistent with the implementation claims.

## 1. Identity, passwords, sessions

- Passwords: Argon2id. Phone numbers verified by OTP before full access;
  Google/Apple OAuth login supported.
- Tokens: RS256 JWTs from a kid-pinned rotating keyset (public keys served
  at `/.well-known/jwks.json`). Access tokens live 30 minutes; refresh
  tokens 30 days with per-use JTI rotation bound to a server-side session
  row (revocable per device).
- Access scopes are evaluated server-side (full vs limited, e.g. unverified
  phone or non-eligible region); claims are display metadata only — guards
  re-evaluate, never trust the token's scope claim.
- Admin surface: separate admin identities with TOTP MFA and a full audit
  log. The mobile app stores tokens and keys only in SecureStore
  (Keychain/Keystore), never in AsyncStorage or logs.

## 2. The request lock (per-request HMAC signing)

Every authenticated or mutating request from the app must be HMAC-signed;
unsigned/badly-signed traffic gets one generic 401 (`request_signature_invalid`)
with the specific reason logged server-side only. Details:

- Canonical form v1 signs `METHOD\nPATH\nTS\nNONCE\nSHA256(body)`; v2 adds
  the query string (decoded, sorted by name+value, strictly re-encoded), so
  parameters are tamper-evident. Unknown canonical versions are refused,
  never downgraded. The client learns its clock offset from the
  `X-TF-Server-Time` response header, so skewed phone clocks self-heal
  instead of locking users out.
- Nonces are single-use, claimed atomically (Redis `SET NX EX`, in-process
  fallback), namespaced by signing-key version, retained for the whole
  replay window. Timestamps are window-checked.
- Exemptions by design: bootstrap auth (register/login/OAuth/refresh/
  password reset — they are how keys are issued and are rate-limited and
  account-locked instead), guest reads, health/infra probes, and provider
  webhooks (they carry their own provider signatures). The chat WebSocket
  authenticates with the access token in its first message; it is not
  HTTP-signed (known limit).
- Key management: master secrets are versioned by key id (`v1`, `v2`, …)
  in `REQUEST_SIGNING_MASTER_SECRETS`, injectable from env or a
  secrets-manager file mount. Legacy `v1` derivation is frozen so old
  devices keep verifying during rotation. Under v2+ masters the per-device
  lock is a **true random 256-bit secret** generated at each login/refresh
  (not derived from anything in the app) and stored server-side only
  AES-GCM-encrypted under the current master kid on the session row — so
  decompiling the app reveals no master, no other user's lock, and nothing
  from which new locks can be created; a DB leak alone yields only
  ciphertext. Verification tries stored locks first (current + previous
  generation for one refresh of overlap), then derived fallbacks, across
  every configured kid. Rotating/dropping a kid is a kill-switch: clients
  self-heal by refreshing once (bootstrap-exempt) and replaying, re-signed.
  A rotation script generates each new master with `secrets.token_hex(32)`.
  Nothing about keys is ever logged on the device.

## 3. Device attestation (implemented, enforcement staged)

- Play Integrity (Android) verified server-side via Google's
  `decodeIntegrityToken` (service-account OAuth; package, action-bound
  requestHash, 5-minute freshness, `PLAY_RECOGNIZED`,
  `MEETS_DEVICE_INTEGRITY` all checked). App Attest (iOS) verified
  cryptographically: bounded CBOR decoder, cert chain to a pinned Apple
  root, server-nonce binding, monotonic counter anti-replay.
- Successful proofs mint short-lived (10 min), **action-scoped** grants;
  checkout already consults them, payout-account changes are wired next.
- Rollout is dormant-safe: `ATTESTATION_REQUIRED` defaults off until store
  keys and the native dev-client modules ship; unconfigured providers
  answer an honest 503; every proof failure is one generic 403. Signing
  proves "holder of this session's lock"; attestation is the layer that
  proves "genuine app on a genuine device."

## 4. Uploads & media

- Product photos: fresh camera captures only — never gallery uploads.
  EXIF capture-time window (7 days, future-dated refused), a real camera
  identity required (EXIF Make/Model or picker-reported; blank/virtual/
  emulator identities refused on both the EXIF and timestamp-fallback
  paths), editor-stamp rejection, and a cross-seller perceptual-hash
  fingerprint that blocks copied/restamped photos even with forged EXIF.
- All images are decoded and re-encoded server-side (EXIF/GPS stripped
  before storage or serving), with type validation that rejects polyglots
  and content-type lies. Profile pictures follow a separate, looser policy.
- Chat attachments require auth **and** a fresh request signature to
  download (signed URLs minted per load).

## 5. Payments & entitlements

- The client never asserts payment success: card payments complete only via
  provider webhooks verified server-side; Play/App Store purchases are
  verified against store APIs server-side before entitlement. Plan
  entitlements and age-based service eligibility are evaluated on the
  server per action; sensitive actions (checkout) sit behind the signing
  lock and, once enabled, attestation.

## 6. Platform hardening

- Security headers on all responses, tight CORS allowlist, GZip, structured
  access logs containing method/path/status/latency only (never headers or bodies).
- Rate limiting plus DB-backed IP throttling/blocking with counters shared
  across instances (failed-login lockout, OTP limits).
- Every signing rejection and honeytoken trip is recorded as a security
  event visible in the admin feed, swept by a 24-hour retention loop.
- Secrets enter only via env or mounted secret files (KMS/Secrets-Manager
  sourced in production); RS256 keyset and signing masters rotate
  independently, JWT kid-pinned so rotation never invalidates live tokens
  unexpectedly.

## 7. The maze (deception layer — landing now, staged)

Inside the server as the outermost middleware: a registry of fake-but-
plausible decoy endpoints (fake user lists, transactions, metrics, a fake
admin login, a fake data export) sitting in front of the real routes.
Decoy responses clone headers from live calls to real "twin" routes
(only the payload differs; 401 twins are byte-identical to the real
unauthenticated response), carry 15–80 ms random jitter, and tarpit
repeat callers progressively (~25× slowdown measured on a scanner sweep).
Honeytoken decoys log trips to the admin security feed. Legitimate traffic
is provably untouched (registry-disjointness is test-enforced). Planned
next stages, not yet built: per-request regenerating decoy data with
swappable generators, persistent auto-block on honeytoken touch only
(never on decoy traffic alone), an optional consistent fake universe for
flagged sessions, external real-time alerts, and externalized decoy config.
Honest limit: the maze misleads scanners/fuzzers and detects intrusion; it
cannot hide real routes from someone holding the decompiled app, which is
why it complements — never replaces — signing and attestation.

## 8. Known limits & open items

- Attestation enforcement is off until Play/App Attest credentials and the
  native client modules ship in a store (dev-client) build; Expo Go cannot
  provide them.
- WebSocket traffic is authenticated but not request-signed.
- No external penetration test has been run yet.
- Migrations and this architecture live in the repo: `docs/SECURITY_AND_SCALING.md`
  (request lock, fast stack), `docs/ATTESTATION_AND_SIGNING.md` (attestation,
  rotation runbooks), `docs/IMAGE_UPLOAD_POLICY.md`, `docs/KEY_MANAGEMENT.md`,
  `docs/THREAT_MODEL.md`. Latest hardening is on the open PR branch
  (`arena/9d185bdb-tradefair`, migrations through `20261224_26`).
