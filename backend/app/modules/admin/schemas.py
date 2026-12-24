from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class FeatureSwitchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    enabled: bool
    description: str
    updated_by: str | None
    updated_at: datetime


class FeatureSwitchUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


class AdminDashboardOut(BaseModel):
    users: int
    active_users: int
    businesses: int
    enabled_switches: int
    audit_events: int
    generated_at: datetime


class AdminAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    actor_id: str
    action: str
    entity_type: str
    entity_id: str | None
    detail: dict[str, Any]
    created_at: datetime


class AdminTwoFactorSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class AdminTwoFactorVerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class AdminTwoFactorChallengeOut(BaseModel):
    challenge: str
    expires_in: int
