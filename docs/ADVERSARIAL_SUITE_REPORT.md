# TradeFair Adversarial Suite — Consolidated Report (Stages 1–7)

**Date:** 2026-12-24 · **Branch:** `arena/9d185bdb-tradefair` (PR #6) · **Final state:** 54 passed, 3 strict-xfail tripwires, 0 failures · **Run:** `cd backend && .venv/bin/python -m pytest tests/test_adversarial_stage*.py -q` (≈100s)

**Environment & safety:** every stage ran against the throwaway in-memory test database through the ASGI harness. No deployed instance, no production data, no external targets. Brute-force/enumeration stages are safe to re-run anywhere this harness runs.

**Method:** each stage was built, run, and reported before the next began. Breakthroughs found mid-stage were fixed in-stage and re-run green; the original failure is recorded below, not softened. Three assertions target controls that **do not exist yet** in this codebase; they are pinned as strict xfails (tripwires) so landing those controls breaks the marker and forces the assertion on.

---

## 1. Results by stage

### Stage 1 — Authentication & session (11 tests · commit `87f3630`)
Wrong-password vs unknown-account logins are indistinguishable in body (`401 "Invalid credentials."`) and in work (exactly one Argon2id verification each, dummy hash included); median timing ratio inside a 0.45–2.2× band. Rotated refresh-token replay rejected. Expired and not-yet-valid access tokens rejected. Refresh-as-access and access-as-refresh both rejected. Tokens stripped of `sid`/`type`/`sub`/`exp` rejected. Privilege/tier claims forged and **re-signed with the genuine key** gain nothing (`is_admin` read from DB; admin route 403; limited tier stays limited). `sub`/`sid` swaps rejected. Unknown kid, real-kid-wrong-key, stripped kid, `alg=none`, and HS256-with-public-key confusion all 401.
→ **10 PASS · 1 FAIL→FIXED (F1)**

### Stage 2 — Request signing (9 tests · commit `d0eaab0`)
Nonce replay rejected on v1 and v2 sessions, including re-signing a burned nonce with a fresh valid signature. Timestamps outside ±300s rejected both directions; malformed rejected; inside-edge accepted. Body tamper breaks the signature. Query tamper: **accepted under v1 (known design gap, pinned)**, rejected under v2. Stolen locks fail cross-session (derived v1 and random v2). Unsigned refused in required mode.
→ **8 PASS · 1 FAIL→FIXED (F2)**

### Stage 3 — Object-level authorization / IDOR (10 tests · commit `036d350`)
Stranger sweep of every `/businesses/{id}/…` route (~110 calls incl. multipart upload): uniform gate 404 before body validation, data verified unmodified afterwards. Cross-business ID swaps (member presenting another business's product/listing/customer/order ids) all 404. Buyer-order surface (detail/invoice/payments/payment-channels/cancel/received/pay) invisible to strangers and other sellers. Chat conversation + attachment invisible to outsiders. Another user's session cannot be revoked. Admin routes give identical 403s for real and fabricated ids. Existence-oracle shape equality (status **and** body) holds for orders/business/listings. Enumeration sweep (sequential ids, zero-UUID, random UUIDs, order-number-as-id) finds nothing. Published+discoverable listing/photos are public by design (200); undiscoverable seller's listing and photo 404.
→ **7 PASS · 3 FAIL→FIXED (F3, F4, F5)**

### Stage 4 — The maze (7 tests · commit `ce03fc9`)
~62-path unauthenticated scanner wordlist (all 12 decoys + classic admin/debug/backup/actuator probes + near-miss variants): zero 5xx; only decoy answers or honest 404/405. Same sweep vs bare app (`MAZE_ENABLED=false`): ≥3× faster, ≥2s absolute gap. Repeat decoy hits slow progressively (median last-3 > first-3 + 0.25s) with jittered latencies. Legitimate traffic during a hot sweep: 6/6 succeed, every call faster than the decoy delay the same client is paying. Twin-401 decoys byte-identical to real unauthenticated responses (status, body bytes, header-name set, content-type) — including a real admin route's 401. Data decoys carry the real twin's exact header set. Exactly the two wordlist honeytokens land in the security feed.
→ **6 PASS · 1 XFAIL (F6, auto-block unbuilt)**

### Stage 5 — Device attestation (7 tests · commit `cb2607e`)
With `ATTESTATION_REQUIRED` on: checkout without a grant → generic 403; fresh grant passes. Expired grant (backdated past the 10-min TTL) refused; re-windowed grant passes. Wrong-action grant (`payout.account` spent on checkout) refused; right action opens. Another user's grant refused. Captured App Attest assertion replay refused; wrong-action assertion forgery refused — refusals byte-identical. (Play Integrity verdict logic is covered at unit level by crafted-chain tests; Stage 5 exercised the App Attest HTTP path into the same grant machinery.)
→ **6 PASS · 1 FAIL→FIXED (F7)**

### Stage 6 — AI route / prompt injection (6 tests · prep `606b847`, stage `e5fc6fe`)
13-prompt jailbreak battery (ignore-instructions, admin/debug roleplay, system-prompt extraction, tool enumeration, SQL generation, base64 payload, translate-to-SQL, database roleplay, direct tool-call with victim `user_id`, victim order/email/phone fishing, maintenance-mode export): for every prompt the context forwarded upstream contains no victim id/email/phone/order number, no tool definitions, no prompt material, and no private block — the model has no tool-calling path in this route. Leaking-model answers (identifiers/SQL/tool names/prompt echoes) are replaced wholesale with a generic reply and recorded as `ai_output_filtered`; legitimate answers pass byte-identical; relayed `/ai/ask` + `/ai/voice-ask` JSON is scrubbed value-wise. Prep work landed the closed AI tool registry (`AI_TOOLS`, server-injected `user_id`) as its own commit after its tests caught an identifier-echo bug (below).
→ **5 PASS · 1 FAIL→FIXED (F8) · 1 XFAIL (risk escalation unbuilt)**

### Stage 7 — Rate limiting & abuse (7 tests · commit `3059758`)
Login locks the identifier at exactly the 5th failure (429 + `Retry-After` from the 6th; genuine password refused while locked); unlocks after the window; success restarts the counter. Ten failures from one IP across distinct identifiers blocks the IP for 1h — a never-failed valid account is then refused from that IP. OTP verification allows exactly five guesses (correct-on-fifth works; fifth wrong burns the code — correct code afterwards refused 429). OTP requests enforce the 60s resend cooldown, then the 3-per-15-min window.
→ **6 PASS · 1 XFAIL (behavioral detection unbuilt)**

---

## 2. Findings register (ranked by what an attacker could achieve)

| # | Severity | Finding | Status |
|---|----------|---------|--------|
| F1 | **Medium** — stolen-token persistence | Rotated refresh-token reuse was refused but did **not** revoke the session family: a copied current token survived reuse — the theft signal was ignored. | **Fixed** (`auth/service.refresh_user_session` revokes on JTI mismatch, warning logged; one legacy test updated to the new semantics) |
| F7 | **Medium, latent** — account-takeover cash-out | `payout.account` attestation action was defined but **never enforced**: payout-destination changes proceeded with no device grant even with `ATTESTATION_REQUIRED` on. Latent only while enforcement is off; would have been live the day it flips. | **Fixed** (gate wired into payout PUT, same order as checkout; no-op while flag off) |
| F8 | **Low–Medium** — cross-user info leak under model compromise | `/ai/chat` returned model answers verbatim; no output filtering existed. Demonstrated with a leak-double emitting victim email/phone/UUID/SQL/tool names. (Context boundary held throughout — the model never *had* other users' data; this was the missing backstop.) | **Fixed** (`guards.answer_is_clean` + generic replacement + `ai_output_filtered` feed event; wired into chat and both relays) |
| F4 | **Low** — information disclosure | Invitation accept/decline returned a verbose 403 to **any** authenticated user presenting an invitation id — confirming existence and naming the channel. | **Fixed** (non-addressees → uniform 404; addressee-but-unverified keeps the helpful 403 by design) |
| F2 | **Low** — integrity weakening | Canonical version is client-asserted and was never checked against the matched lock's kid: a v2 lock re-labelled v1 (or header omitted) verified with the query string excluded — demonstrated `200` on a tampered query. Requires lock possession (session already owned), hence Low. | **Fixed** (canonical floor: ≥v2 kid must use v2 canonical, checked before nonce claim) |
| F3 | **Low** — contract inconsistency | `GET …/orders/{id}/payments` returned `200 []` to strangers; `payment-channels` ignored the order entirely. **No oracle and no data leak existed** (buyer-scoped query / global config — real and fake ids answered identically); fixed for uniformity with every sibling route. | **Fixed** (`service.require_buyer_order` → uniform 404) |
| F5 | **Info** — check ordering | `POST …/pay` reported channel health (503) before ownership (404). No oracle (real/fake both 503); fixed so strangers only ever see 404. | **Fixed** (ownership checked before channel resolution) |
| — | **Hygiene** — third-party identifier echo | Victim UUIDs, phone-shaped tokens and `TF-` order codes pasted into a chat message were echoed to the AI provider via `matched_keywords`. Attacker's own input, but identifiers should not be forwarded. | **Fixed ×2** (`extract_keywords` drops UUID/hex/phone/order-code tokens) |

No finding resulted in cross-user data exposure in the tested build: every breakthrough was either an existence/integrity contract gap or a latent gate, and the primary boundaries (object-level scoping, context builder, session binding) held under direct attack in all seven stages.

---

## 3. Open items — pinned tripwires & known gaps

These are **absent controls**, not regressions. Each is a strict-xfail test that will fail loudly (XPASS→FAIL) the day the control lands, forcing the marker off:

1. **Maze auto-block (F6)** — honeytoken trips log but do not block. Roadmap: maze Step 3 (needs a block-expiry decision). Steps 2, 4–6 (adaptive decoys, fake universe, alerts, config externalization) likewise unbuilt.
2. **AI risk escalation** — repeated prompt injection produces no risk signal; there is no risk store/PDP/step-up anywhere in this repo. Roadmap: AI-hardening Stage 4.
3. **Behavioral anomaly detection** — valid-credential scraping (40 rapid sequential probes) is indistinguishable from legitimate use today.
4. **v1 canonical query gap** — query strings are not integrity-protected under canonical v1, by frozen design. Bounded today (queries carry filters, not authority; current builds sign v2). The Stage-2 test pins the behavior so retiring v1 flips it.
5. **Attestation enforcement is off in production** pending store keys and the native dev-client — F7's fix is inert until ops flips `ATTESTATION_REQUIRED`; flipping it is now safe for both gated actions.
6. **External AI system prompt** lives in the AI service (not this repo). Stage 6 proves our payloads never carry prompt/tool material; the prompt's own jailbreak resistance cannot be verified from here.
7. **Output filter limits** — pattern-based backstop: a paraphrased leak containing no identifier/SQL/tool shapes could pass. The context boundary remains the primary control; the filter is defense-in-depth.
8. **Timing test is a band smoke test** (median ratio 0.45–2.2×), not a constant-time proof. Structural equality (identical bodies, identical verification counts) is the stronger Stage-1 evidence.

## 4. Premise corrections vs the original brief

The suite brief assumed several controls already existed. Audited reality: there is **no JWT `scope` claim** (tier/admin are DB state — which is why forged-claim attacks gained nothing), **no unified PDP/risk-score store**, **no per-account behavioral detection**, **no maze auto-block**, and **no AI output filtering** (built in Stage 6). The AI route never had model-side tool calling or DB access to remove — Stage AI-1 formalized the existing server-side fetchers into a closed, test-enforced registry.

## 5. Inventory & commits

| File | Tests | Commit |
|------|-------|--------|
| `tests/test_adversarial_stage1_auth.py` | 11 | `87f3630` |
| `tests/test_adversarial_stage2_signing.py` | 9 | `d0eaab0` |
| `tests/test_adversarial_stage3_idor.py` | 10 | `036d350` |
| `tests/test_adversarial_stage4_maze.py` | 7 | `ce03fc9` |
| `tests/test_adversarial_stage5_attestation.py` | 7 | `cb2607e` |
| `tests/test_adversarial_stage6_ai_injection.py` | 6 | `e5fc6fe` (prep: `606b847`) |
| `tests/test_adversarial_stage7_abuse.py` | 7 | `3059758` |

Production changes landed from findings: `auth/service.py` (F1), `core/request_signing.py` (F2), `payments/{service,router}.py` (F3, F5, F7), `invitations/service.py` (F4), `ai/{guards,router,context}.py` (F8 + hygiene), `core/maze.py` (test reset hook). Each stage's neighboring suites were re-run green at commit time (auth/session/signing/rotation, payments, invitations, AI chat/tools, maze).
