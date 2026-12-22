# TradeFair AI assistant service

The thing a trader summons by name and asks *"wetin remain for rice?"*.

Python + FastAPI, self-hosted, free, **no external AI API**. It sits between the app and the existing TradeFair
API:

```
React Native app  →  this service  →  TradeFair backend  →  database
                        (never touches the database itself)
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
| 1 | `main.py` | Takes the bearer token, applies the per-caller rate limit, asks the backend who this is |
| 2 | `tools.py` | `GET /businesses/{id}/access` → business, role, resolved permissions. **The backend decides. This service never infers a role.** |
| 3 | `language_processor.py` | Normalises, detects English/Pidgin, scores intents against `data/phrases.json`, matches products against the shop's own list |
| 4 | `brain.py` | Rules first. On a miss, a local Ollama model may name **one tool** — nothing else. Asks which product when two commodities share a word. |
| 5 | `tools.py` | Fetches real figures from `dashboard` / `products` / `debts` |
| 6 | `brain.py` | Builds the sentence from those figures. No number is ever generated. |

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
cp .env.example .env            # set TRADEFAIR_API_BASE_URL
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
