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


class SecurityEventOut(BaseModel):
    """A request the signing checker flagged. Admin-only surface; the app
    itself only ever sees the generic 401."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    reason: str
    method: str
    path: str
    user_id: str | None
    ip_address: str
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


class MazeBlockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_key: str
    subject_kind: str
    user_id: str | None
    trip_path: str
    trip_count: int
    escalated: bool
    created_at: datetime
    expires_at: datetime | None
    unblocked_at: datetime | None
