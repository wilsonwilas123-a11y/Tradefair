# AI provider requirements & verification checklist (F7)

**Date:** 2026-12-24 · **Status:** DRAFT — not in force until signed (see §8)
**Origin:** Finding F7 of `docs/AI_LEAST_PRIVILEGE_ASSESSMENT.md` (AI-hardening Stage 5)
**Applies to:** the co-located AI service (`AI_SERVICE_URL`, port 8100
in the reference deployment) and every downstream inference provider
it calls. **Owner:** `[name/role]` · **Provider contact:** `[name]`

> This is an engineering/contract operations checklist, not legal
> advice. Have counsel review before attaching it to a data processing
> agreement (DPA) or terms of service.

## 1. Purpose and how to use

TradeFair's backend minimises what it sends to the AI service
(closed tool registry, intent-gated private context, ≤2-minute relay
tokens instead of session JWTs — see §6). What the provider *does*
with those payloads after receipt cannot be enforced from TradeFair's
codebase: retention, logging, training use and onward sharing happen
on provider infrastructure. This document converts the assumptions
baked into our code comments ("transcribes locally and deletes its
copy", "never written to logs") into contractual requirements, and
gives the person managing the provider a per-item verification
checklist with evidence to collect.

**How to use:** attach to the provider agreement/DPA if one exists,
otherwise send as a requirements schedule for countersignature. Work
§5 row by row, collecting the evidence in the right-hand columns.
Re-verify on any trigger in §7.

## 2. What TradeFair sends — data inventory

All surfaces require the user's AI consent (`ai_v1`) granted in-app;
nothing below is sent for non-consented users.

| Surface | Payload (caps enforced server-side) | Sensitivity |
|---|---|---|
| `POST /chat` (from `/ai/chat`) | question ≤2000 chars; display language; `live_context` ≤3200 chars serialized: marketplace pulse (counts floored <5), public listings/sellers, and — **only when the question is about the caller** — their recent orders (≤5: order no., status, total, date) and/or shop summary (≤2 shops: name, sales, revenue, open orders, low-stock names, top products; **net profit only on an explicit profit question, receivables only on an explicit receivables question**); optional `client_reference` ≤64 chars (F8: a correlator that will appear in provider logs by design) | Mixed: public data + caller-private financials |
| `POST /ask` (relay from `/ai/ask`) | question ≤4000 chars; language; caller-claimed `business_id` ≤64 (entitlement-checked server-side, F2); headers: `Authorization: Bearer <relay token>` (see §4.3), `X-TradeFair-Service-Key` | Question text + account identity claim |
| `POST /voice-ask` (relay from `/ai/voice-ask`) | audio recording ≤4 MB (multipart stream, captured under a running cap); language; optional entitlement-checked `business_id`; same two headers as `/ask` | Voice recording of the user + transcript |
| `POST /translate-ui` | UI catalog strings (length-capped) | None (no user data) |

Parameters that must never be sent to the provider, and which the
provider must never ask for: session/access tokens, refresh tokens,
passwords/OTPs, user UUIDs, phone numbers, emails, payment details,
or any other user's data. If the provider's API defaults to logging
or retaining any of the §2 payloads, the requirements below govern.

## 3. Hard requirements

### 3.1 Retention and deletion

- **R1 — Voice audio:** transcribe in memory (or encrypted temp
  storage only if unavoidable) and delete the recording immediately
  after transcription. No retention for quality improvement, training,
  or abuse review beyond the controls in R5/R9.
- **R2 — Request payloads:** questions, transcripts and
  `live_context` are processed in-request and not retained beyond
  completion, except transient operational copies strictly covered
  by R3/R11 (logs/backups) with the timelines there.
- **R3 — Backups:** any backup containing TradeFair payloads (only
  possible if R2 is breached by crash dumps etc.) is purged on the
  provider's normal backup cycle, ≤90 days, and restores must not
  resurrect deleted payloads into live systems.
- **R4 — Termination:** on contract end or on TradeFair's written
  request, delete all TradeFair data (including backups per R3) and
  certify deletion in writing within 30 days.

### 3.2 Logging and observability

- **R5 — Never log credentials.** `Authorization` and
  `X-TradeFair-Service-Key` headers must never be written to logs,
  traces, error reports or analytics — in full or redacted-partial
  form that retains usable material. (Relay tokens expire in 120 s,
  but the shared secret does not expire; see §4.3.)
- **R6 — No payload logging.** Request/response bodies (question,
  transcript, `live_context`, audio) must not be logged. If a debug
  mode exists, it must be off by default for the TradeFair tenant and
  re-enable requires documented approval. Access logs may retain
  only: timestamp, endpoint, status, latency, token `jti`/`sub`
  *hash* if needed for abuse correlation — never the token itself.
- **R7 — Error surfaces:** upstream errors returned to TradeFair
  must not echo credentials or other users' payloads; stack traces
  stay provider-side.

### 3.3 Training and human use

- **R8 — No training.** TradeFair payloads (text, transcripts, audio,
  context, metadata) must not be used to train, fine-tune, evaluate
  or improve any model, and must not enter datasets, prompts caches
  shared across customers, or retrieval corpora.
- **R9 — No human review by default.** No provider personnel may
  read payloads except (a) automated safety classifiers, or (b) a
  named, access-logged abuse/safety investigation scoped to a
  specific incident. Any such access is logged (who, when, ticket)
  and the payload is deleted per R1/R2 regardless.

### 3.4 Sub-processors and downstream inference providers

- **R10 — Enumerate and flow down.** List every sub-processor that
  can receive TradeFair payloads (hosting, inference/model providers,
  transcription, observability) in an annex. Each must be bound by
  terms at least as protective as R1–R9, or must not receive the data.
  A provider whose model API retains/logs inputs by default must not
  be in the payload path.
- **R11 — Change notice.** ≥30 days' notice before adding/changing a
  sub-processor or model provider, or changing where payloads are
  processed; TradeFair may object and, if unresolved, terminate the
  affected surface without penalty.

### 3.5 Security controls

- **R12 — Credential handling (provider side).** Verify relay tokens
  per §4.3; validate `X-TradeFair-Service-Key` in constant time;
  store the shared secret only in a secret manager/CDMS-grade store;
  restrict who/what can read it; rotate on suspected compromise or
  relevant personnel departure, coordinated with TradeFair (§4.4).
- **R13 — Access control.** Personnel/system access to any system
  handling TradeFair payloads is least-privilege, MFA-protected for
  humans, and reviewable. TradeFair data is tenant-isolated: no
  cross-customer caching keyed by question text (TradeFair's own
  answer cache is message-keyed and public-only; the provider must
  not build a shared cache that can return one user's private-context
  answer to another).
- **R14 — Transfer & residency transparency.** Declare processing
  regions/countries for each sub-processor in the annex so TradeFair
  can assess transfer obligations (including under the Nigeria Data
  Protection Act 2023) before go-live and on change (R11).

### 3.6 Incident notification

- **R15 — Notify without undue delay and ≤48 hours** after becoming
  aware of a security incident affecting TradeFair payloads or
  credentials (unauthorised access, exposure, lost logs/backups,
  credential leak). Notification goes to `[TradeFair security
  contact]` and includes: nature, data classes affected, time
  window, containment, and a named incident lead. Preserve evidence
  and cooperate with TradeFair's assessment; no public statement
  naming TradeFair without agreement.

### 3.7 Audit and evidence

- **R16 — Evidence on request, at least annually:** current
  sub-processor annex (R10), a completed copy of §5, and one of:
  SOC 2 Type II report, ISO/IEC 27001 certificate, or a satisfactory
  security questionnaire + most recent penetration-test
  attestation letter. Material findings get a remediation plan with
  dates; TradeFair may ask targeted follow-ups (e.g. log samples
  proving R5/R6 redaction, with secrets removed).

## 4. Technical annex

### 4.1 Surfaces and auth

| Provider endpoint | Called by TradeFair route | Auth required by provider |
|---|---|---|
| `POST /chat` | `POST /api/v1/ai/chat` | `X-TradeFair-Service-Key` only |
| `POST /ask` | `POST /api/v1/ai/ask` | service key **and** relay token |
| `POST /voice-ask` | `POST /api/v1/ai/voice-ask` | service key **and** relay token |
| `POST /translate-ui` | `POST /api/v1/ai/ui-translations` | `X-TradeFair-Service-Key` only |

### 4.2 Payload limits the provider can rely on

Message ≤2000 chars (chat) / question ≤4000 (ask); `live_context`
≤~3200 chars serialized; audio ≤4 MB; ids (`business_id`,
`client_reference`) ≤64 chars; region ≤80. Provider-side limits
below these are fine; silently truncating middle bytes is not —
reject over-limit requests instead.

### 4.3 Relay token specification (F1)

Minted per relay request by TradeFair (`create_relay_token`,
`app/core/security.py`), sent as `Authorization: Bearer …`:

| Claim | Value |
|---|---|
| `typ`/`type` | access token type `ai_relay` (never a session token) |
| `aud` | `tradefair-ai` |
| `iss` | TradeFair JWT issuer (same `JWT_ISSUER` as access tokens) |
| `sub` | the caller's user id — resolve the account from this |
| `sid` | caller's session id, when present (limits/logging key only) |
| `iat`/`nbf`/`exp` | issued now; `exp` = issued + **120 s** |
| `jti` | unique per token (abuse correlation; hash before logging, R6) |

Verification (provider must): signature against TradeFair's JWKS
(same keys/algorithm family as access tokens, `JWT_SIGNING_ALGORITHM`,
RS256 by default), `exp`/`nbf`/`iat` enforced, `aud` exactly
`tradefair-ai`, `type` exactly `ai_relay`. Reject — do not downgrade —
anything else, including genuine TradeFair *access* tokens if they
ever arrive (that indicates a TradeFair bug to report, not to honour).
The token authorises nothing except identity resolution on this hop:
the provider must not call TradeFair APIs with it (it will 401) and
must not forward it to sub-processors.

### 4.4 Shared-secret operations

`AI_SERVICE_SHARED_SECRET` authenticates TradeFair → AI service
(set identically in the service's `.env`). Rotate: generate new
secret → set on AI service → set on TradeFair → verify a chat
request → revoke old. Rotate immediately on suspected leak or
relevant personnel change, and at least annually. A leaked relay
token needs no action beyond its 120 s expiry (but see R15 if the
leak channel also exposed the shared secret).

## 5. Verification checklist (complete per provider; attach evidence)

| # | Requirement | Evidence to collect | Owner | Date | ✓ |
|---|---|---|---|---|---|
| 1 | R1 audio deleted post-transcription | Config/code reference or attestation | | | ☐ |
| 2 | R2 no payload retention | Data-flow statement; retention settings screenshot/export | | | ☐ |
| 3 | R3 backup purge ≤90 d | Backup policy excerpt | | | ☐ |
| 4 | R4 termination deletion + certification | Contract clause reference | | | ☐ |
| 5 | R5 credentials never logged | Log sample (redacted) or logging config | | | ☐ |
| 6 | R6 no body/debug logging for tenant | Tenant config export showing debug off | | | ☐ |
| 7 | R8 no training use | Contract/terms clause; model-provider terms | | | ☐ |
| 8 | R9 human review scoped + logged | Policy excerpt; access-log sample | | | ☐ |
| 9 | R10 sub-processor annex complete | Annex received (list each name) | | | ☐ |
| 10 | R10 flow-down terms per sub-processor | Each sub's no-retention/no-training terms | | | ☐ |
| 11 | R11 change-notice commitment | Contract clause (≥30 d) | | | ☐ |
| 12 | R12 secret storage + rotation path | Secret-manager confirmation; rotation runbook | | | ☐ |
| 13 | §4.3 relay-token verification implemented | Test: expired/wrong-aud/access-token rejected | | | ☐ |
| 14 | R13 tenant isolation, no shared answer cache | Architecture note | | | ☐ |
| 15 | R14 processing regions declared | Annex regions received | | | ☐ |
| 16 | R15 incident notification ≤48 h to named contact | Contract clause; contact exchanged | | | ☐ |
| 17 | R16 annual evidence (SOC 2 / ISO / questionnaire + pen-test letter) | Document received + expiry | | | ☐ |

## 6. What TradeFair already guarantees (context for the provider)

So the provider can see the boundary is enforced on our side too
(full detail: `docs/AI_LEAST_PRIVILEGE_ASSESSMENT.md`):

- Consent (`ai_v1`) + assistant-setup gates precede every surface;
  no consent, no provider call.
- `/ai/chat` sends only the shared secret — no user credential —
  and a server-built context from a closed tool registry with
  SQL-level caller scoping and field allowlists.
- Private context is intent-gated (F3): orders/shops only when
  asked about; `net_profit`/`owed_to_shop` only on explicit
  profit/receivables questions. Pulse counts <5 are suppressed (F5).
- Relays send a 120-second audience-locked relay token, never the
  session JWT (F1), and `business_id` is entitlement-checked before
  forwarding (F2).
- Output filtering and risk scoring on our side catch leaking or
  manipulated model output before it reaches the user.
- Residual exposure that remains *by design*: question/transcript
  text, the intent-relevant private figures above, and voice audio
  transit the provider. R1–R16 exist to govern exactly that residue.

## 7. Review triggers

Re-run §5 (at least the affected rows) when any of these change:
inference/model provider or sub-processor; processing region;
logging/retention/**training terms of any provider in the path**;
a new TradeFair surface or new field added to `live_context`;
relay-token claims/TTL; or after any R15 incident.

## 8. Sign-off

| Role | Name | Signature | Date |
|---|---|---|---|
| TradeFair owner | | | |
| TradeFair security reviewer | | | |
| AI service operator | | | |
| Inference provider(s) (per annex) | | | |

## Version history

| Version | Date | Change |
|---|---|---|
| 1.0 | 2026-12-24 | Initial issue from AI Stage 5 assessment finding F7; reflects F1–F6 remediations (relay tokens, entitlement checks, intent-gated context, tool removal, pulse floor) |
