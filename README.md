# TradeFair

A marketplace + business-management app (inventory, sales, orders, deliveries,
team, payments, voice-first AI assistant) for traders — Expo/React Native
client, FastAPI backend, SQLite locally / any SQLAlchemy DB in production.

**Status:** backend and frontend are complete. Remaining launch work is
configuration — API keys, migrations, store approvals. See
[`docs/LAUNCH_AND_KEYS.md`](docs/LAUNCH_AND_KEYS.md) for run instructions and
the ordered key checklist.

## Layout

| Path | What |
|---|---|
| `backend/` | FastAPI app (`app/main.py`), Alembic migrations, pytest suite |
| `frontend/` | Expo app (`App.tsx` root), Jest suite, EAS profiles (`eas.json`) |
| `ai_service/`, `translation_service/` | Sidecar services |
| `docs/` | API reference (`API_DOCUMENTATION.md`, generated), monetization runbook, logistics partners, frontend↔backend plug catalogue |

## Run locally

Backend (works with zero API keys — unconfigured providers answer honestly):

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/python scripts/seed_billing_catalog.py
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Frontend:

```bash
cd frontend
npm install
npx expo start   # EXPO_PUBLIC_API_URL=... for a physical device on your LAN
```

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests -q
cd frontend && npx jest && npx tsc --noEmit
```

## Going live

Follow [`docs/LAUNCH_AND_KEYS.md`](docs/LAUNCH_AND_KEYS.md): payments
(Paystack/Stripe/Interswitch), Google Maps, shipping providers (Shipbubble,
Bob Go, Sendcloud, Easyship), AdMob production IDs, then production env +
`eas build --profile production`.

## Android release build

Release builds need a signing key and two real SSL pins, supplied through environment variables.
The build stops with a clear error if any of them is missing or still a placeholder. See
[docs/ANDROID_RELEASE.md](docs/ANDROID_RELEASE.md) for keystore generation, pin extraction, and the
release command. Debug builds need none of these values.
