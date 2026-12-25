from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PriceTierIn(_Strict):
    min_quantity: Decimal = Field(..., gt=0, max_digits=14, decimal_places=3)
    unit_price_minor: int = Field(..., gt=0)


class ListingUpsert(_Strict):
    # No image links, deliberately (docs/IMAGE_UPLOAD_POLICY.md): a listing's
    # pictures are camera photos uploaded to POST /listings/{id}/photos and
    # served from our storage. Accepting external URLs let a seller hotlink
    # anyone's photo — including a competitor's or a supplier's — under their
    # own listing. `extra="forbid"` makes older clients that still send
    # `image_urls` fail loudly instead of silently losing their links.
    description: str | None = Field(default=None, max_length=2000)
    min_order_quantity: Decimal = Field(default=Decimal("1"), gt=0, max_digits=14, decimal_places=3)
    is_published: bool = True
    price_tiers: list[PriceTierIn] = Field(default_factory=list, max_length=10)


class OrderLineIn(_Strict):
    listing_id: str = Field(..., min_length=8, max_length=36)
    quantity: Decimal = Field(..., gt=0, max_digits=14, decimal_places=3)


class OrderCreate(_Strict):
    lines: list[OrderLineIn] = Field(..., min_length=1, max_length=50)
    note: str | None = Field(default=None, max_length=500)
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class OrderDecision(_Strict):
    note: str | None = Field(default=None, max_length=500)


class OrderComplete(_Strict):
    note: str | None = Field(default=None, max_length=500)
    # How the buyer paid, if they already have. Omit it to leave the invoice unpaid.
    paid_method: Literal["cash", "transfer", "card", "other"] | None = None


class OrderReject(_Strict):
    note: str = Field(..., min_length=3, max_length=500)


OrderStatusFilter = Literal["requested", "approved", "rejected", "cancelled", "shipped", "completed"]
