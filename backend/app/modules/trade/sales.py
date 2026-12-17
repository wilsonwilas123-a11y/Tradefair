"""Invoicing: sales, line items, partial payments, refunds and voids.

The invariants this module exists to protect, all of them from the brief:

* **A sale is never edited.** Lines, prices and totals are fixed at creation. A
  mistake is voided and re-issued, or corrected with a payment/refund row. There is
  no update path for an invoice, deliberately: "controlled reversals" is the phrase
  in the requirements, and it is the only way the books can be explained afterwards.
* **Partial payments are first-class.** `paid` is the sum of payment rows, which may
  be negative (refunds). Status is derived from that sum on every write.
* **Overpayment is rejected, not stored.** A customer credit ledger does not exist
  yet, so ₦10,005 against a ₦10,000 invoice would create cash with nowhere to be
  reconciled. The trader discounts instead, or enters the right amount.
* **Stock moves exactly once per invoice**, and a void restores exactly what that
  invoice took, by walking the sale's own movements.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.trade.catalogue import parse_timestamp
from app.modules.trade.common import (
    load_product,
    money_from_quantity,
    next_identifier,
    resolve_branch,
    stock_on_hand,
    to_decimal,
    write_audit,
    write_movement,
)
from app.modules.trade.counterparties import get_customer
from app.modules.trade.models import (
    Customer,
    MovementKind,
    PaymentMethod,
    Sale,
    SaleItem,
    SalePayment,
    SaleStatus,
    StockMovement,
)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed or None


def _settle(sale: Sale, paid_minor: int) -> None:
    """Derive status from money received. Never called with client-supplied status."""
    if sale.status == SaleStatus.VOIDED.value:
        return
    if paid_minor <= 0:
        sale.status = SaleStatus.UNPAID.value
    elif paid_minor < sale.total_minor:
        sale.status = SaleStatus.PARTIAL.value
    else:
        sale.status = SaleStatus.SETTLED.value


async def _paid_minor(db: AsyncSession, sale_id: str) -> int:
    """Net cash received: payments minus any refunds already booked."""
    rows = await db.scalars(select(SalePayment.amount_minor).where(SalePayment.sale_id == sale_id))
    return int(sum(rows) or 0)


async def create_sale(
    db: AsyncSession,
    business_id: str,
    seller_code: str,
    currency: str,
    actor: User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Write an invoice with its lines, stock movements and any payments, atomically.

    `client_reference` is the mobile app's id for this sale. A retry after a dropped
    network connection hits the unique constraint and answers 409 with the existing
    invoice's id, so the trader cannot be charged twice for one basket.
    """
    branch = await resolve_branch(db, business_id, payload.get("branch_id"))

    customer: Customer | None = None
    if payload.get("customer_id"):
        customer = await get_customer(db, business_id, payload["customer_id"])

    lines = payload.get("lines") or []
    if not lines:
        raise HTTPException(status_code=422, detail="A sale needs at least one line.")

    prepared: list[dict[str, Any]] = []
    needed = [line["product_id"] for line in lines]
    on_hand = await stock_on_hand(db, business_id, needed, branch_id=branch.id)
    # What the lines so far in this same basket have already taken. Two lines naming the
    # same product are one demand, not two independent ones: checking each against the
    # full on-hand figure let `4 + 4` walk out of a shop holding 5 and leave the count at
    # minus three, which is exactly the negative stock this guard exists to prevent.
    claimed: dict[str, Decimal] = {}

    for line in lines:
        product = await load_product(db, business_id, line["product_id"])
        quantity = to_decimal(line.get("quantity", 0))
        if quantity <= 0:
            raise HTTPException(
                status_code=422, detail=f"{product.name}: quantity must be greater than zero."
            )
        unit_price = line.get("unit_price_minor")
        if unit_price is None:
            unit_price = product.sale_price_minor
        if unit_price is None:
            raise HTTPException(
                status_code=422,
                detail=f"{product.name} has no price; pass unit_price_minor or set one.",
            )
        unit_price = int(unit_price)
        if unit_price < 0:
            raise HTTPException(status_code=422, detail="Unit price cannot be negative.")

        if product.track_stock:
            available = on_hand.get(product.id, Decimal("0.000"))
            already = claimed.get(product.id, Decimal("0.000"))
            wanted = already + quantity
            if available < wanted:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Not enough stock for {product.name}: {float(available)} "
                        f"{product.unit} on hand, {float(wanted)} requested"
                        + (" across these lines" if already else "")
                        + "."
                    ),
                )
            claimed[product.id] = wanted

        prepared.append(
            {
                "product": product,
                "quantity": quantity,
                "unit_price_minor": unit_price,
                "line_total_minor": money_from_quantity(quantity, unit_price),
                # Cost is snapshotted now so gross profit stays computable after
                # the next delivery changes the average.
                "unit_cost_minor": (
                    product.avg_cost_minor
                    if product.avg_cost_minor is not None
                    else product.cost_price_minor
                ),
            }
        )

    subtotal = sum(item["line_total_minor"] for item in prepared)
    discount = int(payload.get("discount_minor") or 0)
    if discount < 0:
        raise HTTPException(status_code=422, detail="Discount cannot be negative.")
    if discount > subtotal:
        raise HTTPException(
            status_code=422, detail="Discount cannot exceed the value of the sale."
        )
    total = subtotal - discount

    sale = Sale(
        business_id=business_id,
        branch_id=branch.id,
        customer_id=customer.id if customer else None,
        receipt_number=await next_identifier(
            db, table=Sale, column=Sale.receipt_number, business_id=business_id,
            seller_code=seller_code, kind="SL",
        ),
        client_reference=_clean(payload.get("client_reference")),
        currency=currency,
        subtotal_minor=subtotal,
        discount_minor=discount,
        total_minor=total,
        status=SaleStatus.UNPAID.value,
        notes=_clean(payload.get("notes")),
        occurred_at=parse_timestamp(payload.get("occurred_at"), field="occurred_at") or utc_now(),
        created_by=actor.id,
    )
    db.add(sale)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        reference = _clean(payload.get("client_reference"))
        existing = None
        if reference:
            existing = await db.scalar(
                select(Sale.id).where(
                    Sale.business_id == business_id, Sale.client_reference == reference
                )
            )
        if existing is None:
            # The only other constraint on this row is (business_id, receipt_number), so
            # another transaction allocated the same number between our read and our write.
            # Reporting it as a duplicate basket would be actively wrong: the trader's
            # first copy is not in the database and they would go looking for it.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Two invoices were numbered at the same moment. Retry this sale.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "This sale was already recorded.",
                "sale_id": existing,
                "client_reference": reference,
            },
        ) from exc

    for item in prepared:
        db.add(
            SaleItem(
                sale_id=sale.id,
                product_id=item["product"].id,
                description=item["product"].name,
                quantity=item["quantity"],
                unit_price_minor=item["unit_price_minor"],
                line_total_minor=item["line_total_minor"],
                unit_cost_minor=item["unit_cost_minor"],
                track_stock=item["product"].track_stock,
            )
        )
    await db.flush()

    for item in prepared:
        if not item["product"].track_stock:
            continue
        await write_movement(
            db,
            business_id=business_id,
            product=item["product"],
            branch_id=branch.id,
            kind=MovementKind.SALE_OUT,
            quantity=-item["quantity"],
            unit_cost_minor=item["unit_cost_minor"],
            reference_type="sale",
            reference_id=sale.id,
            actor_id=actor.id,
            occurred_at=sale.occurred_at,
        )

    for payment in payload.get("payments") or []:
        await _append_payment(
            db,
            sale=sale,
            actor=actor,
            amount_minor=int(payment["amount_minor"]),
            method=str(payment.get("method") or PaymentMethod.CASH.value),
            paid_at=parse_timestamp(payment.get("paid_at"), field="paid_at"),
            reference=_clean(payment.get("reference")),
            note=None,
        )

    paid = await _paid_minor(db, sale.id)
    _settle(sale, paid)

    await write_audit(
        db,
        business_id=business_id,
        entity_type="sale",
        entity_id=sale.id,
        action="sale.create",
        actor=actor,
        detail={
            "receipt_number": sale.receipt_number,
            "total_minor": total,
            "received_minor": paid,
            "lines": len(prepared),
            "branch_id": branch.id,
        },
    )
    await db.commit()
    return await get_sale(db, business_id, sale.id)


async def _append_payment(
    db: AsyncSession,
    *,
    sale: Sale,
    actor: User,
    amount_minor: int,
    method: str,
    paid_at: datetime | None,
    reference: str | None,
    note: str | None,
) -> SalePayment:
    if amount_minor <= 0:
        raise HTTPException(
            status_code=422,
            detail="Payment amount must be greater than zero; use a refund to take money back.",
        )
    if method not in {member.value for member in PaymentMethod}:
        raise HTTPException(status_code=422, detail=f"Unknown payment method: {method}")
    paid_so_far = await _paid_minor(db, sale.id)
    if paid_so_far + amount_minor > sale.total_minor:
        raise HTTPException(
            status_code=422,
            detail=(
                f"That overpays the invoice by "
                f"{paid_so_far + amount_minor - sale.total_minor} kobo. "
                "Apply a discount instead, or enter the exact balance."
            ),
        )
    payment = SalePayment(
        sale_id=sale.id,
        business_id=sale.business_id,
        amount_minor=amount_minor,
        method=method,
        currency=sale.currency,
        paid_at=paid_at or utc_now(),
        reference=reference,
        note=note,
        actor_id=actor.id,
    )
    db.add(payment)
    await db.flush()
    _settle(sale, paid_so_far + amount_minor)
    # One trail entry per money movement, whether it arrived with the invoice or a
    # week later. A payment that is only visible inside a "sale.create" record is a
    # payment nobody can find when they reconcile the till.
    await write_audit(
        db,
        business_id=sale.business_id,
        entity_type="sale_payment",
        entity_id=payment.id,
        action="payment.record",
        actor=actor,
        detail={
            "sale_id": sale.id,
            "receipt_number": sale.receipt_number,
            "amount_minor": amount_minor,
            "method": method,
            "balance_after_minor": sale.total_minor - (paid_so_far + amount_minor),
        },
    )
    return payment


async def record_sale_payment(
    db: AsyncSession, business_id: str, sale_id: str, actor: User, payload: dict[str, Any],
    *, branch_pin: str | None = None,
) -> dict[str, Any]:
    sale = await _get_sale_row(db, business_id, sale_id, branch_pin=branch_pin)
    if sale.status == SaleStatus.VOIDED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This invoice has been voided."
        )
    payment = await _append_payment(
        db,
        sale=sale,
        actor=actor,
        amount_minor=int(payload["amount_minor"]),
        method=str(payload.get("method") or PaymentMethod.CASH.value),
        paid_at=parse_timestamp(payload.get("paid_at"), field="paid_at"),
        reference=_clean(payload.get("reference")),
        note=_clean(payload.get("note")),
    )
    paid = await _paid_minor(db, sale.id)
    await db.commit()
    return {
        "payment_id": payment.id,
        "sale_id": sale.id,
        "received_minor": paid,
        "balance_minor": sale.total_minor - paid,
        "status": sale.status,
    }


async def refund_sale_payment(
    db: AsyncSession, business_id: str, sale_id: str, payment_id: str, actor: User,
    payload: dict[str, Any], *, branch_pin: str | None = None,
) -> dict[str, Any]:
    """Append a negative payment that points back at the one it reverses.

    The original row is untouched. Refunding by deleting a payment would rewrite the
    trader's cash history, which is precisely the "silently overwrite financial
    records" failure the brief rules out.
    """
    sale = await _get_sale_row(db, business_id, sale_id, branch_pin=branch_pin)
    original = await db.scalar(
        select(SalePayment).where(SalePayment.id == payment_id, SalePayment.sale_id == sale.id)
    )
    if original is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")
    if original.amount_minor < 0:
        raise HTTPException(
            status_code=422, detail="That row is already a refund; it cannot be refunded."
        )

    refunded_rows = await db.scalars(
        select(SalePayment.amount_minor).where(SalePayment.reverses_payment_id == original.id)
    )
    refunded = -int(sum(refunded_rows) or 0)  # refunds are stored negative
    remaining = original.amount_minor - refunded
    amount = int(payload["amount_minor"])
    if amount <= 0:
        raise HTTPException(status_code=422, detail="Refund amount must be greater than zero.")
    if amount > remaining:
        raise HTTPException(
            status_code=422,
            detail=f"Only {remaining} kobo of that payment is still unrefunded.",
        )

    refund = SalePayment(
        sale_id=sale.id,
        business_id=sale.business_id,
        amount_minor=-amount,
        method=original.method,
        currency=sale.currency,
        paid_at=parse_timestamp(payload.get("paid_at"), field="paid_at") or utc_now(),
        reference=_clean(payload.get("reference")),
        note=_clean(payload.get("reason")),
        actor_id=actor.id,
        reverses_payment_id=original.id,
    )
    db.add(refund)
    await db.flush()

    paid = await _paid_minor(db, sale.id)
    _settle(sale, paid)
    await write_audit(
        db,
        business_id=business_id,
        entity_type="sale_payment",
        entity_id=refund.id,
        action="payment.refund",
        actor=actor,
        reason=_clean(payload.get("reason")),
        detail={
            "sale_id": sale.id,
            "reverses_payment_id": original.id,
            "amount_minor": -amount,
            "received_after_minor": paid,
        },
    )
    await db.commit()
    return {
        "refund_id": refund.id,
        "sale_id": sale.id,
        "received_minor": paid,
        "balance_minor": sale.total_minor - paid,
        "status": sale.status,
    }


async def void_sale(
    db: AsyncSession, business_id: str, seller_code: str, sale_id: str, actor: User,
    payload: dict[str, Any], *, branch_pin: str | None = None,
) -> dict[str, Any]:
    """Cancel an invoice: stock back out, money dealt with explicitly, rows preserved."""
    sale = await _get_sale_row(db, business_id, sale_id, branch_pin=branch_pin)
    if sale.status == SaleStatus.VOIDED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This invoice is already voided."
        )
    reason = _clean(payload.get("reason"))
    if not reason or len(reason) < 3:
        raise HTTPException(
            status_code=422, detail="A void needs a real reason — it goes in the audit trail."
        )

    # Money first. Restoring stock and then discovering the caller did not say what to do
    # with the cash relied on the transaction being rolled back to undo it — correct by
    # accident, and one `db.commit()` added to an earlier step in the same request would
    # have left an invoice that gave its stock back while still showing the money received.
    payments = list(
        await db.scalars(select(SalePayment).where(SalePayment.sale_id == sale.id))
    )
    received = sum(payment.amount_minor for payment in payments)
    if received > 0 and payload.get("payment_handling") != "issue_refund":
        raise HTTPException(
            status_code=422,
            detail=(
                f"{received} kobo has been received on this invoice. Voiding must "
                "say what happens to it: payment_handling='issue_refund' writes the "
                "reversing payment rows. Money is never left recorded as received "
                "against a cancelled invoice."
            ),
        )

    movements = await db.scalars(
        select(StockMovement).where(
            StockMovement.business_id == business_id,
            StockMovement.reference_type == "sale",
            StockMovement.reference_id == sale.id,
            StockMovement.kind == MovementKind.SALE_OUT.value,
        )
    )
    restored: list[dict[str, Any]] = []
    for movement in list(movements):
        product = await load_product(db, business_id, movement.product_id)
        reversal = await write_movement(
            db,
            business_id=business_id,
            product=product,
            branch_id=movement.branch_id,
            kind=MovementKind.VOID_REVERSAL,
            quantity=-movement.quantity,  # stored negative, so this is positive
            unit_cost_minor=movement.unit_cost_minor,
            reference_type="sale_void",
            reference_id=sale.id,
            note=reason,
            actor_id=actor.id,
            reverses_movement_id=movement.id,
        )
        restored.append({"movement_id": reversal.id, "product_id": product.id,
                         "quantity": float(-movement.quantity)})

    refunds: list[str] = []
    if received > 0:
        originals = [payment for payment in payments if payment.amount_minor > 0]
        for payment in originals:
            refunded_rows = await db.scalars(
                select(SalePayment.amount_minor).where(
                    SalePayment.reverses_payment_id == payment.id
                )
            )
            outstanding = payment.amount_minor + int(sum(refunded_rows) or 0)
            if outstanding <= 0:
                continue
            refund = SalePayment(
                sale_id=sale.id,
                business_id=sale.business_id,
                amount_minor=-outstanding,
                method=payment.method,
                currency=sale.currency,
                paid_at=utc_now(),
                reference=None,
                note=f"Void of {sale.receipt_number}: {reason}",
                actor_id=actor.id,
                reverses_payment_id=payment.id,
            )
            db.add(refund)
            await db.flush()
            refunds.append(refund.id)

    sale.status = SaleStatus.VOIDED.value
    sale.voided_at = utc_now()
    sale.void_reason = reason
    sale.voided_by = actor.id

    await write_audit(
        db,
        business_id=business_id,
        entity_type="sale",
        entity_id=sale.id,
        action="sale.void",
        actor=actor,
        reason=reason,
        detail={
            "receipt_number": sale.receipt_number,
            "total_minor": sale.total_minor,
            "stock_restored": restored,
            "refund_payment_ids": refunds,
        },
    )
    await db.commit()
    return {
        "sale_id": sale.id,
        "status": sale.status,
        "stock_restored": restored,
        "refunds_written": len(refunds),
    }


async def get_sale(
    db: AsyncSession, business_id: str, sale_id: str, *, branch_pin: str | None = None
) -> dict[str, Any]:
    return _sale_out(await _get_sale_row(db, business_id, sale_id, branch_pin=branch_pin))


async def _get_sale_row(
    db: AsyncSession, business_id: str, sale_id: str, *, branch_pin: str | None = None
) -> Sale:
    # The relationships are always loaded: _sale_out() touches them, and a lazy
    # load inside an async request would raise MissingGreenlet instead of working.
    stmt = (
        select(Sale)
        .where(Sale.id == sale_id, Sale.business_id == business_id)
        .options(selectinload(Sale.items), selectinload(Sale.payments))
    )
    # Filtering the SELECT rather than checking afterwards means a branch-confined
    # actor cannot void, refund or pay an invoice at another stall even by guessing
    # its id: the row is simply not there for them, same 404 as another business's.
    if branch_pin is not None:
        stmt = stmt.where(Sale.branch_id == branch_pin)
    sale = await db.scalar(stmt)
    if sale is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found.")
    return sale


def _sale_out(sale: Sale) -> dict[str, Any]:
    payments = list(sale.payments or [])
    received = sum(payment.amount_minor for payment in payments)
    return {
        "id": sale.id,
        "receipt_number": sale.receipt_number,
        "client_reference": sale.client_reference,
        "branch_id": sale.branch_id,
        "customer_id": sale.customer_id,
        "customer_name": sale.customer.name if sale.customer else None,
        "status": sale.status,
        "currency": sale.currency,
        "subtotal_minor": sale.subtotal_minor,
        "discount_minor": sale.discount_minor,
        "total_minor": sale.total_minor,
        "received_minor": received,
        "balance_minor": sale.total_minor - received,
        "notes": sale.notes,
        "occurred_at": sale.occurred_at,
        "created_at": sale.created_at,
        "voided_at": sale.voided_at,
        "void_reason": sale.void_reason,
        "created_by": sale.created_by,
        "items": [
            {
                "id": item.id,
                "product_id": item.product_id,
                "description": item.description,
                "quantity": float(item.quantity),
                "unit_price_minor": item.unit_price_minor,
                "line_total_minor": item.line_total_minor,
                "unit_cost_minor": item.unit_cost_minor,
                "track_stock": item.track_stock,
            }
            for item in (sale.items or [])
        ],
        "payments": [
            {
                "id": payment.id,
                "amount_minor": payment.amount_minor,
                "method": payment.method,
                "paid_at": payment.paid_at,
                "reference": payment.reference,
                "note": payment.note,
                "reverses_payment_id": payment.reverses_payment_id,
            }
            for payment in sorted(payments, key=lambda p: (p.paid_at, p.created_at))
        ],
    }


async def list_sales(
    db: AsyncSession,
    business_id: str,
    *,
    status_filter: str | None = None,
    customer_id: str | None = None,
    branch_id: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    stmt = (
        select(Sale)
        .options(selectinload(Sale.items), selectinload(Sale.payments), selectinload(Sale.customer))
        .where(Sale.business_id == business_id)
    )
    if status_filter:
        stmt = stmt.where(Sale.status == status_filter)
    if customer_id:
        stmt = stmt.where(Sale.customer_id == customer_id)
    if branch_id:
        stmt = stmt.where(Sale.branch_id == branch_id)
    if date_from is not None:
        stmt = stmt.where(Sale.occurred_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Sale.occurred_at < date_to)
    rows = await db.scalars(
        stmt.order_by(Sale.occurred_at.desc(), Sale.created_at.desc()).limit(
            min(limit, 200)
        ).offset(max(offset, 0))
    )
    return [_sale_out(sale) for sale in rows]
