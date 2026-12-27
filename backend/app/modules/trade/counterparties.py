"""Customers and suppliers.

These are the counterparty records the credit features depend on: a customer's
outstanding balance is derived from their unsettled sales, a supplier's from their
unpaid bills. Nothing here stores a running balance — a balance column is a second
truth that will not agree with the invoices after the first manual correction.
"""

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import User
from app.modules.trade.models import (
    BillStatus,
    Customer,
    Sale,
    SalePayment,
    SaleStatus,
    Supplier,
    SupplierBill,
    BillPayment,
)
from app.modules.trade.common import LIKE_ESCAPE, like_pattern, write_audit


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed or None


async def create_customer(
    db: AsyncSession,
    business_id: str,
    actor: User,
    payload: dict[str, Any],
) -> Customer:
    name = _clean(payload["name"])
    if not name:
        raise HTTPException(status_code=422, detail="Customer name is required.")
    # Offline replay (Stage 6b): same reference -> 409 with the existing id.
    reference = _clean(payload.get("client_reference"))
    if reference:
        existing_id = await db.scalar(
            select(Customer.id).where(
                Customer.business_id == business_id, Customer.client_reference == reference
            )
        )
        if existing_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "message": "This customer was already recorded.",
                    "customer_id": existing_id,
                    "client_reference": reference,
                },
            )
    customer = Customer(
        business_id=business_id,
        name=name,
        phone=_clean(payload.get("phone")),
        email=_clean(payload.get("email")),
        address=_clean(payload.get("address")),
        note=_clean(payload.get("note")),
        client_reference=reference,
        created_by=actor.id,
    )
    db.add(customer)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if reference:
            existing_id = await db.scalar(
                select(Customer.id).where(
                    Customer.business_id == business_id, Customer.client_reference == reference
                )
            )
            if existing_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "message": "This customer was already recorded.",
                        "customer_id": existing_id,
                        "client_reference": reference,
                    },
                ) from exc
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A customer with this phone number already exists.",
        ) from exc
    await db.refresh(customer)
    return customer


async def list_customers(
    db: AsyncSession, business_id: str, *, search: str | None = None, limit: int = 100
) -> list[Customer]:
    stmt = select(Customer).where(Customer.business_id == business_id, Customer.is_active.is_(True))
    term = _clean(search)
    if term:
        pattern = like_pattern(term)
        stmt = stmt.where(
            or_(
                func.lower(Customer.name).like(pattern, escape=LIKE_ESCAPE),
                func.lower(Customer.phone).like(pattern, escape=LIKE_ESCAPE),
                func.lower(Customer.email).like(pattern, escape=LIKE_ESCAPE),
            )
        )
    rows = await db.scalars(stmt.order_by(Customer.name).limit(min(limit, 200)))
    return list(rows)


async def get_customer(db: AsyncSession, business_id: str, customer_id: str) -> Customer:
    customer = await db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.business_id == business_id)
    )
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    return customer


async def update_customer(
    db: AsyncSession, business_id: str, customer_id: str, actor: User, payload: dict[str, Any]
) -> Customer:
    customer = await get_customer(db, business_id, customer_id)
    changed: dict[str, Any] = {}
    for field in ("name", "phone", "email", "address", "note"):
        if field in payload:
            new_value = _clean(payload[field])
            if field == "name" and not new_value:
                # `name` is NOT NULL at rest but nullable in the PATCH schema (every field
                # there is optional), so `{"name": null}` used to reach the database and
                # fail there — a 500 from a form that cleared a required field.
                raise HTTPException(
                    status_code=422, detail="A customer needs a name; use deactivate instead."
                )
            if getattr(customer, field) != new_value:
                changed[field] = {"from": getattr(customer, field), "to": new_value}
                setattr(customer, field, new_value)
    if "is_active" in payload and bool(payload["is_active"]) != customer.is_active:
        changed["is_active"] = {"from": customer.is_active, "to": bool(payload["is_active"])}
        customer.is_active = bool(payload["is_active"])

    if changed:
        await write_audit(
            db,
            business_id=business_id,
            entity_type="customer",
            entity_id=customer.id,
            action="customer.update",
            actor=actor,
            detail=changed,
        )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A customer with this phone number already exists.",
        ) from exc
    await db.refresh(customer)
    return customer


async def customer_balance(db: AsyncSession, business_id: str, customer_id: str) -> dict[str, Any]:
    """What this customer still owes, derived from their invoices and payments."""
    await get_customer(db, business_id, customer_id)
    sales = list(
        await db.scalars(
            select(Sale).where(
                Sale.business_id == business_id,
                Sale.customer_id == customer_id,
                Sale.status != SaleStatus.VOIDED.value,
            )
        )
    )
    invoiced = sum(sale.total_minor for sale in sales)
    if sales:
        paid = await db.scalar(
            select(func.coalesce(func.sum(SalePayment.amount_minor), 0)).where(
                SalePayment.sale_id.in_([sale.id for sale in sales])
            )
        )
    else:
        paid = 0
    return {
        "customer_id": customer_id,
        "invoices": len(sales),
        "invoiced_minor": invoiced,
        "received_minor": int(paid or 0),
        "outstanding_minor": invoiced - int(paid or 0),
        "currency": sales[0].currency if sales else None,
    }


# ------------------------------------------------------------- suppliers ---


async def create_supplier(
    db: AsyncSession, business_id: str, actor: User, payload: dict[str, Any]
) -> Supplier:
    name = _clean(payload["name"])
    if not name:
        raise HTTPException(status_code=422, detail="Supplier name is required.")
    reference = _clean(payload.get("client_reference"))
    if reference:
        existing_id = await db.scalar(
            select(Supplier.id).where(
                Supplier.business_id == business_id, Supplier.client_reference == reference
            )
        )
        if existing_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "message": "This supplier was already recorded.",
                    "supplier_id": existing_id,
                    "client_reference": reference,
                },
            )
    supplier = Supplier(
        business_id=business_id,
        name=name,
        phone=_clean(payload.get("phone")),
        email=_clean(payload.get("email")),
        contact_name=_clean(payload.get("contact_name")),
        category=_clean(payload.get("category")),
        note=_clean(payload.get("note")),
        client_reference=reference,
        created_by=actor.id,
    )
    db.add(supplier)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if reference:
            existing_id = await db.scalar(
                select(Supplier.id).where(
                    Supplier.business_id == business_id, Supplier.client_reference == reference
                )
            )
            if existing_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "message": "This supplier was already recorded.",
                        "supplier_id": existing_id,
                        "client_reference": reference,
                    },
                ) from exc
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A supplier with this phone number already exists.",
        ) from exc
    await db.refresh(supplier)
    return supplier


async def list_suppliers(db: AsyncSession, business_id: str, *, search: str | None = None) -> list[Supplier]:
    stmt = select(Supplier).where(Supplier.business_id == business_id, Supplier.is_active.is_(True))
    term = _clean(search)
    if term:
        stmt = stmt.where(
            func.lower(Supplier.name).like(like_pattern(term), escape=LIKE_ESCAPE)
        )
    rows = await db.scalars(stmt.order_by(Supplier.name).limit(200))
    return list(rows)


async def get_supplier(db: AsyncSession, business_id: str, supplier_id: str) -> Supplier:
    supplier = await db.scalar(
        select(Supplier).where(Supplier.id == supplier_id, Supplier.business_id == business_id)
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found.")
    return supplier


async def update_supplier(
    db: AsyncSession, business_id: str, supplier_id: str, actor: User, payload: dict[str, Any]
) -> Supplier:
    supplier = await get_supplier(db, business_id, supplier_id)
    changed: dict[str, Any] = {}
    for field in ("name", "phone", "email", "contact_name", "category", "note"):
        if field in payload:
            new_value = _clean(payload[field])
            if field == "name" and not new_value:
                raise HTTPException(
                    status_code=422, detail="A supplier needs a name; use deactivate instead."
                )
            if getattr(supplier, field) != new_value:
                changed[field] = {"from": getattr(supplier, field), "to": new_value}
                setattr(supplier, field, new_value)
    if "is_active" in payload and bool(payload["is_active"]) != supplier.is_active:
        changed["is_active"] = {"from": supplier.is_active, "to": bool(payload["is_active"])}
        supplier.is_active = bool(payload["is_active"])
    if changed:
        await write_audit(
            db,
            business_id=business_id,
            entity_type="supplier",
            entity_id=supplier.id,
            action="supplier.update",
            actor=actor,
            detail=changed,
        )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A supplier with this phone number already exists.",
        ) from exc
    await db.refresh(supplier)
    return supplier


async def supplier_payable(db: AsyncSession, business_id: str, supplier_id: str) -> dict[str, Any]:
    bills = list(
        await db.scalars(
            select(SupplierBill).where(
                SupplierBill.business_id == business_id,
                SupplierBill.supplier_id == supplier_id,
                SupplierBill.status != BillStatus.VOIDED.value,
            )
        )
    )
    billed = sum(bill.amount_minor for bill in bills)
    if bills:
        paid = await db.scalar(
            select(func.coalesce(func.sum(BillPayment.amount_minor), 0)).where(
                BillPayment.bill_id.in_([bill.id for bill in bills])
            )
        )
    else:
        paid = 0
    return {
        "supplier_id": supplier_id,
        "bills": len(bills),
        "billed_minor": billed,
        "paid_minor": int(paid or 0),
        "outstanding_minor": billed - int(paid or 0),
        "currency": bills[0].currency if bills else None,
    }
