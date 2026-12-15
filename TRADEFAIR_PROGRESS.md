# TradeFair — Development Progress

> **Stale as of 2026-12-15.** This file is kept as the original phase log. The current,
> evidence-backed status lives in [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md);
> the audit of what actually runs lives in [`docs/PROJECT_AUDIT.md`](docs/PROJECT_AUDIT.md).
> Specifically: the "In Progress" items below (pip install, running pytest, generating the
> initial Alembic migration) are all done — the suite is 45 tests and head revision is
> `20261215_02`.

**Current Phase:** Phase 1 — Foundation  
**Last Updated:** 2026-12-09

## Completed
- [x] Phase 0: Project & environment inspection, architecture plan, and database design
- [x] `CLAUDE.md` project rules and engineering guardrails
- [x] `.gitignore`, `backend/requirements.txt`, `backend/.env.example`, `backend/pytest.ini`
- [x] Core FastAPI app (`backend/app/main.py`, `core/config.py`, `core/time.py` with `Africa/Lagos`, `core/security.py` with Argon2 + PyJWT)
- [x] Database engine & Alembic setup (`backend/app/db/base.py`, `session.py`, `alembic.ini`, `alembic/env.py`)
- [x] Auth module (`backend/app/modules/auth/`: `User`, `UserSession`, Nigerian phone normalization, register, login, refresh rotation, remote logout, logout-all, PIN set/verify)
- [x] Businesses & Multi-Tenant RBAC module (`backend/app/modules/businesses/`: `Business` with unique `TF-XXXXXXXX` `seller_code`, `Branch`, `Role`, `BusinessMembership`, progressive onboarding status)
- [x] Multi-tenant authorization dependency (`backend/app/core/deps.py`: `require_business_access`)
- [x] Phase 1 test suite written (`backend/tests/conftest.py`, `test_auth.py`, `test_businesses_isolation.py`) and syntax-verified (`py_compile`)

## In Progress (Phase 1 — Foundation)
- [ ] Backend `backend/.venv` package installation (`pip install` running in background)
- [ ] Run `pytest` on Phase 1 auth & cross-business isolation tests once `venv` finishes
- [ ] Generate initial Alembic migration

## Remaining Phases
- **Phase 2:** Core business operations (Products, Inventory/Batches, Sales, Receipts, Customers/Debt Book, Suppliers, Expenses)
- **Phase 3:** Offline-first mobile SQLite + Sync queue + Conflict resolution
- **Phase 4:** Business administration (Employees, Permissions, Branches, Stock transfers, Business Vault, Calendar, Activity Log)
- **Phase 5:** Reporting & AI Business Assistant
- **Phase 6:** Marketplace, Verification, TradeFair Chat, Orders & Delivery
- **Phase 7:** QR/Barcodes, OCR scanning, Voice entry, Document generator, Services
- **Phase 8:** Announcements, Social integrations, Ads, Customer feedback, Knowledge Centre
- **Phase 9:** Advanced security, Backups, Exports, Subscriptions, Production readiness

## Technical Decisions
- **Backend:** Python 3.13 + FastAPI (Modular Monolith) + SQLAlchemy 2.0 + Alembic.
- **Database:** PostgreSQL for production; SQLite (`aiosqlite`) supported for local development and fast isolated tests.
- **Passwords & PINs:** `argon2-cffi` for password/PIN hashing; `PyJWT` for access/refresh tokens with server-side session tracking (`user_sessions`) to support remote logout and device management.
- **Timezone & Currency:** All timestamps stored in UTC and formatted/grouped in `Africa/Lagos` (`WAT`); monetary values stored as integer kobo (`int`) or `NUMERIC(14, 2)` in `NGN` (never floating point).

## Known Bugs
- None yet.
