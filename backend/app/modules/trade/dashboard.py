"""The dashboard figures, and the arithmetic they come from.

The brief is explicit that the dashboard must not present one number where there are
four different ones. So this module returns, separately and labelled:

    revenue_minor        invoices raised in the period (accrual; voided excluded)
    cogs_minor           cost of the goods actually sold, from the per-line cost snapshot
    gross_profit_minor   revenue - cogs
    expenses_minor       costs incurred in the period (accrual)
    net_profit_minor     gross profit - expenses
    cash_received_minor  money that arrived in the period (payments, net of refunds)
    cash_paid_out_minor  money that left (expense payments + supplier bill payments)
    cash_flow_minor      cash in - cash out
    receivables_minor    owed to the business, all-time (partial and unpaid invoices)
    payables_minor       owed to suppliers, all-time (unpaid bills)

Why gross profit is *not* revenue minus purchases: a trader who buys ₦500,000 of stock
and sells ₦120,000 of it did not make a ₦380,000 loss, and showing that number is how
people stop trusting the app. Purchases move cash and inventory; only the sold portion
touches profit, through `cogs_minor`.

`cash_paid_out_minor` deliberately includes supplier bill payments (stock restocking is
a real cash outflow) while *excluding* the expense rows that have not been paid yet.

Windows are Lagos days: the API takes naive dates, interprets them as Africa/Lagos
midnight, and converts to UTC before filtering. Doing it the other way round puts every
sale between 00:00 and 01:00 WAT into the previous UTC day, which is exactly how a
trader's month-end stops matching their own diary.
"""

from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import LAGOS_TZ, utc_now
from app.modules.businesses.models import Business
from app.modules.trade.common import MONEY_QUANT, as_aware
from app.modules.trade.models import (
    BillStatus,
    BillPayment,
    Customer,
    Expense,
    Product,
    RecordStatus,
    Sale,
    SaleItem,
    SalePayment,
    SaleStatus,
    StockMovement,
    Supplier,
    SupplierBill,
)


def window_bounds(
    date_from: date | None, date_to: date | None
) -> tuple[datetime, datetime, dict[str, str]]:
    """Half-open UTC range [start, end) plus the Lagos labels to show the user.

    A reversed range is refused rather than answered with an empty window. Returning
    zeros for `date_from=20th, date_to=1st` is the worst possible behaviour: the report
    looks like a bad month, and the trader believes it.
    """
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail=(
                f"date_from ({date_from.isoformat()}) is after date_to ({date_to.isoformat()})."
            ),
        )
    today = datetime.now(LAGOS_TZ).date()
    start_local = datetime.combine(date_from or today.replace(day=1), time.min, tzinfo=LAGOS_TZ)
    # `date_to` is inclusive of that day, so the bound is the following midnight.
    end_local = datetime.combine((date_to or today) + timedelta(days=1), time.min, tzinfo=LAGOS_TZ)
    return (
        start_local.astimezone(timezone.utc),
        end_local.astimezone(timezone.utc),
        {"from": start_local.date().isoformat(), "to": end_local.date().isoformat()},
    )


async def summarize(
    db: AsyncSession,
    business: Business,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: str | None = None,
) -> dict[str, Any]:
    """P&L and balances for a window, optionally confined to one branch.

    `branch_id=None` means the whole business, which is what an owner or a member with
    no branch assignment gets. When it is set, every figure that can be attributed to a
    stall is: sales, the cash they took, expenses, and the open balances built from
    them. Supplier bills are deliberately *not* filtered — `supplier_bills` has no branch
    column, so there is nothing honest to scope on and inventing one would make the
    number look attributable when it is not.
    """
    start, end, labels = window_bounds(date_from, date_to)
    business_id = business.id

    sale_conditions = [
        Sale.business_id == business_id,
        Sale.status != SaleStatus.VOIDED.value,
        Sale.occurred_at >= start,
        Sale.occurred_at < end,
    ]
    if branch_id:
        sale_conditions.append(Sale.branch_id == branch_id)
    sales = list(await db.scalars(select(Sale).where(*sale_conditions)))
    revenue = sum(sale.total_minor for sale in sales)
    invoiced_gross = sum(sale.subtotal_minor for sale in sales)
    discounts = sum(sale.discount_minor for sale in sales)

    sale_ids = [sale.id for sale in sales]
    cogs = 0
    uncosted_lines = 0
    units_sold = Decimal("0")
    if sale_ids:
        rows = (
            await db.execute(
                select(
                    SaleItem.sale_id,
                    SaleItem.product_id,
                    SaleItem.description,
                    SaleItem.quantity,
                    SaleItem.unit_cost_minor,
                    SaleItem.line_total_minor,
                ).where(SaleItem.sale_id.in_(sale_ids))
            )
        ).all()
        for _sale_id, product_id, _description, quantity, unit_cost, _line_total in rows:
            units_sold += Decimal(str(quantity))
            if unit_cost is None:
                uncosted_lines += 1
                continue
            cogs += int((Decimal(str(quantity)) * Decimal(unit_cost)).to_integral_value(rounding="ROUND_HALF_UP"))
    else:
        rows = []

    if branch_id:
        # SalePayment carries no branch of its own, so it is scoped through the invoice
        # it belongs to. Left unscoped this would show a stall cash it never took.
        branch_sale_ids = select(Sale.id).where(
            Sale.business_id == business_id, Sale.branch_id == branch_id
        )
        cash_received = await db.scalar(
            select(func.coalesce(func.sum(SalePayment.amount_minor), 0)).where(
                SalePayment.business_id == business_id,
                SalePayment.sale_id.in_(branch_sale_ids),
                SalePayment.paid_at >= start,
                SalePayment.paid_at < end,
            )
        )
    else:
        cash_received = await db.scalar(
            select(func.coalesce(func.sum(SalePayment.amount_minor), 0)).where(
                SalePayment.business_id == business_id,
                SalePayment.paid_at >= start,
                SalePayment.paid_at < end,
            )
        )
    expense_conditions = [
        Expense.business_id == business_id,
        Expense.status != RecordStatus.VOIDED.value,
        Expense.incurred_at >= start,
        Expense.incurred_at < end,
    ]
    if branch_id:
        expense_conditions.append(Expense.branch_id == branch_id)
    expenses_rows = list(await db.scalars(select(Expense).where(*expense_conditions)))
    expenses = sum(expense.amount_minor for expense in expenses_rows)
    paid_conditions = [
        Expense.business_id == business_id,
        Expense.status != RecordStatus.VOIDED.value,
        Expense.paid_at >= start,
        Expense.paid_at < end,
    ]
    if branch_id:
        paid_conditions.append(Expense.branch_id == branch_id)
    expenses_paid_in_window = await db.scalar(
        select(func.coalesce(func.sum(Expense.amount_minor), 0)).where(*paid_conditions)
    )
    bill_payments = await db.scalar(
        select(func.coalesce(func.sum(BillPayment.amount_minor), 0)).where(
            BillPayment.business_id == business_id,
            BillPayment.paid_at >= start,
            BillPayment.paid_at < end,
        )
    )

    # --- balances that are deliberately *not* window-bound -------------------
    open_conditions = [Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value]
    if branch_id:
        open_conditions.append(Sale.branch_id == branch_id)
    all_open_sales = list(await db.scalars(select(Sale).where(*open_conditions)))
    total_invoiced = sum(sale.total_minor for sale in all_open_sales)
    collected_conditions = [SalePayment.business_id == business_id]
    if branch_id:
        collected_conditions.append(
            SalePayment.sale_id.in_(
                select(Sale.id).where(Sale.business_id == business_id, Sale.branch_id == branch_id)
            )
        )
    total_collected = await db.scalar(
        select(func.coalesce(func.sum(SalePayment.amount_minor), 0)).where(*collected_conditions)
    )
    open_bill_rows = list(
        await db.scalars(
            select(SupplierBill).where(
                SupplierBill.business_id == business_id,
                SupplierBill.status != BillStatus.VOIDED.value,
            )
        )
    )
    total_billed = sum(bill.amount_minor for bill in open_bill_rows)
    total_bill_paid = await db.scalar(
        select(func.coalesce(func.sum(BillPayment.amount_minor), 0)).where(
            BillPayment.business_id == business_id
        )
    )

    cash_in = int(cash_received or 0)
    cash_out = int(expenses_paid_in_window or 0) + int(bill_payments or 0)

    # --- what the trader also needs to see at a glance ----------------------
    top_products: list[dict[str, Any]] = []
    if rows:
        # Line totals are gross of the invoice discount. Summing them as "revenue by
        # product" produced a table whose total was larger than `revenue_minor` on the
        # same response — a trader given two different answers for the same month. Share
        # each invoice's discount across its lines pro rata so the breakdown adds up.
        discount_by_sale = {sale.id: sale.discount_minor for sale in sales}
        gross_by_sale: dict[str, int] = {}
        for sale_id, _pid, _desc, _qty, _cost, line_total in rows:
            gross_by_sale[str(sale_id)] = gross_by_sale.get(str(sale_id), 0) + int(line_total)

        by_product: dict[str, dict[str, Any]] = {}
        sale_line_count: dict[str, int] = {}
        for sale_id, _pid, _desc, _qty, _cost, _line_total in rows:
            sid = str(sale_id)
            sale_line_count[sid] = sale_line_count.get(sid, 0) + 1
        sale_allocated_discount: dict[str, int] = {}
        sale_gross_remaining: dict[str, int] = dict(gross_by_sale)
        for sale_id, product_id, description, quantity, _unit_cost, line_total in rows:
            gross = int(line_total)
            sid = str(sale_id)
            sale_gross = gross_by_sale[str(sale_id)] or 1
            share = discount_by_sale.get(str(sale_id), 0)
            allocated = sale_allocated_discount.get(sid, 0)
            gross_remaining = sale_gross_remaining[sid]
            remaining_lines = sale_line_count[sid]
            if remaining_lines <= 1:
                line_share = share - allocated
            elif gross_remaining <= 0:
                line_share = 0
            else:
                line_share = int(
                    (Decimal(share - allocated) * Decimal(gross) / Decimal(gross_remaining)).quantize(
                        MONEY_QUANT, rounding=ROUND_HALF_UP
                    )
                )
                sale_line_count[sid] = remaining_lines - 1
            sale_allocated_discount[sid] = allocated + line_share
            sale_gross_remaining[sid] = gross_remaining - gross
            net = gross - line_share
            bucket = by_product.setdefault(
                str(product_id),
                {"product_id": str(product_id), "name": description,
                 "units": Decimal("0"), "revenue_minor": 0},
            )
            bucket["units"] += Decimal(str(quantity))
            bucket["revenue_minor"] += net
        top_products = sorted(by_product.values(), key=lambda b: b["revenue_minor"], reverse=True)[:5]
        for bucket in top_products:
            bucket["units"] = float(bucket["units"])

    below_reorder = await _below_reorder_level(db, business_id)

    return {
        "business_id": business_id,
        "currency": business.currency,
        "period": {**labels, "timezone": "Africa/Lagos"},
        "revenue_minor": revenue,
        "invoiced_gross_minor": invoiced_gross,
        "discounts_minor": discounts,
        "cogs_minor": cogs,
        "uncosted_sale_lines": uncosted_lines,
        "gross_profit_minor": revenue - cogs,
        "expenses_minor": expenses,
        "net_profit_minor": (revenue - cogs) - expenses,
        "cash_received_minor": cash_in,
        "cash_paid_out_minor": cash_out,
        "cash_flow_minor": cash_in - cash_out,
        "receivables_minor": total_invoiced - int(total_collected or 0),
        "payables_minor": total_billed - int(total_bill_paid or 0),
        "sales_count": len(sales),
        "units_sold": float(units_sold),
        # Half-up, not int(): `int()` truncates, so ₦199.90 averaged over two sales
        # reported ₦99 instead of ₦100 and every "average basket" figure read slightly low.
        "average_sale_minor": (
            int((Decimal(revenue) / Decimal(len(sales))).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))
            if sales
            else 0
        ),
        "top_products": top_products,
        "products_below_reorder": below_reorder,
        "generated_at": utc_now().isoformat(),
    }


async def _below_reorder_level(db: AsyncSession, business_id: str) -> list[dict[str, Any]]:
    """Products whose derived stock has fallen under their reorder point.

    Computed, not stored: the alternative is a flag that goes stale the moment a
    movement arrives.
    """
    products = list(
        await db.scalars(
            select(Product).where(
                Product.business_id == business_id,
                Product.is_active.is_(True),
                Product.track_stock.is_(True),
                Product.reorder_level.is_not(None),
            )
        )
    )
    if not products:
        return []
    sums = dict(
        (
            await db.execute(
                select(StockMovement.product_id, func.coalesce(func.sum(StockMovement.quantity), 0))
                .where(StockMovement.business_id == business_id)
                .group_by(StockMovement.product_id)
            )
        ).all()
    )
    flagged = []
    for product in products:
        on_hand = Decimal(str(sums.get(product.id, 0) or 0))
        threshold = Decimal(str(product.reorder_level))
        if on_hand <= threshold:
            flagged.append(
                {
                    "product_id": product.id,
                    "name": product.name,
                    "unit": product.unit,
                    "on_hand": float(on_hand),
                    "reorder_level": float(threshold),
                }
            )
    return sorted(flagged, key=lambda item: item["on_hand"])


async def debts(db: AsyncSession, business: Business, *, limit: int = 100) -> dict[str, Any]:
    """Who owes the business, and who the business owes."""
    business_id = business.id
    receivable_rows = (
        await db.execute(
            select(
                Sale.customer_id,
                Customer.name,
                func.count(Sale.id),
                func.sum(Sale.total_minor),
            )
            .join(Customer, Customer.id == Sale.customer_id)
            .where(Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value)
            .group_by(Sale.customer_id, Customer.name)
        )
    ).all()

    # Collected per customer in one grouped query. The loop that used to sit here issued a
    # SELECT per customer (and one per supplier below), so /debts cost 2 + N + M round trips
    # and got slower with the trader's success — the failing case being exactly the busy shop
    # that needs the report.
    paid_by_customer = dict(
        (
            await db.execute(
                select(Sale.customer_id, func.coalesce(func.sum(SalePayment.amount_minor), 0))
                .join(SalePayment, SalePayment.sale_id == Sale.id)
                .where(Sale.business_id == business_id, Sale.customer_id.is_not(None))
                .group_by(Sale.customer_id)
            )
        ).all()
    )
    owed: list[dict[str, Any]] = []
    for customer_id, name, _count, total in receivable_rows:
        balance = int(total or 0) - int(paid_by_customer.get(customer_id, 0) or 0)
        if balance > 0:
            owed.append(
                {"customer_id": str(customer_id), "name": name, "outstanding_minor": balance}
            )

    payable_rows = (
        await db.execute(
            select(
                SupplierBill.supplier_id,
                func.sum(SupplierBill.amount_minor),
            )
            .where(
                SupplierBill.business_id == business_id,
                SupplierBill.status != BillStatus.VOIDED.value,
            )
            .group_by(SupplierBill.supplier_id)
        )
    ).all()

    paid_by_supplier = dict(
        (
            await db.execute(
                select(SupplierBill.supplier_id, func.coalesce(func.sum(BillPayment.amount_minor), 0))
                .join(BillPayment, BillPayment.bill_id == SupplierBill.id)
                .where(SupplierBill.business_id == business_id)
                .group_by(SupplierBill.supplier_id)
            )
        ).all()
    )
    names = dict(
        (
            await db.execute(
                select(Supplier.id, Supplier.name).where(Supplier.business_id == business_id)
            )
        ).all()
    )
    owing: list[dict[str, Any]] = []
    for supplier_id, total in payable_rows:
        balance = int(total or 0) - int(paid_by_supplier.get(supplier_id, 0) or 0)
        if balance > 0:
            owing.append(
                {
                    "supplier_id": str(supplier_id),
                    "name": names.get(supplier_id),
                    "outstanding_minor": balance,
                }
            )

    owed.sort(key=lambda item: item["outstanding_minor"], reverse=True)
    owing.sort(key=lambda item: item["outstanding_minor"], reverse=True)
    return {
        "currency": business.currency,
        "receivables": owed[:limit],
        "receivables_total_minor": sum(item["outstanding_minor"] for item in owed),
        "payables": owing[:limit],
        "payables_total_minor": sum(item["outstanding_minor"] for item in owing),
        "oldest_days": await _oldest_days(db, business_id),
    }


async def _oldest_days(db: AsyncSession, business_id: str) -> int | None:
    """Age of the oldest unpaid invoice, so credit risk has a number attached.

    One aggregate instead of a query per invoice. The old shape was three SELECTs per
    sale — for a year of trading that is thousands of round trips to answer one number
    on a dashboard a cashier opens ten times a day.
    """
    unpaid_ids = list(
        await db.scalars(
            select(Sale.id)
            .outerjoin(SalePayment, SalePayment.sale_id == Sale.id)
            .where(Sale.business_id == business_id, Sale.status != SaleStatus.VOIDED.value)
            .group_by(Sale.id)
            .having(func.coalesce(func.sum(SalePayment.amount_minor), 0) < func.max(Sale.total_minor))
        )
    )
    if not unpaid_ids:
        return None
    oldest_occurred = await db.scalar(
        select(func.min(Sale.occurred_at)).where(Sale.id.in_(unpaid_ids))
    )
    if oldest_occurred is None:
        return None
    return max((utc_now() - as_aware(oldest_occurred)).days, 0)
