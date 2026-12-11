from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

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
