# Multi-Cloud Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the config-driven seams (service registry, internal channel, gateway routing table, health monitoring, Postgres schemas/roles, env configs) that let a single-process deployment later split into five cloud services by changing environment only.

**Architecture:** Services are referenced by logical name (`auth`, `businesses`, `marketplace`, `communication`, `analytics`), each with a stable path prefix and an env-driven `base_url`. A URL left blank means "co-located in this process" — no HTTP call is made. A provider-independent `InternalServiceChannel` refuses HTTP when co-located. A `/health/services` endpoint reports each service's placement and reachability. A Postgres-only Alembic migration creates the five schemas without moving tables; roles are created by an operator-run SQL script.

**Tech Stack:** Python 3.13, FastAPI 0.115.6, SQLAlchemy 2.0, Alembic 1.14.0, httpx 0.28.1, pytest + pytest-asyncio. Already installed — no new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-15-multicloud-services-design.md`

## Global Constraints

- Do NOT deploy to multiple clouds yet; do NOT create fake microservices or placeholder modules.
- Do NOT break existing auth or onboarding; all 21 existing tests stay green.
- Do NOT move tables into schemas yet; do NOT drop working foreign keys.
- Do NOT introduce unnecessary network calls while co-located — a blank URL must never trigger HTTP.
- Keep diffs minimal; reuse existing patterns (`app/core/config.py`, `app/modules/*/router.py`, `pytest` in `tests/`).
- Strict typing: Python functions carry type hints; Pydantic models for responses.
- Commit messages end with `Co-Authored-By: Claude Code <noreply@anthropic.com>`.

## Review Focus

The five input classes / failure modes the spec implies but no single feature test pins:

1. **Health path must skip auth and rate-limit middleware.** `/health/services` and `/health/services/{name}` currently fall through both middlewares because only the exact `/health` is exempt. A health probe must return 200 unauthenticated and never be rate-limited. → Task 4 tests `GET /health/services` returns 200 with no auth header, and `rate_limit_middleware` skips any `/health/`-prefixed path.
2. **Co-located service must never issue an HTTP call.** A misread blank URL becoming `localhost` would silently add network calls. → Task 3 test: `InternalServiceChannel.request` on a co-located service raises `ServiceColocatedError`.
3. **Trailing slash in a service URL must not produce double-slash paths.** → Task 3 test: base URL `https://auth.example.com/` + path `/health` → `https://auth.example.com/health`.
4. **A missing env URL must read as co-located, never crash.** → Task 2 test: unset settings resolve to `None` and `is_colocated` is `True`.
5. **Schema migration must be a no-op on SQLite** (dev/tests default). → Task 5 verification: `alembic upgrade head` against the SQLite dev DB succeeds and creates no Postgres DDL.

---

### Task 1: Environment configs and staging/prod env files

**Files:**
- Modify: `app/core/config.py` (append fields to `Settings`)
- Modify: `.env.example`
- Create: `.env.staging.example`
- Create: `.env.prod.example`

**Interfaces:**
- Consumes: existing `Settings` (pydantic-settings `BaseSettings`).
- Produces: five new `Settings` fields, each `str | None = None`:
  - `AUTH_SERVICE_URL`
  - `BUSINESSES_SERVICE_URL`
  - `MARKETPLACE_SERVICE_URL`
  - `COMMUNICATION_SERVICE_URL`
  - `ANALYTICS_SERVICE_URL`

- [x] **Step 1: Add the five fields**

Append to `class Settings` in `app/core/config.py`, under a comment `# Service registry (multi-cloud foundation). Leave blank to run co-located.`:

```python
AUTH_SERVICE_URL: str | None = None
BUSINESSES_SERVICE_URL: str | None = None
MARKETPLACE_SERVICE_URL: str | None = None
COMMUNICATION_SERVICE_URL: str | None = None
ANALYTICS_SERVICE_URL: str | None = None
```

- [x] **Step 2: Add the block to `.env.example`**

```ini
# Service registry (multi-cloud foundation). Leave a URL blank to run that
# service co-located in this process (no internal HTTP call).
AUTH_SERVICE_URL=
BUSINESSES_SERVICE_URL=
MARKETPLACE_SERVICE_URL=
COMMUNICATION_SERVICE_URL=
ANALYTICS_SERVICE_URL=
```

- [x] **Step 3: Create `.env.staging.example` and `.env.prod.example`**

Start each from `.env.example`, set `APP_ENV=staging` / `APP_ENV=production`, and leave the five `*_SERVICE_URL` blank with a comment that staging/prod fill only the split ones. Do not include real secrets.

- [x] **Step 4: Verify import**

Run: `backend\.venv\Scripts\python -c "from app.core.config import Settings; print(Settings().AUTH_SERVICE_URL is None)"`
Expected: `True`.

- [x] **Step 5: Commit**

```bash
git add app/core/config.py .env.example .env.staging.example .env.prod.example
git commit -m "feat(config): add per-service URL settings for multi-cloud split"
```

---

### Task 2: Service registry

**Files:**
- Create: `app/core/service_registry.py`
- Test: `tests/test_service_registry.py`

**Interfaces:**
- Consumes: `get_settings()` from `app.core.config`; the five URL fields from Task 1.
- Produces (exact names, used by Tasks 3–4):
  - `ServiceName = Literal["auth", "businesses", "marketplace", "communication", "analytics"]`
  - `SERVICE_PREFIXES: dict[ServiceName, str]`
  - `@dataclass(frozen=True) class ServiceInfo` with fields `name: ServiceName`, `prefix: str`, `base_url: str | None`, property `is_colocated -> bool`
  - `def get_service_url(name: ServiceName) -> str | None`
  - `def get_service_info(name: ServiceName) -> ServiceInfo`
  - `def get_routing_table() -> list[ServiceInfo]`

- [x] **Step 1: Write the failing tests**

`tests/test_service_registry.py`:

```python
from app.core.service_registry import (
    SERVICE_PREFIXES, get_service_info, get_routing_table, get_service_url,
)

def test_prefixes_cover_five_services():
    assert SERVICE_PREFIXES == {
        "auth": "/auth",
        "businesses": "/businesses",
        "marketplace": "/marketplace",
        "communication": "/communication",
        "analytics": "/analytics",
    }

def test_missing_env_url_is_colocated(monkeypatch):
    monkeypatch.delenv("AUTH_SERVICE_URL", raising=False)
    from app.core.config import get_settings
    get_settings.cache_clear()
    info = get_service_info("auth")
    assert info.base_url is None
    assert info.is_colocated is True

def test_routing_table_has_five_entries_order_stable(monkeypatch):
    from app.core.config import get_settings
    get_settings.cache_clear()
    tbl = get_routing_table()
    assert [s.name for s in tbl] == ["auth", "businesses", "marketplace", "communication", "analytics"]
```

- [x] **Step 2: Run tests to verify they fail**

Run: `backend\.venv\Scripts\pytest tests/test_service_registry.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.service_registry'`.

- [x] **Step 3: Implement `app/core/service_registry.py`**

Map each `ServiceName` to its `Settings` field; `get_service_url` returns the field value. `get_routing_table` iterates `SERVICE_PREFIXES` in definition order (dicts preserve insertion order) and returns `ServiceInfo` per service. Use `get_settings()`; do not memoize settings inside this module beyond what `get_settings` already caches.

- [x] **Step 4: Run tests to verify they pass**

Run: `backend\.venv\Scripts\pytest tests/test_service_registry.py -q`
Expected: `3 passed`.

- [x] **Step 5: Commit**

```bash
git add app/core/service_registry.py tests/test_service_registry.py
git commit -m "feat(core): add config-driven service registry and prefixes"
```

---

### Task 3: Provider-independent internal channel

**Files:**
- Create: `app/core/service_channel.py`
- Test: `tests/test_service_channel.py`

**Interfaces:**
- Consumes: `get_service_url` from Task 2; `httpx.AsyncClient` (already installed).
- Produces:
  - `class ServiceColocatedError(RuntimeError)`
  - `class InternalServiceChannel` with:
    - `__init__(self, client: httpx.AsyncClient | None = None, timeout: float = 10.0) -> None`
    - `def is_colocated(self, service: ServiceName) -> bool`
    - `def base_url(self, service: ServiceName) -> str`  (raises `ServiceColocatedError` when co-located)
    - `async def request(self, service: ServiceName, method: str, path: str, *, json: dict | None = None, headers: dict[str, str] | None = None) -> httpx.Response`

- [x] **Step 1: Write the failing tests**

`tests/test_service_channel.py` using `httpx.MockTransport`:

```python
import httpx
import pytest
from app.core.service_channel import InternalServiceChannel, ServiceColocatedError

def test_colocated_request_raises(monkeypatch):
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.delenv("AUTH_SERVICE_URL", raising=False)
    ch = InternalServiceChannel()
    with pytest.raises(ServiceColocatedError):
        ch.base_url("auth")

def _channel(handler):
    return InternalServiceChannel(client=httpx.AsyncClient(
        transport=httpx.MockTransport(handler)))

@pytest.mark.asyncio
async def test_trailing_slash_normalized(monkeypatch):
    from app.core.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setenv("AUTH_SERVICE_URL", "https://auth.example.com/")
    seen = {}
    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        return httpx.Response(200)
    ch = _channel(handler)
    await ch.request("auth", "GET", "/health")
    assert seen["url"] == "https://auth.example.com/health"
```

- [x] **Step 2: Run tests to verify they fail**

Run: `backend\.venv\Scripts\pytest tests/test_service_channel.py -q`
Expected: FAIL `ModuleNotFoundError: No module named 'app.core.service_channel'`.

- [x] **Step 3: Implement `app/core/service_channel.py`**

`base_url(service)` reads `get_service_url(service)` and strips a trailing `/`. If the value is `None`, raise `ServiceColocatedError`. `request` composes `f"{base_url(service)}{path}"` and forwards to the client with the given method, `json`, `headers`, and `timeout`. Use `httpx.AsyncClient` created in `__init__` when none is passed; provide `async def aclose(self)` for symmetry but keep it minimal.

- [x] **Step 4: Run tests to verify they pass**

Run: `backend\.venv\Scripts\pytest tests/test_service_channel.py -q`
Expected: `2 passed`.

- [x] **Step 5: Commit**

```bash
git add app/core/service_channel.py tests/test_service_channel.py
git commit -m "feat(core): add provider-independent internal service channel"
```

---

### Task 4: Service health endpoint + middleware exemption

**Files:**
- Create: `app/modules/system/__init__.py`
- Create: `app/modules/system/router.py`
- Modify: `app/main.py` (include router; extend health exemptions)
- Modify: `app/core/security_middleware.py` (`rate_limit_middleware` skip and `SecurityMiddleware` dispatch to cover `/health/` prefix)
- Test: `tests/test_service_health.py`

**Interfaces:**
- Consumes: `get_routing_table` from Task 2; `InternalServiceChannel` from Task 3.
- Produces: Pydantic `ServiceHealthOut` with fields `name: str`, `prefix: str`, `base_url: str | None`, `mode: Literal["colocated", "remote", "unreachable"]`; router `router = APIRouter(tags=["System"])` exposing `GET /health/services`.

- [x] **Step 1: Write the failing tests**

`tests/test_service_health.py` (uses existing `httpx.ASGITransport` pattern; check `tests/conftest.py` for an existing app fixture and reuse it):

```python
import httpx
from app.main import app

async def test_health_services_unauthenticated_returns_200():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        res = await client.get("/health/services")
        assert res.status_code == 200
        body = res.json()
        assert len(body) == 5
        assert body[0]["name"] == "auth"
        assert body[0]["mode"] == "colocated"

def test_rate_limit_skips_health_prefix():
    # verify skip condition is startswith('/health'), not exact match
    from app.core.security_middleware import rate_limit_middleware
    import inspect
    src = inspect.getsource(rate_limit_middleware)
    assert 'startswith("/health")' in src
```

- [x] **Step 2: Run tests to verify they fail**

Run: `backend\.venv\Scripts\pytest tests/test_service_health.py -q`
Expected: FAIL (endpoint 404 or route missing; and `startswith` assertion fails).

- [x] **Step 3: Implement `app/modules/system/router.py`**

`GET /health/services` builds a `ServiceHealthOut` per routing-table entry. `mode` = `"colocated"` when `base_url is None`; else issue `GET {base_url}/health` through `InternalServiceChannel` with a 2-second timeout and set `"remote"` on 2xx or `"unreachable"` on any error/timeout (catch `httpx.HTTPError`). One response = the list, status always 200.

- [x] **Step 4: Wire into `app/main.py` and exempt the path**

Add `from app.modules.system.router import router as system_router`; `app.include_router(system_router)` with no prefix (health lives at root). In `create_app`, extend `SecurityMiddleware` `excluded_paths` to `["/health", "/health/services", "/docs", "/redoc", "/openapi.json"]`. In `app/core/security_middleware.py`, change the `rate_limit_middleware` skip from `request.url.path == "/health"` to `request.url.path == "/health" or request.url.path.startswith("/health/")`, and change `SecurityMiddleware.dispatch`'s skip from `request.url.path in self.excluded_paths` to also treat `request.url.path.startswith("/health/")` as excluded.

- [x] **Step 5: Run all tests**

Run: `backend\.venv\Scripts\pytest -q`
Expected: all pass (21 existing + new; new total ≥ 26).

- [x] **Step 6: Commit**

```bash
git add app/modules/system app/main.py app/core/security_middleware.py tests/test_service_health.py
git commit -m "feat(system): add /health/services monitoring and health-path exemptions"
```

---

### Task 5: Postgres schemas (migration) + roles (operator SQL)

**Files:**
- Create: `alembic/versions/20261215_02_service_schemas.py`
- Create: `deploy/infra/init_roles.sql`
- Create: `deploy/infra/README.md`

**Interfaces:**
- Consumes: existing Alembic env (`revision = "20261211_00"` is head).
- Produces: migration `revision = "20261215_02"`, `down_revision = "20261211_00"` that creates schemas `auth`, `market`, `biz`, `comm`, `analytics` on Postgres only.

- [x] **Step 1: Write the migration**

`upgrade()`:

```python
def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return  # SQLite dev/tests: schemas are unsupported; no-op.
    for schema in ("auth", "market", "biz", "comm", "analytics"):
        op.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
```

`downgrade()` is a no-op with a comment explaining schemas are intentionally retained (dropping them could delete future data). Do not move any table here.

- [x] **Step 2: Write `deploy/infra/init_roles.sql`**

A single script run once by an operator (superuser), since roles are cluster-scoped and non-transactional. Template: `DO $$ ... EXCEPTION WHEN duplicate_object THEN NULL ...` creating roles `svc_auth`, `svc_market`, `svc_biz`, `svc_comm`, `svc_analytics` with `LOGIN`, then `GRANT USAGE, CREATE ON SCHEMA <x> TO svc_<x>` and `ALTER ROLE svc_<x> SET search_path TO <x>`. Use `:password` placeholders and a loud comment that real passwords come from a secret manager, never committed.

- [x] **Step 3: Write `deploy/infra/README.md`**

Short: what each file does, the exact one-time command to create roles (`psql "$DATABASE_URL" -f init_roles.sql`), and that tables move into schemas in a later migration phase.

- [x] **Step 4: Verify migration runs clean on SQLite dev**

Run: `backend\.venv\Scripts\alembic upgrade head`
Expected: succeeds, logs the new revision, no error, SQLite DB still openable (Alembic no-op guard worked). Then `backend\.venv\Scripts\pytest -q` still green.

- [x] **Step 5: Commit**

```bash
git add alembic/versions/20261215_02_service_schemas.py deploy/infra/init_roles.sql deploy/infra/README.md
git commit -m "feat(db): add five-service schemas (Postgres-only) and roles script"
```

---

### Task 6: Migration guide documentation

**Files:**
- Create: `docs/ops/service-migration-guide.md`

**Interfaces:**
- Consumes: `ServiceInfo`, `SERVICE_PREFIXES`, env fields from Tasks 1–2.

- [x] **Step 1: Write `docs/ops/service-migration-guide.md`**

Cover, concretely: the five service names and their path prefixes; how a blank URL means co-located; the exact steps to move one service (e.g. `biz`) to another cloud — set `BIZ_SERVICE_URL`-analog (actually `BUSINESSES_SERVICE_URL`), point its `DATABASE_URL` at the split schema, deploy the same image, update the gateway routing row — all without editing business logic. State that the gateway deployable (`deploy/gateway`) is the next slice and today the routing table is served by `/health/services`.

- [x] **Step 2: Commit**

```bash
git add docs/ops/service-migration-guide.md
git commit -m "docs(ops): add per-service cloud migration guide"
```

---

## Self-Review Notes

- Spec coverage: the eight requested foundations map to Tasks 1 (configs), 2 (registry), 3 (internal channel), 4 (health + gateway routing table), 5 (schemas + roles), 6 (migration docs). No requirement is left without a task.
- No table moves, no FK drops, no HS256→RS256 yet — those are later phases per the spec's phase A/B/C, deliberately out of scope here.
- Type consistency: `ServiceName` and `SERVICE_PREFIXES` are defined once in Task 2 and reused verbatim in Tasks 3–4.
- Existing 21 tests must stay green; Task 4 Step 5 and Task 5 Step 4 re-run the full suite.
---

## Execution notes (2026-12-15 run)

Deltas from the plan as written, all recorded so the checkmarks mean what they say:

- **Environment.** Executed on Linux with the system Python (3.13.18); there is no
  `backend\.venv\`, so commands were `python -m pytest` / `python -m alembic` from
  `backend/` instead of `backend\.venv\Scripts\...`. Same commands, different path.
- **Commits.** Task 1 `1b86ec5`, Task 2 `7a515a6`, Task 3 `2d31057`, Task 4
  `5e3bcfe`, Task 5 `8a4cc46`, Task 6 `a752c63`.
- **Task 4, `init` deviation.** `rate_limit_middleware` skips on
  `path.startswith("/health")` rather than the plan's
  `== "/health" or startswith("/health/")`: the plan's own test asserts the literal
  `startswith("/health")` appears in the source. `SecurityMiddleware` got an
  `_is_excluded()` helper so `/health/*` is exempt by prefix, and
  `excluded_paths` in `main.py` still lists `/health/services` explicitly.
- **Task 4, test-harness fix that was necessary.** `tests/test_service_channel.py`
  monkeypatches `*_SERVICE_URL` and clears the `get_settings` cache *before*
  setting the variable; once monkeypatch tore the env down, the cache still held a
  remote URL and `/health/services` reported `unreachable`. Added an autouse
  `reset_settings_cache` fixture in `tests/conftest.py` (clear before and after
  every test). Without it the full suite is order-dependent and fails.
- **Task 5, `init_roles.sql` rewritten.** The plan's template used `PASSWORD
  ':password'` inside `DO $$ ... $$`. psql does **not** substitute variables inside
  dollar-quoted blocks (verified against a live server: the body kept the literal
  `:password`), so the template would have silently created all five roles with the
  password `:password`. Passwords now arrive as psql variables set into a custom
  GUC (`SET tf.svc_password = :'x_password'`) and are read back with
  `current_setting()` + `format(%L)`. Roles are created `NOSUPERUSER
  NOCREATEDB NOCREATEROLE`.
- **Task 5, added dependency.** `requirements.txt` gained `psycopg[binary]>=3.2,<4`:
  `.env.prod.example` already pointed `DATABASE_URL` at
  `postgresql+psycopg://`, which cannot connect without a driver. Dev and tests are
  unaffected (they use `aiosqlite`).
- **Task 5, extra tests.** `tests/test_service_schemas_migration.py` (4 tests):
  revision chain, schema/service-count parity, SQLite no-op that still records the
  revision, and an opt-in Postgres tier
  (`TF_TEST_PG_ADMIN_URL`) that asserts schemas exist, all 7 tables stay in
  `public`, all 8 FKs stay intact, and no table has moved. It skips cleanly when no
  Postgres is reachable, so CI without a database is unaffected.
- **Test totals.** The plan expected "21 existing + new ≥ 26". Actual baseline was
  21 existing tests; the suite is now 32 tests (31 passing + 1 Postgres-only tier
  that skips without `TF_TEST_PG_ADMIN_URL`, or passes when a throwaway server is
  present).
- **Not done, deliberately:** no deployment, no paid infrastructure, no cloud
  accounts, no table moves, no FK drops, no HS256→RS256. Postgres verification ran
  against a local throwaway server started inside the sandbox and was torn down.
