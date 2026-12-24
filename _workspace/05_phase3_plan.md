# Phase 3 - Admin dashboard and switches

## Existing code to extend

- Admin authorization: `backend/app/core/deps.py::require_admin`
- Existing admin plans, overrides, audit: `backend/app/modules/billing/router.py`
- Existing eligibility audit: `backend/app/modules/billing/models.py`
- Existing frontend API service and root authentication state

## Scope

Backend:
- Add generic append-only platform audit events for admin mutations.
- Add platform feature switches. No payment or KYC activation in this phase.
- Add default-off switch keys for future digital purchases, Boost, verified status, AI, escrow, and wallet.
- Add 2FA setup/verify for administrators using existing dependencies only. No new package.
- Add admin dashboard summary and switch read/update endpoints.
- Keep existing `require_admin` gate and never accept `is_admin` from clients.

Frontend:
- Add an admin-only screen reachable only when `User.is_admin` is true.
- Show dashboard summary and switches.
- Add admin 2FA setup and verification UI.
- Show audit entries.
- Do not add payment checkout or admin pricing in this phase.

## Verification

- Backend py_compile and focused pytest.
- Frontend npm run type-check.
- QA: admin-only enforcement, audit entries, switch defaults, 2FA mutation/replay protection, no secrets in app.
