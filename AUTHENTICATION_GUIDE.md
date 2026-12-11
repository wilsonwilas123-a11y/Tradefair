# 🔐 TradeFair Authentication System — Complete Guide

**Last Updated:** December 9, 2026, 10:26 PM

---

## ✅ Authentication Methods Implemented

Your TradeFair app now supports **4 authentication methods**:

1. ✅ **Phone Number + Password** — Primary method (Nigerian users)
2. ✅ **Email + Password** — Alternative credential  
3. 🔄 **Google Sign-In** — OAuth (UI ready, backend needs OAuth token verification)
4. 🔄 **Apple Sign-In** — OAuth (UI ready, iOS only, backend needs OAuth token verification)

---

## 🎯 What Works Right Now

### ✅ **Backend (Ready to Use)**
- Phone number, email, or business name + password authentication
- Registration with both a phone number and an email (both required)
- JWT token generation (access + refresh tokens)
- Session management
- Login endpoint: `POST /api/v1/auth/login`
- Register endpoint: `POST /api/v1/auth/register`
- OAuth endpoint added: `POST /api/v1/auth/oauth/login` (needs implementation)

### ✅ **Frontend (Ready to Use)**
- Login screen with Phone / Email / Business modes
- Signup screen with phone number and email (both required)
- Google Sign-In button (shows "Coming Soon" until backend is ready)
- Apple Sign-In button (iOS only, shows "Coming Soon" until backend is ready)
- Form validation
- Error handling

---

## 📱 Mobile UI Flow

### **Login Screen**
```
┌─────────────────────────────┐
│      TradeFair Logo         │
│   Business made simple      │
├─────────────────────────────┤
│ [Phone] [Email] [Business]  │
│ Phone / email / business    │
├─────────────────────────────┤
│ Password Input              │
│ ••••••••                    │
│           [Forgot password?]│
├─────────────────────────────┤
│      [Sign In Button]       │
├─────────────────────────────┤
│    or continue with         │
├─────────────────────────────┤
│  [Google]  |  [Apple iOS]   │
├─────────────────────────────┤
│ Don't have an account?      │
│          [Sign up]          │
└─────────────────────────────┘
```

### **Signup Screen**
```
┌─────────────────────────────┐
│   [← Back]                  │
│ Create your account         │
├─────────────────────────────┤
│ [Continue with Google]      │
│ [Continue with Apple]  iOS  │
├─────────────────────────────┤
│    or sign up with          │
├─────────────────────────────┤
│ Full Name: John Doe         │
│ Phone: 080 1234 5678        │
│ Email: (Optional)           │
│ Password: ••••••••          │
│ Confirm: ••••••••           │
├─────────────────────────────┤
│   [Create Account Button]   │
├─────────────────────────────┤
│ Already have an account?    │
│          [Sign in]          │
└─────────────────────────────┘
```

---

## 🔧 Backend Schema Changes

### **User Model** (`app/modules/auth/models.py`)

**BEFORE:**
```python
phone: str (required, unique)
email: str | None (optional)
password_hash: str (required)
```

**AFTER:**
```python
phone: str | None (optional, unique)
email: str | None (optional, unique)
password_hash: str | None (optional for OAuth)

# NEW OAuth fields
google_id: str | None (unique)
apple_id: str | None (unique)
avatar_url: str | None
is_email_verified: bool
```

**Migration Required:** Yes, run database migration to add new columns.

---

## 🔌 API Endpoints

### **1. Register (Phone Number + Email)**

```bash
POST /api/v1/auth/register

{
  "phone": "08012345678",           # Required
  "email": "john@example.com",      # Required
  "full_name": "John Doe",
  "password": "password123",
  "device_name": "iPhone 15"        # Optional
}

Response:
{
  "access_token": "eyJhbGc...",
  "refresh_token": "eyJhbGc...",
  "token_type": "bearer",
  "session_id": "uuid",
  "user": {
    "id": "uuid",
    "phone": "+2348012345678",
    "email": "john@example.com",
    "full_name": "John Doe",
    "access_tier": "full",
    ...
  }
}
```

`access_tier` is `full` when the stored phone number is `+234...`, otherwise `limited`.

### **2. Login (Phone / Email / Business Name)**

```bash
POST /api/v1/auth/login

{
  "phone_or_email": "08012345678",  # phone number, email, or business name
  "password": "password123",
  "identifier_type": "phone",       # phone | email | business_name (optional; auto-detected)
  "country_code": "NG",             # used to normalize phone numbers
  "device_name": "iPhone 15"
}

Response: Same as register
```

Business name login:

```bash
POST /api/v1/auth/login

{
  "phone_or_email": "Adaeze Cold Room",
  "password": "password123",
  "identifier_type": "business_name"
}
```

Business names are not unique. The backend checks the password against every owner of a business with that name; exactly one match signs in. All failures return the same `401 Invalid credentials.` so the endpoint cannot be used to discover which names exist.

### **3. Link a Phone Number (OTP)**

Accounts that sign in without a phone number (legacy email-only accounts and OAuth users) receive a restricted token with `access_scope: "link_phone_only"`. That token can read `/auth/me`, manage its own sessions, and call the two phone endpoints. Business and PIN routes return `403` until linking completes.

```bash
# Step 1 — request a code
POST /api/v1/auth/phone/request-otp
Authorization: Bearer <restricted access token>

{
  "phone": "08055556666",
  "country_code": "NG"
}

Response 202:
{
  "message": "Verification code sent.",
  "expires_in": 600,
  "resend_after": 60
}
```

```bash
# Step 2 — verify the code
POST /api/v1/auth/phone/verify-otp
Authorization: Bearer <restricted access token>

{
  "phone": "08055556666",
  "otp": "123456",
  "country_code": "NG"
}

Response 200: the same TokenResponse as login, with access_scope "full".
The old restricted session is revoked.
```

OTP rules: 10-minute expiry, 5 verification attempts, 60-second resend cooldown, and 3 requests per 15 minutes per user and per phone number. A number already linked to another account is rejected at both steps, including a race-safe unique-constraint check at verification.

Login failures are also limited per normalized identifier (email, phone, or business name): 5 failures trigger a 15-minute lockout that follows the identifier even if the attacker rotates IPs. The limiter stores state in-process by default; set `REDIS_URL` to share it across workers. OTP codes are sent via Termii (`SMS_PROVIDER_API_KEY`); without a key, development logs them to the console.

### **4. OAuth Login (Google/Apple)** 🔄 **Needs Implementation**

```bash
POST /api/v1/auth/oauth/login

{
  "provider": "google",             # or "apple"
  "id_token": "eyJhbGc...",         # From Google/Apple SDK
  "full_name": "John Doe",          # Optional
  "email": "john@gmail.com",        # Optional
  "avatar_url": "https://...",      # Optional
  "device_name": "iPhone 15"        # Optional
}

Response: Same as register
```

**Status:** Endpoint exists but returns `NotImplementedError`. Needs OAuth token verification logic.

---

## 📦 Required Packages (Already Added)

### **Frontend** (`package.json` updated)

```json
"@react-native-google-signin/google-signin": "^11.0.0",
"@invertase/react-native-apple-authentication": "^2.3.0",
"@react-native-async-storage/async-storage": "^1.21.0"
```

### **Backend** (Need to add)

```bash
pip install google-auth httpx PyJWT[crypto]
```

For Apple Sign-In, you'll need to verify the JWT token using Apple's public keys.

---

## 🚀 Setup Instructions

### **1. Install New Dependencies**

```bash
cd frontend
npm install
```

### **2. Configure Google Sign-In**

#### **Android:**
1. Get OAuth 2.0 Client ID from [Google Cloud Console](https://console.cloud.google.com/)
2. Add to `android/app/build.gradle`:
```gradle
defaultConfig {
    resValue "string", "google_web_client_id", "YOUR_CLIENT_ID.apps.googleusercontent.com"
}
```

#### **iOS:**
1. Add GoogleService-Info.plist to `ios/` folder
2. Add URL scheme in `Info.plist`

### **3. Configure Apple Sign-In (iOS Only)**

Add capability in Xcode:
- Open `ios/[YourApp].xcworkspace`
- Select target → Signing & Capabilities
- Add "Sign in with Apple"

### **4. Database Migration**

Create Alembic migration for new User fields:

```bash
cd backend
alembic revision --autogenerate -m "Add OAuth fields to User"
alembic upgrade head
```

---

## 🔄 What Still Needs Implementation

### **Backend (Priority 1)**

#### **OAuth Token Verification Service**

Create `backend/app/modules/auth/oauth_service.py`:

```python
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests

async def verify_google_token(token: str) -> dict:
    """Verify Google ID token and return user info"""
    try:
        idinfo = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            "YOUR_GOOGLE_CLIENT_ID"
        )
        return {
            "google_id": idinfo["sub"],
            "email": idinfo.get("email"),
            "full_name": idinfo.get("name"),
            "avatar_url": idinfo.get("picture"),
            "is_email_verified": idinfo.get("email_verified", False),
        }
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid Google token")

async def verify_apple_token(token: str) -> dict:
    """Verify Apple ID token and return user info"""
    # Apple uses JWT with their public keys
    # Implementation needed
    pass
```

#### **Update `authenticate_oauth_user` in `service.py`**

```python
async def authenticate_oauth_user(
    db: AsyncSession,
    payload: OAuthLoginRequest,
    ip_address: str | None = None,
) -> TokenResponse:
    # 1. Verify token with Google/Apple
    if payload.provider == "google":
        oauth_data = await verify_google_token(payload.id_token)
    elif payload.provider == "apple":
        oauth_data = await verify_apple_token(payload.id_token)
    
    # 2. Find or create user
    if payload.provider == "google":
        user = await db.scalar(select(User).where(User.google_id == oauth_data["google_id"]))
    elif payload.provider == "apple":
        user = await db.scalar(select(User).where(User.apple_id == oauth_data["apple_id"]))
    
    if not user:
        # Create new user
        user = User(
            google_id=oauth_data.get("google_id"),
            apple_id=oauth_data.get("apple_id"),
            email=oauth_data.get("email"),
            full_name=payload.full_name or oauth_data.get("full_name"),
            avatar_url=oauth_data.get("avatar_url"),
            is_email_verified=oauth_data.get("is_email_verified", False),
            password_hash=None,  # No password for OAuth users
        )
        db.add(user)
        await db.flush()
    
    # 3. Create session and return tokens
    # ... (same as regular login)
```

---

## 🧪 Testing Guide

### **Test Phone/Email Login (Works Now)**

```bash
# Start backend
cd backend
uvicorn app.main:app --reload

# Register with phone
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "phone": "08012345678",
    "email": "john@example.com",
    "full_name": "John Doe",
    "password": "password123"
  }'

# Login with phone
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "phone_or_email": "08012345678",
    "password": "password123",
    "identifier_type": "phone"
  }'

# Login with email
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "phone_or_email": "john@example.com",
    "password": "password123",
    "identifier_type": "email"
  }'

# Login with business name
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "phone_or_email": "Adaeze Cold Room",
    "password": "password123",
    "identifier_type": "business_name"
  }'
```

### **Test Google Sign-In (After Implementation)**

1. Run mobile app: `npm run android` or `npm run ios`
2. Tap "Continue with Google"
3. Select Google account
4. App receives OAuth token
5. Sends to backend: `POST /api/v1/auth/oauth/login`
6. Backend verifies token, creates/logs in user
7. App receives access token

---

## 📋 Summary of Changes Made

### **Backend Files Changed:**
1. ✅ `app/modules/auth/models.py` — Added OAuth fields to User model
2. ✅ `app/modules/auth/schemas.py` — Added OAuthLoginRequest, made phone/email optional
3. ✅ `app/modules/auth/router.py` — Added `/oauth/login` endpoint

### **Frontend Files Changed:**
1. ✅ `src/screens/auth/LoginScreen.tsx` — Added Google/Apple buttons
2. ✅ `src/screens/auth/SignupScreen.tsx` — Added Google/Apple buttons
3. ✅ `package.json` — Added OAuth packages

### **New Files Needed:**
1. 🔄 `backend/app/modules/auth/oauth_service.py` — Token verification logic
2. 🔄 Database migration file — Add new User columns

---

## 🎯 Next Steps

### **Priority 1: Get Phone/Email Login Working**
1. Run database migration
2. Test registration and login
3. ✅ This already works!

### **Priority 2: Implement OAuth Backend**
1. Add Google/Apple token verification
2. Update `authenticate_oauth_user` service
3. Test with Postman/curl

### **Priority 3: Configure OAuth SDKs**
1. Set up Google Cloud project
2. Set up Apple Developer account
3. Configure mobile app with client IDs

---

## 📚 Documentation References

- **Google Sign-In:** https://react-native-google-signin.github.io/docs/
- **Apple Sign-In:** https://github.com/invertase/react-native-apple-authentication
- **Google Token Verification:** https://developers.google.com/identity/sign-in/web/backend-auth
- **Apple Token Verification:** https://developer.apple.com/documentation/sign_in_with_apple/sign_in_with_apple_rest_api/verifying_a_user

---

**🎉 Your authentication system is now ready for multi-method login!**

**What works:** Phone/Email + Password  
**What's next:** OAuth token verification (1-2 days of work)
