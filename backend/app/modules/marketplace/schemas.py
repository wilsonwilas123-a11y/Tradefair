from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PriceTierIn(_Strict):
    min_quantity: Decimal = Field(..., gt=0, max_digits=14, decimal_places=3)
    unit_price_minor: int = Field(..., gt=0)


class ListingUpsert(_Strict):
    description: str | None = Field(default=None, max_length=2000)
    min_order_quantity: Decimal = Field(default=Decimal("1"), gt=0, max_digits=14, decimal_places=3)
    image_urls: list[str] = Field(default_factory=list, max_length=6)
    is_published: bool = True
    price_tiers: list[PriceTierIn] = Field(default_factory=list, max_length=10)

    @field_validator("image_urls")
    @classmethod
    def _https_only(cls, urls: list[str]) -> list[str]:
        for url in urls:
            if not url.startswith("https://") or len(url) > 512:
                raise ValueError("Image links must be https URLs of at most 512 characters.")
        return urls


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
