from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.businesses.models import OperatingType, VerificationStatus


class BusinessCreate(BaseModel):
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


# Columns the backend derives from real events: hiring someone sets
# has_employees/employees_have_phones (staff.py:305-308) and creating a branch sets
# has_multiple_branches (service.py:162-163). They were also writable here, so a client
# could erase what the server had observed — hire a cashier, add a branch, then PATCH all
# three false and the business keeps the staff and the branch while reporting neither.
# Nothing recomputes them on read, so the wrong value stayed. They remain accepted on
# create, where they are the owner's declared onboarding intent.
DERIVED_SIGNAL_FIELDS = ("has_employees", "employees_have_phones", "has_multiple_branches")


class BusinessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    category: str | None = Field(default=None, min_length=2, max_length=80)
    operating_type: OperatingType | None = None
    description: str | None = Field(default=None, max_length=1000)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    timezone: str | None = Field(default=None, min_length=3, max_length=40)
    state: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    operating_hours: dict[str, Any] | None = None
    bank_names: list[str] | None = None
    has_employees: bool | None = None
    employees_have_phones: bool | None = None
    has_multiple_branches: bool | None = None
    uses_existing_software: bool | None = None
    existing_software_name: str | None = Field(default=None, max_length=120)

    @model_validator(mode="before")
    @classmethod
    def _reject_derived_signals(cls, data):
        # Refusing beats ignoring: ignoring keeps the data honest but leaves the client
        # believing its write landed, which is how this class of drift goes unnoticed.
        # A 422 naming the columns and the events that set them is the cheaper surprise.
        if isinstance(data, dict):
            present = [field for field in DERIVED_SIGNAL_FIELDS if field in data]
            if present:
                raise ValueError(
                    "Derived by the server from real events, not settable here: "
                    + ", ".join(present)
                    + ". Hire an employee or create a branch instead; these are accepted "
                    "when the business is created."
                )
        return data


class BranchCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    state: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=20)
    operating_hours: dict[str, Any] | None = None


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class BusinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    seller_code: str
    name: str
    category: str
    operating_type: str
    description: str | None
    country_code: str
    state: str | None
    city: str | None
    address: str | None
    phone: str | None
    email: str | None
    operating_hours: dict[str, Any] | None
    bank_names: list[str] | None
    has_employees: bool
    employees_have_phones: bool | None
    has_multiple_branches: bool
    uses_existing_software: bool | None
    existing_software_name: str | None
    currency: str
    timezone: str
    verification_status: VerificationStatus
    is_active: bool
    created_at: datetime


class OnboardingStatusOut(BaseModel):
    business_id: str
    completed_steps: list[str]
    remaining_steps: list[str]
    completion_percentage: int


# ------------------------------------------------------- employees / roles ----
#
# The write models are deliberately small. There is no `is_owner` and no `permissions` on an
# employee payload: ownership is a column only `create_business()` sets, and an employee's
# permissions always come from the role they hold, so the API cannot express "a person with
# these bespoke rights". If either were accepted here, the staff list would stop being a
# truthful answer to "what can this person do?".


class EmployeeOut(BaseModel):
    membership_id: str
    user_id: str
    full_name: str | None
    phone: str | None
    email: str | None
    role_id: str
    role_name: str | None
    role_is_system: bool
    permissions: list[str]
    branch_id: str | None
    branch_name: str | None
    is_owner: bool
    is_active: bool
    # Employment and account status are separate facts: a resigned cashier and a cashier
    # whose login we suspended are different rows in the audit trail.
    account_active: bool
    phone_verified: bool
    joined_at: datetime


class EmployeeCreate(BaseModel):
    """Add an existing account to the business.

    Phone is matched after normalisation, so the owner can paste "0803 123 4567" and reach
    the account that registered as "+238031234567".
    """

    role_id: str
    phone: str | None = Field(default=None, min_length=7, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    branch_id: str | None = None


class EmployeeUpdate(BaseModel):
    role_id: str | None = None
    branch_id: str | None = None
    is_active: bool | None = None


class EmployeeDeactivateRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class RoleOut(BaseModel):
    id: str
    name: str
    permissions: list[str]
    is_system: bool
    employee_count: int
    ever_held_by: int
    # Mirrors `is_system` from the client's point of view: the app uses this to grey out the
    # edit control rather than letting the owner hit a 409 after filling in the form.
    editable: bool
    created_at: datetime


class RoleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    permissions: list[str] = Field(default_factory=list, max_length=64)


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    permissions: list[str] | None = Field(default=None, max_length=64)
