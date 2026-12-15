This file is a merged representation of a subset of the codebase, containing specifically included files, combined into a single document by Repomix.
The content has been processed where content has been compressed (code blocks are separated by ⋮---- delimiter).

# File Summary

## Purpose
This file contains a packed representation of a subset of the repository's contents that is considered the most important context.
It is designed to be easily consumable by AI systems for analysis, code review,
or other automated processes.

## File Format
The content is organized as follows:
1. This summary section
2. Repository information
3. Directory structure
4. Repository files (if enabled)
5. Multiple file entries, each consisting of:
  a. A header with the file path (## File: path/to/file)
  b. The full contents of the file in a code block

## Usage Guidelines
- This file should be treated as read-only. Any changes should be made to the
  original repository files, not this packed version.
- When processing this file, use the file path to distinguish
  between different files in the repository.
- Be aware that this file may contain sensitive information. Handle it with
  the same level of security as you would the original repository.

## Notes
- Some files may have been excluded based on .gitignore rules and Repomix's configuration
- Binary files are not included in this packed representation. Please refer to the Repository Structure section for a complete list of file paths, including binary files
- Only files matching these patterns are included: backend/app/core/deps.py, backend/app/modules/auth/**, backend/app/modules/businesses/**, backend/tests/**
- Files matching patterns in .gitignore are excluded
- Files matching default ignore patterns are excluded
- Content has been compressed - code blocks are separated by ⋮---- delimiter
- Files are sorted by Git change count (files with more changes are at the bottom)

# Directory Structure
```
backend/
  app/
    core/
      deps.py
    modules/
      auth/
        __init__.py
        identifiers.py
        models.py
        router.py
        schemas.py
        service.py
      businesses/
        __init__.py
        models.py
        router.py
        schemas.py
        service.py
  tests/
    __init__.py
    conftest.py
    test_auth.py
    test_businesses_isolation.py
    test_phone_linking.py
    test_rate_limit.py
```

# Files

## File: backend/app/core/deps.py
```python
_bearer_scheme = HTTPBearer(auto_error=False)
⋮----
@dataclass(frozen=True)
class BusinessContext
⋮----
business: Business
membership: BusinessMembership
permissions: set[str]
⋮----
claims = decode_token(credentials.credentials)
⋮----
user_id = claims.get("sub")
session_id = claims.get("sid")
⋮----
session = await db.scalar(select(UserSession).where(UserSession.id == session_id))
⋮----
expires_at = session.expires_at
⋮----
expires_at = expires_at.replace(tzinfo=timezone.utc)
⋮----
user = await db.scalar(select(User).where(User.id == user_id))
⋮----
"""Allow only sessions that have completed phone linking.

    Tokens issued before scoping existed have no ``scope`` claim; they are
    treated as full access so existing sessions are not broken.
    """
⋮----
business = await db.scalar(
⋮----
membership = await db.scalar(
⋮----
# Same 404 as a missing business: reveal neither existence
# nor ownership to outsiders probing UUIDs.
⋮----
perms: set[str] = set(membership.role.permissions or [])
```

## File: backend/app/modules/auth/__init__.py
```python

```

## File: backend/app/modules/auth/identifiers.py
```python
"""Helpers for resolving and normalizing login identifiers."""
⋮----
def resolve_identifier_type(identifier: str, explicit: str | None = None) -> str
⋮----
"""Decide whether a login identifier is a phone number, email, or business name."""
⋮----
compact = re.sub(r"[\s\-()]", "", identifier)
⋮----
compact = compact[1:]
⋮----
def login_rate_key(identifier: str, identifier_type: str, country_code: str) -> str
⋮----
"""Build the stable key used by the per-identifier login limiter."""
⋮----
normalized = normalize_phone(identifier, country_code)
⋮----
normalized = identifier.strip()
⋮----
# Business-name matching is case-sensitive, but the lockout key is
# lowercased so repeated attempts against the same name with different
# casing still count toward one identifier's limit.
```

## File: backend/app/modules/auth/models.py
```python
class User(UUIDPrimaryKeyMixin, TimestampMixin, Base)
⋮----
__tablename__ = "users"
⋮----
phone: Mapped[str | None] = mapped_column(String(20), unique=True, index=True, nullable=True)
email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
full_name: Mapped[str] = mapped_column(String(120), nullable=False)
password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
is_phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
phone_verified_at: Mapped[datetime | None] = mapped_column(
⋮----
# Pending phone-link verification (OTP)
pending_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
phone_otp_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
phone_otp_expires_at: Mapped[datetime | None] = mapped_column(
phone_otp_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
phone_otp_sent_at: Mapped[datetime | None] = mapped_column(
⋮----
# OAuth provider fields
google_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
apple_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
⋮----
sessions: Mapped[list["UserSession"]] = relationship(
⋮----
class UserSession(UUIDPrimaryKeyMixin, TimestampMixin, Base)
⋮----
__tablename__ = "user_sessions"
⋮----
user_id: Mapped[str] = mapped_column(
refresh_jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
device_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
last_used_at: Mapped[datetime] = mapped_column(
⋮----
user: Mapped[User] = relationship(back_populates="sessions")
```

## File: backend/app/modules/auth/router.py
```python
router = APIRouter(prefix="/auth", tags=["Authentication"])
⋮----
ip = request.client.host if request.client else None
⋮----
# Cap account creation per IP: blocks mass fake-account registration.
signup_key = f"signup:ip:{ip or 'unknown'}"
⋮----
retry = await otp_request_limiter.retry_after(
⋮----
# Validate password strength
⋮----
identifier = payload.phone_or_email.strip()
identifier_type = resolve_identifier_type(identifier, payload.identifier_type)
rate_key = login_rate_key(identifier, identifier_type, payload.country_code)
⋮----
# Per-identifier lockout survives IP rotation.
⋮----
retry_after = await login_attempt_limiter.retry_after(rate_key)
⋮----
# Check if IP is blocked
⋮----
result = await authenticate_user(db, payload, ip_address=ip)
⋮----
"""
    OAuth login for Google and Apple Sign-In.
    Mobile app sends the ID token from Google/Apple SDK.
    Backend verifies the token and creates/logs in the user.
    """
⋮----
@router.get("/me", response_model=UserOut)
async def get_me(current_user: User = Depends(get_current_user)) -> UserOut
⋮----
sessions = await list_user_sessions(db, current_user.id)
⋮----
revoked_count = await revoke_all_sessions(db, current_user.id)
⋮----
errors = validate_pin_strength(payload.pin)
⋮----
key = f"pin:{current_user.id}"
⋮----
retry_after = await login_attempt_limiter.retry_after(key)
⋮----
verified = verify_user_pin(current_user, payload.pin)
```

## File: backend/app/modules/auth/schemas.py
```python
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
⋮----
# Dial codes for supported countries (ISO-3166 alpha-2 -> calling code).
_DIAL_CODES: dict[str, str] = {
⋮----
def normalize_phone(raw: str, country_code: str = "NG") -> str
⋮----
"""Normalize a phone number to E.164 using the given country.

    - Accepts full international numbers (``+234...``, ``+44...``).
    - Nigerian local formats: ``08012345678`` (11 digits) or ``8012345678``.
    - Other countries: national number is prefixed with the country's dial code.
    """
cleaned = re.sub(r"[\s\-()]", "", raw.strip())
cc = (country_code or "NG").upper()
⋮----
# Nigerian local formats: 08012345678 (11) or 8012345678 (10).
⋮----
national = cleaned[1:]
⋮----
national = cleaned[3:]
⋮----
national = cleaned
⋮----
dial = _DIAL_CODES.get(cc)
⋮----
national = cleaned[1:] if cleaned.startswith("0") else cleaned
⋮----
candidate = "+" + national
⋮----
candidate = "+" + dial + national
⋮----
class RegisterRequest(BaseModel)
⋮----
country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")
phone: str = Field(..., min_length=7, max_length=20)
full_name: str = Field(..., min_length=2, max_length=120)
password: str = Field(..., min_length=6, max_length=128)
email: str = Field(..., max_length=255)
device_name: str | None = Field(default=None, max_length=120)
⋮----
@model_validator(mode="after")
    def validate_and_normalize(self)
⋮----
@field_validator("email")
@classmethod
    def validate_email(cls, v: str) -> str
⋮----
cleaned = v.strip().lower()
⋮----
class LoginRequest(BaseModel)
⋮----
phone_or_email: str = Field(..., min_length=3, max_length=255)
password: str = Field(..., min_length=1, max_length=128)
⋮----
identifier_type: Literal["phone", "email", "business_name"] | None = None
⋮----
class PhoneOtpRequest(BaseModel)
⋮----
@model_validator(mode="after")
    def normalize(self)
⋮----
class PhoneOtpVerifyRequest(PhoneOtpRequest)
⋮----
otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
⋮----
class PhoneOtpRequestResponse(BaseModel)
⋮----
message: str
expires_in: int
resend_after: int
⋮----
class OAuthLoginRequest(BaseModel)
⋮----
"""Request for OAuth login (Google/Apple)"""
provider: str = Field(..., pattern="^(google|apple)$")
id_token: str = Field(..., min_length=10)
full_name: str | None = Field(default=None, min_length=2, max_length=120)
email: str | None = Field(default=None, max_length=255)
avatar_url: str | None = Field(default=None, max_length=512)
⋮----
class RefreshRequest(BaseModel)
⋮----
refresh_token: str = Field(..., min_length=10)
⋮----
class PinSetRequest(BaseModel)
⋮----
pin: str = Field(..., pattern=r"^\d{4,6}$")
current_password: str = Field(..., min_length=1, max_length=128)
⋮----
class PinVerifyRequest(BaseModel)
⋮----
class UserOut(BaseModel)
⋮----
model_config = ConfigDict(from_attributes=True)
⋮----
id: str
phone: str | None
email: str | None
full_name: str
access_tier: Literal["full", "limited"] = "limited"
is_active: bool
is_phone_verified: bool
is_email_verified: bool
has_pin: bool = False
avatar_url: str | None = None
google_id: str | None = None
apple_id: str | None = None
created_at: datetime
⋮----
class TokenResponse(BaseModel)
⋮----
access_token: str
refresh_token: str
token_type: str = "bearer"
session_id: str
access_scope: Literal["full", "link_phone_only"] = "full"
user: UserOut
⋮----
class SessionOut(BaseModel)
⋮----
device_name: str | None
ip_address: str | None
last_used_at: datetime
expires_at: datetime
revoked_at: datetime | None
⋮----
class PinVerifyResponse(BaseModel)
⋮----
verified: bool
```

## File: backend/app/modules/auth/service.py
```python
# A fixed hash used to equalize timing when an identifier does not exist.
_DUMMY_PASSWORD_HASH = hash_secret("tradefair-timing-equalizer-not-a-real-password")
⋮----
def to_user_out(user: User) -> UserOut
⋮----
settings = get_settings()
jti = str(uuid.uuid4())
now = utc_now()
session = UserSession(
⋮----
scope = "full" if user.phone and user.is_phone_verified else "link_phone_only"
access_token = create_access_token(
refresh_token = create_refresh_token(subject=user.id, session_id=session.id, jti=jti)
⋮----
existing = await db.scalar(
⋮----
user = User(
⋮----
"""Resolve a business name to its owner, using the password as the tiebreaker.

    Business names are not unique and matching is case-sensitive: the name
    must match exactly what the user saved. When two owners share a name, the
    password decides which account is signing in. All failures are reported
    as generic invalid credentials so the endpoint cannot be used to
    enumerate names.
    """
candidates = (
⋮----
matches = [
⋮----
identifier = payload.phone_or_email.strip()
identifier_type = resolve_identifier_type(identifier, payload.identifier_type)
user: User | None = None
password_verified = False
⋮----
user = await _find_user_by_business_name(db, identifier, payload.password)
password_verified = user is not None
⋮----
user = await db.scalar(select(User).where(User.email == identifier.lower()))
⋮----
normalized = normalize_phone(identifier, payload.country_code)
⋮----
normalized = identifier
user = await db.scalar(select(User).where(User.phone == normalized))
⋮----
# Burn the same hashing work as a real account to blunt timing probes.
⋮----
# Phone-less accounts sign in with a restricted token and finish linking.
⋮----
def _clear_phone_otp(user: User) -> None
⋮----
def _as_utc(value: datetime | None) -> datetime | None
⋮----
# Accounts verifying their own signup phone are allowed; accounts that
# already hold a verified number may not add or change it here.
⋮----
sent_at = _as_utc(user.phone_otp_sent_at)
⋮----
elapsed = (now - sent_at).total_seconds()
⋮----
wait = int(settings.OTP_RESEND_SECONDS - elapsed) + 1
⋮----
user_key = f"otp:user:{user.id}"
⋮----
retry = await otp_request_limiter.retry_after(
⋮----
phone_key = f"otp:phone:{payload.phone}"
⋮----
taken = await db.scalar(
⋮----
otp = f"{secrets.randbelow(1_000_000):06d}"
⋮----
message = (
⋮----
expires_at = _as_utc(user.phone_otp_expires_at)
⋮----
# Re-check at verification time in case another account claimed it meanwhile.
⋮----
# The restricted session is replaced by a full-access session.
⋮----
claims = decode_token(refresh_token)
⋮----
session_id = claims.get("sid")
jti = claims.get("jti")
user_id = claims.get("sub")
⋮----
session = await db.scalar(select(UserSession).where(UserSession.id == session_id))
⋮----
expires_at = session.expires_at
⋮----
expires_at = expires_at.replace(tzinfo=timezone.utc)
⋮----
user = await db.scalar(select(User).where(User.id == user_id))
⋮----
# Rotate refresh JTI
new_jti = str(uuid.uuid4())
⋮----
access_token = create_access_token(subject=user.id, session_id=session.id)
new_refresh_token = create_refresh_token(subject=user.id, session_id=session.id, jti=new_jti)
⋮----
async def list_user_sessions(db: AsyncSession, user_id: str) -> list[UserSession]
⋮----
result = await db.scalars(
⋮----
async def revoke_session(db: AsyncSession, user_id: str, session_id: str) -> None
⋮----
session = await db.scalar(
⋮----
async def revoke_all_sessions(db: AsyncSession, user_id: str) -> int
⋮----
sessions = await list_user_sessions(db, user_id)
⋮----
count = 0
⋮----
def verify_user_pin(user: User, pin: str) -> bool
⋮----
async def _verify_google_token(id_token: str) -> dict[str, Any]
⋮----
"""Verify Google ID token and return user info."""
⋮----
# Verify the ID token
idinfo = google_id_token.verify_oauth2_token(
⋮----
# Verify the token is from the correct issuer
⋮----
async def _verify_apple_token(id_token: str) -> dict[str, Any]
⋮----
"""Verify Apple ID token and return user info.

    Apple uses a different approach - we need to fetch their public keys
    and verify the JWT signature. For simplicity, we use the PyJWT library
    with the Apple public keys endpoint.
    """
⋮----
# Fetch Apple's public keys
⋮----
keys_response = await client.get("https://appleid.apple.com/auth/keys")
⋮----
keys = keys_response.json()["keys"]
⋮----
# Find the matching key
unverified_header = jwt.get_unverified_header(id_token)
key = None
⋮----
key = jwt.algorithms.RSAAlgorithm.from_jwk(k)
⋮----
# Verify and decode the token
payload = jwt.decode(
⋮----
"full_name": None,  # Apple doesn't provide name in token
⋮----
"""Authenticate user via Google or Apple OAuth."""
⋮----
user_info = await _verify_google_token(payload.id_token)
⋮----
user_info = await _verify_apple_token(payload.id_token)
⋮----
provider_id = user_info["provider_id"]
email = user_info.get("email")
full_name = payload.full_name or user_info.get("full_name") or "User"
avatar_url = payload.avatar_url or user_info.get("avatar_url")
⋮----
# Try to find existing user by OAuth provider ID
⋮----
user = await db.scalar(select(User).where(User.google_id == provider_id))
⋮----
user = await db.scalar(select(User).where(User.apple_id == provider_id))
⋮----
# If not found by provider ID, try by email
⋮----
user = await db.scalar(select(User).where(User.email == email.lower()))
⋮----
# Create new user
⋮----
password_hash=None,  # OAuth users don't have passwords initially
⋮----
# Update existing user with OAuth info
```

## File: backend/app/modules/businesses/__init__.py
```python

```

## File: backend/app/modules/businesses/models.py
```python
class OperatingType(str, Enum)
⋮----
RETAILER = "retailer"
WHOLESALER = "wholesaler"
BOTH = "both"
⋮----
class VerificationStatus(str, Enum)
⋮----
UNVERIFIED = "unverified"
PENDING = "pending"
VERIFIED = "verified"
REJECTED = "rejected"
⋮----
ALL_PERMISSIONS: tuple[str, ...] = (
⋮----
class Business(UUIDPrimaryKeyMixin, TimestampMixin, Base)
⋮----
__tablename__ = "businesses"
⋮----
owner_id: Mapped[str] = mapped_column(
seller_code: Mapped[str] = mapped_column(
name: Mapped[str] = mapped_column(String(160), nullable=False)
category: Mapped[str] = mapped_column(String(80), nullable=False)
operating_type: Mapped[str] = mapped_column(
description: Mapped[str | None] = mapped_column(Text, nullable=True)
country_code: Mapped[str] = mapped_column(String(2), default="NG", nullable=False)
state: Mapped[str | None] = mapped_column(String(60), nullable=True)
city: Mapped[str | None] = mapped_column(String(80), nullable=True)
address: Mapped[str | None] = mapped_column(String(255), nullable=True)
phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
email: Mapped[str | None] = mapped_column(String(255), nullable=True)
operating_hours: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
bank_names: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
⋮----
has_employees: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
employees_have_phones: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
has_multiple_branches: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
uses_existing_software: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
existing_software_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
⋮----
currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
timezone: Mapped[str] = mapped_column(String(40), default="Africa/Lagos", nullable=False)
verification_status: Mapped[str] = mapped_column(
is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
⋮----
branches: Mapped[list["Branch"]] = relationship(
roles: Mapped[list["Role"]] = relationship(
memberships: Mapped[list["BusinessMembership"]] = relationship(
⋮----
class Branch(UUIDPrimaryKeyMixin, TimestampMixin, Base)
⋮----
__tablename__ = "branches"
⋮----
business_id: Mapped[str] = mapped_column(
name: Mapped[str] = mapped_column(String(120), nullable=False)
is_headquarters: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
⋮----
business: Mapped[Business] = relationship(back_populates="branches")
⋮----
class Role(UUIDPrimaryKeyMixin, TimestampMixin, Base)
⋮----
__tablename__ = "roles"
__table_args__ = (
⋮----
name: Mapped[str] = mapped_column(String(60), nullable=False)
is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
permissions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
⋮----
business: Mapped[Business] = relationship(back_populates="roles")
⋮----
class BusinessMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base)
⋮----
__tablename__ = "business_memberships"
⋮----
user_id: Mapped[str] = mapped_column(
branch_id: Mapped[str | None] = mapped_column(
role_id: Mapped[str] = mapped_column(
is_owner: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
⋮----
business: Mapped[Business] = relationship(back_populates="memberships")
role: Mapped[Role] = relationship()
```

## File: backend/app/modules/businesses/router.py
```python
router = APIRouter(
⋮----
business = await create_business(db, current_user, payload)
⋮----
businesses = await list_user_businesses(db, current_user.id)
⋮----
updated = await update_business(db, ctx.business, payload)
⋮----
branches = await list_branches(db, ctx.business.id)
⋮----
branch = await create_branch(db, ctx.business, payload)
⋮----
# Mobile-friendly endpoint for quick business setup
⋮----
"""
    Mobile-optimized business setup endpoint for onboarding flow.
    Creates a business with minimal required fields.
    """
```

## File: backend/app/modules/businesses/schemas.py
```python
class BusinessCreate(BaseModel)
⋮----
name: str = Field(..., min_length=2, max_length=160)
category: str = Field(..., min_length=2, max_length=80)
operating_type: OperatingType = OperatingType.RETAILER
description: str | None = Field(default=None, max_length=1000)
country_code: str = Field(default="NG", min_length=2, max_length=2)
currency: str = Field(default="NGN", min_length=3, max_length=3)
timezone: str = Field(default="Africa/Lagos", min_length=3, max_length=40)
state: str | None = Field(default=None, max_length=60)
city: str | None = Field(default=None, max_length=80)
address: str | None = Field(default=None, max_length=255)
phone: str | None = Field(default=None, max_length=20)
email: str | None = Field(default=None, max_length=255)
operating_hours: dict[str, Any] | None = None
bank_names: list[str] | None = None
has_employees: bool = False
employees_have_phones: bool | None = None
has_multiple_branches: bool = False
uses_existing_software: bool | None = None
existing_software_name: str | None = Field(default=None, max_length=120)
⋮----
class BusinessUpdate(BaseModel)
⋮----
name: str | None = Field(default=None, min_length=2, max_length=160)
category: str | None = Field(default=None, min_length=2, max_length=80)
operating_type: OperatingType | None = None
⋮----
country_code: str | None = Field(default=None, min_length=2, max_length=2)
currency: str | None = Field(default=None, min_length=3, max_length=3)
timezone: str | None = Field(default=None, min_length=3, max_length=40)
⋮----
has_employees: bool | None = None
⋮----
has_multiple_branches: bool | None = None
⋮----
class BranchCreate(BaseModel)
⋮----
name: str = Field(..., min_length=2, max_length=120)
⋮----
class BranchOut(BaseModel)
⋮----
model_config = ConfigDict(from_attributes=True)
⋮----
id: str
business_id: str
name: str
is_headquarters: bool
country_code: str
state: str | None
city: str | None
address: str | None
phone: str | None
operating_hours: dict[str, Any] | None
is_active: bool
created_at: datetime
⋮----
class BusinessOut(BaseModel)
⋮----
owner_id: str
seller_code: str
⋮----
category: str
operating_type: str
description: str | None
⋮----
email: str | None
⋮----
bank_names: list[str] | None
has_employees: bool
employees_have_phones: bool | None
has_multiple_branches: bool
uses_existing_software: bool | None
existing_software_name: str | None
currency: str
timezone: str
verification_status: VerificationStatus
⋮----
class OnboardingStatusOut(BaseModel)
⋮----
completed_steps: list[str]
remaining_steps: list[str]
completion_percentage: int
```

## File: backend/app/modules/businesses/service.py
```python
_SELLER_CODE_ALPHABET = string.ascii_uppercase + string.digits
⋮----
async def _generate_unique_seller_code(db: AsyncSession) -> str
⋮----
suffix = "".join(secrets.choice(_SELLER_CODE_ALPHABET) for _ in range(8))
candidate = f"TF-{suffix}"
exists = await db.scalar(select(Business.id).where(Business.seller_code == candidate))
⋮----
seller_code = await _generate_unique_seller_code(db)
business = Business(
⋮----
hq_branch = Branch(
owner_role = Role(
staff_role = Role(
⋮----
membership = BusinessMembership(
⋮----
async def list_user_businesses(db: AsyncSession, user_id: str) -> list[Business]
⋮----
result = await db.scalars(
⋮----
updates = payload.model_dump(exclude_unset=True)
⋮----
async def list_branches(db: AsyncSession, business_id: str) -> list[Branch]
⋮----
branch = Branch(
⋮----
def compute_onboarding_status(business: Business) -> OnboardingStatusOut
⋮----
checks: list[tuple[str, bool]] = [
completed = [step for step, done in checks if done]
remaining = [step for step, done in checks if not done]
pct = int(round((len(completed) / len(checks)) * 100))
```

## File: backend/tests/__init__.py
```python

```

## File: backend/tests/conftest.py
```python
@pytest.fixture(autouse=True)
async def reset_rate_limiters() -> None
⋮----
"""Keep limiter state from leaking between tests."""
⋮----
@pytest.fixture
async def engine() -> AsyncGenerator[AsyncEngine, None]
⋮----
engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
⋮----
app = create_app()
⋮----
async def override_get_db() -> AsyncGenerator[AsyncSession, None]
⋮----
transport = ASGITransport(app=app)
```

## File: backend/tests/test_auth.py
```python
PASSWORD = "StrongPassword123"
⋮----
resp = await client.post(
⋮----
async def _create_business(client: AsyncClient, token: str, name: str) -> dict
⋮----
async def test_health_check(client: AsyncClient) -> None
⋮----
resp = await client.get("/health")
⋮----
data = resp.json()
⋮----
async def test_signup_requires_both_phone_and_email(client: AsyncClient) -> None
⋮----
missing_email = await client.post(
⋮----
missing_phone = await client.post(
⋮----
async def test_register_login_refresh_and_remote_logout(client: AsyncClient) -> None
⋮----
reg_data = await _register(
⋮----
access_token = reg_data["access_token"]
refresh_token = reg_data["refresh_token"]
session_id = reg_data["session_id"]
⋮----
# Me endpoint
me = await client.get(
⋮----
# Refresh token rotation
refreshed = await client.post(
⋮----
new_refresh = refreshed.json()["refresh_token"]
⋮----
# Old refresh token must be rejected after rotation
reused = await client.post(
⋮----
# Set & verify PIN
pin_set = await client.post(
⋮----
pin_ok = await client.post(
⋮----
pin_bad = await client.post(
⋮----
# Remote logout revokes session immediately
rev = await client.delete(
⋮----
me_after = await client.get(
⋮----
async def test_login_by_email_resolves_phone_and_tier(client: AsyncClient) -> None
⋮----
login = await client.post(
⋮----
async def test_non_nigerian_number_is_limited(client: AsyncClient) -> None
⋮----
reg = await _register(
⋮----
async def test_password_is_case_sensitive(client: AsyncClient) -> None
⋮----
wrong_case = await client.post(
⋮----
right_case = await client.post(
⋮----
async def test_login_by_business_name(client: AsyncClient) -> None
⋮----
reg = await _register(client, phone="08031234567", email="adaeze@example.com")
⋮----
# Explicit identifier type
⋮----
# Auto-detected business name must match the saved case exactly
exact = await client.post(
⋮----
# Wrong casing is a different business name and must not match
lower = await client.post(
⋮----
# Wrong password
wrong = await client.post(
⋮----
async def test_business_name_collision_uses_password(client: AsyncClient) -> None
⋮----
alpha = await _register(
beta = await _register(
⋮----
login_alpha = await client.post(
⋮----
login_beta = await client.post(
⋮----
first = await _register(
second = await _register(
⋮----
ambiguous = await client.post(
```

## File: backend/tests/test_businesses_isolation.py
```python
resp = await client.post(
⋮----
data = resp.json()
⋮----
user_a = await _register(
user_b = await _register(
⋮----
headers_a = {"Authorization": f"Bearer {user_a['token']}"}
headers_b = {"Authorization": f"Bearer {user_b['token']}"}
⋮----
biz_a_resp = await client.post(
⋮----
biz_a = biz_a_resp.json()
⋮----
biz_b_resp = await client.post(
⋮----
biz_b = biz_b_resp.json()
⋮----
# Default Main Branch created automatically
branches_a = await client.get(
⋮----
# Onboarding progress check
onboarding = await client.get(
⋮----
# Multi-tenant isolation: User B must NOT access User A's business
cross_get = await client.get(
⋮----
cross_patch = await client.patch(
⋮----
cross_branch = await client.post(
```

## File: backend/tests/test_phone_linking.py
```python
PASSWORD = "StrongPassword123"
SessionFactory = async_sessionmaker[AsyncSession]
⋮----
resp = await client.post(
⋮----
async def _make_phone_less(session_factory: SessionFactory, email: str) -> None
⋮----
user = await session.scalar(select(User).where(User.email == email))
⋮----
async def _restricted_login(client: AsyncClient, email: str) -> dict
⋮----
body = resp.json()
⋮----
def _headers(token: str) -> dict[str, str]
⋮----
login = await _restricted_login(client, "adaeze@example.com")
restricted_headers = _headers(login["access_token"])
⋮----
# A restricted session can read itself and link a phone, but not touch business data.
⋮----
requested = await client.post(
⋮----
verified = await client.post(
⋮----
linked = verified.json()
⋮----
# The old restricted session is revoked.
⋮----
# The new token reaches business routes.
full_headers = _headers(linked["access_token"])
⋮----
user = await session.scalar(select(User).where(User.email == "adaeze@example.com"))
⋮----
login = await _restricted_login(client, "other@example.com")
⋮----
login = await _restricted_login(client, "attempts@example.com")
headers = _headers(login["access_token"])
⋮----
wrong = await client.post(
⋮----
exhausted = await client.post(
⋮----
# The OTP was invalidated, so even the correct code needs a fresh request.
after = await client.post(
⋮----
login = await _restricted_login(client, "expired@example.com")
⋮----
user = await session.scalar(select(User).where(User.email == "expired@example.com"))
⋮----
expired = await client.post(
⋮----
login = await _restricted_login(client, "cooldown@example.com")
⋮----
first = await client.post(
⋮----
second = await client.post(
⋮----
async def test_phone_endpoints_require_authentication(client: AsyncClient) -> None
⋮----
failed = await client.post(
⋮----
locked = await client.post(
⋮----
# The same account can still sign in with its phone number.
by_phone = await client.post(
⋮----
reg = await _register(client, phone="08012341111", email="business@example.com")
created = await client.post(
⋮----
existing = await client.post(
missing = await client.post(
```

## File: backend/tests/test_rate_limit.py
```python
async def test_redis_sliding_window_blocks_after_limit() -> None
⋮----
client = fakeredis.aioredis.FakeRedis(decode_responses=True)
limiter = RedisSlidingWindow(client)
⋮----
async def test_redis_login_attempts_lock_after_max_failures() -> None
⋮----
limiter = RedisLoginAttempts(client)
settings = get_settings()
key = "email:locked@example.com"
⋮----
retry_after = await limiter.retry_after(key)
⋮----
async def test_redis_login_attempts_expire_old_failures() -> None
⋮----
# A failure older than the lockout window must not count toward a lock.
old = 1.0
```
