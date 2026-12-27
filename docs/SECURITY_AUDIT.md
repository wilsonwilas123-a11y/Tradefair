# Security audit — 2026-12-24 (baseline grades & risk-ordered plan)

Scope: all 12 areas in the security programme (payments, identity,
authorization, attestation, request signing, risk/PoW, maze, AI, mobile,
uploads/abuse, infra/supply-chain, ops/privacy). Method: code + test +
docs inspection against the live tree, plus a full-suite run.

**Verified baseline (2026-12-24):** backend `739 passed, 6 skipped, 0
failed` (full pytest, 831s); frontend Jest `370 passed` (35 suites). Census:
191 routes, 697 backend test functions. Grades below cite the files/tests
behind them. "A+" requires implemented + abuse-tested + monitored +
documented; nothing here is A+ yet — monitoring/CI evidence is the systemic
gap (see Area 11).

## Grades

| # | Area | Grade | Strongest evidence | Main gap to next grade |
|---|---|---|---|---|
| 1 | Payments & payouts | **B** | Idempotent webhooks + audit table (`billing/models.py:153`, `service.py:369`); verified-event grants; `client_reference` offline idempotency; payout PUT owner-only + attestation (`payments/router.py:49`) | Payout change: no step-up re-auth, no notification, no hold; no automated provider reconciliation |
| 2 | Identity & recovery | **B** | Refresh-reuse family revoke (adversarial stage 1); OTP attempt caps/429 (`auth/service.py:524`); generic password reset; phone link/change w/ audit; OAuth ID-token verify + linking tests; admin TOTP implemented | TOTP enrollment voluntary; phone change proves new number only (no old-factor proof); no global SMS spend cap |
| 3 | Authorization | **B+** | 191 routes; IDOR suite (stage 3); business scoping (`require_business_access(owner_only)`, financials scope); `extra="forbid"` on request schemas (39 sites) | No CI route→test coverage gate (CI not landed); `setattr` update loops need allowlist audit |
| 4 | Attestation | **A−** | Default-on fail-closed; Play package + cert-digest pin; iOS rpIdHash pin; clone-simulation tests; tarpit | Prod cert digest unset (owner action); live verdicts unverifiable here; no honest-user support path |
| 5 | Request signing | **A−** | Replay/tamper suites (stage 2); kid-based rotation w/ previous secrets (`config.py:255`, `test_signing_rotation`); documented as hurdle | Rotation runbook thin |
| 6 | Risk engine & PoW | **B** | Explainable weights, 3-stage decisions (`risk.py`); behavioral suite; PoW challenge + client solver (`proof_of_work.py`) | PoW unmeasured on low-end phones, still opt-in/off; no formal appeals path (degraded mode is the mercy path) |
| 7 | Maze | **B+** | Exact-match decoy registry, jitter, honeytoken logging (path/IP only, no credentials), auto-block, Telegram alerts; 4 maze suites + stage 4 | Alert grouping/dedup not evidenced → fatigue risk |
| 8 | AI assistant | **B** | Auth-required session scope; per-user daily+burst limits (`ai/router.py:161`); injection suite (stage 6) + output filter; session-scoped tools | Provider checklist (F7) drafted, not sent — data handling unverified; no global spend alarm |
| 9 | Mobile client | **B** | Tokens in SecureStore (`api.ts:1229`); no payment secrets in build (only `EXPO_PUBLIC_` API URL/client-id/Maps key); obfuscation shipped; tamper signals risk-only except attestation | Refresh-token storage unaudited; server-supplied URLs opened unchecked; Maps demo-key fallback must be key-restricted |
| 10 | Uploads & marketplace abuse | **B+** | Magic-byte sniffing, 5MB/2000px caps, decode+re-encode kills EXIF/GPS (`core/uploads.py`); image-policy tests; trade reporting | No admin moderation queue for listings; scam-warning UX unverified |
| 11 | Infra & supply chain | **C+** | Hashed requirements; Dependabot; pip-audit severity gate + test; `security.yml` authored (gitleaks/pip-audit/npm) | **CI workflow uncommitted** (workflows permission) → gates don't run; TLS/DB/Redis/secrets-manager unverifiable from repo |
| 12 | Ops & privacy | **C** | Telegram alerts; admin-log retention sweep (24h) | **No account-deletion endpoint** (NDPR rights); no user-data retention jobs; no backup/restore evidence; no incident/privacy docs |

## Per-area notes

1. **Payments.** Money core is genuinely strong: webhooks are
   signature-verified, stored, and idempotent on `(provider,
   provider_event_id)`; grants flow only through the verified-event path;
   amounts are server-computed. The weak point is the *lifecycle* of the
   payout destination: today an owner session + attestation can redirect
   payouts instantly, silently. Attestation proves a genuine app instance,
   not that the user intended the change. No scheduled reconciliation
   against Paystack/store reports was found (perks rows are reconcilable
   manually by design).
2. **Identity.** Reuse-revocation, reset, linking, and OAuth are tested.
   Two takeover-shaped gaps: (a) phone change requires proving the *new*
   number but not the old one or a password re-confirmation, so a stolen
   session pivots identity; (b) admin TOTP exists with replay/lockout
   protections (`core/deps.py:252`) but only gates admins who enabled it.
   SMS pumping protection is per-user attempt caps — no daily spend ceiling
   was found in `core/sms.py`/`auth/service.py`.
3. **Authorization.** The adversarial IDOR/auth suites are real. What
   doesn't exist is the *systematic* guarantee: nothing enumerates all 191
   routes and fails CI when a sensitive route lacks an abuse test.
4. **Attestation.** Closest to A. Remaining distance is operational, not
   code: the official Play App Signing SHA-256 must be set in prod env
   (blank = fail-closed, currently refusing gated routes for everyone —
   correct security posture, blocks payouts/checkout until set).
5. **Request signing.** Rotation is implemented (current kid issues,
   previous masters verify) and tested. Residual honesty: with PoW
   optional, a determined RE client can omit optional claims — documented
   as accepted risk, hurdle not proof.
6. **Risk/PoW.** Rules are explainable (named signals/weights). PoW's own
   acceptance criterion — measure on a low-end phone, remove if not worth
   it — is unmet: solver exists client-side, `POW_REQUIRED` still off, zero
   device data.
7. **Maze.** Cheap, isolated, credential-free logging — criteria met.
   Alert grouping couldn't be evidenced in `core/alerts.py`.
8. **AI.** Session scope + limits + injection tests are in. Provider-side
   data handling is the open item (F7 checklist unsent — owner action).
9. **Mobile.** SecureStore for tokens; `EXPO_PUBLIC_` surface is URLs/IDs
   only, plus a hardcoded Maps *demo* fallback key (must be SHA-1/API
   restricted in Google Cloud — unverifiable here). No custom scheme found
   in `app.json`; client opens server-supplied payment URLs, which is a
   deliberate trust choice to keep conscious.
10. **Uploads.** Best-in-class small surface: never store as received.
    Abuse side lags: reporting exists trade-side; no moderation queue
    endpoint was found in admin routes.
11. **Infra.** Artifacts exist, enforcement doesn't: `security.yml` is
    authored but uncommitted (GitHub `workflows` scope), so gitleaks/
    pip-audit/npm gates have never run in CI.
12. **Ops/privacy.** Alerts exist; lifecycle doesn't. No deletion endpoint,
    no retention beyond admin logs, no restore drill evidence, no incident
    plan. NDPR (Nigeria) makes deletion/retention a legal exposure, not
    just hygiene.

## What could not be verified from this repo/sandbox

Production TLS termination, secret values/management, DB/Redis network
restrictions, service-account least privilege; live Play Integrity / App
Attest verdicts (needs store-signed builds + devices); SMS provider
pricing/behaviour under pumping; AI provider data handling (F7 unsent);
backup existence/restore; PoW and obfuscation runtime cost on low-end
hardware (benchmark scripts ready, no device here); whether `security.yml`
passes on first run (never landed).

## Risk-ordered plan (awaiting approval)

**P0 — unblock (owner/deploy actions, no code):**
1. Land `.github/workflows/security.yml` (reconnect GitHub `workflows`
   scope or commit manually); triage first-run findings.
2. Set `PLAY_INTEGRITY_CERT_SHA256` (official Play App Signing digest) in
   prod env — attestation currently (correctly) refuses gated routes.
3. Owner-attest prod basics checklist (TLS, DB/Redis not public, secrets
   manager/file perms) — recorded as unverifiable-here today.

**P1 — money-out & takeover paths (highest risk, first code):**
4. Payout-change lifecycle: step-up re-auth (OTP/password) + out-of-band
   notification + hold period. Abuse test: stolen session token alone
   cannot redirect payouts.
5. Phone change: require old-factor proof (old-number OTP or password
   re-confirmation) before re-issue.
6. Admin MFA enforcement (scope per business decision) + recovery-code
   flow, abuse-tested (replay/lockout already covered).
7. Global SMS daily budget cap + spend alert.

**P2 — systemic guarantees:**
8. Route-coverage CI gate: enumerate all routes; sensitive routes require
   mapped auth/IDOR abuse tests or CI fails.
9. Mass-assignment sweep: `extra="forbid"` everywhere; audit `setattr`
   loops against allowlists; add injection tests (role/owner fields).
10. PoW device measurement (low-end profile) → enable `POW_REQUIRED` or
    remove; document FP/appeals path (support unblock runbook).
11. Signing-rotation runbook drilled once in staging.

**P3 — abuse & client hardening:**
12. Moderation queue: report → admin action with SLA; verify scam warnings.
13. Mobile audit: refresh-token storage, deep-link inventory, restrict
    Maps key; CI grep gate for `EXPO_PUBLIC_` secrets.
14. Maze alert grouping/dedup with a test; AI global spend alarm.

**P4 — ops/privacy (NDPR):**
15. Account deletion endpoint + retention/purge jobs (shape per business
    decision) with abuse tests (deletion can't be triggered cross-user).
16. Backup restore drill executed once and timed; incident plan + privacy
    notice docs.
17. Send AI provider checklist (F7, owner); confirm provider retention terms.

**Final deliverables (after P1–P3):** grade table before/after (this doc's
successor), architecture document claiming only tested behaviour, and an
independent-penetration-test scope document.

## Business decisions needed

Recorded below from owner answers (2026-12-24):

- Payout-change friction: **24h hold + step-up OTP + instant notification**
  (new payout account cannot receive payouts for 24h; owner notified
  immediately out-of-band; change requires OTP re-confirmation).
- Admin MFA enforcement scope: **mandatory for superadmin + finance roles**
  (other staff roles voluntary, with alerts on non-enrollment).
- Account deletion/retention shape: **delete everything, but retain payment
  records in the database** (owner, verbatim intent). Plan shape: hard-delete
  the account and personal data; payment/billing/ledger rows retained but
  decoupled from identity (buyer/seller references anonymized) so retention
  doesn't silently keep the profile alive.
- Verified-phone hard gates: **payout changes + withdrawals only** (selling
  stays open; money-out requires a verified phone).
