# TradeFair Backend API — Authentication & Business Setup

**Updated:** 2026-12-09

## ✅ Backend Updates Summary

### 1. Business Setup Endpoint Added

A new mobile-friendly endpoint was added to `app/modules/businesses/router.py`:

```python
@router.post("/setup", response_model=BusinessOut, status_code=status.HTTP_201_CREATED)
async def mobile_business_setup(
    payload: BusinessCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BusinessOut:
    """
    Mobile-optimized business setup endpoint for onboarding flow.
    Creates a business with minimal required fields.
    """
    business = await create_business(db, current_user, payload)
    return BusinessOut.model_validate(business)
```

**Endpoint:** `POST /api/v1/businesses/setup`

**Expected Request (from mobile app):**
```json
{
  "name": "Adaeze Cold Room",
  "category": "frozen-food",
  "operating_type": "both",
  "country_code": "NG",
  "state": "Lagos"
}
```

**Response:**
```json
{
  "id": "uuid",
  "owner_id": "user_uuid",
  "seller_code": "TF-ABC12345",
  "name": "Adaeze Cold Room",
  "category": "frozen-food",
  "operating_type": "both",
  "country_code": "NG",
  "state": "Lagos",
  "created_at": "2026-12-09T22:03:38.096Z",
  ...
}
```

---

## 🔐 Authentication Flow

Your backend already has authentication in `app/modules/auth/`. The mobile app now uses:

### Login
**Endpoint:** `POST /api/v1/auth/login`
```json
{
  "email": "user@example.com",
  "password": "password123"
}
```

### Register
**Endpoint:** `POST /api/v1/auth/register`
```json
{
  "full_name": "John Doe",
  "email": "john@example.com",
  "phone": "+234 801 234 5678",
  "password": "password123"
}
```

---

## 📱 Mobile App Integration

The mobile app's API service (`src/services/api.ts`) now includes:

✅ `login(email, password)` — User login  
✅ `signup(data)` — User registration  
✅ `logout()` — Clear auth token  
✅ `createBusinessProfile(data)` — Business setup  
✅ `getBusinessProfile(businessId)` — Get business details  
✅ `updateBusinessProfile(businessId, data)` — Update business  

---

## 🧪 Testing the Backend

### 1. Start Backend Server

```bash
cd backend
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
uvicorn app.main:app --reload
```

Backend runs at: `http://localhost:8000`

### 2. Test Health Check

```bash
curl http://localhost:8000/health
```

Expected response:
```json
{
  "status": "ok",
  "currency": "NGN",
  "timezone": "Africa/Lagos",
  "lagos_time": "2026-12-09T22:03:38.096Z"
}
```

### 3. Test Business Setup (with auth token)

First, register a user, then create a business:

```bash
# Register
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "full_name": "Test User",
    "email": "test@example.com",
    "phone": "+234 801 234 5678",
    "password": "password123"
  }'

# Login (get token)
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "test@example.com",
    "password": "password123"
  }'

# Create business (use token from login)
curl -X POST http://localhost:8000/api/v1/businesses/setup \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -d '{
    "name": "Adaeze Cold Room",
    "category": "frozen-food",
    "operating_type": "both",
    "country_code": "NG",
    "state": "Lagos"
  }'
```

---

## 🚀 Mobile App Testing

### 1. Update API URL

In `frontend/src/services/api.ts`, ensure the URL points to your backend:

```typescript
const API_BASE_URL = __DEV__
  ? 'http://localhost:8000/api/v1'  // ← Adjust if needed
  : 'https://api.tradefair.com/api/v1';
```

**For Android Emulator:** Use `http://10.0.2.2:8000/api/v1`  
**For iOS Simulator:** Use `http://localhost:8000/api/v1`  
**For Physical Device:** Use your computer's local IP (e.g., `http://192.168.1.100:8000/api/v1`)

### 2. Run Mobile App

```bash
cd frontend
npm install
npm run android  # or npm run ios
```

---

## 🔧 Backend CORS Configuration

CORS is already configured in `app/main.py` for local development:

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:8081"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

**Add mobile origins if needed:**
```python
allow_origins=[
    "http://localhost:3000",
    "http://localhost:8081",
    "http://10.0.2.2:8081",  # Android emulator
],
```

---

## ✅ Next Steps

1. **Test authentication flow** (signup → login → business setup)
2. **Add token persistence** (AsyncStorage in mobile app)
3. **Build remaining endpoints:**
   - Sales recording (`POST /api/v1/sales`)
   - Inventory management
   - Customer debt tracking
4. **Deploy backend** to production server
5. **Configure production API URL** in mobile app

---

## 📄 Backend Schema Reference

### BusinessCreate Schema
```python
name: str              # Required, 2-160 chars
category: str          # Required, 2-80 chars
operating_type: str    # "retailer" | "wholesaler" | "both"
country_code: str      # Default: "NG"
state: str | None      # Optional
city: str | None       # Optional
address: str | None    # Optional
phone: str | None      # Optional
email: str | None      # Optional
```

Your backend already supports all these fields!

## AI assistant (Phase 4)

AI assistant use is opt-in. The app must record the decision through
`PUT /api/v1/me/consents/ai_assistant` with `{"granted": true|false, "version": "ai_v1"}`.
The latest decision is authoritative; revocation blocks subsequent requests immediately.
After granting consent, save a trimmed 1–32 character assistant name and supported locale through
`PUT /api/v1/ai/settings`:

```json
{"assistant_name": "Ayo", "language": "yo"}
```

`GET /api/v1/ai/settings` returns `enabled`, the saved name and language, `setup_complete`, and the latest
consent snapshot (`granted`, `version`, `decided_at`) or `null` when no decision exists. Settings cannot be
saved before consent. The app must send assistant text questions to the main API, not directly to the AI process:

`POST /api/v1/ai/ask`

```json
{
  "question": "How much stock do I have left?",
  "business_id": "optional-business-id",
  "language": "en"
}
```

The supported `language` values are `en`, `pcm`, `ha`, `yo`, `ig`, `fr`, `zh-Hans`, `zh-Hant`, `ar`,
`sw`, `es`, `pt`, and `hi`. The request's optional `language` is ignored in favor of the saved preference.
The API rejects requests without consent (`403`, `ai_consent_required`) or setup (`409`, `ai_setup_required`)
before contacting the AI service. It authenticates the account, then forwards its bearer token and saved locale
to the co-located AI service. The
backend/AI shared secret is server-only and must never be embedded in the mobile app or exposed in a response.
AI use is free and has no daily/monthly quota or payment gate; the AI service retains its technical limit of
20 requests per minute per account.

For non-English/Pidgin locales, the AI process uses its local Ollama model to interpret the incoming question
and translate the response. It protects business names, product/customer names, dates, currency, and numeric
values as opaque placeholders. The response includes `language` for the actual answer language,
`requested_language`, and `language_fallback`; if local translation is unavailable or fails verification, the
answer remains English and the fallback flag is true. Translation is best-effort, not a human-reviewed
translation guarantee. If `language` is omitted, `requested_language` is `null` and `detected_language`
reports the service's English/Pidgin detection. Main-backend errors that occur before the AI service is reached
may remain English.
