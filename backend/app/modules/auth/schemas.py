from datetime import date, datetime, timezone
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.core.request_signing import current_signing_kid, signing_key_for_token

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_date_of_birth(value: object) -> date:
    if isinstance(value, datetime):
        raise ValueError("Enter your date of birth as YYYY-MM-DD.")
    if isinstance(value, date):
        birth_date = value
    elif isinstance(value, str) and _ISO_DATE_RE.fullmatch(value):
        try:
            birth_date = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Enter a valid date of birth.") from exc
    else:
        raise ValueError("Enter your date of birth as YYYY-MM-DD.")

    today = datetime.now(timezone.utc).date()
    if birth_date > today:
        raise ValueError("Date of birth cannot be in the future.")
    if _age_on(birth_date, today) < 13:
        raise ValueError("You must be at least 13 years old to create an account.")
    return birth_date


def _age_on(birth_date: date, today: date) -> int:
    return today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day)
    )


def is_under_18(birth_date: date | None) -> bool:
    """Treat an unknown legacy birth date conservatively until it is completed."""
    if birth_date is None:
        return True
    today = datetime.now(timezone.utc).date()
    return _age_on(birth_date, today) < 18


class AgePolicyFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date_of_birth: date
    terms_accepted: StrictBool
    privacy_accepted: StrictBool
    # Optional here so the age-policy completion endpoint can learn the
    # user's country after signup; RegisterRequest pins its own default.
    country_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")

    @field_validator("country_code", mode="after")
    @classmethod
    def normalize_country_code(cls, value: str | None) -> str | None:
        return value.upper() if value else None


    @field_validator("date_of_birth", mode="before")
    @classmethod
    def validate_birth_date(cls, value: object) -> date:
        return _validate_date_of_birth(value)

    @model_validator(mode="after")
    def validate_policy_choices(self) -> "AgePolicyFields":
        if not self.terms_accepted or not self.privacy_accepted:
            raise ValueError("You must accept the Terms of Service and Privacy Policy.")
        return self


class PushTokenIn(BaseModel):
    """One device's Expo push token, registered by the signed-in app."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=10, max_length=255)
    platform: str | None = Field(default=None, max_length=16)
    device_id: str | None = Field(default=None, max_length=120)


class AccountDeleteIn(BaseModel):
    """Password confirmation for permanent account deletion."""

    model_config = ConfigDict(extra="forbid")

    password: str = Field(..., min_length=1, max_length=128)


class TrackingConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    granted: StrictBool


class SavedLocationIn(BaseModel):
    """A place resolved by the Google Maps picker: coordinates plus the
    formatted address Google returned. Shared by the buyer's default delivery
    address and the seller's shop pin — the app resolves once, the server
    stores verbatim and never re-geocodes."""

    model_config = ConfigDict(extra="forbid")

    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    formatted_address: str = Field(..., min_length=1, max_length=512)

    @field_validator("formatted_address")
    @classmethod
    def _address_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("formatted_address must not be blank.")
        return cleaned


class SavedLocationOut(BaseModel):
    lat: float
    lng: float
    formatted_address: str


# Dial codes for supported countries (ISO-3166 alpha-2 -> calling code).
_DIAL_CODES: dict[str, str] = {
    "NG": "234",
    "GH": "233",
    "KE": "254",
    "ZA": "27",
    "EG": "20",
    "US": "1",
    "CA": "1",
    "GB": "44",
    "AE": "971",
    "IN": "91",
    "CN": "86",
    "BR": "55",
    "FR": "33",
    "DE": "49",
    "IT": "39",
    "ES": "34",
    "NL": "31",
    "TR": "90",
    "SA": "966",
    "PK": "92",
}


def normalize_phone(raw: str, country_code: str = "NG") -> str:
    """Normalize a phone number to E.164 using the given country.

    - Accepts full international numbers (``+234...``, ``+44...``).
    - Nigerian local formats: ``08012345678`` (11 digits) or ``8012345678``.
    - Other countries: national number is prefixed with the country's dial code.
    """
    cleaned = re.sub(r"[\s\-()]", "", raw.strip())
    cc = (country_code or "NG").upper()

    if cleaned.startswith("+"):
        if not re.fullmatch(r"\+[1-9]\d{7,14}", cleaned):
            raise ValueError(
                "Enter a valid phone number in international format (e.g. +2348012345678)."
            )
        return cleaned

    if not cleaned.isdigit():
        raise ValueError("Enter a valid phone number (digits only).")

    if cc == "NG":
        # Nigerian local formats: 08012345678 (11) or 8012345678 (10).
        if len(cleaned) == 11 and cleaned.startswith("0"):
            national = cleaned[1:]
        elif len(cleaned) == 13 and cleaned.startswith("234"):
            national = cleaned[3:]
        elif len(cleaned) == 10:
            national = cleaned
        else:
            raise ValueError(
                "Enter a valid 11-digit Nigerian phone number (e.g. 08012345678)."
            )
        return "+234" + national

    dial = _DIAL_CODES.get(cc)
    if dial is None:
        raise ValueError(f"Unsupported country code: {cc}.")
    national = cleaned[1:] if cleaned.startswith("0") else cleaned
    if national.startswith(dial) and len(national) > len(dial) + 4:
        candidate = "+" + national
    else:
        candidate = "+" + dial + national
    if not re.fullmatch(r"\+[1-9]\d{7,14}", candidate):
        raise ValueError("Enter a valid phone number for the selected country.")
    return candidate


class RegisterRequest(AgePolicyFields):
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")
    phone: str = Field(..., min_length=7, max_length=20)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    email: str = Field(..., max_length=255)
    device_name: str | None = Field(default=None, max_length=120)
    website: str | None = Field(default=None, max_length=255)  # honeypot

    @model_validator(mode="after")
    def validate_and_normalize(self):
        if not self.full_name.strip():
            raise ValueError("Enter your name.")
        self.country_code = self.country_code.upper()
        self.phone = normalize_phone(self.phone, self.country_code)
        return self

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _EMAIL_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    phone_or_email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)
    device_name: str | None = Field(default=None, max_length=120)
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")
    identifier_type: Literal["phone", "email", "business_name"] | None = None
    # Layer 2: the signed token from POST /auth/challenge/{id}/solve (required for every
    # sign-in), and the fingerprint id it was issued for. The token is single-use.
    challenge_token: str | None = Field(default=None, max_length=512)
    fingerprint_id: str | None = Field(default=None, max_length=64)


class PowChallengeRequest(BaseModel):
    """Ask for a proof-of-work challenge for a bootstrap auth attempt.

    `identifier` is optional: when present (and the account exists) the
    difficulty tiers by that account's risk score; otherwise the base
    tier is issued — the response shape is identical either way.
    """

    identifier: str | None = Field(default=None, max_length=255)
    identifier_type: Literal["phone", "email", "business_name"] | None = None
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")
    # "register" binds the claim to the register endpoint and raises the floor.
    purpose: Literal["bootstrap", "register"] = "bootstrap"
    # Stable per-install id (SecureStore). Opaque, hashed server-side, and client-supplied.
    # The per-IP climb is the bound that matters if it is spoofed.
    device_id: str | None = Field(default=None, min_length=8, max_length=128)


class PowChallengeResponse(BaseModel):
    nonce: str
    difficulty: int
    expires_at: int
    mac: str


class PhoneOtpRequest(BaseModel):
    phone: str = Field(..., min_length=7, max_length=20)
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")

    @model_validator(mode="after")
    def normalize(self):
        self.country_code = self.country_code.upper()
        self.phone = normalize_phone(self.phone, self.country_code)
        return self


class PhoneOtpVerifyRequest(PhoneOtpRequest):
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class PhoneOtpRequestResponse(BaseModel):
    message: str
    expires_in: int
    resend_after: int


class OAuthLoginRequest(BaseModel):
    """Request for OAuth login (Google/Apple)"""
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(..., pattern="^(google|apple)$")
    id_token: str = Field(..., min_length=10)
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    avatar_url: str | None = Field(default=None, max_length=512)
    device_name: str | None = Field(default=None, max_length=120)
    date_of_birth: date | None = None
    terms_accepted: StrictBool | None = None
    privacy_accepted: StrictBool | None = None
    country_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")

    @field_validator("country_code", mode="after")
    @classmethod
    def normalize_oauth_country_code(cls, value: str | None) -> str | None:
        return value.upper() if value else None

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def validate_optional_birth_date(cls, value: object) -> date | None:
        if value is None:
            return None
        return _validate_date_of_birth(value)

    @model_validator(mode="after")
    def validate_optional_policy_choices(self) -> "OAuthLoginRequest":
        if self.date_of_birth is None:
            if any(
                choice is not None
                for choice in (
                    self.terms_accepted,
                    self.privacy_accepted,
                )
            ):
                raise ValueError("Date of birth is required when submitting age-policy choices.")
            return self
        if self.terms_accepted is not True or self.privacy_accepted is not True:
            raise ValueError("You must accept the Terms of Service and Privacy Policy.")
        return self


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class PinSetRequest(BaseModel):
    pin: str = Field(..., pattern=r"^\d{4,6}$")
    current_password: str = Field(..., min_length=1, max_length=128)


class PinVerifyRequest(BaseModel):
    pin: str = Field(..., pattern=r"^\d{4,6}$")


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    phone: str | None
    email: str | None
    full_name: str
    is_under_18: bool = True
    country_code: str | None = None
    # Computed from date_of_birth + country_code by the server (never
    # accepted from a client). age_band is informational; the parental
    # consent flag tells the app whether a teen still needs a verified
    # parent before restricted services unlock — the backend enforces
    # either way.
    age_band: str = "unknown"
    needs_parental_consent: bool = False
    age_verified: bool = False
    access_tier: Literal["full", "limited"] = "limited"
    # Informational only. The backend re-evaluates entitlements on every
    # protected request; nothing here is trusted as an authorization decision.
    access_features: list[str] = []
    entitlement_source: str | None = None
    is_active: bool
    is_phone_verified: bool
    is_email_verified: bool
    # Read-only: set by an operator in the database. No request schema accepts it,
    # so a client cannot promote itself; it is here so the app knows whether to
    # show the admin area at all (the endpoints deny again independently).
    is_admin: bool = False
    has_pin: bool = False
    avatar_url: str | None = None
    # The buyer's saved default delivery address (one for now), exactly as the
    # Maps picker resolved it. Null until the user drops a pin.
    default_delivery_lat: float | None = None
    default_delivery_lng: float | None = None
    default_delivery_address: str | None = None
    google_id: str | None = None
    apple_id: str | None = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    session_id: str
    # Per-token request-signing key (derived server-side from the master
    # secret and bound to this access token under v2+ masters; see
    # app/core/request_signing.py). Filled from the token + user id below
    # so every token-issuing path — register, login, OAuth, refresh, phone
    # linking — hands the device a freshly rotated lock without each call
    # site repeating it.
    signing_key: str = ""
    # Which master-secret version issued signing_key. The device stores it
    # alongside the key (diagnostics + rotation visibility); verification
    # itself accepts every configured kid during a rotation window.
    signing_key_id: str = ""
    # ``verify_phone_or_subscribe`` replaces ``link_phone_only``: a session is
    # restricted either because no phone is verified yet or because the verified
    # number is outside the free full-access region. ``link_phone_only`` stays
    # accepted so a token issued before this change still validates.
    access_scope: Literal["full", "limited", "verify_phone_or_subscribe", "link_phone_only"] = "full"
    user: UserOut

    def model_post_init(self, __context: Any) -> None:
        # The lock is bound to THIS access token (v2+ masters): every
        # login/refresh hands out a fresh, random-derived signing key,
        # so an extracted key expires with the token it rode in on.
        if not self.signing_key:
            key, kid = signing_key_for_token(self.access_token, str(self.user.id))
            self.signing_key = key
            if not self.signing_key_id:
                self.signing_key_id = kid
        elif not self.signing_key_id:
            self.signing_key_id = current_signing_kid()


class ProfileUpdate(BaseModel):
    """The personal record. Two fields, and that narrowness is the whole point.

    A user's name and photo are theirs; the business's name, logo and storefront are the
    owner's, behind PATCH /businesses/{id}/storefront. Before this route existed there was no
    way to change a profile at all, so the separation was untestable rather than enforced —
    and an endpoint that grew `email` or `phone` later would be the thing to watch.

    Not here, deliberately:
      * `email` / `phone` — those are identity claims. Phone already has a verified-change
        flow (/auth/phone/change/*) and email needs the same treatment before it can move.
      * `password` — /auth/password/reset.
      * `is_admin`, `access_tier`, verification flags — server-side state, never client-writable.
    """

    # Unknown keys are refused, not dropped. A profile is the one surface where a client could
    # try to promote itself, and silently ignoring `is_admin` leaves the caller believing the
    # write landed.
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=512)

    @field_validator("full_name")
    @classmethod
    def _name_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Enter your name.")
        return cleaned

    @field_validator("avatar_url")
    @classmethod
    def _avatar_is_url(cls, value: str | None) -> str | None:
        # A profile photo is the one upload a user may pick from their gallery,
        # and it must come through POST /auth/me/avatar so the bytes are
        # re-encoded (EXIF stripped) and served from our storage
        # (docs/IMAGE_UPLOAD_POLICY.md). Linking someone else's uploaded
        # picture as your avatar is the same copied-photo problem as listing
        # links, so external URLs are refused here. (Provider pictures set at
        # sign-up — e.g. Google's — are written server-side and unaffected.)
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            return None
        if not trimmed.startswith("/api/v1/auth/avatars/"):
            raise ValueError(
                "Upload your profile photo in the app instead of linking a picture."
            )
        return trimmed


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    device_name: str | None
    ip_address: str | None
    last_used_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


class PinVerifyResponse(BaseModel):
    verified: bool


class PasswordResetRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=255)
    identifier_type: Literal["phone", "email"]
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")

    @model_validator(mode="after")
    def normalize(self):
        self.identifier_type = self.identifier_type.lower()
        self.country_code = self.country_code.upper()
        if self.identifier_type == "phone":
            self.identifier = normalize_phone(self.identifier, self.country_code)
        elif self.identifier_type == "email":
            self.identifier = self.identifier.strip().lower()
        return self


class PasswordResetResponse(BaseModel):
    message: str
    expires_in_minutes: int | None = None
    # Development/test only: never populated when APP_ENV is production, because
    # the reset token is a bearer credential.
    reset_token: str | None = None


class PasswordResetConfirm(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=255)
    identifier_type: Literal["phone", "email"]
    token: str = Field(..., min_length=8, max_length=64)
    new_password: str = Field(..., min_length=8, max_length=128)
    country_code: str = Field(default="NG", pattern=r"^[A-Za-z]{2}$")

    @model_validator(mode="after")
    def normalize(self):
        self.identifier_type = self.identifier_type.lower()
        self.country_code = self.country_code.upper()
        if self.identifier_type == "phone":
            self.identifier = normalize_phone(self.identifier, self.country_code)
        else:
            self.identifier = self.identifier.strip().lower()
        return self


class PasswordResetConfirmResponse(BaseModel):
    message: str
    sessions_revoked: int


class ParentalConsentRequestIn(BaseModel):
    """A teen asks a parent/guardian to consent (and verify their ID)."""

    model_config = ConfigDict(extra="forbid")

    parent_name: str = Field(..., min_length=2, max_length=120)
    parent_email: str = Field(..., max_length=255)

    @field_validator("parent_name")
    @classmethod
    def clean_parent_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Enter the parent or guardian's name.")
        return cleaned

    @field_validator("parent_email")
    @classmethod
    def validate_parent_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _EMAIL_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid email address for the parent or guardian.")
        return cleaned


class ParentalConsentManageIn(BaseModel):
    """Capability-token calls from the parent side (no account needed)."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=16, max_length=256)


class AgeVerificationSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # "self" = the signed-in user proves they are 18+. Parental sessions
    # are started from the parent manage token, never from the teen side.
    purpose: Literal["self"] = "self"


class AgeVerificationCallbackIn(BaseModel):
    """Delivered after the hosted flow; the server re-fetches the outcome
    from the provider — nothing in this body is trusted as a result."""

    model_config = ConfigDict(extra="forbid")

    provider_session_id: str = Field(..., min_length=8, max_length=255)


# ------------------------------------------------------- device attestation ----
# Appended below every other schema on purpose (see the schema-append rule in
# docs): new fields inside existing classes can break validation of payloads
# already in flight. Attestation payloads are additive either way.

_ATTEST_ACTION_RE = r"^[a-z][a-z0-9_.]{2,63}$"


class PlayIntegrityIn(BaseModel):
    """A Play Integrity token bound to `action` (the client requested it with
    attestation_request_hash(action)), plus the app-generated device id and
    the client's emulator signal when it has one."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=10, max_length=8192)
    action: str = Field(..., pattern=_ATTEST_ACTION_RE)
    device_id: str = Field(..., min_length=8, max_length=64)
    emulator: bool | None = None


class AppAttestChallengeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(..., pattern=_ATTEST_ACTION_RE)


class AppAttestAttestIn(BaseModel):
    """First-time credential registration: the attestation object for a fresh
    key, against the challenge nonce the server issued for this action."""

    model_config = ConfigDict(extra="forbid")

    attestation_object: str = Field(..., min_length=16, max_length=32768)  # base64
    nonce: str = Field(..., min_length=16, max_length=128)  # base64, from the challenge
    action: str = Field(..., pattern=_ATTEST_ACTION_RE)
    emulator: bool | None = None


class AppAttestAssertIn(BaseModel):
    """Per-grant assertion from a previously registered credential."""

    model_config = ConfigDict(extra="forbid")

    key_id: str = Field(..., min_length=8, max_length=256)
    assertion_object: str = Field(..., min_length=16, max_length=32768)  # base64
    nonce: str = Field(..., min_length=16, max_length=128)  # base64, from the challenge
    action: str = Field(..., pattern=_ATTEST_ACTION_RE)
    emulator: bool | None = None


class SessionStepUpVerify(BaseModel):
    """The SMS code sent by POST /auth/session/step-up/request."""
    code: str = Field(min_length=4, max_length=8)


class PowClientEvent(BaseModel):
    """A solve-timeout report from the app. It is logged and never acted on: it carries no
    claim, no account and no decision."""

    event: Literal["pow_solve_timeout"]
    purpose: Literal["bootstrap", "register"]
    difficulty: int = Field(ge=1, le=40)
    budget_ms: int = Field(ge=0, le=600_000)
    elapsed_ms: int = Field(ge=0, le=600_000)
    platform: Literal["ios", "android", "web", "other"] = "other"
    device_id: str | None = Field(default=None, min_length=8, max_length=128)
    user_agent: str | None = Field(default=None, max_length=300)
