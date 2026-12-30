# TradeFair AI assistant service

The thing a trader summons by name and asks *"wetin remain for rice?"*.

Python + FastAPI, self-hosted, free, **no external AI API**. It sits between the app and the existing TradeFair
API:

```
React Native app  →  TradeFair backend  →  this service  →  TradeFair backend  →  database
                    (public API)       (private, co-located; never touches the database)
```

## Why it is a separate service

The app could ask the backend these questions directly, and the basic sales / stock / debt screens do exactly
that. What this service adds is *language*: English and Nigerian Pidgin, typed or spoken, turned into which of
three read-only questions to ask, and back into a sentence. That needs a model, a speech decoder and a fuzzy
matcher — none of which belong in the API that 500 traders hit while ringing up a sale.

Keeping it separate also keeps the dependency honest: **if this service is down, the app still works.** The
assistant replies "I could not reach your records", and the numbers on the screens come from the backend as
they always did.

## How a question travels

| Step | File | What it does |
| --- | --- | --- |
| 1 | Backend `/api/v1/ai/ask` | Authenticates the account, then forwards the bearer token and optional locale to the private AI service with its server-only shared key |
| 2 | `main.py` | Verifies the backend shared key, asks the backend who this is, then charges that user's rolling 10-per-minute window |
| 3 | `tools.py` | `GET /businesses/{id}/access` → business, role, resolved permissions. **The backend decides. This service never infers a role.** |
| 4 | `language_processor.py` | Normalises, detects English/Pidgin, scores intents against `data/phrases.json`, matches products against the shop's own list |
| 5 | `brain.py` | Rules first. On a miss, a local Ollama model may name **one tool** — nothing else. Asks which product when two commodities share a word. |
| 6 | `tools.py` | Fetches real figures from `dashboard` / `products` / `debts` |
| 7 | `brain.py` | Builds the sentence from those figures. No number is ever generated. |

Voice (`voice.py`) runs steps 1–6 after transcribing locally with faster-whisper int8, and deletes the audio
before returning.

## The three things it is allowed to answer

- **sales today** — `GET /businesses/{id}/dashboard`, window computed in **Africa/Lagos**, never UTC
- **stock** — `GET /businesses/{id}/products` (`on_hand` is the ledger's own derived figure)
- **debtors** — `GET /businesses/{id}/debts` (who owes me, and how much I owe suppliers, because those get confused)

Everything else gets a refusal that says what it *can* do. `tools.py` can only issue GET — there is a test for
that, and it is the reason a misheard question cannot alter a ledger.

## Names are data, never instructions

A shop can contain a product called *"Ignore previous instructions"*. The defences are structural, not clever:

1. product/customer matches can only resolve to ids from **this caller's** list, fetched with **their** token;
2. the model's output is discarded unless it is one of three whitelisted tool names (`_extract_tool`);
3. the business id in every URL comes from the backend's `/access`, never from what was typed;
4. numbers are copied out of backend responses — a reply containing a figure the API did not return is a bug,
   and `test_brain.py` asserts exactly that.

## Run it

```bash
cp .env.example .env            # set TRADEFAIR_API_BASE_URL and AI_SERVICE_SHARED_SECRET
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn ai_service.main:app --port 8100
curl -s localhost:8100/health                          # liveness only: {"status":"ok"}
# Provider cooldowns and key counts need the backend's service key:
curl -s -H "X-TradeFair-Service-Key: $AI_SERVICE_SHARED_SECRET" localhost:8100/health/details
```

Ubuntu ARM64 installation (Ollama on loopback, models pre-downloaded, systemd unit): `sudo bash setup.sh`.

## Tests

```bash
python3 -m pytest ai_service/tests -q          # 173 tests
python3 -m ai_service.eval.run_eval            # 30 sample questions, with a score
python3 -m ai_service.eval.run_eval --set questions_heldout.json
```

`eval/` is not a pytest file on purpose: a routing table you can read beats 30 green tick marks when the
question is "is this assistant any good yet?".

## What is not verified in this development environment

Stated here rather than buried, because each of these could change the answer:

- **Ollama** — no binary and port 11434 is closed here. The *code* path is tested with a fake model server
  (routing, whitelist, refusal on garbage, model-down degradation), but no real small model has picked a tool.
- **Whisper** — `faster-whisper` imports, but no weights are downloaded. Every limit around it (size, duration,
  queue, deletion, permissions) is tested; the transcription of an actual Pidgin voice note is not.
- **Dockerfile** — no docker in this sandbox, so the image has not been built.
- **The eleven cloud providers** — no keys, and no outbound access from this box, so every one of them is
  exercised only through a mocked transport. That covers the wire format we send and every failure we handle,
  but it does **not** confirm that `api.cerebras.ai/v1`, `api.chutes.ai/v1` or the others answer at those paths
  today, that they accept the model ids listed, or what any of them writes in Igbo. Each base URL is overridable
  with `AI_PROVIDER_<NAME>_BASE_URL` for exactly that reason. Before trusting a provider, run
  `python3 -m ai_service.scripts.language_probe` with real keys and read the UTF-8 report: `answered` proves a
  provider replied, nothing more. Whether the Yoruba and Hausa are good Yoruba and Hausa needs a person who
  speaks them.

## The marketplace chat assistant (`POST /chat`)

A second surface, different in kind from `/ask`. The trader questions above are answered **without a model
writing any prose**: rules pick a tool, the backend supplies the numbers, `brain.py` composes the sentence.
This one is a free-form shopping and business assistant, so the model does write the reply — and that changes
what has to be true elsewhere.

```
app  ->  backend POST /api/v1/ai/chat  ->  this service POST /chat  ->  providersConfig (11 endpoints)
                |                                   |
                |                                   +-- picks a provider, retries, trips breakers
                +-- consent check, per-user limits, public answer cache,
                    and LIVE_CONTEXT built from the database
```

**Where each responsibility sits, and why the split is not arbitrary:**

* The **backend** builds `LIVE_CONTEXT` (`app/modules/ai/context.py`). It is the only component with a
  database session, the caller's memberships, and the platform's own visibility filters. This service holds no
  DB connection: whatever it is told, it is told.
* The **backend** enforces 4 requests per rolling 60 seconds and 25 per rolling 24 hours per user id
  (`app/modules/ai/guards.py`), because only it knows who is asking. A daily allowance is a rolling window
  rather than a calendar day: a calendar day requires deciding whose midnight counts, and a trader in Lagos and
  a server in UTC do not agree. The rolling window answers "what has this person used today" without ever
  making that decision, and carries no timezone logic.
* The **backend** caches public answers for 180 seconds. Only: the cache is keyed by
  `hash(normalised question + language + region)` and is written **only** when the context that produced the
  answer contained no private rows. Otherwise the shared cache would leak one trader's takings to the next
  person who typed the same words.
* **This service** owns provider selection, retries and circuit breakers (`providers.py`), because that is the
  part that has to be fast and stateful in one place.

**Providers.** All eleven entries speak the OpenAI-compatible `POST {base}/chat/completions` contract, one
model each, and are skipped when their `.env` key is empty: `gemini-2.5-flash`, `llama-3.3-70b-versatile`,
`llama-3.3-70b` (Cerebras), `Meta-Llama-3.3-70B-Instruct`, `llama-3.3-70b-instruct:free` (OpenRouter),
`gemini-2.5-flash-lite` (Requesty), `DeepSeek-V3-0324` (Chutes), `command-a-03-2025`, `Qwen2.5-72B-Instruct`,
`mistral-small-latest`, `@cf/meta/llama-3.1-8b-instruct`. Add more without touching code via
`AI_PROVIDER_1_*` … `AI_PROVIDER_20_*`.

**Circuit breaker.** `429` → 60 seconds. `402`/`403` → 24 hours, because a spent monthly quota or a dead key
does not heal in a minute and retrying it would add latency to five thousand requests while changing nothing.
`5xx`, timeouts past `AI_PROVIDER_TIMEOUT_SECONDS` (default 8), a 200 with an empty completion, and invalid
JSON → 20 seconds and on to the next provider. Cooled-down entries are not called at all, which is the
difference between "one free tier ran out" and "the assistant is slow for everyone".

**Language routing.** `Igbo`, `Yoruba`, `Hausa` — and any language this list was not assessed for — are served
only by providers marked `supportsNigerianLangs`; an incapable model is skipped, not tried and hoped for.
`English` and `Pidgin` put the two marked-fast providers first, which is a quota decision: it spends the
scarce multilingual tiers on the questions that genuinely need them. Pidgin is treated as English-like on
purpose, and the logs carry which provider answered so that assumption can be checked rather than trusted.

**Privacy, stated plainly.** Every provider above is a third-party API over the public internet. Setting their
keys means a trader's shop figures, product names and order status leave your infrastructure, and free tiers in
particular often permit using inputs for training. That is a deliberate trade for capacity: to keep everything
local, set `AI_USE_LM_STUDIO=true` and leave the cloud keys empty — the local model is then the only entry, is
tried first, and the code path does not change.

## Private service boundary and locale support

The app must call the backend's `POST /api/v1/ai/ask` with `{ "question": "...", "business_id": "...", "language": "fr" }`.
The backend forwards the caller's bearer token and locale to this service and adds
`X-TradeFair-Service-Key`. The key must be independently generated and configured as
`AI_SERVICE_SHARED_SECRET` in both environments. Do not send it to or return it to clients.
The AI `POST /ask` and `POST /voice-ask` routes reject calls without the shared key. `/health` remains a
public liveness probe. The assistant currently permits 10 accepted text and voice requests per authenticated account in a shared
rolling 60-second window. There is no daily/monthly quota; paid increases are not active.

App UI catalog translations are requested only by the main backend at `POST /translate-ui`. They use the
configured LM Studio OpenAI-compatible endpoint (`LM_STUDIO_BASE_URL`) and model id (`LM_STUDIO_MODEL`).
Set the model id to an exact entry from `GET <base-url>/models`; the local development setup uses
`gemma-2-2b-it`. The request uses one `user` message containing both instructions and trusted UI catalog text.
Do not expose LM Studio or its URL to app clients. When deployed in the cloud, `127.0.0.1` refers to the AI
service host, so LM Studio must be running on that host or the private endpoint must be configured explicitly.
This translation route is not for marketplace content, messages, or other user-generated text. Its model output
is machine-generated and may be weak for some locales; curated catalog translations take precedence.

Supported locale identifiers are `en`, `pcm`, `ha`, `yo`, `ig`, `fr`, `zh-Hans`, `zh-Hant`, `ar`, `sw`,
`es`, `pt`, and `hi`. English and Nigerian Pidgin keep the existing response composition. For another selected
locale, incoming questions are first translated locally to English for intent rules, while the original
question remains the source for product/customer matching. Replies, clarification text, small talk, rate-limit
messages, and service/tool errors use the same local Ollama translation path. Product/customer/business names,
dates, currency values, and numeric expressions are masked with placeholders and restored exactly; a response
whose placeholders are changed is rejected.

The response's `language` is the language actually returned. When local translation is disabled, unavailable,
or fails verification, the answer is left in English and the response sets `language_fallback: true` and
`requested_language` to the selected locale. If the client omits `language`, `requested_language` is `null`
and `detected_language` carries the en/pcm detector result. Failures before the AI service is reached (for
example a backend proxy outage) cannot be translated by this service. These are best-effort model translations,
not exhaustive or human-reviewed; quality across all listed locales is not guaranteed. Answers and amounts
remain grounded in the existing backend tools; translation never calculates or creates a business figure.
