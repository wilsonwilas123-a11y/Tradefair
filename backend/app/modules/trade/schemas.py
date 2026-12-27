"""Request and response shapes for the trade endpoints.

Two things are deliberately impossible here:

* **A client cannot state a total.** `SaleCreate` carries lines with quantities and
  unit prices; subtotal, discount total, balance and status are computed by the
  service. A `total_minor` field would be an invitation to book a sale that does not
  match its own lines.
* **There is no update route for money.** No schema exists for editing a sale line, a
  payment or a stock movement, because the endpoints that would consume them do not
  exist. Prices and catalogue attributes are editable; transactions are not.

Money is always integer minor units (kobo for NGN) with the `Minor` suffix, so a
mistake between naira and kobo is visible in the field name rather than in the
ledger.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    """Reject unknown fields on writes.

    A silently dropped `total_minor` is worse than a 422: the caller believes they
    sent it. FastAPI's default ignore-behaviour is a foot-gun on money endpoints.
    """

    model_config = ConfigDict(extra="forbid")


# ----------------------------------------------------- counterparties ------


class CustomerCreate(_Strict):
    name: str = Field(..., min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=2000)
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class CustomerUpdate(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class SupplierCreate(_Strict):
    name: str = Field(..., min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    contact_name: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=2000)
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class SupplierUpdate(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    contact_name: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    note: str | None = None
    client_reference: str | None = None
    is_active: bool
    created_at: datetime


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    phone: str | None = None
    email: str | None = None
    contact_name: str | None = None
    category: str | None = None
    note: str | None = None
    client_reference: str | None = None
    is_active: bool
    created_at: datetime


# ----------------------------------------------------------- catalogue -----


class ProductCreate(_Strict):
    name: str = Field(..., min_length=1, max_length=160)
    sku: str | None = Field(default=None, max_length=60)
    barcode: str | None = Field(default=None, max_length=64)
    category: str | None = Field(default=None, max_length=80)
    unit: str = Field(default="pc", min_length=1, max_length=16)
    track_stock: bool = True
    sale_price_minor: int | None = Field(default=None, ge=0)
    cost_price_minor: int | None = Field(default=None, ge=0)
    reorder_level: float | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=2000)
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class ProductUpdate(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    sku: str | None = Field(default=None, max_length=60)
    barcode: str | None = Field(default=None, max_length=64)
    category: str | None = Field(default=None, max_length=80)
    unit: str | None = Field(default=None, min_length=1, max_length=16)
    track_stock: bool | None = None
    sale_price_minor: int | None = Field(default=None, ge=0)
    cost_price_minor: int | None = Field(default=None, ge=0)
    reorder_level: float | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class StockReceiveLine(_Strict):
    product_id: str = Field(..., min_length=8, max_length=36)
    quantity: float = Field(..., gt=0)
    unit_price_minor: int | None = Field(default=None, ge=0)


class StockReceive(_Strict):
    lines: list[StockReceiveLine] = Field(..., min_length=1, max_length=200)
    branch_id: str | None = Field(default=None, max_length=36)
    note: str | None = Field(default=None, max_length=255)
    occurred_at: str | None = Field(default=None, max_length=40)
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class StockAdjust(_Strict):
    product_id: str = Field(..., min_length=8, max_length=36)
    quantity: float | None = None
    counted_quantity: float | None = None
    reason: str = Field(..., min_length=3, max_length=255)
    branch_id: str | None = Field(default=None, max_length=36)
    occurred_at: str | None = Field(default=None, max_length=40)
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class ProductOut(BaseModel):
    """`on_hand` is derived from stock movements on every read, never stored."""

    id: str
    name: str
    sku: str | None = None
    barcode: str | None = None
    category: str | None = None
    unit: str
    track_stock: bool
    sale_price_minor: int | None = None
    cost_price_minor: int | None = None
    avg_cost_minor: int | None = None
    reorder_level: float | None = None
    on_hand: float | None = None
    note: str | None = None
    client_reference: str | None = None
    is_active: bool
    created_at: datetime


class MovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    product_id: str
    branch_id: str
    kind: str
    quantity: float
    unit_cost_minor: int | None = None
    reference_type: str | None = None
    reference_id: str | None = None
    client_reference: str | None = None
    note: str | None = None
    actor_id: str | None = None
    occurred_at: datetime


# --------------------------------------------------------------- sales -----


class SaleLine(_Strict):
    product_id: str = Field(..., min_length=8, max_length=36)
    quantity: float = Field(..., gt=0)
    # Omitted means "use the product's current price", resolved by the service.
    unit_price_minor: int | None = Field(default=None, ge=0)


class SalePaymentCreate(_Strict):
    amount_minor: int = Field(..., gt=0)
    method: Literal["cash", "transfer", "card", "voucher", "other"] = "cash"
    paid_at: str | None = Field(default=None, max_length=40)
    reference: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=255)


class SalePaymentInSale(SalePaymentCreate):
    pass


class SaleCreate(_Strict):
    lines: list[SaleLine] = Field(..., min_length=1, max_length=200)
    branch_id: str | None = Field(default=None, max_length=36)
    customer_id: str | None = Field(default=None, max_length=36)
    discount_minor: int = Field(default=0, ge=0)
    notes: str | None = Field(default=None, max_length=255)
    occurred_at: str | None = Field(default=None, max_length=40)
    # The app's own id for this basket, so a retried upload cannot create a second
    # invoice. Max length matches the column.
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)
    payments: list[SalePaymentInSale] = Field(default_factory=list, max_length=20)


class SaleRefundCreate(_Strict):
    amount_minor: int = Field(..., gt=0)
    reason: str = Field(..., min_length=3, max_length=255)
    paid_at: str | None = Field(default=None, max_length=40)
    reference: str | None = Field(default=None, max_length=80)


class SaleVoid(_Strict):
    reason: str = Field(..., min_length=3, max_length=255)
    # Only one answer is accepted when money has been received: reversing it. A
    # "keep it as credit" option would leave cash recorded against a cancelled
    # invoice, which is the sort of book that cannot be reconciled later.
    payment_handling: Literal["issue_refund"] | None = None


class ExpenseCreate(_Strict):
    category: str = Field(..., min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=255)
    amount_minor: int = Field(..., gt=0)
    method: Literal["cash", "transfer", "card", "voucher", "other"] = "cash"
    incurred_at: str | None = Field(default=None, max_length=40)
    paid: bool = True
    supplier_id: str | None = Field(default=None, max_length=36)
    branch_id: str | None = Field(default=None, max_length=36)
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class ExpensePay(_Strict):
    paid_at: str | None = Field(default=None, max_length=40)
    method: Literal["cash", "transfer", "card", "voucher", "other"] | None = None


class ExpenseVoid(_Strict):
    reason: str = Field(..., min_length=3, max_length=255)


class BillLine(_Strict):
    product_id: str = Field(..., min_length=8, max_length=36)
    quantity: float = Field(..., gt=0)
    unit_price_minor: int = Field(..., ge=0)


class BillCreate(_Strict):
    supplier_id: str = Field(..., min_length=8, max_length=36)
    amount_minor: int = Field(..., gt=0)
    description: str | None = Field(default=None, max_length=255)
    bill_date: str | None = Field(default=None, max_length=40)
    due_date: str | None = Field(default=None, max_length=40)
    receive_into_stock: bool = False
    lines: list[BillLine] = Field(default_factory=list, max_length=200)
    branch_id: str | None = Field(default=None, max_length=36)
    amount_paid_now_minor: int = Field(default=0, ge=0)
    method: Literal["cash", "transfer", "card", "voucher", "other"] = "transfer"
    client_reference: str | None = Field(default=None, min_length=1, max_length=60)


class BillPay(_Strict):
    amount_minor: int = Field(..., gt=0)
    method: Literal["cash", "transfer", "card", "voucher", "other"] = "transfer"
    paid_at: str | None = Field(default=None, max_length=40)
    reference: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=255)


class BillVoid(_Strict):
    reason: str = Field(..., min_length=3, max_length=255)
    payment_handling: Literal["issue_refund"] | None = None


class SaleItemOut(BaseModel):
    id: str
    product_id: str
    description: str
    quantity: float
    unit_price_minor: int
    line_total_minor: int
    unit_cost_minor: int | None = None
    track_stock: bool


class SalePaymentOut(BaseModel):
    id: str
    amount_minor: int
    method: str
    paid_at: datetime
    reference: str | None = None
    note: str | None = None
    reverses_payment_id: str | None = None


class SaleOut(BaseModel):
    id: str
    receipt_number: str
    client_reference: str | None = None
    branch_id: str
    customer_id: str | None = None
    customer_name: str | None = None
    status: str
    currency: str
    subtotal_minor: int
    discount_minor: int
    total_minor: int
    received_minor: int
    balance_minor: int
    notes: str | None = None
    occurred_at: datetime
    created_at: datetime
    voided_at: datetime | None = None
    void_reason: str | None = None
    # Who recorded it. `created_by` is a column on the row, so this costs no join; the id is
    # resolved against GET /employees rather than denormalising a name that could go stale.
    created_by: str | None = None
    items: list[SaleItemOut] = Field(default_factory=list)
    payments: list[SalePaymentOut] = Field(default_factory=list)


class ExpenseOut(BaseModel):
    id: str
    category: str
    description: str | None = None
    amount_minor: int
    currency: str
    method: str
    incurred_at: datetime
    paid_at: datetime | None = None
    is_paid: bool
    supplier_id: str | None = None
    branch_id: str | None = None
    status: str
    void_reason: str | None = None
    created_by: str | None = None
    created_at: datetime


class BillPaymentOut(BaseModel):
    id: str
    amount_minor: int
    method: str
    paid_at: datetime
    reference: str | None = None
    reverses_payment_id: str | None = None


class BillOut(BaseModel):
    id: str
    bill_number: str
    supplier_id: str
    description: str | None = None
    amount_minor: int
    currency: str
    paid_minor: int
    balance_minor: int
    status: str
    bill_date: datetime
    due_date: datetime | None = None
    received_into_stock: bool
    void_reason: str | None = None
    created_by: str | None = None
    created_at: datetime
    payments: list[BillPaymentOut] = Field(default_factory=list)


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    entity_type: str
    entity_id: str
    action: str
    reason: str | None = None
    actor_id: str | None = None
    actor_label: str | None = None
    detail: dict[str, Any] | None = None
    created_at: datetime


class SyncMovementOut(BaseModel):
    """A stock movement as the sync feed carries it.

    `MovementOut` is the movements-page shape; the feed additionally
    publishes `created_at` — the instant the server learned of the
    movement — because that, not `occurred_at`, is the order the
    device must apply changes in.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str
    product_id: str
    branch_id: str
    kind: str
    quantity: float
    unit_cost_minor: int | None = None
    reference_type: str | None = None
    reference_id: str | None = None
    client_reference: str | None = None
    note: str | None = None
    actor_id: str | None = None
    occurred_at: datetime
    created_at: datetime


class SyncChangesOut(BaseModel):
    """One page of `GET /sync/changes` (offline-sync Stage 6).

    `next_cursor` is opaque: store it verbatim and hand it back next
    time. `has_more` means at least one stream filled its page —
    keep pulling until it is false.
    """

    audit_events: list[AuditEventOut]
    stock_movements: list[SyncMovementOut]
    next_cursor: str
    has_more: bool


class DashboardOut(BaseModel):
    """The whole summary, because every field on it is a different question.

    The naming makes the accrual/cash split explicit; a client that renders
    `revenue_minor` next to `cash_received_minor` cannot accidentally present one as
    the other.
    """

    business_id: str
    currency: str
    period: dict[str, str]
    revenue_minor: int
    invoiced_gross_minor: int
    discounts_minor: int
    cogs_minor: int
    uncosted_sale_lines: int
    gross_profit_minor: int
    expenses_minor: int
    net_profit_minor: int
    cash_received_minor: int
    cash_paid_out_minor: int
    cash_flow_minor: int
    receivables_minor: int
    payables_minor: int
    sales_count: int
    units_sold: float
    average_sale_minor: int
    top_products: list[dict[str, Any]] = Field(default_factory=list)
    products_below_reorder: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: str
