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
| 2 | `main.py` | Verifies the backend shared key, applies the existing 20 requests/minute per-caller throttle, asks the backend who this is |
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
curl -s localhost:8100/health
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
