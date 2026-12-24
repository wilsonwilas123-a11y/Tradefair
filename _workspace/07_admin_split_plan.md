# Admin frontend separation

## Customer app

- Remove the `AdminDashboardScreen` route.
- Remove the Admin quick action from `HomeWorkspaceScreen`.
- Remove admin API methods and admin types from `frontend/src/services/api.ts`.
- The main TradeFair app contains no admin UI or admin API surface.

## Separate admin app

- Create `admin/` as a dependency-free static web frontend.
- Run on `http://localhost:8081`.
- Call only existing `auth/me` and `/admin/*` backend endpoints.
- Store the access token in session storage only.
- Keep TOTP codes and setup secrets in memory only.
- Never place admin credentials or TOTP codes in source code.

## Verification

- Main frontend type-check.
- JavaScript syntax check.
- Static server smoke test.
- Search customer app for admin route/API/type references.
