"""Expenses and supplier bills.

Two ideas keep these separate from each other and from sales:

*An expense is a cost; a bill is a payable.* Restocking goods is not an expense in a
trading business — it is inventory that becomes cost of goods sold when it is sold.
`SupplierBill` therefore never writes an expense row, and the dashboard counts
`expenses` against revenue while bills move only cash and payables. Mixing them is
how a trader ends up believing they made a loss on a month they were profitable.

*Accrual and cash are different columns.* `incurred_at` (when it happened) and
`paid_at` (when money left, nullable). Reporting one number for both is what makes
"the books say profit but the account is empty" a surprise.
"""

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.trade.catalogue import parse_timestamp
from app.modules.trade.common import (
    load_product,
    money_from_quantity,
    next_identifier,
    resolve_branch,
    to_decimal,
    write_audit,
    write_movement,
)
from app.modules.trade.counterparties import get_supplier
from app.modules.trade.models import (
    BillPayment,
    BillStatus,
    Expense,
    MovementKind,
    PaymentMethod,
    RecordStatus,
    StockMovement,
    SupplierBill,
)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed or None


# ------------------------------------------------------------- expenses ----


async def create_expense(
    db: AsyncSession, business_id: str, currency: str, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Record a cost. `paid=false` means owed now, paid later — the accrual split."""
    category = _clean(payload.get("category"))
    amount = int(payload["amount_minor"])
    if not category:
        raise HTTPException(status_code=422, detail="An expense needs a category.")
    if amount <= 0:
        raise HTTPException(
            status_code=422,
            detail="Expense amount must be greater than zero; a refund belongs on the sale.",
        )
    if payload.get("supplier_id"):
        await get_supplier(db, business_id, payload["supplier_id"])

    paid_now = bool(payload.get("paid", True))
    method = str(payload.get("method") or PaymentMethod.CASH.value)
    if method not in {member.value for member in PaymentMethod}:
        raise HTTPException(status_code=422, detail=f"Unknown payment method: {method}")
    incurred_at = parse_timestamp(payload.get("incurred_at"), field="incurred_at") or utc_now()
    # Resolve rather than store: an unvalidated `branch_id` was written straight to the
    # column, which SQLite accepted as an arbitrary string (its foreign keys are off by
    # default) and Postgres rejected as an unhandled IntegrityError — a 500 from a form
    # field. `resolve_branch` returns 404 for both a typo and another business's branch.
    branch = await resolve_branch(db, business_id, _clean(payload.get("branch_id")))

    expense = Expense(
        business_id=business_id,
        branch_id=branch.id,
        category=category.lower(),
        description=_clean(payload.get("description")),
        amount_minor=amount,
        currency=currency,
        method=method,
        incurred_at=incurred_at,
        paid_at=incurred_at if paid_now else None,
        supplier_id=payload.get("supplier_id"),
        status=RecordStatus.RECORDED.value,
        client_reference=_clean(payload.get("client_reference")),
        created_by=actor.id,
    )
    db.add(expense)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        existing = await db.scalar(
            select(Expense.id).where(
                Expense.business_id == business_id,
                Expense.client_reference == _clean(payload.get("client_reference")),
            )
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "This expense was already recorded.", "expense_id": existing},
        ) from exc

    await write_audit(
        db,
        business_id=business_id,
        entity_type="expense",
        entity_id=expense.id,
        action="expense.create",
        actor=actor,
        detail={"category": expense.category, "amount_minor": amount, "paid": paid_now},
    )
    await db.commit()
    return _expense_out(expense)


async def mark_expense_paid(
    db: AsyncSession, business_id: str, expense_id: str, actor: User, payload: dict[str, Any],
    *, branch_pin: str | None = None,
) -> dict[str, Any]:
    expense = await _get_expense(db, business_id, expense_id, branch_pin=branch_pin)
    if expense.status == RecordStatus.VOIDED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Expense is voided.")
    if expense.paid_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This expense is already marked paid.",
        )
    expense.paid_at = parse_timestamp(payload.get("paid_at"), field="paid_at") or utc_now()
    expense.method = str(payload.get("method") or expense.method)
    await write_audit(
        db,
        business_id=business_id,
        entity_type="expense",
        entity_id=expense.id,
        action="expense.pay",
        actor=actor,
        detail={"amount_minor": expense.amount_minor, "paid_at": expense.paid_at.isoformat()},
    )
    await db.commit()
    return _expense_out(expense)


async def void_expense(
    db: AsyncSession, business_id: str, expense_id: str, actor: User, payload: dict[str, Any],
    *, branch_pin: str | None = None,
) -> dict[str, Any]:
    """Reverse an expense. The row stays; the reason is mandatory."""
    expense = await _get_expense(db, business_id, expense_id, branch_pin=branch_pin)
    if expense.status == RecordStatus.VOIDED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already voided.")
    reason = _clean(payload.get("reason"))
    if not reason or len(reason) < 3:
        raise HTTPException(status_code=422, detail="A void needs a real reason.")
    expense.status = RecordStatus.VOIDED.value
    expense.voided_at = utc_now()
    expense.void_reason = reason
    expense.voided_by = actor.id
    await write_audit(
        db,
        business_id=business_id,
        entity_type="expense",
        entity_id=expense.id,
        action="expense.void",
        actor=actor,
        reason=reason,
        detail={"amount_minor": expense.amount_minor, "was_paid": expense.paid_at is not None},
    )
    await db.commit()
    return _expense_out(expense)


async def list_expenses(
    db: AsyncSession, business_id: str, *, category: str | None = None,
    date_from=None, date_to=None, limit: int = 100, branch_id: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(Expense).where(Expense.business_id == business_id)
    if branch_id is not None:
        stmt = stmt.where(Expense.branch_id == branch_id)
    if category:
        stmt = stmt.where(Expense.category == category.lower())
    if date_from is not None:
        stmt = stmt.where(Expense.incurred_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Expense.incurred_at < date_to)
    rows = await db.scalars(stmt.order_by(Expense.incurred_at.desc()).limit(min(limit, 500)))
    return [_expense_out(expense) for expense in rows]


async def _get_expense(
    db: AsyncSession, business_id: str, expense_id: str, *, branch_pin: str | None = None
) -> Expense:
    stmt = select(Expense).where(Expense.id == expense_id, Expense.business_id == business_id)
    if branch_pin is not None:
        stmt = stmt.where(Expense.branch_id == branch_pin)
    expense = await db.scalar(stmt)
    if expense is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found.")
    return expense


def _expense_out(expense: Expense) -> dict[str, Any]:
    return {
        "id": expense.id,
        "category": expense.category,
        "description": expense.description,
        "amount_minor": expense.amount_minor,
        "currency": expense.currency,
        "method": expense.method,
        "incurred_at": expense.incurred_at,
        "paid_at": expense.paid_at,
        "is_paid": expense.paid_at is not None,
        "branch_id": expense.branch_id,
        "supplier_id": expense.supplier_id,
        "status": expense.status,
        "void_reason": expense.void_reason,
        "created_by": expense.created_by,
        "created_at": expense.created_at,
    }


# ---------------------------------------------------------------- bills ----


async def create_bill(
    db: AsyncSession, business_id: str, seller_code: str, currency: str, actor: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Register what a supplier is owed.

    `receive_into_stock` is the convenience path that also books the arriving goods.
    When it is set, every line must name a product and the bill total must equal the
    value of those lines: otherwise a trader can pay ₦120,000 for stock the books
    recorded at ₦90,000 and never find out which figure is wrong.
    """
    supplier = await get_supplier(db, business_id, payload["supplier_id"])
    amount = int(payload["amount_minor"])
    if amount <= 0:
        raise HTTPException(status_code=422, detail="Bill amount must be greater than zero.")
    lines = payload.get("lines") or []
    receive = bool(payload.get("receive_into_stock", False))
    if receive and not lines:
        raise HTTPException(
            status_code=422,
            detail="receive_into_stock requires product lines so the stock and the bill agree.",
        )

    bill = SupplierBill(
        business_id=business_id,
        supplier_id=supplier.id,
        bill_number=await next_identifier(
            db, table=SupplierBill, column=SupplierBill.bill_number, business_id=business_id,
            seller_code=seller_code, kind="BL",
        ),
        client_reference=_clean(payload.get("client_reference")),
        description=_clean(payload.get("description")),
        amount_minor=amount,
        currency=currency,
        bill_date=parse_timestamp(payload.get("bill_date"), field="bill_date") or utc_now(),
        due_date=parse_timestamp(payload.get("due_date"), field="due_date"),
        status=BillStatus.UNPAID.value,
        received_into_stock=receive,
        created_by=actor.id,
    )
    db.add(bill)
    try:
        await db.flush()
    except IntegrityError as exc:
        # The unique constraint on (business_id, client_reference) is the offline-retry
        # guard, and `POST /bills` was the one money route that let it surface as an
        # unhandled IntegrityError: a phone retrying an upload after a dropped connection
        # got a 500 and no bill id, which is the case the reference exists to serve.
        await db.rollback()
        reference = _clean(payload.get("client_reference"))
        existing = None
        if reference:
            existing = await db.scalar(
                select(SupplierBill.id).where(
                    SupplierBill.business_id == business_id,
                    SupplierBill.client_reference == reference,
                )
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                {"message": "This bill was already recorded.", "bill_id": existing,
                 "client_reference": reference}
                if existing
                else "This bill could not be recorded (the supplier reference or document "
                     "number is already taken). Retry the upload."
            ),
        ) from exc

    line_value = 0
    if lines:
        # Validated like every other branch reference in the module. Before this, a bill
        # could be received into *another business's* branch: the id came from the request
        # body, was never checked against `business_id`, and the movement was written
        # against it, quietly moving the neighbour's stock figure.
        branch = await resolve_branch(db, business_id, _clean(payload.get("branch_id")))
        for line in lines:
            product = await load_product(db, business_id, line["product_id"])
            quantity = to_decimal(line["quantity"])
            if quantity <= 0:
                raise HTTPException(status_code=422, detail="Bill line quantity must be positive.")
            unit_cost = int(line["unit_price_minor"])
            if unit_cost < 0:
                raise HTTPException(status_code=422, detail="Unit cost cannot be negative.")
            if receive and not product.track_stock:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"{product.name} is not stock-tracked, so it cannot be received "
                        "into stock from a bill. Leave receive_into_stock off for services."
                    ),
                )
            if receive:
                await write_movement(
                    db,
                    business_id=business_id,
                    product=product,
                    branch_id=branch.id,
                    kind=MovementKind.PURCHASE_IN,
                    quantity=quantity,
                    unit_cost_minor=unit_cost,
                    reference_type="bill",
                    reference_id=bill.id,
                    actor_id=actor.id,
                    occurred_at=bill.bill_date,
                    update_average_cost=True,
                )
            # Same rounding as an invoice line, so a bill and the sale of the same goods
            # cannot disagree by a kobo because one truncated and the other rounded.
            line_value += money_from_quantity(quantity, unit_cost)

    if lines and line_value != amount:
        # Checked whenever lines are supplied, not only when they restock: a bill whose
        # stated total disagrees with its own lines is the same broken document either way.
        # There is deliberately no tolerance. Each line is rounded half-up to the kobo by
        # the same function an invoice uses, so `sum(lines)` is exact and final — a slack
        # of one kobo would only hide the off-by-one keying error this check exists to catch.
        await db.rollback()
        raise HTTPException(
            status_code=422,
            detail=(
                f"The lines add up to {line_value} kobo but the bill says {amount}. "
                "Make them agree, or leave the lines out."
            ),
        )

    if int(payload.get("amount_paid_now_minor") or 0) > 0:
        await _append_bill_payment(
            db,
            bill=bill,
            actor=actor,
            amount_minor=int(payload["amount_paid_now_minor"]),
            method=str(payload.get("method") or PaymentMethod.TRANSFER.value),
            paid_at=bill.bill_date,
            reference=None,
            note="paid at bill entry",
        )

    await write_audit(
        db,
        business_id=business_id,
        entity_type="supplier_bill",
        entity_id=bill.id,
        action="bill.create",
        actor=actor,
        detail={
            "bill_number": bill.bill_number,
            "supplier_id": supplier.id,
            "amount_minor": amount,
            "lines": len(lines),
            "received_into_stock": receive,
        },
    )
    await db.commit()
    return await get_bill(db, business_id, bill.id)


async def pay_bill(
    db: AsyncSession, business_id: str, bill_id: str, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    bill = await _get_bill_row(db, business_id, bill_id)
    if bill.status == BillStatus.VOIDED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This bill is voided.")
    payment = await _append_bill_payment(
        db,
        bill=bill,
        actor=actor,
        amount_minor=int(payload["amount_minor"]),
        method=str(payload.get("method") or PaymentMethod.TRANSFER.value),
        paid_at=parse_timestamp(payload.get("paid_at"), field="paid_at"),
        reference=_clean(payload.get("reference")),
        note=_clean(payload.get("note")),
    )
    outstanding = await _bill_outstanding(db, bill)
    await write_audit(
        db,
        business_id=business_id,
        entity_type="bill_payment",
        entity_id=payment.id,
        action="bill.pay",
        actor=actor,
        detail={"bill_id": bill.id, "amount_minor": payment.amount_minor,
                "balance_after_minor": outstanding},
    )
    await db.commit()
    return {
        "payment_id": payment.id,
        "bill_id": bill.id,
        "paid_minor": bill.amount_minor - outstanding,
        "balance_minor": outstanding,
        "status": bill.status,
    }


async def void_bill(
    db: AsyncSession, business_id: str, bill_id: str, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Void a bill. If stock was received against it, that stock must be reversed too."""
    bill = await _get_bill_row(db, business_id, bill_id)
    if bill.status == BillStatus.VOIDED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already voided.")
    reason = _clean(payload.get("reason"))
    if not reason or len(reason) < 3:
        raise HTTPException(status_code=422, detail="A void needs a real reason.")

    paid = await _bill_paid(db, bill.id)
    if paid > 0 and payload.get("payment_handling") != "issue_refund":
        raise HTTPException(
            status_code=422,
            detail=(
                f"{paid} kobo has already been paid on this bill. Pass "
                "payment_handling='issue_refund' to reverse it explicitly."
            ),
        )
    if paid > 0:
        payments = list(await db.scalars(select(BillPayment).where(BillPayment.bill_id == bill.id)))
        for payment in [row for row in payments if row.amount_minor > 0]:
            refund = BillPayment(
                bill_id=bill.id,
                business_id=bill.business_id,
                amount_minor=-payment.amount_minor,
                method=payment.method,
                currency=bill.currency,
                paid_at=utc_now(),
                note=f"Void of {bill.bill_number}: {reason}",
                actor_id=actor.id,
                reverses_payment_id=payment.id,
            )
            db.add(refund)
        await db.flush()

    reversed_movements = 0
    if bill.received_into_stock:
        # The goods are already in the stock ledger as a purchase_in against this bill.
        # Voiding the bill does not physically un-receive them, so the reversal is an
        # explicit, audited adjustment rather than a silent deletion.
        rows = list(
            await db.scalars(
                select(StockMovement).where(
                    StockMovement.reference_type == "bill",
                    StockMovement.reference_id == bill.id,
                    StockMovement.kind == MovementKind.PURCHASE_IN.value,
                )
            )
        )
        for movement in rows:
            product = await load_product(db, business_id, movement.product_id)
            await write_movement(
                db,
                business_id=business_id,
                product=product,
                branch_id=movement.branch_id,
                kind=MovementKind.ADJUSTMENT,
                quantity=-movement.quantity,
                unit_cost_minor=movement.unit_cost_minor,
                reference_type="bill_void",
                reference_id=bill.id,
                note=reason,
                actor_id=actor.id,
                reverses_movement_id=movement.id,
            )
            reversed_movements += 1

    bill.status = BillStatus.VOIDED.value
    bill.voided_at = utc_now()
    bill.void_reason = reason
    bill.voided_by = actor.id
    await write_audit(
        db,
        business_id=business_id,
        entity_type="supplier_bill",
        entity_id=bill.id,
        action="bill.void",
        actor=actor,
        reason=reason,
        detail={"bill_number": bill.bill_number, "amount_minor": bill.amount_minor,
                "stock_movements_reversed": reversed_movements},
    )
    await db.commit()
    return {"bill_id": bill.id, "status": bill.status, "stock_movements_reversed": reversed_movements}


async def _append_bill_payment(
    db: AsyncSession, *, bill: SupplierBill, actor: User, amount_minor: int, method: str,
    paid_at, reference: str | None, note: str | None,
) -> BillPayment:
    if amount_minor <= 0:
        raise HTTPException(status_code=422, detail="Payment amount must be greater than zero.")
    if method not in {member.value for member in PaymentMethod}:
        raise HTTPException(status_code=422, detail=f"Unknown payment method: {method}")
    paid = await _bill_paid(db, bill.id)
    if paid + amount_minor > bill.amount_minor:
        raise HTTPException(
            status_code=422,
            detail=f"That overpays the bill by {paid + amount_minor - bill.amount_minor} kobo.",
        )
    payment = BillPayment(
        bill_id=bill.id,
        business_id=bill.business_id,
        amount_minor=amount_minor,
        method=method,
        currency=bill.currency,
        paid_at=paid_at or utc_now(),
        reference=reference,
        note=note,
        actor_id=actor.id,
    )
    db.add(payment)
    await db.flush()
    new_paid = paid + amount_minor
    bill.status = BillStatus.PAID.value if new_paid >= bill.amount_minor else BillStatus.PARTIAL.value
    return payment


async def _bill_paid(db: AsyncSession, bill_id: str) -> int:
    rows = await db.scalars(select(BillPayment.amount_minor).where(BillPayment.bill_id == bill_id))
    return int(sum(rows) or 0)


async def _bill_outstanding(db: AsyncSession, bill: SupplierBill) -> int:
    return bill.amount_minor - await _bill_paid(db, bill.id)


async def get_bill(db: AsyncSession, business_id: str, bill_id: str) -> dict[str, Any]:
    return _bill_out(await _get_bill_row(db, business_id, bill_id))


async def _get_bill_row(db: AsyncSession, business_id: str, bill_id: str) -> SupplierBill:
    bill = await db.scalar(
        select(SupplierBill)
        .where(SupplierBill.id == bill_id, SupplierBill.business_id == business_id)
        .options(selectinload(SupplierBill.payments))
    )
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bill not found.")
    return bill


def _bill_out(bill: SupplierBill) -> dict[str, Any]:
    paid = sum(payment.amount_minor for payment in (bill.payments or []))
    return {
        "id": bill.id,
        "bill_number": bill.bill_number,
        "supplier_id": bill.supplier_id,
        "description": bill.description,
        "amount_minor": bill.amount_minor,
        "currency": bill.currency,
        "paid_minor": paid,
        "balance_minor": bill.amount_minor - paid,
        "status": bill.status,
        "bill_date": bill.bill_date,
        "due_date": bill.due_date,
        "received_into_stock": bill.received_into_stock,
        "void_reason": bill.void_reason,
        "created_by": bill.created_by,
        "created_at": bill.created_at,
        "payments": [
            {
                "id": payment.id,
                "amount_minor": payment.amount_minor,
                "method": payment.method,
                "paid_at": payment.paid_at,
                "reference": payment.reference,
                "reverses_payment_id": payment.reverses_payment_id,
            }
            for payment in sorted(bill.payments or [], key=lambda p: (p.paid_at, p.created_at))
        ],
    }


async def list_bills(
    db: AsyncSession, business_id: str, *, supplier_id: str | None = None,
    status_filter: str | None = None, limit: int = 100,
) -> list[dict[str, Any]]:
    stmt = (
        select(SupplierBill)
        .where(SupplierBill.business_id == business_id)
        .options(selectinload(SupplierBill.payments))
    )
    if supplier_id:
        stmt = stmt.where(SupplierBill.supplier_id == supplier_id)
    if status_filter:
        stmt = stmt.where(SupplierBill.status == status_filter)
    rows = await db.scalars(stmt.order_by(SupplierBill.bill_date.desc()).limit(min(limit, 500)))
    return [_bill_out(bill) for bill in rows]
