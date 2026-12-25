"""Request/response shapes for the billing and entitlement endpoints.

Note what is **absent**: no schema accepts an entitlement, a tier, an
`is_admin` flag or a "payment succeeded" boolean. Those are computed or
signature-verified server-side, so there is no field for a client to tamper with.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class PlanCreate(BaseModel):
    key: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    billing_interval: Literal["none", "month", "year"] = "month"
    price_minor_units: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_default: bool = False
    features: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("features")
    @classmethod
    def _clean(cls, value: list[str]) -> list[str]:
        out = []
        for item in value:
            token = item.strip().lower()
            if not token or len(token) > 80 or " " in token:
                raise ValueError("Feature keys are single lowercase tokens, e.g. reports:export")
            out.append(token)
        return list(dict.fromkeys(out))


class CheckoutRequest(BaseModel):
    plan_key: str = Field(..., min_length=2, max_length=64)
    # Optional rail choice (paystack | stripe | interswitch | local_dev).
    # Omitted = server precedence. An unconfigured named rail answers 503.
    provider: Literal["paystack", "stripe", "interswitch", "local_dev"] | None = None
    # Which client surface is buying. Store policy keys off this: digital
    # goods on android/ios must use Play Billing / Apple IAP (US
    # storefronts have court-ordered alternatives); web uses the external
    # gateway. See docs/STORE_POLICIES_AGE_PAYMENTS.md.
    channel: Literal["web", "android", "ios"] = "web"


class StoreVerifyRequest(BaseModel):
    """A store purchase credential to verify server-side. The credential
    alone grants nothing — it is checked with the store's server API and
    only then applied through the verified-event path."""

    plan_key: str = Field(..., min_length=2, max_length=64)
    credential: str = Field(..., min_length=8, max_length=4096)


class OverrideCreate(BaseModel):
    user_id: str = Field(..., min_length=8, max_length=36)
    effect: Literal["grant_full", "deny_all"]
    reason: str = Field(..., min_length=5, max_length=300)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class PaymentWebhookIn(BaseModel):
    """Body of a provider callback. Signature arrives in the header."""

    event: Literal["checkout.completed", "subscription.renewed", "subscription.canceled"]
    reference: str = Field(..., min_length=4, max_length=190)
    user_id: str = Field(..., min_length=8, max_length=36)
    event_id: str | None = Field(default=None, max_length=190)
    external_reference: str | None = Field(default=None, max_length=190)


class PlanOut(BaseModel):
    key: str
    name: str
    description: str | None
    billing_interval: str
    price_minor_units: int | None
    currency: str | None
    is_default: bool
    features: list[str]


class EntitlementView(BaseModel):
    access_tier: Literal["full", "limited"]
    features: list[str]
    source: str
    reasons: list[str]
    plan: str | None = None
    period_end: datetime | None = None


class OverrideOut(BaseModel):
    id: str
    user_id: str
    effect: str
    reason: str
    expires_at: datetime | None
    is_active: bool
    created_by: str | None


class AuditEntry(BaseModel):
    id: str
    event: str
    tier: str | None
    detail: dict[str, Any] | None
    actor_id: str | None
    created_at: datetime
