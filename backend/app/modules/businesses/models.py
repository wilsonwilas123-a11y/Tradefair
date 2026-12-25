from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class OperatingType(str, Enum):
    RETAILER = "retailer"
    WHOLESALER = "wholesaler"
    BOTH = "both"


class ShopPosition(str, Enum):
    """Where the shop physically sits, as a trader would say it to a buyer.

    Not decoration. It decides which free-text field carries the findable part of the address,
    and it is the reason the setup screen asks at all: most shops in Nigeria are described by
    landmark ("inside Computer Village, line 4"), not by a street number, and most markets are not
    in any mapping service. `market_name` is meaningless for a shop along a road, and vice versa.
    """

    INSIDE_MARKET = "inside_market"
    ON_STREET = "on_street"
    ALONG_ROAD = "along_road"


class VerificationStatus(str, Enum):
    UNVERIFIED = "unverified"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


ALL_PERMISSIONS: tuple[str, ...] = (
    "sales:create",
    "sales:read",
    "sales:edit",
    "sales:delete",
    "financials:read",
    "inventory:read",
    "inventory:manage",
    "stock_transfers:approve",
    "customers:read",
    "customers:manage",
    "suppliers:read",
    "suppliers:manage",
    # Added with the trade module: expenses have no other write key, and the brief
    # requires that financial access is not the default for every employee role.
    "expenses:manage",
    # Employee and role management (stage 5b). Read and write are split so an owner can
    # give a manager a staff list without handing them the ability to hire, fire or re-role.
    "employees:read",
    "employees:manage",
    "roles:manage",
    "reports:read",
    # Marketplace: what the shop publishes, and who may answer buyers' order requests.
    "listings:manage",
    "orders:manage",
    "business:manage",
)


class Business(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "businesses"

    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    seller_code: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    operating_type: Mapped[str] = mapped_column(
        String(20),
        default=OperatingType.RETAILER.value,
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    country_code: Mapped[str] = mapped_column(String(2), default="NG", nullable=False)
    state: Mapped[str | None] = mapped_column(String(60), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    operating_hours: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    bank_names: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    has_employees: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    employees_have_phones: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    has_multiple_branches: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    uses_existing_software: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    existing_software_name: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # ------------------------------------------------------------ physical site ----
    #
    # How a buyer or a dispatch rider actually finds the shop. `address` above is a single free
    # line and cannot be matched against anything, which is why the marketplace and delivery
    # screens could never offer a location autocomplete. `city` doubles as the LGA / area the
    # setup screen labels "LGA / Area" - it is already the column every other screen reads, and a
    # second near-identical one would only create a tie between them.
    #
    # Which of `market_name` / `street_name` is required follows `shop_position`, and that rule
    # lives in BusinessCreate so a bad combination is refused rather than stored.
    shop_position: Mapped[str | None] = mapped_column(String(20), nullable=True)
    market_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    street_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    line_block: Mapped[str | None] = mapped_column(String(80), nullable=True)

    # The shop pin dropped on the Google Maps picker at setup: where a rider
    # actually collects. Coordinates + Google's formatted address, captured
    # once and reused at booking time; the free-text site fields above stay
    # the human directions ("Line 4") a map pin cannot express.
    location_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_address: Mapped[str | None] = mapped_column(String(512), nullable=True)

    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    timezone: Mapped[str] = mapped_column(String(40), default="Africa/Lagos", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(20),
        default=VerificationStatus.UNVERIFIED.value,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # ------------------------------------------------------------- storefront ----
    #
    # The shop's public identity, kept separate from the columns above, which describe the
    # operating business (currency, timezone, address, banks). The separation is not cosmetic:
    # a cashier posting a sale needs `sales:create`, and in the old shape the same person could
    # hold `business:manage` and rename the shop or swap its phone number out from under the
    # owner. Everything here is written only through `/storefront`, which refuses non-owners.
    #
    # `description` still lives above, because it predates this split and is already returned by
    # `BusinessOut`; `StorefrontOut` exposes it too rather than duplicating the column.
    logo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cover_image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    tagline: Mapped[str | None] = mapped_column(String(160), nullable=True)
    announcement: Mapped[str | None] = mapped_column(String(240), nullable=True)
    is_discoverable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    social_links: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    contact_whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Who last changed the public face of the shop, and when. The audit trail records the
    # change; this is the cheap in-row answer for "did my partner just edit the storefront?".
    storefront_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    storefront_updated_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    branches: Mapped[list["Branch"]] = relationship(
        back_populates="business",
        cascade="all, delete-orphan",
    )
    roles: Mapped[list["Role"]] = relationship(
        back_populates="business",
        cascade="all, delete-orphan",
    )
    memberships: Mapped[list["BusinessMembership"]] = relationship(
        back_populates="business",
        cascade="all, delete-orphan",
    )
    invitations: Mapped[list["Invitation"]] = relationship(
        back_populates="business",
        cascade="all, delete-orphan",
    )


class Branch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "branches"

    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_headquarters: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), default="NG", nullable=False)
    state: Mapped[str | None] = mapped_column(String(60), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    operating_hours: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    business: Mapped[Business] = relationship(back_populates="branches")


class Role(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("business_id", "name", name="uq_roles_business_name"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    permissions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    business: Mapped[Business] = relationship(back_populates="roles")


class BusinessMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_memberships"
    __table_args__ = (
        UniqueConstraint("business_id", "user_id", name="uq_membership_business_user"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    branch_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )
    role_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_owner: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    business: Mapped[Business] = relationship(back_populates="memberships")
    role: Mapped[Role] = relationship()


class InvitationStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    REVOKED = "revoked"


class Invitation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An offer to join a business, addressed to an email address or a phone number.

    The invitation is a *claim*, not an identity: it says "whoever verifies this contact may
    join with this role". Nothing here trusts the token alone to create a membership —
    acceptance always runs through a signed-in user whose own verified contact matches the
    row, so a leaked invite link cannot enrol someone who is not that person.

    Only the SHA-256 of the token is stored, for the same reason passwords are: the column is
    read by the accept path and by nobody who should be able to reconstruct the link. The raw
    token leaves the server once, in the create response, where the deployment either hands it
    to the owner to share or passes it to the SMS sender.

    `permissions` is a snapshot of the role as it was when the owner sent the invite, which is
    what the invitee is asked to agree to. If the role changes afterwards the accept path
    re-reads the role and the audit row records the permissions actually granted — the snapshot
    is disclosure, not the authority.
    """

    __tablename__ = "invitations"
    __table_args__ = (
        # A token is single-use across the whole table, not merely within a business.
        UniqueConstraint("token_hash", name="uq_invitations_token"),
        # One live invitation per contact per business, enforced in the database rather than
        # by a read-then-insert race: tapping "invite" twice must not double-book the seat.
        Index(
            "uq_invitations_pending_email",
            "business_id",
            "invitee_email",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index(
            "uq_invitations_pending_phone",
            "business_id",
            "invitee_phone",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index("ix_invitations_business_status", "business_id", "status"),
        # The invitee-side lookup: "what is pending for this verified contact?"
        Index("ix_invitations_email_pending", "invitee_email", "status"),
        Index("ix_invitations_phone_pending", "invitee_phone", "status"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("businesses.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    inviter_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    # SET NULL, not RESTRICT: deleting a role must not be blocked by an outstanding invite, and
    # must not silently hand the invitee a different role. A null role_id therefore makes the
    # invitation unacceptable, and `accept_invitation` says so rather than guessing.
    role_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("roles.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    invitee_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    invitee_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Which stall the person will be confined to. Optional, but honoured on accept: an
    # invitation that dropped it would enrol every invited employee business-wide, undoing the
    # branch confinement the rest of the API enforces.
    branch_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    permissions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(12), default=InvitationStatus.PENDING.value, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    business: Mapped[Business] = relationship(back_populates="invitations")
    # No relationship to `User` here on purpose: the businesses models module does not import
    # the auth models today, and eager relationships would be the first thing loaded on every
    # business read. The service joins `users` explicitly where it needs a name.
