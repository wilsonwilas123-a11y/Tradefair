from enum import Enum
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class OperatingType(str, Enum):
    RETAILER = "retailer"
    WHOLESALER = "wholesaler"
    BOTH = "both"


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

    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    timezone: Mapped[str] = mapped_column(String(40), default="Africa/Lagos", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(20),
        default=VerificationStatus.UNVERIFIED.value,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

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
