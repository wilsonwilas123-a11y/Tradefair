"""Trade endpoints: catalogue, stock, sales, expenses, payables, reporting.

Every route hangs under `/businesses/{business_id}`, so `require_business_access` is
what resolves tenancy — an id belonging to another business returns 404, identical to one
that does not exist. The whole router additionally sits behind `require_full_access`,
which re-evaluates entitlements from the database on each request (see
`docs/ENTITLEMENTS.md`).

Permission keys come from `ALL_PERMISSIONS` in the businesses module, so an owner can give
a cashier `sales:create` while withholding `financials:read` and keep the dashboard shut.
Voiding an invoice is gated on `sales:delete` — that key predates this module, and since
deleting a financial record is never permitted, the key now means "may reverse a sale
under an audit trail".

Note what has no route: editing a sale, its lines, a payment or a stock movement. Those
operations do not exist here because they must not exist anywhere.
"""

from datetime import date, datetime
from typing import Literal
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    BusinessContext,
    get_current_user,
    require_business_access,
    require_workspace_access,
)
from app.core.motion_validator import require_motion_telemetry
from app.core.time import LAGOS_TZ
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.trade import catalogue, counterparties, dashboard, insights, ledger, reports, sales, sync
from app.modules.trade.dashboard import window_bounds
from app.modules.trade.models import AuditEvent, BillStatus, MovementKind, SaleStatus
from app.modules.trade.schemas import (
    AuditEventOut,
    BillCreate,
    BillOut,
    BillPay,
    BillVoid,
    CustomerCreate,
    CustomerOut,
    CustomerUpdate,
    DashboardOut,
    ExpenseCreate,
    ExpenseOut,
    ExpensePay,
    ExpenseVoid,
    MovementOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    SaleCreate,
    SaleOut,
    SalePaymentCreate,
    SaleRefundCreate,
    SaleVoid,
    StockAdjust,
    StockReceive,
    SyncChangesOut,
    SyncMovementOut,
    SupplierCreate,
    SupplierOut,
    SupplierUpdate,
)

router = APIRouter(
    prefix="/businesses/{business_id}",
    tags=["Trade"],
    dependencies=[Depends(require_workspace_access)],
)


def _payload(model) -> dict[str, Any]:
    """Services take plain dicts so one code path serves create and update."""
    return model.model_dump(exclude_unset=True)


# ----------------------------------------------------------- customers -----


@router.post("/customers", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
async def create_customer(
    payload: CustomerCreate,
    ctx: BusinessContext = Depends(require_business_access("customers:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CustomerOut:
    customer = await counterparties.create_customer(
        db, ctx.business.id, current_user, _payload(payload)
    )
    return CustomerOut.model_validate(customer)


@router.get("/customers", response_model=list[CustomerOut])
async def list_customers(
    search: str | None = Query(default=None, max_length=80),
    ctx: BusinessContext = Depends(require_business_access("customers:read")),
    db: AsyncSession = Depends(get_db),
) -> list[CustomerOut]:
    rows = await counterparties.list_customers(db, ctx.business.id, search=search)
    return [CustomerOut.model_validate(row) for row in rows]


@router.get("/customers/{customer_id}", response_model=CustomerOut)
async def get_customer(
    customer_id: str,
    ctx: BusinessContext = Depends(require_business_access("customers:read")),
    db: AsyncSession = Depends(get_db),
) -> CustomerOut:
    customer = await counterparties.get_customer(db, ctx.business.id, customer_id)
    return CustomerOut.model_validate(customer)


@router.patch("/customers/{customer_id}", response_model=CustomerOut)
async def update_customer(
    payload: CustomerUpdate,
    customer_id: str,
    ctx: BusinessContext = Depends(require_business_access("customers:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CustomerOut:
    customer = await counterparties.update_customer(
        db, ctx.business.id, customer_id, current_user, _payload(payload)
    )
    return CustomerOut.model_validate(customer)


@router.get("/customers/{customer_id}/balance")
async def customer_balance(
    customer_id: str,
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await counterparties.customer_balance(db, ctx.business.id, customer_id)


# ----------------------------------------------------------- suppliers -----


@router.post("/suppliers", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
async def create_supplier(
    payload: SupplierCreate,
    ctx: BusinessContext = Depends(require_business_access("suppliers:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SupplierOut:
    supplier = await counterparties.create_supplier(
        db, ctx.business.id, current_user, _payload(payload)
    )
    return SupplierOut.model_validate(supplier)


@router.get("/suppliers", response_model=list[SupplierOut])
async def list_suppliers(
    search: str | None = Query(default=None, max_length=80),
    ctx: BusinessContext = Depends(require_business_access("suppliers:read")),
    db: AsyncSession = Depends(get_db),
) -> list[SupplierOut]:
    rows = await counterparties.list_suppliers(db, ctx.business.id, search=search)
    return [SupplierOut.model_validate(row) for row in rows]


@router.patch("/suppliers/{supplier_id}", response_model=SupplierOut)
async def update_supplier(
    payload: SupplierUpdate,
    supplier_id: str,
    ctx: BusinessContext = Depends(require_business_access("suppliers:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SupplierOut:
    supplier = await counterparties.update_supplier(
        db, ctx.business.id, supplier_id, current_user, _payload(payload)
    )
    return SupplierOut.model_validate(supplier)


@router.get("/suppliers/{supplier_id}/payable")
async def supplier_payable(
    supplier_id: str,
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await counterparties.supplier_payable(db, ctx.business.id, supplier_id)


# ------------------------------------------------------------ products -----


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(
    payload: ProductCreate,
    ctx: BusinessContext = Depends(require_business_access("inventory:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await catalogue.create_product(
        db, ctx.business.id, current_user, payload.model_dump()
    )


@router.get("/products", response_model=list[ProductOut])
async def list_products(
    search: str | None = Query(default=None, max_length=80),
    branch_id: str | None = Query(default=None, max_length=36),
    include_inactive: bool = Query(default=False),
    ctx: BusinessContext = Depends(require_business_access("inventory:read")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await catalogue.list_products(
        db, ctx.business.id, search=search, include_inactive=include_inactive,
        branch_id=ctx.scope_branch(branch_id),
    )


@router.get("/products/{product_id}", response_model=ProductOut)
async def get_product(
    product_id: str,
    branch_id: str | None = Query(default=None, max_length=36),
    ctx: BusinessContext = Depends(require_business_access("inventory:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await catalogue.get_product(
        db, ctx.business.id, product_id, branch_id=ctx.scope_branch(branch_id)
    )


@router.patch("/products/{product_id}", response_model=ProductOut)
async def update_product(
    payload: ProductUpdate,
    product_id: str,
    ctx: BusinessContext = Depends(require_business_access("inventory:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await catalogue.update_product(
        db, ctx.business.id, product_id, current_user, _payload(payload)
    )


# --------------------------------------------------------------- stock -----


@router.post("/stock/receive", status_code=status.HTTP_201_CREATED)
async def receive_stock(
    payload: StockReceive,
    ctx: BusinessContext = Depends(require_business_access("inventory:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await catalogue.receive_stock(
        db, ctx.business.id, current_user,
        {
            # A pinned actor can only ever move stock at their own branch; the
            # request's branch_id is narrowed, not merely checked, so omitting it
            # lands on their stall instead of on the headquarters branch.
            "branch_id": ctx.scope_branch(payload.branch_id),
            "note": payload.note,
            "occurred_at": payload.occurred_at,
            "client_reference": payload.client_reference,
            "lines": [line.model_dump() for line in payload.lines],
        },
    )


@router.post("/stock/adjust", status_code=status.HTTP_201_CREATED)
async def adjust_stock(
    payload: StockAdjust,
    ctx: BusinessContext = Depends(require_business_access("inventory:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    body = payload.model_dump()
    body["branch_id"] = ctx.scope_branch(body.get("branch_id"))
    return await catalogue.adjust_stock(db, ctx.business.id, current_user, body)


@router.get("/stock/movements", response_model=list[MovementOut])
async def list_movements(
    product_id: str | None = Query(default=None, max_length=36),
    branch_id: str | None = Query(default=None, max_length=36),
    kind: MovementKind | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: BusinessContext = Depends(require_business_access("inventory:read")),
    db: AsyncSession = Depends(get_db),
) -> list[MovementOut]:
    rows = await catalogue.list_movements(
        db, ctx.business.id, product_id=product_id, branch_id=ctx.scope_branch(branch_id),
        kind=kind.value if kind else None, limit=limit,
    )
    return [MovementOut.model_validate(row) for row in rows]


# --------------------------------------------------------------- sales -----


@router.post("/sales", response_model=SaleOut, status_code=status.HTTP_201_CREATED)
async def create_sale(
    payload: SaleCreate,
    ctx: BusinessContext = Depends(require_business_access("sales:create")),
    current_user: User = Depends(get_current_user),
    _: None = Depends(require_motion_telemetry),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    body = payload.model_dump()
    # Scope before the ledger stamps the row: `resolve_branch` only proves the branch
    # belongs to the *business*, never that it belongs to the caller.
    body["branch_id"] = ctx.scope_branch(body.get("branch_id"))
    return await sales.create_sale(
        db,
        ctx.business.id,
        ctx.business.seller_code,
        ctx.business.currency,
        current_user,
        body,
    )


@router.get("/sales", response_model=list[SaleOut])
async def list_sales(
    # Typed as the enum rather than a string: `?status=pai` (a typo, or a stale client
    # after a rename) used to answer 200 with an empty list, which a mobile screen renders
    # as "no sales today". FastAPI turns an unknown value into a 422 naming the allowed set.
    sale_status: SaleStatus | None = Query(default=None, alias="status"),
    customer_id: str | None = Query(default=None, max_length=36),
    branch_id: str | None = Query(default=None, max_length=36),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: BusinessContext = Depends(require_business_access("sales:read")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    # A single day should mean that Lagos day, so when both bounds are the same date
    # the window stays [day, day+1) rather than collapsing to nothing.
    if date_from is None and date_to is None:
        start = end = None
    else:
        start, end, _labels = window_bounds(date_from or date_to, date_to or date_from)
    return await sales.list_sales(
        db, ctx.business.id, status_filter=sale_status.value if sale_status else None,
        customer_id=customer_id,
        branch_id=ctx.scope_branch(branch_id),
        date_from=start, date_to=end, limit=limit, offset=offset,
    )


@router.get("/sales/{sale_id}", response_model=SaleOut)
async def get_sale(
    sale_id: str,
    ctx: BusinessContext = Depends(require_business_access("sales:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await sales.get_sale(db, ctx.business.id, sale_id, branch_pin=ctx.branch_pin)


@router.post("/sales/{sale_id}/payments", status_code=status.HTTP_201_CREATED)
async def record_sale_payment(
    payload: SalePaymentCreate,
    sale_id: str,
    ctx: BusinessContext = Depends(require_business_access("sales:edit")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await sales.record_sale_payment(
        db, ctx.business.id, sale_id, current_user, payload.model_dump(),
        branch_pin=ctx.branch_pin,
    )


@router.post("/sales/{sale_id}/payments/{payment_id}/refund")
async def refund_sale_payment(
    payload: SaleRefundCreate,
    sale_id: str,
    payment_id: str,
    ctx: BusinessContext = Depends(require_business_access("sales:edit")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await sales.refund_sale_payment(
        db, ctx.business.id, sale_id, payment_id, current_user, payload.model_dump(),
        branch_pin=ctx.branch_pin,
    )


@router.post("/sales/{sale_id}/void")
async def void_sale(
    payload: SaleVoid,
    sale_id: str,
    ctx: BusinessContext = Depends(require_business_access("sales:delete")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await sales.void_sale(
        db, ctx.business.id, ctx.business.seller_code, sale_id, current_user,
        payload.model_dump(), branch_pin=ctx.branch_pin,
    )


# --------------------------------------------------- expenses and bills ----


@router.post("/expenses", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
async def create_expense(
    payload: ExpenseCreate,
    ctx: BusinessContext = Depends(require_business_access("expenses:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    body = payload.model_dump()
    body["branch_id"] = ctx.scope_branch(body.get("branch_id"))
    return await ledger.create_expense(
        db, ctx.business.id, ctx.business.currency, current_user, body
    )


@router.get("/expenses", response_model=list[ExpenseOut])
async def list_expenses(
    category: str | None = Query(default=None, max_length=60),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    start = end = None
    if date_from or date_to:
        start, end, _labels = window_bounds(date_from or date_to, date_to or date_from)
    return await ledger.list_expenses(
        db, ctx.business.id, category=category, date_from=start, date_to=end, limit=limit,
        branch_id=ctx.branch_pin,
    )


@router.post("/expenses/{expense_id}/pay", response_model=ExpenseOut)
async def pay_expense(
    payload: ExpensePay,
    expense_id: str,
    ctx: BusinessContext = Depends(require_business_access("expenses:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await ledger.mark_expense_paid(
        db, ctx.business.id, expense_id, current_user, payload.model_dump(exclude_unset=True),
        branch_pin=ctx.branch_pin,
    )


@router.post("/expenses/{expense_id}/void", response_model=ExpenseOut)
async def void_expense(
    payload: ExpenseVoid,
    expense_id: str,
    ctx: BusinessContext = Depends(require_business_access("expenses:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await ledger.void_expense(
        db, ctx.business.id, expense_id, current_user, payload.model_dump(),
        branch_pin=ctx.branch_pin,
    )


@router.post("/bills", response_model=BillOut, status_code=status.HTTP_201_CREATED)
async def create_bill(
    payload: BillCreate,
    ctx: BusinessContext = Depends(require_business_access("suppliers:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await ledger.create_bill(
        db, ctx.business.id, ctx.business.seller_code, ctx.business.currency,
        current_user, payload.model_dump(),
    )


@router.get("/bills", response_model=list[BillOut])
async def list_bills(
    supplier_id: str | None = Query(default=None, max_length=36),
    bill_status: BillStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    return await ledger.list_bills(
        db, ctx.business.id, supplier_id=supplier_id,
        status_filter=bill_status.value if bill_status else None, limit=limit,
    )


@router.post("/bills/{bill_id}/payments", status_code=status.HTTP_201_CREATED)
async def pay_bill(
    payload: BillPay,
    bill_id: str,
    ctx: BusinessContext = Depends(require_business_access("suppliers:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await ledger.pay_bill(
        db, ctx.business.id, bill_id, current_user, payload.model_dump()
    )


@router.post("/bills/{bill_id}/void")
async def void_bill(
    payload: BillVoid,
    bill_id: str,
    ctx: BusinessContext = Depends(require_business_access("suppliers:manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await ledger.void_bill(
        db, ctx.business.id, bill_id, current_user, payload.model_dump()
    )


# ------------------------------------------------------------ reporting ----


@router.get("/dashboard", response_model=DashboardOut)
async def get_dashboard(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    branch_id: str | None = Query(default=None, max_length=36),
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # Without this a branch manager with financials:read got the whole company's P&L
    # while every list endpoint above was confined to their stall.
    return await dashboard.summarize(
        db, ctx.business, date_from=date_from, date_to=date_to,
        branch_id=ctx.scope_branch(branch_id),
    )


@router.get("/debts")
async def get_debts(
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await dashboard.debts(db, ctx.business)


@router.get("/audit-events", response_model=list[AuditEventOut])
async def list_audit_events(
    entity_type: str | None = Query(default=None, max_length=24),
    entity_id: str | None = Query(default=None, max_length=36),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> list[AuditEventOut]:
    stmt = select(AuditEvent).where(AuditEvent.business_id == ctx.business.id)
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    rows = await db.scalars(stmt.order_by(AuditEvent.created_at.desc()).limit(limit))
    return [AuditEventOut.model_validate(row) for row in rows]


@router.get("/sync/changes", response_model=SyncChangesOut)
async def list_sync_changes(
    cursor: str | None = Query(default=None, max_length=512),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> SyncChangesOut:
    """What changed since the device last synced (Stage 6, the pull half).

    One cursor-paginated page over both append-only ledgers — audit
    events and stock movements — oldest first. Hand `next_cursor`
    back on the next call; pull until `has_more` is false. Movements
    honour the caller's branch pin; the audit stream is
    business-wide, like `/audit-events`. A malformed cursor is a 422:
    re-sync from no cursor rather than guess a position and lose rows.
    """
    changes = await sync.list_changes(
        db,
        business_id=ctx.business.id,
        cursor=cursor,
        limit=limit,
        branch_id=ctx.scope_branch(None),
    )
    return SyncChangesOut(
        audit_events=[AuditEventOut.model_validate(row) for row in changes["audit_events"]],
        stock_movements=[SyncMovementOut.model_validate(row) for row in changes["stock_movements"]],
        next_cursor=changes["next_cursor"],
        has_more=changes["has_more"],
    )


# ------------------------------------------------- invoices and reports ----


@router.get("/sales/{sale_id}/invoice")
async def get_invoice(
    sale_id: str,
    ctx: BusinessContext = Depends(require_business_access("sales:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """The sale as a printable invoice: seller, buyer, lines, payments, amount due."""
    return await reports.invoice(db, ctx.business, sale_id, branch_pin=ctx.branch_pin)


@router.get("/customers/{customer_id}/statement")
async def customer_statement(
    customer_id: str,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    ctx: BusinessContext = Depends(require_business_access("financials:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    start = end = None
    if date_from or date_to:
        start, end, _ = window_bounds(date_from or date_to, date_to or date_from)
    return await reports.customer_statement(db, ctx.business, customer_id, start=start, end=end)


def _maybe_csv(name: str, rows: list[dict[str, Any]], fmt: str):
    return reports.as_csv(f"{name}.csv", rows) if fmt == "csv" else rows


@router.get("/reports/sales")
async def sales_report(
    group_by: Literal["day", "product", "customer", "payment_method", "branch"] = "day",
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    branch_id: str | None = Query(default=None, max_length=36),
    format: Literal["json", "csv"] = "json",
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
):
    start, end, _ = window_bounds(date_from, date_to)
    rows = await reports.sales_report(
        db, ctx.business.id, start=start, end=end, group_by=group_by,
        branch_id=ctx.scope_branch(branch_id))
    return _maybe_csv(f"sales-by-{group_by}", rows, format)


@router.get("/reports/expenses")
async def expense_report(
    group_by: Literal["category", "day"] = "category",
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    branch_id: str | None = Query(default=None, max_length=36),
    format: Literal["json", "csv"] = "json",
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
):
    start, end, _ = window_bounds(date_from, date_to)
    rows = await reports.expense_report(
        db, ctx.business.id, start=start, end=end, group_by=group_by,
        branch_id=ctx.scope_branch(branch_id))
    return _maybe_csv(f"expenses-by-{group_by}", rows, format)


@router.get("/reports/stock")
async def stock_report(
    branch_id: str | None = Query(default=None, max_length=36),
    format: Literal["json", "csv"] = "json",
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
):
    """Stock on hand valued at cost and at selling price, with low-stock flags."""
    result = await reports.stock_valuation(
        db, ctx.business.id, branch_id=ctx.scope_branch(branch_id))
    result["currency"] = ctx.business.currency
    return reports.as_csv("stock.csv", result["products"]) if format == "csv" else result


@router.get("/reports/receivables-aging")
async def receivables_aging(
    branch_id: str | None = Query(default=None, max_length=36),
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    today = datetime.now(LAGOS_TZ).date()
    return await reports.receivables_aging(
        db, ctx.business.id, branch_id=ctx.scope_branch(branch_id), today=today)


@router.get("/reports/payables-aging")
async def payables_aging(
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await reports.payables_aging(
        db, ctx.business.id, today=datetime.now(LAGOS_TZ).date())


# ------------------------------------------------- business intelligence ----


@router.get("/insights/demand")
async def demand_trends(
    weeks: int = Query(default=8, ge=2, le=26),
    branch_id: str | None = Query(default=None, max_length=36),
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Weekly units per product, with whether demand is rising, steady or falling."""
    return await insights.demand_trends(db, ctx.business.id, weeks=weeks, branch_id=ctx.scope_branch(branch_id))


@router.get("/insights/stock-forecast")
async def stock_forecast(
    days: int = Query(default=28, ge=7, le=180),
    branch_id: str | None = Query(default=None, max_length=36),
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Days of cover and the expected stock-out date, from recent average daily sales."""
    return await insights.stock_forecast(db, ctx.business.id, days=days, branch_id=ctx.scope_branch(branch_id))


@router.get("/insights/profit")
async def profit_insights(
    days: int = Query(default=30, ge=7, le=365),
    branch_id: str | None = Query(default=None, max_length=36),
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await insights.profit_insights(db, ctx.business.id, days=days, branch_id=ctx.scope_branch(branch_id))


@router.get("/insights/purchasing")
async def purchase_recommendations(
    days: int = Query(default=28, ge=7, le=180),
    lead_time_days: int = Query(default=7, ge=0, le=60),
    cover_days: int = Query(default=14, ge=1, le=90),
    branch_id: str | None = Query(default=None, max_length=36),
    ctx: BusinessContext = Depends(require_business_access("reports:read")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """What to buy, how much, and roughly what it costs, with the reasoning for each line."""
    return await insights.purchase_recommendations(
        db, ctx.business.id, days=days, lead_time_days=lead_time_days, cover_days=cover_days,
        branch_id=ctx.scope_branch(branch_id))
