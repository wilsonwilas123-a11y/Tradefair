# AI least-privilege assessment (AI-hardening Stage 5)

**Date:** 2026-12-24 · **Branch:** `arena/9d185bdb-tradefair` @ `ddcb44c` (after Maze Steps 2–6)
**Type:** Report-only. No code was changed for this stage; findings are
recommendations for follow-up stages, in the same staged discipline as
Stages 1–4.

## Executive summary

The `/ai/chat` surface is genuinely least-privilege: a closed tool
registry, server-injected identity, SQL-level scoping, explicit field
allowlists, and a shared-secret-only upstream call. The two **relay**
surfaces (`/ai/ask`, `/ai/voice-ask`) break that model in one important
way: they forward the caller's **live bearer token** to the external AI
service (Finding F1, High). Two further medium findings — an unvalidated
caller-claimed `business_id` forwarded on the relays (F2) and always-on
private context on `/ai/chat` regardless of question relevance (F3) —
are worth fixing before the assistant is marketed on its shop-data
smarts. Everything else is low/info polish.

## Data flow, per surface

| Surface | Auth to provider | What leaves this server | Server-side data assembly |
|---|---|---|---|
| `POST /ai/chat` | `X-TradeFair-Service-Key` only | raw question (≤2000 ch), language, `live_context` (≤3200 ch serialized), optional `client_reference` | ✅ full — tools.py via context.py |
| `POST /ai/ask` | **caller's live JWT** + service key | `AskIn` verbatim (question ≤4000, `business_id`, language), Accept-Language | ❌ none — provider resolves account itself |
| `POST /ai/voice-ask` | **caller's live JWT** + service key | audio file (≤4 MB, streamed under cap), language, optional `business_id` | ❌ none — provider transcribes + resolves |
| `POST /ai/ui-translate` (catalog) | service key only | translation strings (length-capped) | n/a (no user data) |

Shared gates on all three answer surfaces: consent (`ai_v1`) + assistant
setup, entitlement quota (burst 4/min rolling + daily `ai:daily:<n>`,
free floor 20), unified risk gate (Stage 4: injection fingerprint →
step-up on chat / refuse on relays), output filter (chat + relay scrub).

## Tool inventory (`app/modules/ai/tools.py`, the closed `AI_TOOLS` registry)

| Tool | Fields emitted | Scope enforcement | Verdict |
|---|---|---|---|
| `get_marketplace_pulse` | aggregate counts (floored below 5 → `null`, F5); top-5 trending item names + order/unit counts (region substring filter applies to counts, not trending) | public-only query | Necessary; small cells suppressed |
| `search_public_listings` | item, category, unit, price, bulk_price, min_order, seller **name**, city/state, `in_stock` **bool** | public search service; no ids, no contact data, cost/stock-count never leave seller | Necessary, tight |
| `search_public_sellers` | seller name, **seller_code**, listings count, location, tagline | public search service | Necessary; `seller_code` is a public storefront id by design |
| `get_my_orders` | order_number, status, total, placed (≤5) | `buyer_id = user_id` in SQL; `user_id` server-injected | Necessary |
| `get_my_shop_summary` | shop name, sales_count, revenue, **net_profit**, open_orders, **owed_to_shop**, low-stock names, top products (≤2 shops) | active-membership join in SQL | Necessary core; `net_profit`/receivables are candidates to trim (F3) |
| `get_order_status` | same 4 fields as `get_my_orders` | entitlement re-checked (buyer or active member); strangers get `None` | **Removed** — F4 |

Context assembly (`context.py`): keywords ≤4, identifier-like tokens
(UUID/hex/phone/`TF-…`) stripped before they can echo upstream; char
whitelist degrades crafted text to plain words; 3200-char budget;
trimming drops whole sections (sellers → me → listings) before rows.

## Protections verified (keep doing these)

- Closed registry; no generic query tool; `context.py` performs no DB
  access (test-enforced).
- `user_id` is never accepted from model, message, or request body on
  any tool; public tools take no `user_id` at all; no user UUID appears
  in the chat-path `live_context`.
- Cache correctness: key = sha256(normalized message|language|region),
  180 s TTL, ≤256 entries; **writes only when the answer was built from
  public rows** (`includes_private` false, OR-ed from provider flag and
  context flag). Degraded (step-up) answers are public-only and safe to
  cache/serve cross-user.
- Language is an allowlist (`schemas.CHAT_LANGUAGES`) — the language
  field can't smuggle a prompt instruction.
- Schema caps everywhere (`extra="forbid"`, message 2000 / question 4000
  / region 80 / ids 64); voice audio is read under a 4 MB cap before
  use and never persisted app-side.
- Output backstop on every surface (Stage 6) + risk escalation (Stage 4).

## Findings

### F1 — High: live user JWT forwarded to the provider on `/ai/ask` and `/ai/voice-ask`

`router.py` forwards `Authorization: Bearer <access token>` verbatim
(ask ~L400, voice ~L501). Access tokens live 30 minutes
(`ACCESS_TOKEN_EXPIRE_MINUTES`) and carry **full user privileges** (no
scope/audience claim exists). Impact: the provider (or anyone reading
its logs/traces) holds a live user credential and could call our API
*as that user* — completely bypassing the closed-tool boundary this
assessment otherwise praises, and inconsistent with `/ai/chat`, which
sends only the shared secret and server-built context.

**Recommendation (Now):** bring relays onto the chat model — server-side
context + service-key-only upstream. If the provider genuinely needs
identity resolution, mint a short-lived (≤2 min), single-audience
"AI-scoped" token: provider may resolve *who*, can call nothing else.
Until then, confirm contractually that the provider never logs
`Authorization` headers and deletes them in-flight.

### F2 — Medium: caller-claimed `business_id` forwarded unchecked on relays

`AskIn.business_id` and the voice form field are passed through as-is.
Our side never verifies the caller belongs to that business before the
provider sees it. If the provider honors it to scope shop answers, this
is IDOR-by-proxy. **Recommendation (Now):** verify entitlement
server-side (membership check exists in `tools._caller_businesses` —
reuse it) or strip the field until the provider's use is documented.

### F3 — Medium: private context is always-on and broader than most questions need

Every consented `/ai/chat` from a shop owner ships `my_recent_orders`
and up to two `my_shops` blocks — including **net profit and
receivables** — to the provider regardless of whether the question is
about their shop. The trimmed budget drops `me` first under pressure,
but the common case fits and ships. **Recommendation (Soon):** intent-
gate the private block (include orders/shops only when the message is
plausibly about the caller's own data) and drop `net_profit` (and
review `owed_to_shop`) from `_business_performance` unless a
profit question is being answered. Cuts provider exposure and prompt
cost simultaneously.

### F4 — Low: `get_order_status` is dormant surface

Registered in `AI_TOOLS` but called by no code path (context is
prebuilt; there is no provider tool-calling today). Its entitlement
re-check is correct, so risk is latent, not live. **Recommendation:**
remove until a tool-calling stage creates it deliberately, or document
the activation criteria next to the registry entry.

### F5 — Low: pulse small-cell counts via free-text region

`region` is a caller-supplied substring (`ilike` on state/city); counts
can isolate tiny cells (e.g. `active_sellers: 1` for a rare substring).
Public aggregates, low sensitivity. **Recommendation (Later):**
suppress counts below a small floor (e.g. <5 → `null`), or constrain
region to the state/city values the app already publishes.

### F6 — Low: `includes_private` can overstate after trimming

`trim_context` may drop the `me` section while leaving
`includes_private: true`. Safe direction (blocks caching, marks the
answer private in UI) but the audit signal lies. **Recommendation:**
recompute the flag after trimming (when `me` is absent, the shipped
context contained no private data). Add a pinning test.

### F7 — Info: provider-side retention is asserted, not verifiable here

Voice docstring states the provider "transcribes locally and deletes
its copy"; chat private blocks necessarily transit the provider. None
of this is enforceable from this repo. **Recommendation:** retention /
no-logging terms in the provider agreement (esp. `Authorization`
headers per F1), and revisit if the provider changes.

### F8 — Info: `client_reference` pass-through

Caller-supplied ≤64-char correlator forwarded verbatim on chat. Fine
by design; just note it will appear in provider logs.

## Recommendation order

1. **Now:** F1 (relay auth redesign — scoped token or chat-style
   server context) and F2 (validate/strip relay `business_id`).
2. **Soon:** F3 (intent-gated private context; trim profit fields).
3. **Later/cleanup:** F4 (dormant tool), F5 (pulse floor), F6 (flag
   honesty), F7 (provider terms).

## Remediation status (updated 2026-12-24)

- **F1 ✅ fixed (`dc10c60`):** relays forward a 2-minute,
  audience-locked relay token (`type="ai_relay"`, `aud="tradefair-ai"`)
  instead of the caller's session JWT; our API rejects it everywhere.
- **F2 ✅ fixed (`dc10c60`):** relay `business_id` is
  entitlement-checked server-side before forwarding (`403
  ai_business_forbidden`, no existence oracle).
- **F3 ✅ fixed:** `context.private_context_intent` gates the private
  block by message intent — orders only for order questions, shops
  only for shop questions — and `net_profit` / `owed_to_shop` are
  stripped at assembly unless the message explicitly asks about
  profit / who owes them. A public question from a shop owner now
  builds a public, cacheable context. Pinned by
  `tests/test_ai_context_intent.py`.
- **F6 ✅ fixed (with F3):** `trim_context` recomputes
  `includes_private` from what actually ships after dropping sections.
- **F4 ✅ fixed:** the dormant `get_order_status` tool was removed
  from `tools.py` and the `AI_TOOLS` registry outright (not merely
  unregistered). The registry comment records the reintroduction
  criteria: a tool returns only in a stage that actually calls it,
  entitlement re-check and tests included. Registry pinned at five
  tools by `test_ai_tools.py`.
- **F5 ✅ fixed:** pulse scalar counts (`active_listings`,
  `active_sellers`, `listings_with_bulk_discount`) below
  `MIN_PULSE_CELL` (5) are suppressed to `null` in
  `get_marketplace_pulse`; a region substring matching nothing is a
  suppressed zero-cell, indistinguishable from a small one. Trending
  rows (product names + order/unit counts, not region-filtered) are
  unchanged.
- **F7 ✅ checklist drafted:** `docs/AI_PROVIDER_REQUIREMENTS.md`
  turns the provider-side assumptions (audio deletion, no header/body
  logging, no training, sub-processor flow-down, ≤48 h incident
  notice, relay-token verification spec) into R1–R16 requirements
  with a 17-row evidence checklist and sign-off block. Execution —
  sending it, collecting evidence, signatures — is an owner action
  with the provider; re-verify on provider/model changes.
- **F8 (info):** `client_reference` pass-through; noted in the
  provider checklist's data inventory. No action.

## Method & limits

Static audit of `app/modules/ai/{tools,context,router,guards,schemas}.py`,
`app/core/config.py` (token TTL), entitlements quota wiring, cross-checked
against the Stage 6 battery and Stage 4 risk tests. The external AI
service (prompt, providers, tool-calling, retention) is outside this
repo and was assessed only at the payloads we send it. No code changed;
no tests were modified for this stage.
