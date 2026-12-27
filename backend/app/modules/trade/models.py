"""The money spine: catalogue, stock, sales, expenses, payables.

Design rules this file encodes, all of them from the product brief:

**Money is an integer in minor units.** Nigerian naira is stored as kobo, so
100000 means ₦1,000. No floats anywhere near a financial column: 0.1 + 0.2 style
drift in a trader's books is not a rounding error, it is a lost sale. Columns are
`BigInteger` because ₦21.47m is the int32 ceiling in kobo and a wholesale
distributor passes that in a month.

**Amounts are never overwritten.** There is no UPDATE path in this schema's API
surface for a sale line, a payment, or a stock movement. A mistake is corrected by
appending the opposite: a refund is a negative payment row linked to the original,
a voided sale restores stock with a new movement. The original row stays, which is
the only way the `audit_events` trail means anything later.

**Stock on hand is derived, not stored.** `Product` has no `quantity` column; the
answer is the sum of `stock_movements.quantity` for a product and branch. A cached
column would be a second source of truth to drift out of step with the movements
that caused it, and drift in a stock count is exactly what the trader is paying us
to avoid.

**Every row is tenant-scoped by `business_id`.** Including the child rows
(`sale_items` reaches its business through the sale, but `stock_movements` carries
it directly) so a scoped query never has to trust a join to keep two businesses
apart.

Target schema once Phase A moves tables: `biz`. Kept in `public` for now, like
every existing table.
"""

from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.core.time import utc_now


# ---------------------------------------------------------------- enums ----


class MovementKind(str, Enum):
    """Why stock changed. The sign of the movement is fixed by the kind.

    `adjustment` is the only kind that may point either way (a stock count that
    finds 2 bags missing and a delivery that arrived short are both adjustments),
    so it is the kind that requires a reason and is always audited.
    """

    PURCHASE_IN = "purchase_in"      # goods received from a supplier
    SALE_OUT = "sale_out"            # goods left on a sale
    RETURN_IN = "return_in"          # customer returned goods
    TRANSFER_IN = "transfer_in"      # branch transfer arriving
    TRANSFER_OUT = "transfer_out"    # branch transfer leaving
    ADJUSTMENT = "adjustment"        # stock count / damage / loss
    VOID_REVERSAL = "void_reversal"  # stock restored because a sale was voided

    @property
    def is_inbound(self) -> bool:
        return self in (
            MovementKind.PURCHASE_IN,
            MovementKind.RETURN_IN,
            MovementKind.TRANSFER_IN,
            MovementKind.VOID_REVERSAL,
        )

    @property
    def is_outbound(self) -> bool:
        return self in (MovementKind.SALE_OUT, MovementKind.TRANSFER_OUT)


class PaymentMethod(str, Enum):
    CASH = "cash"
    TRANSFER = "transfer"
    CARD = "card"
    VOUCHER = "voucher"
    OTHER = "other"


class SaleStatus(str, Enum):
    UNPAID = "unpaid"
    PARTIAL = "partial"
    SETTLED = "settled"
    VOIDED = "voided"


class BillStatus(str, Enum):
    UNPAID = "unpaid"
    PARTIAL = "partial"
    PAID = "paid"
    VOIDED = "voided"


class RecordStatus(str, Enum):
    RECORDED = "recorded"
    VOIDED = "voided"


# ----------------------------------------------------- counterparties ------


class Customer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A person or business this trader sells to (CRM record)."""

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("business_id", "phone", name="uq_customers_business_phone"),
        UniqueConstraint("business_id", "client_reference", name="uq_customers_business_client_ref"),
        Index("ix_customers_business_name", "business_id", "name"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Offline-sync Stage 6b: the creating device's op id; unique per business
    # so an outbox replay answers 409-with-this-id instead of double-creating.
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Supplier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Someone this trader buys from. Bills and payables hang off this."""

    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("business_id", "phone", name="uq_suppliers_business_phone"),
        UniqueConstraint("business_id", "client_reference", name="uq_suppliers_business_client_ref"),
        Index("ix_suppliers_business_name", "business_id", "name"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


# ------------------------------------------------------------- catalogue ---


class Product(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A sellable item or service.

    `track_stock=False` is how a service (a delivery fee, a repair) is represented:
    it can appear on a sale but never generates a stock movement, and its on-hand
    is reported as `null` rather than as zero.

    `avg_cost_minor` is the weighted-average cost, recomputed when goods arrive.
    It is a *derived convenience column*, not a source of truth: it is always
    rewritten from the movement that changed it, and COGS uses the per-line
    snapshot on `SaleItem.unit_cost_minor` so a later delivery cannot silently
    re-price a sale that already happened.
    """

    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("business_id", "sku", name="uq_products_business_sku"),
        UniqueConstraint("business_id", "client_reference", name="uq_products_business_client_ref"),
        Index("ix_products_business_active_name", "business_id", "is_active", "name"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(60), nullable=True)
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    unit: Mapped[str] = mapped_column(String(16), default="pc", nullable=False)
    track_stock: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    sale_price_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cost_price_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    avg_cost_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    reorder_level: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StockMovement(UUIDPrimaryKeyMixin, Base):
    """Append-only ledger of every quantity that entered or left a branch.

    `quantity` is signed: positive inbound, negative outbound. There is no
    UPDATE or DELETE path for these rows anywhere in the API — a corrected count
    is another movement, which is why `reference_type`/`reference_id` exist: they
    tie a movement back to the sale or bill that caused it so a void can reverse
    exactly the right quantities.
    """

    __tablename__ = "stock_movements"
    __table_args__ = (
        Index("ix_stock_movements_product_branch", "product_id", "branch_id", "occurred_at"),
        Index("ix_stock_movements_business_occurred", "business_id", "occurred_at"),
        Index("ix_stock_movements_business_client_ref", "business_id", "client_reference"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("products.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    branch_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("branches.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_cost_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reference_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # When the goods physically moved (a delivery recorded yesterday evening is
    # entered this morning); `created_at` is when the row was written.
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    # Set when the movement reverses another one (void, count correction).
    reverses_movement_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("stock_movements.id", ondelete="SET NULL"), nullable=True
    )
    # Offline-sync Stage 6b: the creating device's op id for manual receives /
    # adjustments. Indexed, not unique: one receive writes one movement per
    # line under a single reference, so dedup is check-then-write in the
    # service (the outbox replays serially; refs are per-op device UUIDs, so
    # two devices cannot mint the same one). NULL on sale/bill movements.
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)


# --------------------------------------------------------------- sales -----


class Sale(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One invoice. Amounts are fixed at creation; corrections are void + re-issue.

    `receipt_number` is the human-facing identifier the trader quotes on a paper
    slip or a WhatsApp message, unique per business and generated in a retry loop
    (see `service._next_receipt_number`). `client_reference` is the mobile app's
    own id for the sale: a retried upload after a network drop hits the unique
    constraint and is reported as a conflict instead of double-counting a sale —
    the property offline sync will depend on.
    """

    __tablename__ = "sales"
    __table_args__ = (
        UniqueConstraint("business_id", "receipt_number", name="uq_sales_business_receipt"),
        UniqueConstraint("business_id", "client_reference", name="uq_sales_business_client_ref"),
        Index("ix_sales_business_occurred", "business_id", "occurred_at"),
        Index("ix_sales_business_status", "business_id", "status"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    branch_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("branches.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    customer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("customers.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    receipt_number: Mapped[str] = mapped_column(String(30), nullable=False)
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status: Mapped[str] = mapped_column(
        String(12), default=SaleStatus.UNPAID.value, nullable=False
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_minor: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    voided_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    items: Mapped[list["SaleItem"]] = relationship(
        back_populates="sale", cascade="all, delete-orphan"
    )
    payments: Mapped[list["SalePayment"]] = relationship(
        back_populates="sale", cascade="all, delete-orphan"
    )
    # Eager-loaded by the service (`selectinload`): an async session cannot lazily
    # fetch during serialization, so every read path that returns a sale loads these.
    customer: Mapped["Customer | None"] = relationship(lazy="selectin")


class SaleItem(UUIDPrimaryKeyMixin, Base):
    """A line on an invoice, with the price and cost snapshotted at that moment.

    The snapshots are the point: a product's price changing next week must not
    rewrite what a customer was charged yesterday, and gross profit must be
    computable for a period after the cost of the goods has moved.
    """

    __tablename__ = "sale_items"
    __table_args__ = (Index("ix_sale_items_sale", "sale_id"),)

    sale_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sales.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("products.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    description: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    line_total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit_cost_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    track_stock: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    sale: Mapped[Sale] = relationship(back_populates="items")


class SalePayment(UUIDPrimaryKeyMixin, Base):
    """Money actually received against an invoice. Signed, append-only.

    `amount_minor` may be negative: that is a refund, and it is linked back to the
    payment it reverses rather than replacing it. Cash received (`paid_at`) is what
    drives the cash-flow figure, which is deliberately not the same number as
    revenue.
    """

    __tablename__ = "sale_payments"
    __table_args__ = (Index("ix_sale_payments_sale", "sale_id"),)

    sale_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sales.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    method: Mapped[str] = mapped_column(String(12), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    paid_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reverses_payment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sale_payments.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    sale: Mapped[Sale] = relationship(back_populates="payments")


# ------------------------------------------------------------- expenses ----


class Expense(UUIDPrimaryKeyMixin, Base):
    """Money spent or owed for something that is not stock.

    `incurred_at` is when the cost happened (accrual) and `paid_at` is when cash
    left (nullable). Keeping both is what lets the dashboard say "this month's
    expenses were ₦480,000 but you only paid ₦300,000 of it" instead of conflating
    the two.
    """

    __tablename__ = "expenses"
    __table_args__ = (
        UniqueConstraint("business_id", "client_reference", name="uq_expenses_business_client_ref"),
        Index("ix_expenses_business_incurred", "business_id", "incurred_at"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    branch_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    method: Mapped[str] = mapped_column(String(12), nullable=False)
    incurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supplier_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(12), default=RecordStatus.RECORDED.value, nullable=False
    )
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    voided_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


# ------------------------------------------------------ payables (bills) ---


class SupplierBill(UUIDPrimaryKeyMixin, Base):
    """Goods bought on credit: the payable side of the books."""

    __tablename__ = "supplier_bills"
    __table_args__ = (
        UniqueConstraint("business_id", "bill_number", name="uq_bills_business_number"),
        UniqueConstraint("business_id", "client_reference", name="uq_bills_business_client_ref"),
        Index("ix_bills_business_bill_date", "business_id", "bill_date"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    supplier_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("suppliers.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    bill_number: Mapped[str] = mapped_column(String(30), nullable=False)
    client_reference: Mapped[str | None] = mapped_column(String(60), nullable=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    bill_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(12), default=BillStatus.UNPAID.value, nullable=False
    )
    # Stock that arrived with this bill, so paying it can be reconciled with the
    # movements already recorded against the products.
    received_into_stock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    voided_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    payments: Mapped[list["BillPayment"]] = relationship(
        back_populates="bill", cascade="all, delete-orphan"
    )


class BillPayment(UUIDPrimaryKeyMixin, Base):
    """Money actually paid to a supplier. Signed, append-only, mirrors SalePayment."""

    __tablename__ = "bill_payments"
    __table_args__ = (Index("ix_bill_payments_bill", "bill_id"),)

    bill_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("supplier_bills.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    method: Mapped[str] = mapped_column(String(12), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    paid_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reverses_payment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("bill_payments.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    bill: Mapped[SupplierBill] = relationship(back_populates="payments")


# ----------------------------------------------------------- audit trail ---


class AuditEvent(UUIDPrimaryKeyMixin, Base):
    """Who changed which financial record, why, and what the effect was.

    Closes the general half of audit gap G6 (the eligibility half already lives in
    `eligibility_audit_logs`). Written by the service layer on every mutation that
    moves money or stock: create, void, refund, adjustment, payment reversal.

    `actor_label` is a snapshot of the acting user's email/name at the time, so the
    trail still reads correctly after that account is deleted — a trail that
    foreign-keys away into nothing is not an audit log.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_business_created", "business_id", "created_at"),
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
    )

    business_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    entity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
