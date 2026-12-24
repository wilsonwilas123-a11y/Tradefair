# TradeFair Admin

This is a separate web frontend for platform administrators. It is not bundled into the TradeFair mobile app.

## Run

```powershell
cd admin
python -m http.server 8081
```

Open `http://localhost:8081`.

Configure `window.TRADEFAIR_API_BASE_URL` in `config.js` if the API is not running at `http://localhost:8000/api/v1`.

The page uses the existing `/api/v1/auth/login`, `/api/v1/auth/me`, `/api/v1/admin/*`, and 2FA endpoints. It stores the access token only in session storage. TOTP codes and setup secrets are never persisted.
