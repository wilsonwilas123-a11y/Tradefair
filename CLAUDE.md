# TradeFair — Project Rules & Architecture

## Tech Stack
- **Backend:** Python 3.13 + FastAPI 0.115 + SQLAlchemy 2.0 + Alembic + Argon2 + PyJWT (`backend/.venv`)
- **Frontend:** React Native 0.73 + Expo 58 + TypeScript 5.3 + React Navigation 6
- **Currency & Locale:** Nigerian Naira (`NGN` / `₦`, stored as integer kobo or `NUMERIC(14,2)` — never `float`), Lagos timezone (`Africa/Lagos` display, UTC storage), phones normalized to `+234XXXXXXXXXX`
- **Database:** PostgreSQL (prod) / SQLite `aiosqlite` (dev & tests)

---

## Token & Context Efficiency Rules (CRITICAL)
1. **Use Context Mode First for Large Data:** When exploring logs, large files, or multi-file searches, prefer `context-mode` tools (`ctx_execute`, `ctx_execute_file`, `ctx_search`, `ctx_index`) instead of dumping raw files or huge outputs into chat. Only read raw files directly when making targeted edits or verifying exact line numbers.
2. **Keep Commands Quiet:** RTK automatically compresses terminal outputs—avoid verbose flags (`-vvv`, `--debug`) unless troubleshooting a specific failure.
3. **Read Targeted Ranges:** When using standard `Read`, specify `offset` and `limit` for large files rather than reading entire files unnecessarily.

---

## Anti-Slop & No-Duplication Rules (CRITICAL)
1. **Check Before Writing:** Search the codebase (`Grep`/`Glob`) before creating any file, function, component, or route. Reuse or extend existing code—NEVER create duplicates.
2. **Minimal, Focused Diffs:** Only write code required for the current task. Do NOT rewrite entire files for targeted edits or add unrequested features/abstractions.
3. **Zero Placeholders:** Never leave `// TODO`, `# TODO`, `pass`, or fake mock logic. Every touched function must be complete and working.
4. **Strict Typing:**
   - **TypeScript:** Never use `any` or `@ts-ignore`. Place shared interfaces in `frontend/src/types/`.
   - **Python:** Use strict type hints (`typing`, Pydantic models) on all functions and endpoints.
5. **No Unapproved Dependencies:** Do not run `pip install` or `npm install` without explicit approval first.

---

## Verification Workflow (Run After Every Change)
- **Backend (Python):** Run `backend\.venv\Scripts\python -m py_compile <modified_files>` and `backend\.venv\Scripts\pytest` (when tests exist).
- **Frontend (TypeScript):** Run `cd frontend && npm run type-check` (`npx tsc --noEmit`) to confirm zero errors.
- **Stop & Report:** Once checks pass, report concisely and stop immediately.

---

## Project Structure & Key Conventions
```text
TradeFair/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory + middleware
│   │   ├── core/                    # config.py, deps.py, security.py, security_middleware.py, time.py
│   │   ├── db/                      # base.py, session.py
│   │   └── modules/
│   │       ├── auth/                # models, schemas, router, service (register, login, OAuth, PIN)
│   │       └── businesses/          # models, schemas, router, service (multi-tenant, TF-XXXXXXXX)
│   ├── alembic/                     # DB migrations
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── screens/                 # Login, Signup, BusinessSetup, HomeWorkspace, RecordSale
│   │   ├── services/api.ts          # Axios client + API methods
│   │   ├── components/common/       # Button, Input, Chip, Picker, ProgressBar, BusinessTypeSelector
│   │   ├── theme/                   # colors, typography, spacing, radius, motion
│   │   ├── types/                   # Shared TypeScript interfaces
│   │   ├── constants/               # Business categories, Nigerian states
│   │   └── utils/                   # Formatters, platform detection, shadows
│   └── App.tsx                      # Root navigator + auth flow
└── CLAUDE.md
```

### Quick Commands (Windows PowerShell)
- **Backend Dev:** `backend\.venv\Scripts\uvicorn app.main:app --reload` (`http://localhost:8000/docs`)
- **Backend Tests:** `backend\.venv\Scripts\pytest`
- **Frontend Check:** `cd frontend; npm run type-check`
- **Mobile API URLs:** Android Emulator `http://10.0.2.2:8000/api/v1` | iOS Simulator `http://localhost:8000/api/v1`

---

## Current Phase: Phase 1 — Foundation
- **Done:** FastAPI + security middleware, JWT/session auth, Argon2 password/PIN hashing, `+234` phone normalization, Google/Apple OAuth, Business model (`TF-XXXXXXXX` codes) + RBAC, `/api/v1/businesses/setup`, adaptive RN screens (Login → Signup → BusinessSetup → Home).
- **Pending:**
  - [ ] Install backend deps (`backend\.venv\Scripts\pip install -r backend\requirements.txt`)
  - [ ] Run `pytest` on backend tests
  - [ ] Generate initial Alembic migration
  - [ ] Add `AsyncStorage` token persistence in mobile app
  - [ ] Complete navigation wiring in `frontend/App.tsx`
