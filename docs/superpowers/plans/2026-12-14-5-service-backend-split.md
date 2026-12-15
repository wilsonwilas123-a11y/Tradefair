# TradeFair 5-Service Backend Split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split monolithic FastAPI backend into 5 services hosted across free-tier platforms (Oracle Cloud, Cloudflare, Render, Fly.io) to maximize compute resources while maintaining performance.

**Architecture:** Extract current modules into independent FastAPI apps sharing a single PostgreSQL database on Oracle Cloud. Each service validates the same JWT tokens and connects to the shared DB.

**Tech Stack:** FastAPI 0.115, SQLAlchemy 2.0, PyJWT, Argon2, PostgreSQL, Docker, Cloudflare Workers

**Spec:** `docs/superpowers/specs/2026-12-14-5-service-backend-split-design.md` (approved design doc)

## Global Constraints

- Currency stored as integer kobo or `NUMERIC(14,2)` — never `float`
- Timezones stored in UTC, formatted for `Africa/Lagos` at presentation
- Phone numbers normalized to `+234XXXXXXXXXX`
- JWT tokens validated with shared `SECRET_KEY` across all services
- All services connect to single PostgreSQL on Oracle Cloud (internal VPC network)

## Review Focus

1. **JWT validation** — tokens issued by Auth must be accepted by all other services
2. **Database connection strings** — each service must read correct `DATABASE_URL` for its host
3. **Cross-service HTTP calls** — timeouts, retries, error handling
4. **Rate limiting** — IP/identifier limits must work per-service
5. **CORS configuration** — mobile app origins allowed on all services

---

## Task Decomposition

### Task 1: Shared Package Structure

**Files:**
- Create: `backend/shared/__init__.py`
- Create: `backend/shared/security.py` (copy from `backend/app/core/security.py`)
- Create: `backend/shared/db.py` (copy from `backend/app/db/session.py`)
- Create: `backend/shared/config.py` (copy from `backend/app/core/config.py`)
- Create: `backend/shared/schemas.py` (extract Pydantic models from `backend/app/modules/auth/schemas.py`)
- Create: `backend/shared/rbac.py` (extract RBAC logic from `backend/app/core/deps.py`)

**Interfaces:**
- `hash_secret(plain: str) -> str`
- `verify_secret(plain: str, hashed: str) -> bool`
- `create_access_token(subject: str, session_id: str, extra_claims: dict | None) -> str`
- `create_refresh_token(subject: str, session_id: str, jti: str) -> str`
- `decode_token(token: str) -> dict[str, Any]`
- `get_db() -> AsyncSession`
- `get_settings() -> Settings`

- [ ] **Step 1: Create shared package directory**

```bash
mkdir -p backend/shared
```

- [ ] **Step 2: Copy security.py with modifications**

Copy `backend/app/core/security.py` to `backend/shared/security.py`. Remove imports of `app.core.config` and `app.core.time`. Import from `backend.shared.config` instead.

- [ ] **Step 3: Copy config.py**

Copy `backend/app/core/config.py` to `backend/shared/config.py`. Add environment variable prefix `SERVICE_` for service-specific overrides.

- [ ] **Step 4: Copy db.py**

Copy `backend/app/db/session.py` to `backend/shared/db.py`. Ensure it uses `backend.shared.config`.

- [ ] **Step 5: Extract common schemas**

Create `backend/shared/schemas.py` with shared Pydantic models: `TokenResponse`, `UserOut`, `SessionOut`, `BusinessOut`, `BranchOut`.

- [ ] **Step 6: Extract RBAC helpers**

Create `backend/shared/rbac.py` with `get_current_user`, `require_business_access`, `BusinessContext`.

- [ ] **Step 7: Verify shared package imports**

```bash
cd backend
python -c "from backend.shared import security, db, config, schemas, rbac; print('OK')"
```

Expected: No import errors, prints "OK"

- [ ] **Step 8: Commit**

```bash
git add backend/shared/
git commit -m "feat: extract shared package for multi-service architecture"
```

---

### Task 2: Auth Service (Oracle Cloud)

**Files:**
- Create: `backend/services/auth/main.py`
- Create: `backend/services/auth/Dockerfile`
- Create: `backend/services/auth/docker-compose.yml`
- Modify: `backend/app/modules/auth/router.py` → copy to `backend/services/auth/router.py`
- Modify: `backend/app/modules/auth/service.py` → copy to `backend/services/auth/service.py`
- Modify: `backend/app/modules/auth/schemas.py` → copy to `backend/services/auth/schemas.py`
- Modify: `backend/app/modules/auth/models.py` → copy to `backend/services/auth/models.py`

**Interfaces:**
- Consumes: `backend/shared/security.py`, `backend/shared/db.py`, `backend/shared/config.py`, `backend/shared/rbac.py`
- Produces: FastAPI app at `/auth/*` endpoints

**Endpoints:**
- `POST /auth/register`
- `POST /auth/login`
- `POST /auth/phone/request-otp`
- `POST /auth/phone/verify-otp`
- `POST /auth/password/reset`
- `POST /auth/oauth/login`
- `POST /auth/refresh`
- `GET /auth/me`
- `GET /auth/sessions`
- `DELETE /auth/sessions/{session_id}`
- `POST /auth/logout-all`
- `POST /auth/pin`
- `POST /auth/pin/verify`

- [ ] **Step 1: Create auth service directory**

```bash
mkdir -p backend/services/auth
```

- [ ] **Step 2: Copy auth module files**

Copy `backend/app/modules/auth/*` to `backend/services/auth/`. Update imports to use `backend.shared.*`.

- [ ] **Step 3: Create main.py**

```python
from fastapi import FastAPI
from backend.shared.config import get_settings
from .router import router

settings = get_settings()
app = FastAPI(title="TradeFair Auth Service")

app.include_router(router)

@app.get("/health")
async def health():
    return {"status": "healthy", "service": "auth"}
```

- [ ] **Step 4: Create Dockerfile**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 5: Create docker-compose.yml**

```yaml
version: '3.8'
services:
  auth:
    build: .
    ports:
      - "8001:8000"
    environment:
      - DATABASE_URL=postgresql://user:pass@db:5432/tradefair
      - SECRET_KEY=${SECRET_KEY}
    depends_on:
      - db
  db:
    image: postgres:15
    environment:
      - POSTGRES_DB=tradefair
      - POSTGRES_USER=user
      - POSTGRES_PASSWORD=pass
    volumes:
      - postgres_data:/var/lib/postgresql/data
volumes:
  postgres_data:
```

- [ ] **Step 6: Update imports in auth service files**

Change all `from app.*` to `from backend.shared.*` and local imports.

- [ ] **Step 7: Verify auth service builds**

```bash
cd backend/services/auth
docker-compose build
```

Expected: Build succeeds, no errors

- [ ] **Step 8: Commit**

```bash
git add backend/services/auth/
git commit -m "feat: extract Auth service for Oracle Cloud deployment"
```

---

### Task 3: Payments Service (Oracle Cloud)

**Files:**
- Create: `backend/services/payments/`
- Create: `backend/services/payments/main.py`
- Create: `backend/services/payments/router.py`
- Create: `backend/services/payments/service.py`
- Create: `backend/services/payments/schemas.py`
- Create: `backend/services/payments/models.py`
- Create: `backend/services/payments/Dockerfile`

**Interfaces:**
- Consumes: `backend/shared/*`, Auth service JWT validation
- Produces: FastAPI app at `/payments/*`, `/sales/*`, `/records/*`

**Endpoints:**
- `POST /payments/record`
- `GET /payments/records`
- `GET /payments/records/{id}`
- `PATCH /payments/records/{id}`
- `DELETE /payments/records/{id}`
- `GET /sales/summary`
- `GET /sales/daily`

- [ ] **Step 1: Create payments service directory**

```bash
mkdir -p backend/services/payments
```

- [ ] **Step 2: Define PaymentRecord model**

```python
# backend/services/payments/models.py
from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey
from backend.shared.db import Base

class PaymentRecord(Base):
    __tablename__ = "payment_records"
    id = Column(String, primary_key=True, index=True)
    business_id = Column(String, ForeignKey("businesses.id"), nullable=False)
    amount_kobo = Column(Integer, nullable=False)
    payment_method = Column(String, nullable=False)
    recorded_at = Column(DateTime, nullable=False)
```

- [ ] **Step 3: Define Pydantic schemas**

```python
# backend/services/payments/schemas.py
from pydantic import BaseModel
from datetime import datetime

class PaymentRecordCreate(BaseModel):
    amount_kobo: int
    payment_method: str
    recorded_at: datetime

class PaymentRecordOut(PaymentRecordCreate):
    id: str
    business_id: str
```

- [ ] **Step 4: Create service layer**

```python
# backend/services/payments/service.py
from sqlalchemy.ext.asyncio import AsyncSession
from .models import PaymentRecord
from .schemas import PaymentRecordCreate

async def create_payment_record(db: AsyncSession, payload: PaymentRecordCreate, business_id: str) -> PaymentRecord:
    record = PaymentRecord(**payload.dict(), business_id=business_id, id=str(uuid.uuid4()))
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record
```

- [ ] **Step 5: Create router**

```python
# backend/services/payments/router.py
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from backend.shared.db import get_db
from backend.shared.rbac import require_business_access
from .schemas import PaymentRecordCreate, PaymentRecordOut
from .service import create_payment_record, list_payment_records

router = APIRouter(prefix="/payments", tags=["Payments"])

@router.post("/record", response_model=PaymentRecordOut)
async def record_payment(payload: PaymentRecordCreate, db: AsyncSession = Depends(get_db), ctx = Depends(require_business_access())):
    return await create_payment_record(db, payload, ctx.business.id)
```

- [ ] **Step 6: Create main.py**

```python
from fastapi import FastAPI
from backend.shared.config import get_settings
from .router import router

settings = get_settings()
app = FastAPI(title="TradeFair Payments Service")
app.include_router(router)

@app.get("/health")
async def health():
    return {"status": "healthy", "service": "payments"}
```

- [ ] **Step 7: Create Dockerfile**

Same as Auth service, adjust port to 8002.

- [ ] **Step 8: Verify payments service builds**

```bash
cd backend/services/payments
docker-compose build
```

- [ ] **Step 9: Commit**

```bash
git add backend/services/payments/
git commit -m "feat: extract Payments service for Oracle Cloud deployment"
```

---

### Task 4: Businesses Service (Render)

**Files:**
- Create: `backend/services/businesses/`
- Copy from `backend/app/modules/businesses/*`
- Create: `backend/services/businesses/main.py`
- Create: `backend/services/businesses/Dockerfile`
- Create: `render.yaml`

**Interfaces:**
- Consumes: `backend/shared/*`
- Produces: `/businesses/*`, `/branches/*`, `/rbac/*`

- [ ] **Step 1: Create businesses service directory**

```bash
mkdir -p backend/services/businesses
```

- [ ] **Step 2: Copy business module**

Copy `backend/app/modules/businesses/*` to `backend/services/businesses/`. Update imports.

- [ ] **Step 3: Create main.py**

```python
from fastapi import FastAPI
from .router import router

app = FastAPI(title="TradeFair Businesses Service")
app.include_router(router)

@app.get("/health")
async def health():
    return {"status": "healthy", "service": "businesses"}
```

- [ ] **Step 4: Create render.yaml**

```yaml
services:
  - type: web
    name: tradefair-businesses
    env: docker
    plan: free
    buildCommand: docker build -t tradefair-businesses ./backend/services/businesses
    startCommand: docker run -p 8000:8000 tradefair-businesses
    envVars:
      - key: DATABASE_URL
        sync: false
      - key: SECRET_KEY
        sync: false
```

- [ ] **Step 5: Update imports**

Change `from app.*` to `from backend.shared.*`.

- [ ] **Step 6: Verify build**

```bash
cd backend/services/businesses
docker build -t tradefair-businesses .
```

- [ ] **Step 7: Commit**

```bash
git add backend/services/businesses/ render.yaml
git commit -m "feat: extract Businesses service for Render deployment"
```

---

### Task 5: Marketplace Service (Cloudflare Workers)

**Files:**
- Create: `backend/services/marketplace/`
- Create: `backend/services/marketplace/wrangler.toml`
- Create: `backend/services/marketplace/src/index.ts`
- Create: `backend/services/marketplace/package.json`

**Interfaces:**
- Consumes: Cloudflare D1 (SQLite), KV for caching
- Produces: `/marketplace/*`, `/listings/*`, `/search/*`

**Note:** This service is TypeScript/Cloudflare Workers, not Python/FastAPI.

- [ ] **Step 1: Create marketplace service directory**

```bash
mkdir -p backend/services/marketplace/src
```

- [ ] **Step 2: Create package.json**

```json
{
  "name": "tradefair-marketplace",
  "version": "1.0.0",
  "scripts": {
    "dev": "wrangler dev",
    "deploy": "wrangler deploy"
  },
  "dependencies": {
    "hono": "^3.0"
  },
  "devDependencies": {
    "wrangler": "^3.0"
  }
}
```

- [ ] **Step 3: Create wrangler.toml**

```toml
name = "tradefair-marketplace"
main = "src/index.ts"
compatibility_date = "2024-01-01"

[[d1_databases]]
binding = "DB"
database_name = "tradefair-marketplace"
database_id = "YOUR_D1_DATABASE_ID"

[[kv_namespaces]]
binding = "CACHE"
id = "YOUR_KV_NAMESPACE_ID"
```

- [ ] **Step 4: Create index.ts**

```typescript
import { Hono } from 'hono';

const app = new Hono();

app.get('/health', (c) => c.json({ status: 'healthy', service: 'marketplace' }));

app.get('/listings', async (c) => {
  const cache = c.env.CACHE;
  const cached = await cache.get('listings');
  if (cached) return c.json(JSON.parse(cached));
  
  // Fetch from D1
  const listings = await c.env.DB.prepare('SELECT * FROM listings').all();
  await cache.put('listings', JSON.stringify(listings), { expirationTtl: 60 });
  return c.json(listings);
});

export default app;
```

- [ ] **Step 5: Install dependencies**

```bash
cd backend/services/marketplace
npm install
```

- [ ] **Step 6: Verify build**

```bash
npm run dev
```

- [ ] **Step 7: Commit**

```bash
git add backend/services/marketplace/
git commit -m "feat: create Marketplace service for Cloudflare Workers deployment"
```

---

### Task 6: Notifications Service (Fly.io)

**Files:**
- Create: `backend/services/notifications/`
- Create: `backend/services/notifications/main.py`
- Create: `backend/services/notifications/router.py`
- Create: `backend/services/notifications/service.py`
- Create: `backend/services/notifications/Dockerfile`
- Create: `backend/services/notifications/fly.toml`

**Interfaces:**
- Consumes: `backend/shared/*`, Twilio API (SMS), SendGrid API (email)
- Produces: `/notify/sms`, `/notify/email`, `/notify/push`

- [ ] **Step 1: Create notifications service directory**

```bash
mkdir -p backend/services/notifications
```

- [ ] **Step 2: Create service layer**

```python
# backend/services/notifications/service.py
import httpx
from backend.shared.config import get_settings

settings = get_settings()

async def send_sms(to: str, message: str) -> bool:
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.twilio.com/2010-04-01/Accounts/YOUR_ACCOUNT_SID/Messages.json",
            auth=(settings.TWILIO_SID, settings.TWILIO_TOKEN),
            data={"To": to, "From": settings.TWILIO_FROM, "Body": message}
        )
        return response.status_code == 201

async def send_email(to: str, subject: str, body: str) -> bool:
    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={"Authorization": f"Bearer {settings.SENDGRID_KEY}"},
            json={"personalizations": [{"to": [{"email": to}]}], "subject": subject, "content": [{"type": "text/plain", "value": body}]}
        )
        return response.status_code == 202
```

- [ ] **Step 3: Create router**

```python
# backend/services/notifications/router.py
from fastapi import APIRouter, Depends
from .service import send_sms, send_email
from .schemas import NotifyRequest, NotifyResponse

router = APIRouter(prefix="/notify", tags=["Notifications"])

@router.post("/sms", response_model=NotifyResponse)
async def send_notification_sms(payload: NotifyRequest):
    success = await send_sms(payload.to, payload.message)
    return NotifyResponse(success=success)

@router.post("/email", response_model=NotifyResponse)
async def send_notification_email(payload: NotifyRequest):
    success = await send_email(payload.to, payload.subject, payload.body)
    return NotifyResponse(success=success)
```

- [ ] **Step 4: Create main.py**

```python
from fastapi import FastAPI
from .router import router

app = FastAPI(title="TradeFair Notifications Service")
app.include_router(router)

@app.get("/health")
async def health():
    return {"status": "healthy", "service": "notifications"}
```

- [ ] **Step 5: Create fly.toml**

```toml
app = "tradefair-notifications"
primary_region = "lhr"

[build]
  dockerfile = "Dockerfile"

[env]
  PORT = "8000"

[[services]]
  http_checks = []
  internal_port = 8000
  processes = ["app"]
  protocol = "tcp"
  script_checks = []

  [[services.ports]]
    force_https = true
    handlers = ["http"]
    port = 80

  [[services.ports]]
    handlers = ["tls", "http"]
    port = 443
```

- [ ] **Step 6: Create Dockerfile**

Same as Auth service, port 8005.

- [ ] **Step 7: Verify build**

```bash
cd backend/services/notifications
docker build -t tradefair-notifications .
```

- [ ] **Step 8: Commit**

```bash
git add backend/services/notifications/
git commit -m "feat: extract Notifications service for Fly.io deployment"
```

---

### Task 7: API Gateway Configuration

**Files:**
- Create: `backend/gateway/nginx.conf`
- Create: `backend/gateway/Dockerfile`
- Create: `backend/gateway/docker-compose.yml`

**Interfaces:**
- Routes `/auth/*` → Auth service (port 8001)
- Routes `/payments/*` → Payments service (port 8002)
- Routes `/businesses/*` → Businesses service (Render URL)
- Routes `/marketplace/*` → Marketplace service (Cloudflare Workers URL)
- Routes `/notify/*` → Notifications service (Fly.io URL)

- [ ] **Step 1: Create gateway directory**

```bash
mkdir -p backend/gateway
```

- [ ] **Step 2: Create nginx.conf**

```nginx
events { worker_connections 1024; }

http {
    upstream auth { server auth:8000; }
    upstream payments { server payments:8000; }
    upstream businesses { server tradefair-businesses.onrender.com:443; }
    upstream marketplace { server tradefair-marketplace.workers.dev:443; }
    upstream notifications { server tradefair-notifications.fly.dev:443; }

    server {
        listen 80;

        location /auth/ {
            proxy_pass http://auth;
        }

        location /payments/ {
            proxy_pass http://payments;
        }

        location /businesses/ {
            proxy_pass https://businesses;
        }

        location /marketplace/ {
            proxy_pass https://marketplace;
        }

        location /notify/ {
            proxy_pass https://notifications;
        }
    }
}
```

- [ ] **Step 3: Create gateway Dockerfile**

```dockerfile
FROM nginx:alpine
COPY nginx.conf /etc/nginx/nginx.conf
```

- [ ] **Step 4: Create docker-compose.yml**

```yaml
version: '3.8'
services:
  gateway:
    build: ./gateway
    ports:
      - "80:80"
  auth:
    extends:
      file: services/auth/docker-compose.yml
      service: auth
  payments:
    extends:
      file: services/payments/docker-compose.yml
      service: payments
```

- [ ] **Step 5: Verify gateway builds**

```bash
cd backend/gateway
docker-compose build
```

- [ ] **Step 6: Commit**

```bash
git add backend/gateway/
git commit -m "feat: add API Gateway for routing to 5 services"
```

---

### Task 8: Integration Tests

**Files:**
- Create: `backend/tests/test_services_integration.py`

**Interfaces:**
- Tests JWT flow across Auth → Payments → Businesses
- Tests database isolation
- Tests cross-service HTTP calls

- [ ] **Step 1: Create integration test file**

```python
# backend/tests/test_services_integration.py
import pytest
import httpx
from backend.shared.security import create_access_token

@pytest.mark.asyncio
async def test_jwt_validated_across_services():
    token = create_access_token(subject="user123", session_id="session456")
    
    async with httpx.AsyncClient() as client:
        # Auth service issues token
        auth_response = await client.post("http://localhost:8001/auth/login", json={...})
        assert auth_response.status_code == 200
        
        # Payments service accepts same token
        headers = {"Authorization": f"Bearer {token}"}
        payments_response = await client.get("http://localhost:8002/payments/records", headers=headers)
        assert payments_response.status_code == 200
```

- [ ] **Step 2: Run integration tests**

```bash
cd backend
python -m pytest tests/test_services_integration.py -v
```

Expected: All tests pass

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_services_integration.py
git commit -m "test: add integration tests for 5-service architecture"
```

---

### Task 9: Deployment Documentation

**Files:**
- Create: `backend/DEPLOYMENT.md`

- [ ] **Step 1: Create deployment guide**

```markdown
# TradeFair 5-Service Deployment Guide

## Oracle Cloud (Auth + Payments + DB)

1. Create VM instance (ARM, 4 CPU, 24GB RAM)
2. Install Docker
3. Clone repo
4. Run `docker-compose up -d` in `backend/`

## Render (Businesses)

1. Connect GitHub repo
2. Deploy `render.yaml`
3. Set env vars: `DATABASE_URL`, `SECRET_KEY`

## Cloudflare Workers (Marketplace)

1. `cd backend/services/marketplace`
2. `npm install`
3. `wrangler login`
4. `wrangler deploy`

## Fly.io (Notifications)

1. `cd backend/services/notifications`
2. `flyctl auth login`
3. `flyctl deploy`
4. Set secrets: `TWILIO_SID`, `TWILIO_TOKEN`, `SENDGRID_KEY`
```

- [ ] **Step 2: Commit**

```bash
git add backend/DEPLOYMENT.md
git commit -m "docs: add 5-service deployment guide"
```

---

## Review Focus (for self-review)

1. **JWT validation** — tokens issued by Auth must be accepted by all other services
2. **Database connection strings** — each service must read correct `DATABASE_URL` for its host
3. **Cross-service HTTP calls** — timeouts, retries, error handling
4. **Rate limiting** — IP/identifier limits must work per-service
5. **CORS configuration** — mobile app origins allowed on all services

---

## Self-Review Checklist

- [ ] **Spec coverage:** All 5 services defined, all hosting platforms covered
- [ ] **Step scan:** Each step is one action with one checkable result
- [ ] **Type consistency:** Shared schemas match across services
- [ ] **Review Focus:** Each risk has a test in some task
- [ ] **Proportion:** Plan is not longer than the code it describes
