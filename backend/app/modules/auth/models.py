from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import utc_now
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    phone: Mapped[str | None] = mapped_column(String(20), unique=True, index=True, nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Signup country (ISO-3166 alpha-2). Drives the per-country age policy
    # (app/core/age_policy.py); NULL = not stated yet, which the policy
    # treats as unenforced rather than guessing a regime.
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    # When an external provider (or manual review) confirmed this user is
    # over 18. The method says by what; neither field is ever set from a
    # client claim.
    age_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    age_verified_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    assistant_name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    assistant_language: Mapped[str | None] = mapped_column(String(12), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Sensitive-change timestamps: a payout change shortly after a password
    # reset or phone change demands extra step-up verification.
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    phone_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # When this account accepted tracking (ads/analytics) consent. This, not
    # the phone number, is what unlocks full feature access — see
    # app/core/entitlements.py. NULL means consent was never given or was withdrawn.
    tracking_consent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Default delivery address, captured once with the Google Maps location
    # picker (signup / profile) as coordinates plus Google's formatted
    # address. Saved verbatim and reused at shipment time — nothing on the
    # server re-geocodes it. One address for now; multiple saved addresses
    # later move this to its own table without changing the picker contract.
    default_delivery_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    default_delivery_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    default_delivery_address: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Pending phone-link verification (OTP)
    pending_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone_otp_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone_otp_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    phone_otp_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    phone_otp_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Platform administrator: may create/remove entitlement overrides and read
    # the eligibility audit trail. Never settable through an API payload.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    admin_totp_secret_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)
    admin_totp_temp_secret_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)
    admin_totp_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    admin_totp_last_counter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Operator-assigned admin tier (never client-settable). Roles in
    # ADMIN_MFA_MANDATORY_ROLES must enroll in TOTP before any admin route
    # answers — see core/deps.require_admin.
    admin_role: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Password reset: the token is stored hashed (Argon2), never in the clear,
    # and is single-use. See docs/KEY_MANAGEMENT.md.
    password_reset_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_reset_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    password_reset_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Wrong-password count for password sign-in. Reset on success and on a completed password reset.
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Set when the count reaches LOGIN_MAX_FAILED_ATTEMPTS. Cleared only by a completed password reset.
    login_locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # OAuth provider fields
    google_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    apple_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class UserSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "user_sessions"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    refresh_jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # Trust tier of the sign-in that opened this session: "visual" (solved the maze, or
    # no tier recorded), "accessible" (answered the text questions: limited until a
    # step-up), or "stepped_up" (an accessible session that completed the SMS step-up).
    # Sensitive routes check this server-side (app/core/deps.py require_trusted_session).
    trust_level: Mapped[str] = mapped_column(
        String(16), default="visual", server_default="visual", nullable=False)
    # Pending step-up code for this session: SHA-256 hash only, with its own expiry and
    # attempt counter. Cleared on success; a new request replaces it.
    stepup_code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stepup_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stepup_attempts: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False)
    device_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    # The session's random signing lock (v2+ masters), AES-GCM-encrypted
    # under the issuing master kid — "kid:nonce:ciphertext". The plaintext
    # lock exists only on the user's device (SecureStore) and briefly in
    # the checker; the database alone cannot be used to sign anything.
    # The previous generation is kept one refresh so requests in flight
    # during lock rotation still verify.
    signing_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    signing_key_prev_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    signing_kid: Mapped[str | None] = mapped_column(String(8), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")


class ParentalConsent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A parent/guardian's consent for a teen (13-17) account.

    Lifecycle: ``pending`` (teen asked) -> ``verified`` (the parent's own
    identity was checked by the provider, or an admin manually reviewed
    it and marked parental identification satisfied) -> ``revoked``.
    Only ``verified`` unlocks restricted services. The parent never gets
    an account here: the manage token (hashed at rest, shown once to the
    teen who relays it) is their capability link, and the identity check
    happens inside the provider's hosted flow — we store the outcome,
    never document images.
    """

    __tablename__ = "parental_consents"

    teen_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    parent_name: Mapped[str] = mapped_column(String(120), nullable=False)
    parent_email: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    # yoti_id | yoti_face | manual_review | store_signal
    verification_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    manage_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class GuardianVerification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One guardian identity check, kept apart from user age checks.

    A guardian consenting for a teen is **not** a TradeFair user: they
    may have no account at all, or their own unrelated adult account.
    Their verification must therefore never merge with — or be mistaken
    for — an adult's self age verification, so guardian checks live in
    this table only, keyed by the consent row, never by a user id. The
    only join back to the teen is through ``parental_consents``.
    ``provider_session_id`` is NULL for manual reviews.
    """

    __tablename__ = "guardian_verifications"

    consent_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("parental_consents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_session_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    # yoti_id | yoti_face | manual_review
    method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AgeVerificationSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One provider age-check attempt by a signed-in user proves 18+.

    Self-verification only. Guardian checks for a teen's consent live in
    ``guardian_verifications`` (above) — a different table on purpose, so
    a parent's ID check can never collide with an adult account's own
    signup verification. The ``purpose`` column is retained for rows
    written before the split. The provider session id is the only join
    key back to the outcome; ambiguous outcomes grant nothing.
    """

    __tablename__ = "age_verification_sessions"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    consent_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("parental_consents.id", ondelete="CASCADE"),
        nullable=True,
    )
    provider_session_id: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    outcome_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DeviceAttestation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A device credential proven genuine by Play Integrity or App Attest.

    Android rows key on the client-generated device id (Play tokens carry no
    key); iOS rows key on the App Attest credential id, and the credential
    public key + monotonic counter are kept so per-action assertions can be
    verified (and replays detected) without Apple's servers. A row existing
    is never itself proof — only a fresh, verified grant (below) authorizes
    a sensitive action, and only while attestation enforcement is enabled.
    """

    __tablename__ = "device_attestations"
    __table_args__ = (UniqueConstraint("user_id", "key_id", name="uq_device_attestations_user_key"),)

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    platform: Mapped[str] = mapped_column(String(10), nullable=False)  # android | ios
    key_id: Mapped[str] = mapped_column(String(128), nullable=False)
    public_key_pem: Mapped[str | None] = mapped_column(Text, nullable=True)
    counter: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    app_package: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_attested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AttestationChallenge(UUIDPrimaryKeyMixin, Base):
    """A single-use server nonce for App Attest flows. Stored hashed; a
    consumed or expired nonce can never mint a grant."""

    __tablename__ = "attestation_challenges"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    nonce_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AttestationGrant(UUIDPrimaryKeyMixin, Base):
    """Proof a genuine device attested for one named action moments ago.

    Grants are action-scoped and short-lived (10 minutes): a checkout grant
    cannot authorize a payout-account change, and an old one authorizes
    nothing. Sensitive endpoints consult this table only when
    ATTESTATION_REQUIRED is enabled.
    """

    __tablename__ = "attestation_grants"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(10), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PushToken(UUIDPrimaryKeyMixin, Base):
    """Registered Expo push token for one user's device.

    The token itself is the capability Expo addresses; a user may have several
    (phone + tablet), and re-registering the same token reassigns it to the
    current user (device handed over / re-login). Revoked on logout-from-device
    (client calls DELETE) and pruned when Expo reports DeviceNotRegistered."""

    __tablename__ = "push_tokens"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    platform: Mapped[str | None] = mapped_column(String(16), nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
