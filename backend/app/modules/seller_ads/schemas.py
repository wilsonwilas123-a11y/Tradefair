"""Request/response shapes for seller ad campaigns."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SellerAdCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=120)
    body: str = Field(..., min_length=1, max_length=500)
    image_url: str | None = Field(default=None, max_length=512)
    link_url: str | None = Field(default=None, max_length=512)
    days: int = Field(..., ge=1, le=90)


class SellerAdStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "paused"]


class SellerAdPurchaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["paystack", "stripe", "interswitch", "local_dev"] | None = None


class SellerAdOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    business_id: str
    title: str
    body: str
    image_url: str | None = None
    link_url: str | None = None
    daily_rate_minor: int
    days: int
    amount_minor: int
    # Effective status: a paid flight past ends_at reads "ended" even though
    # the stored status stays "active" (expiry is computed, never swept).
    status: str
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    impressions: int
    clicks: int
    created_at: datetime


class SellerAdFeedOut(BaseModel):
    """The public serving shape: creative + attribution, nothing operational."""

    id: str
    title: str
    body: str
    image_url: str | None = None
    link_url: str | None = None
    business_name: str
    seller_code: str
