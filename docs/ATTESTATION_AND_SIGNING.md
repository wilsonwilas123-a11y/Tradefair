# Device attestation, versioned signing keys, canonical v2, clock sync

Principal-AppSec hardening round. Five areas: (1) Play Integrity / App Attest
device attestation gating sensitive actions, (2) versioned HMAC signing keys
with zero-downtime rotation, (3) canonical signing v2 + server-clock sync,
(4) atomic Redis nonce store + KMS/Secrets-Manager key injection,
(5) runtime compromise signals + camera-identity hardening.

**Rollout posture:** everything here ships *dormant-safe*. Attestation
enforcement (`ATTESTATION_REQUIRED`, default off) and provider credentials
are off until store keys + native modules are live; the camera-identity and
signing changes are active immediately because they only ever refuse
payloads that no genuine current client sends. Failure posture is uniform:
provider unconfigured → honest `503`; proof bad/missing → one generic `403`
that never reveals which check failed; clock skew → self-healing offset.

```mermaid
flowchart LR
    subgraph Device
      SIG[v1/v2 request signature<br/>+ clock offset]
      DS[deviceSignals:<br/>emulator / hook / debugger]
      NAT[Native attestation module<br/>Play Integrity / App Attest]
    end
    subgraph Server
      MW[Signing middleware<br/>kid loop + canonical gate]
      VER[verifiers:<br/>Google decode / Apple chain]
      GRANT[(attestation_grants<br/>action-scoped, 10 min)]
      GATE{ATTESTATION_REQUIRED?}
    end
    SIG --> MW
    DS -->|emulator flag| NAT
    NAT -->|token / object bound to action| VER
    VER --> GRANT
    GRANT --> GATE -->|fresh grant| ACT[Sensitive action:<br/>checkout / payout]
    GATE -->|off| ACT
```

## 1. Device attestation

### Play Integrity (Android)

```mermaid
sequenceDiagram
    participant App
    participant Native as Play Integrity SDK
    participant API as Tradefair API
    participant G as Google decode API
    App->>Native: requestIntegrityToken(requestHash = base64url(sha256("tf-attest-grant:v1:payment.checkout")))
    Native-->>App: integrity token (encrypted verdict)
    App->>API: POST /auth/attestation/play-integrity {token, action, device_id}
    API->>G: service-account OAuth2 (JWT bearer, replay-scoped)
    API->>G: POST /v1/{package}:decodeIntegrityToken
    G-->>API: tokenPayloadExternal verdict
    API->>API: package == config? requestHash == expected? age <= 5 min? not testing? PLAY_RECOGNIZED? MEETS_DEVICE_INTEGRITY?
    API-->>App: 200 {attested, expires_at} (+ grant row) — or generic 403
```

Server code: `backend/app/core/attestation.py::verify_play_integrity`
(order matters, per Google's guidance: `requestDetails` first, then app,
then device verdicts). The service-account JWT is minted locally with
`cryptography` — no extra Google client dependency. Google itself refuses
token reuse, and the 5-minute freshness window bounds replay anyway.

### App Attest (iOS)

```mermaid
sequenceDiagram
    participant App
    participant Native as App Attest (DCAppAttestService)
    participant API as Tradefair API
    App->>API: POST /auth/attestation/app-attest/challenge {action}
    API-->>App: single-use nonce (stored hashed, 5 min)
    alt first time on this device
        App->>Native: generateKey() + attestKey(keyId, clientDataHash=sha256(nonce))
        Native-->>App: attestation object (CBOR + cert chain)
        App->>API: POST .../attest {attestation_object, nonce, action}
    else credential exists
        App->>Native: generateAssertion(keyId, sha256("tf-attest-grant:v1:"+action+":"+nonce))
        Native-->>App: assertion object
        App->>API: POST .../assert {key_id, assertion_object, nonce, action}
    end
    API->>API: chain to pinned Apple root? nonce? rpIdHash? counter strictly increasing?
    API-->>App: 200 + grant — or generic 403
```

Server verification (`verify_app_attest_attestation/assertion`): bounded
CBOR decoder (depth/item/size budgets — untrusted input), certificate chain
to the configured Apple root CA (`APP_ATTEST_ROOT_CA_PATH`), server nonce in
the attestation statement, `rpIdHash == sha256(APP_ATTEST_APP_ID)`, credential
public key bound to the leaf certificate at registration, monotonic counter
(replay ⇒ refuse), signature over `authenticatorData ‖ clientDataHash`.

### Grants and gating

Grants are **action-scoped and short-lived** (10 minutes): a checkout proof
cannot authorize a payout-account change. `require_attestation(db, user,
action)` is consulted by billing checkout (`payment.checkout`) and is ready
for the payout-account mutation (`payout.account`); it is a no-op while
`ATTESTATION_REQUIRED=false`. Client orchestration lives in
`frontend/src/utils/attestation.ts` (`attestForAction`, called from
`BillingPanel` before checkout) and fails soft to `false` — the server
decides whether a missing grant matters.

**Native module status:** the JS layer looks up a dev-client native module
(`globalThis.TradefairAttestation` with `integrityToken` /
`generateAttestation` / `assertAttestation`). Expo Go has neither Play
Integrity nor App Attest; a dev-client build (EAS) with the store SDKs is a
launch step. Until then `attestForAction` resolves `false` and, with
enforcement off, nothing changes for users.

### Edge cases / failure modes

| Case | Behaviour |
|---|---|
| Provider not configured | `503` "not available on this server yet" — honest, like the age-verification provider |
| Token for another action/package | refused (requestHash/package binding) |
| Stale or replayed Play token | freshness window + Google-side replay refusal |
| Testing-mode Play response | refused (`isTestingResponse`) |
| Google API down / bad service account | `google_unavailable` → generic `403`, session untouched |
| Challenge replay (iOS) | single-use, stored hashed; consumed row can never mint twice |
| Assertion counter replay | refused; stored counter only advances |
| Emulator-flagged client | refused before any platform call |
| Expo Go / sideload / no native module | no grant; enforcement off ⇒ actions proceed; enforcement on ⇒ generic `403` with "update the app" |

## 2. Versioned HMAC keys: random per-token locks + master rotation

Decompiling the app cannot reveal the server master or anyone else's lock —
neither ever ships in the app. What extraction from a device's SecureStore
*can* expose is that one user's current lock. The design makes that copy
worthless within minutes:

- **Locks are true random secrets (v2+ masters).** At every login and
  every refresh the server generates a fresh 256-bit lock with
  `secrets.token_hex(32)` — not derived from the user id, session id,
  token claims or anything else in the app, so there is nothing for a
  decompiler to recompute or "create the key" from. The device receives
  it once (with the token pair; `saveAuth` persists it) and replaces it
  at each refresh. An extracted lock dies at the next-but-one refresh
  (see grace below) and cannot be stockpiled, replayed into another
  session, or used to mint locks for anyone else.
- **The server keeps only an encrypted copy.** The lock is stored on the
  session row as `kid:nonce:ciphertext` (AES-GCM under a key derived
  from that kid's master) — the plaintext exists only on the device and
  briefly in the checker. A database leak alone yields nothing signable;
  a master leak alone cannot recreate locks (it would still need each
  session's ciphertext). Verification: one indexed session lookup per
  signed request decrypts the stored lock(s) as primary candidates,
  with the derived forms (`HMAC(master, "tf-signing:<kid>:<user>:<sid>:<jti>")`
  token-bound, then per-user) as fallbacks for pre-existing sessions.
  The previous lock generation is retained for exactly one refresh, so
  requests signed before rotation (including attachment downloads minted
  at render time) still verify through the overlap; the generation
  before that is gone. Unverified token claims only *select* candidates
  — self-defeating to fake, exactly like `sub` before.
- **v1 is frozen.** The legacy kid keeps its original per-user derivation
  (`tf-signing:v1:<user>`) byte-for-byte, so every device issued before
  versioning keeps verifying until it refreshes onto a v2+ lock.

```mermaid
flowchart LR
    subgraph "Lock lifecycle"
      L[login] -->|random lock A issued| A[access token A<br/>30 min]
      A -->|refresh: new jti| B[access token B<br/>NEW random lock]
      B -->|refresh again| C["... rotates every refresh ..."]
      X[extracted lock A] -.->|dead with token A| Z[useless]
    end
```

### Rotating the server master

Masters are addressed by kid (`v1`, `v2`, …) in
`REQUEST_SIGNING_MASTER_SECRETS` (JSON); `REQUEST_SIGNING_CURRENT_KID`
selects the kid issued at login/refresh (default: newest configured).
Generate rotations with the tool — never hand-invent a master:

```
python scripts/rotate_signing_master.py            # prints map with fresh v(N+1)
python scripts/rotate_signing_master.py --drop v1  # ...and retires v1 in the same deploy
```

Runbook: (1) deploy the printed map with current unchanged — old locks
keep verifying under their kid; (2) set `REQUEST_SIGNING_CURRENT_KID` to
the new kid and deploy — new logins/refreshes carry new-kid locks within
one refresh cycle (≤30 min), no forced re-login; (3) after the overlap
window, deploy a map without the old kid. Verification tries every
configured kid (current first) and nonce keys are namespaced by kid, so
the overlap is collision-free. `REQUEST_SIGNING_SECRET_FILE` (secrets-
manager mount for the legacy v1 master) is cached per settings tuple —
rotate the file **and restart** to pick up new contents.

**Kill-switch (suspected master leak):** deploy the new map *without* the
leaked kid and `CURRENT_KID=<new>` in one step. Every lock under the
leaked master dies instantly; the client interceptor sees
`request_signature_invalid`, refreshes once (bootstrap-exempt, RS256-
authenticated), receives a fresh lock, and replays the failed request
re-signed — self-healing with no user-visible logout. One retry only; a
second refusal surfaces normally.

## 3. Canonical signing v2 + clock sync

v2 canonical string (behind `X-TF-Canonical: v2`):
`METHOD\nPATH\nQUERY\nTS\nNONCE\nSHA256(body)`, where QUERY is decoded,
sorted by (name, value), and strictly re-encoded (`quote(safe='')` server-
side; JS `encodeURIComponent` + escaping of `!'()*` client-side) — duplicates
and blank values survive, parameter order and `+`/`%20` spellings collapse.
v1 (path-only) remains accepted for older builds; unknown versions are
refused (`unknown_canonical_version`), never silently downgraded. Every
response carries `X-TF-Server-Time` (unix seconds); the client learns its
clock offset from that header (HTTP `Date` fallback) in
`frontend/src/utils/signing.ts::estimateServerOffsetMs` and applies it to
future signing timestamps, so a skewed phone clock self-heals instead of
locking the user out. A larger skew than the 300 s window still fails closed
— correctly — until the next response re-syncs the offset.

## 4. Nonce store + secret injection

Pre-existing behaviour, retained and hardened in this round: nonce claims are
atomic (`SET NX EX` semantics via Redis when configured, in-process fallback
otherwise) and are now **namespaced by signing kid**. Secret injection paths,
in priority order: `REQUEST_SIGNING_MASTER_SECRETS` (JSON) →
`REQUEST_SIGNING_SECRET(_FILE)` → `SECRET_KEY` fallback. The same
file-mount pattern should be used for RS256 JWT keys and provider secrets in
production (mount from KMS/Secrets Manager via your orchestrator —
External Secrets, CSI driver, etc.); the application only ever reads the
resolved value. Per-user signing keys are never persisted server-side
(derived on demand), so there is no key table to leak.

## 5. Runtime signals + camera identity

`frontend/src/utils/deviceSignals.ts` collects best-effort JS signals
(emulator model hints, `Constants.device.isDevice`, Frida/Xposed/tampered
`Function.toString` tells, debugger attachment). Honesty rules: these raise
the cost of the cheapest attacks and feed the server's refusal reasons; they
are **not** proof of root/jailbreak. They short-circuit attestation attempts
(saving round-trips), and they also feed the **device claim** (`X-TF-Device`,
§3 of `SECURITY_AND_SCALING.md`): on sensitive writes the count of strong
signals (each detection counted once) rides the signature, and ≥ 2 refuses
the write with the generic verification surface — silently, with no fake UI
in v1. A stock device counts 0 and is untouched. Root/jailbreak *proof*
belongs to the platform verdicts in §1.

**Future task — native key custody (not scheduled in v1).** Today the
per-user HMAC lock lives in JS memory (`utils/signing.ts`), so a fully
hooked runtime can read it and sign arbitrarily. The categorical fix is a
small native module (TurboModule) holding the lock in Android Keystore
(StrongBox where available) / iOS Keychain with Secure Enclave, signing
on-device without the key ever entering JS — non-exportable, hardware-bound
where the hardware exists. Until that lands, RE extraction can yield a
*working signer* for that one account (bounded by attestation verdicts,
risk accumulation, and per-user locks that rotate); the design in §2
assumes this honestly. Tracked here so the gap is a decision, not an
oversight.

Camera hardening (`backend/app/core/uploads.py`): product photos must carry a
real camera identity — EXIF Make/Model in the file, or the make/model the
camera picker reported (forwarded by `frontend/src/utils/photos.ts` +
`api.ts` as `exif_make`/`exif_model`). Missing identity, or a positively
virtual one (emulator/virtual/SDK-built/vbox/qemu, blank/unknown/generic),
is refused with 422 on both the EXIF and the `captured_at` fallback paths.
The captured device model is stored on the listing photo (`device_model`,
migration `20261224_25`) for audit. Layering reminder: identity is cheap to
forge in isolation — the editor-stamp refusal and cross-seller perceptual
fingerprint (migration `_24`) remain the forgery-resistant barriers, and
attestation (§1) is the endgame for "this binary, on this device, right now".

## Launch checklist (attestation enablement)

1. Dev-client build with Play Integrity + App Attest native modules.
2. Play Console: package name + service account with Play Integrity API
   access → `PLAY_INTEGRITY_PACKAGE_NAME`, `GOOGLE_SERVICE_ACCOUNT_JSON`
   (or `_FILE`).
3. Apple: App Attest entitlement + app id; pin the Apple WebAuthn root CA →
   `APP_ATTEST_APP_ID`, `APP_ATTEST_ROOT_CA_PATH`.
4. Watch `/auth/attestation/status` `grants` in staging with real devices.
5. Flip `ATTESTATION_REQUIRED=true`; monitor generic-403 rate on checkout.
6. Signing rotation: follow §2's runbook; keep v1 in the map ≥ 30 days
   after flipping the current kid.
