---
name: tradefair-backend-standards
description: "Enforces TradeFair backend architecture and domain rules (NGN kobo/NUMERIC precision, UTC storage with Africa/Lagos display, +234 phone normalization, TF-XXXXXXXX multi-tenant isolation, Argon2/PyJWT, Alembic, pytest). Use when implementing or reviewing any Python/FastAPI backend code in TradeFair."
---

# TradeFair Backend Standards

Follow these rules whenever creating or modifying code under `backend/`.

## 1. Domain & Financial Invariants
- **Currency (NGN / ₦):** Store amounts as integer kobo (`int`) or `NUMERIC(14,2)` (`Decimal`). Never use `float` for money, fees, or totals because binary floating-point rounding corrupts Naira/kobo ledgers.
- **Timezones:** Store all timestamps in UTC (`backend/app/core/time.py`). Convert to `Africa/Lagos` only at presentation boundaries.
- **Phone Normalization:** Normalize Nigerian phone numbers to `+234XXXXXXXXXX` at the service/schema boundary. Remember `+234` numbers receive full free access while non-`+234` dial codes are subscription-gated.
- **Multi-Tenant Isolation:** Every business-scoped query must filter by `business_id` / `TF-XXXXXXXX` code and verify the authenticated user's RBAC role. Never trust client-supplied `business_id` without membership validation.

## 2. Code & Typing Discipline
- Search `backend/app/modules/` before adding a new module, schema, or helper. Extend existing services rather than duplicating logic.
- Use strict Python type hints and Pydantic v2 models on all routes and service functions.
- Leave zero `TODO`, `pass`, or mock stubs.
- Do not install packages (`pip install`) without explicit user approval.

## 3. Verification
1. Compile modified files:
   ```powershell
   backend\.venv\Scripts\python -m py_compile <modified_files>
   ```
2. Run the test suite and confirm async tests actually execute (not skipped):
   ```powershell
   backend\.venv\Scripts\pytest
   ```
3. When models change, verify or generate the Alembic migration under `backend/alembic/versions/`.
