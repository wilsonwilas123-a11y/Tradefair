# Backend with Docker

```bash
docker build -t tradefair-backend backend
```

## Local development

SQLite, throwaway keys, no secrets needed:

```bash
docker run --rm -p 8000:8000 -e APP_ENV=development \
  -e DATABASE_URL=sqlite+aiosqlite:////data/dev.db \
  -e JWT_KEYSET_DIR=/data/jwt \
  -v tradefair-data:/data tradefair-backend
```

## Production

Required variables (full list: `backend/.env.prod.example`):

| Variable | Purpose |
| --- | --- |
| `APP_ENV=production` | enables the production guards |
| `SECRET_KEY` | random, at least 32 characters |
| `DATABASE_URL` | `postgresql+psycopg://USER:PASSWORD@HOST:5432/DB` |
| `JWT_KEYSET_DIR` | mounted keyset, readable by uid 10001 (or set `JWT_JWKS_URL` on verify-only services) |

Optional: `REDIS_URL`, `SMS_PROVIDER_API_KEY` or `SMS_PROVIDER_URL`.
See `docs/KEY_MANAGEMENT.md` for creating the keyset.

Run migrations **before** starting a new version. The app also calls
`create_all` at startup, so starting first would create new tables and make the
matching migration fail.

```bash
docker run --rm --env-file prod.env -v /path/to/jwt:/run/secrets/tradefair-jwt:ro \
  tradefair-backend alembic upgrade head
docker run -d -p 8000:8000 --env-file prod.env \
  -v /path/to/jwt:/run/secrets/tradefair-jwt:ro tradefair-backend
```

Keep `prod.env` out of git. Behind a reverse proxy, add
`--forwarded-allow-ips=<proxy CIDR>` to the uvicorn command, or every client
shares the proxy's address for rate limiting.


## Migrations

Outside `development`, `test` and `local`, the app no longer creates tables at
startup. Run `alembic upgrade head` before starting a new version.

## Reference data

`python scripts/seed.py` (in `backend/`) loads the markets the price-comparison screens need. It is
idempotent and refuses a non-local `DATABASE_URL` unless `--allow-remote` is passed. Run it plain:
the `--sample-content` and `--demo-prices` flags write partner, perk and price rows that are claims
about commercial agreements and about what traders reported, and belong on a demo device only.
See `docs/SEEDING.md`.

## Mobile app

The app reads its API address from `EXPO_PUBLIC_API_URL`, for example
`EXPO_PUBLIC_API_URL=http://192.168.1.20:8000/api/v1 npx expo start`. Without it,
debug builds use the Android emulator address and release builds use
`https://api.tradefair.com/api/v1`.
