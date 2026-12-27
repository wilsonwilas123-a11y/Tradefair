"""Catalogue and stock.

`Product` deliberately has **no quantity column**. On-hand is the sum of
`stock_movements`, so the number a trader sees is always explainable by the receipts,
sales, transfers and counts that produced it. When the sum looks wrong, the movements
are the evidence; a stored quantity would just be a second, disagreeing answer.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import LAGOS_TZ, utc_now
from app.modules.auth.models import User
from app.modules.trade.common import (
    LIKE_ESCAPE,
    like_pattern,
    load_product,
    resolve_branch,
    stock_on_hand,
    to_decimal,
    write_audit,
    write_movement,
)
from app.modules.trade.models import (
    MovementKind,
    Product,
    StockMovement,
)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed or None


async def create_product(
    db: AsyncSession, business_id: str, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Returns the derived view (with `on_hand`), not the ORM row: a route that answers
    201 with a product must include the field the response model promises."""
    name = _clean(payload["name"])
    if not name:
        raise HTTPException(status_code=422, detail="Product name is required.")
    sale_price = payload.get("sale_price_minor")
    cost_price = payload.get("cost_price_minor")
    for label, value in (("sale_price_minor", sale_price), ("cost_price_minor", cost_price)):
        if value is not None and int(value) < 0:
            raise HTTPException(status_code=422, detail=f"{label} cannot be negative.")

    # Offline replay (Stage 6b): the same client_reference already produced
    # this product - answer with its id rather than creating a twin. The
    # pre-check handles the ordinary retry; the IntegrityError branch below
    # covers the race where two copies land at once.
    reference = _clean(payload.get("client_reference"))
    if reference:
        existing_id = await db.scalar(
            select(Product.id).where(
                Product.business_id == business_id, Product.client_reference == reference
            )
        )
        if existing_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "message": "This product was already recorded.",
                    "product_id": existing_id,
                    "client_reference": reference,
                },
            )

    product = Product(
        business_id=business_id,
        name=name,
        sku=_clean(payload.get("sku")),
        barcode=_clean(payload.get("barcode")),
        category=_clean(payload.get("category")),
        unit=_clean(payload.get("unit")) or "pc",
        track_stock=bool(payload.get("track_stock", True)),
        sale_price_minor=int(sale_price) if sale_price is not None else None,
        cost_price_minor=int(cost_price) if cost_price is not None else None,
        # A product's opening average cost is its stated cost until a delivery says otherwise.
        avg_cost_minor=int(cost_price) if cost_price is not None else None,
        reorder_level=(
            to_decimal(payload["reorder_level"], field="reorder_level")
            if payload.get("reorder_level") is not None
            else None
        ),
        note=_clean(payload.get("note")),
        client_reference=reference,
        created_by=actor.id,
    )
    db.add(product)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if reference:
            existing_id = await db.scalar(
                select(Product.id).where(
                    Product.business_id == business_id, Product.client_reference == reference
                )
            )
            if existing_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "message": "This product was already recorded.",
                        "product_id": existing_id,
                        "client_reference": reference,
                    },
                ) from exc
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A product with this SKU already exists."
        ) from exc
    await db.refresh(product)
    await write_audit(
        db,
        business_id=business_id,
        entity_type="product",
        entity_id=product.id,
        action="product.create",
        actor=actor,
        detail={"name": product.name, "sku": product.sku},
    )
    await db.commit()
    on_hand = await stock_on_hand(db, business_id, [product.id])
    return _product_out(product, on_hand)


async def list_products(
    db: AsyncSession,
    business_id: str,
    *,
    search: str | None = None,
    include_inactive: bool = False,
    branch_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    stmt = select(Product).where(Product.business_id == business_id)
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))
    term = _clean(search)
    if term:
        pattern = like_pattern(term)
        stmt = stmt.where(
            func.lower(Product.name).like(pattern, escape=LIKE_ESCAPE)
            | func.lower(Product.sku).like(pattern, escape=LIKE_ESCAPE)
        )
    products = list(await db.scalars(stmt.order_by(Product.name).limit(min(limit, 200))))
    on_hand = await stock_on_hand(db, business_id, [p.id for p in products], branch_id=branch_id)
    return [_product_out(product, on_hand) for product in products]


async def get_product(
    db: AsyncSession, business_id: str, product_id: str, *, branch_id: str | None = None
) -> dict[str, Any]:
    product = await load_product(db, business_id, product_id)
    on_hand = await stock_on_hand(db, business_id, [product.id], branch_id=branch_id)
    return _product_out(product, on_hand)


def _product_out(product: Product, on_hand: dict[str, Decimal]) -> dict[str, Any]:
    return {
        "id": product.id,
        "name": product.name,
        "sku": product.sku,
        "client_reference": product.client_reference,
        "barcode": product.barcode,
        "category": product.category,
        "unit": product.unit,
        "track_stock": product.track_stock,
        "sale_price_minor": product.sale_price_minor,
        "cost_price_minor": product.cost_price_minor,
        "avg_cost_minor": product.avg_cost_minor,
        "reorder_level": float(product.reorder_level) if product.reorder_level is not None else None,
        # `None` for a service, never a fake 0 — a delivery fee does not have stock.
        "on_hand": (
            float(on_hand.get(product.id, Decimal("0.000"))) if product.track_stock else None
        ),
        "note": product.note,
        "is_active": product.is_active,
        "created_at": product.created_at,
    }


async def update_product(
    db: AsyncSession, business_id: str, product_id: str, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Catalogue fields and prices. Stock is not settable here — only via movements.

    Price edits are audited. A trader who later disputes a charge needs to know the
    price moved on 3rd December, not that it "is" ₦800.
    """
    product = await load_product(db, business_id, product_id)
    changed: dict[str, Any] = {}

    for field in ("name", "sku", "barcode", "category", "unit", "note"):
        if field in payload:
            new_value = _clean(payload[field]) if field != "unit" else _clean(payload[field]) or "pc"
            if field == "name" and not new_value:
                raise HTTPException(
                    status_code=422, detail="A product needs a name; use is_active=false instead."
                )
            if getattr(product, field) != new_value:
                changed[field] = {"from": getattr(product, field), "to": new_value}
                setattr(product, field, new_value)

    new_cost: int | None = None
    cost_given = False
    for field in ("sale_price_minor", "cost_price_minor"):
        if field in payload:
            raw = payload[field]
            if raw is not None and int(raw) < 0:
                raise HTTPException(status_code=422, detail=f"{field} cannot be negative.")
            new_value = int(raw) if raw is not None else None
            if field == "cost_price_minor":
                cost_given, new_cost = True, new_value
            if getattr(product, field) != new_value:
                changed[field] = {"from": getattr(product, field), "to": new_value}
                setattr(product, field, new_value)

    # A stated cost is the trader correcting the record. It has to reach `avg_cost_minor`
    # whenever there is no stock to average against — otherwise the edit changes the price
    # on the label while cost of goods sold keeps using the old figure, and gross profit
    # quietly overstates. Once stock exists the average is earned by deliveries and a label
    # edit does not rewrite it.
    if cost_given and new_cost is not None:
        on_hand_now = await stock_on_hand(db, business_id, [product.id])
        if (on_hand_now.get(product.id) or Decimal("0")) <= 0 or product.avg_cost_minor is None:
            if product.avg_cost_minor != new_cost:
                changed["avg_cost_minor"] = {
                    "from": product.avg_cost_minor,
                    "to": new_cost,
                    "reason": "no stock on hand to average against",
                }
                product.avg_cost_minor = new_cost

    if "track_stock" in payload and bool(payload["track_stock"]) != product.track_stock:
        on_hand = await stock_on_hand(db, business_id, [product.id])
        if not payload["track_stock"] and on_hand.get(product.id, Decimal("0")) != 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Stock is still recorded against this product; reverse it first.",
            )
        changed["track_stock"] = {"from": product.track_stock, "to": bool(payload["track_stock"])}
        product.track_stock = bool(payload["track_stock"])

    if "is_active" in payload and bool(payload["is_active"]) != product.is_active:
        changed["is_active"] = {"from": product.is_active, "to": bool(payload["is_active"])}
        product.is_active = bool(payload["is_active"])

    if changed:
        await write_audit(
            db,
            business_id=business_id,
            entity_type="product",
            entity_id=product.id,
            action="product.update",
            actor=actor,
            detail=changed,
        )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A product with this SKU already exists."
        ) from exc
    await db.refresh(product)
    on_hand = await stock_on_hand(db, business_id, [product.id])
    return _product_out(product, on_hand)


async def receive_stock(
    db: AsyncSession, business_id: str, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Goods arrived. Creates one movement per line, and optionally records the bill.

    Offline replay (Stage 6b): a retried receive must not double-book stock.
    Dedup is check-then-write on `(business_id, client_reference)` over the
    movements this op stamped — there is no unique constraint to lean on,
    because one receive legitimately writes many movements under one
    reference. The outbox replays serially and references are per-op device
    UUIDs, so the pre-check is the guard; see the StockMovement model note.
    """
    branch = await resolve_branch(db, business_id, payload.get("branch_id"))
    lines = payload["lines"]
    if not lines:
        raise HTTPException(status_code=422, detail="At least one line is required.")
    reference = _clean(payload.get("client_reference"))
    if reference:
        existing_ids = list(await db.scalars(
            select(StockMovement.id).where(
                StockMovement.business_id == business_id,
                StockMovement.client_reference == reference,
            )
        ))
        if existing_ids:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "message": "This delivery was already recorded.",
                    "movement_ids": existing_ids,
                    "client_reference": reference,
                },
            )

    movements: list[dict[str, Any]] = []
    total_value = 0
    for line in lines:
        product = await load_product(db, business_id, line["product_id"])
        if not product.track_stock:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{product.name} is not stock-tracked, so it cannot be received "
                    "into stock. Sell it directly instead."
                ),
            )
        quantity = to_decimal(line["quantity"])
        if quantity <= 0:
            raise HTTPException(
                status_code=422, detail="Received quantity must be greater than zero."
            )
        unit_cost = int(line["unit_price_minor"]) if line.get("unit_price_minor") is not None else None
        if unit_cost is not None and unit_cost < 0:
            raise HTTPException(status_code=422, detail="Unit cost cannot be negative.")
        movement = await write_movement(
            db,
            business_id=business_id,
            product=product,
            branch_id=branch.id,
            kind=MovementKind.PURCHASE_IN,
            quantity=quantity,
            unit_cost_minor=unit_cost,
            reference_type="manual",
            note=_clean(payload.get("note")),
            actor_id=actor.id,
            occurred_at=parse_timestamp(payload.get("occurred_at")),
            update_average_cost=unit_cost is not None,
            client_reference=reference,
        )
        if unit_cost is not None:
            total_value += int((quantity * Decimal(unit_cost)).to_integral_value(rounding="ROUND_HALF_UP"))
        movements.append(
            {
                "movement_id": movement.id,
                "product_id": product.id,
                "name": product.name,
                "quantity": float(quantity),
                "unit_cost_minor": unit_cost,
            }
        )

    await write_audit(
        db,
        business_id=business_id,
        entity_type="stock",
        entity_id=branch.id,
        action="stock.receive",
        actor=actor,
        reason=_clean(payload.get("note")),
        detail={"lines": len(movements), "value_minor": total_value, "branch_id": branch.id,
                "client_reference": reference},
    )
    await db.commit()
    return {"branch_id": branch.id, "movements": movements, "value_minor": total_value}


async def adjust_stock(
    db: AsyncSession, business_id: str, actor: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Stock count correction. A reason is mandatory and the trail is written.

    Two input shapes are supported because they mean different things and are easy
    to confuse: `quantity` is a signed delta (short/over), `counted_quantity` is the
    number actually on the shelf and is converted to a delta against the current
    figure. Allowing both silently would let a mis-keyed count invent stock.
    """
    if payload.get("quantity") is None and payload.get("counted_quantity") is None:
        raise HTTPException(
            status_code=422, detail="Provide either quantity (delta) or counted_quantity."
        )
    if payload.get("quantity") is not None and payload.get("counted_quantity") is not None:
        raise HTTPException(
            status_code=422, detail="Provide only one of quantity or counted_quantity."
        )

    # Offline replay (Stage 6b), checked before any delta is computed: for a
    # counted_quantity retry the "right" delta changed the moment the first
    # attempt landed, so recomputing would invent a second adjustment.
    reference = _clean(payload.get("client_reference"))
    if reference:
        existing_id = await db.scalar(
            select(StockMovement.id).where(
                StockMovement.business_id == business_id,
                StockMovement.client_reference == reference,
            )
        )
        if existing_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "message": "This adjustment was already recorded.",
                    "movement_id": existing_id,
                    "client_reference": reference,
                },
            )

    branch = await resolve_branch(db, business_id, payload.get("branch_id"))
    product = await load_product(db, business_id, payload["product_id"])
    if not product.track_stock:
        raise HTTPException(
            status_code=422,
            detail=f"{product.name} is not stock-tracked; there is no count to adjust.",
        )
    on_hand = await stock_on_hand(db, business_id, [product.id], branch_id=branch.id)
    current = on_hand[product.id]

    if payload.get("counted_quantity") is not None:
        counted = to_decimal(payload["counted_quantity"])
        delta = counted - current
    else:
        delta = to_decimal(payload["quantity"])

    if delta == 0:
        raise HTTPException(
            status_code=422,
            detail="That changes nothing — the count already matches the recorded stock.",
        )
    if current + delta < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Adjustment would take {product.name} to {float(current + delta)} "
                f"{product.unit}, below zero. Receive the stock first."
            ),
        )

    movement = await write_movement(
        db,
        business_id=business_id,
        product=product,
        branch_id=branch.id,
        kind=MovementKind.ADJUSTMENT,
        quantity=delta,
        reference_type="stock_count",
        note=_clean(payload.get("reason")),
        actor_id=actor.id,
        occurred_at=parse_timestamp(payload.get("occurred_at")),
        client_reference=reference,
    )
    await write_audit(
        db,
        business_id=business_id,
        entity_type="stock",
        entity_id=movement.id,
        action="stock.adjust",
        actor=actor,
        reason=_clean(payload.get("reason")),
        detail={
            "product_id": product.id,
            "branch_id": branch.id,
            "before": float(current),
            "delta": float(delta),
            "after": float(current + delta),
        },
    )
    await db.commit()
    return {
        "movement_id": movement.id,
        "product_id": product.id,
        "before": float(current),
        "delta": float(delta),
        "on_hand": float(current + delta),
    }


async def list_movements(
    db: AsyncSession,
    business_id: str,
    *,
    product_id: str | None = None,
    branch_id: str | None = None,
    kind: str | None = None,
    limit: int = 100,
) -> list[StockMovement]:
    stmt = select(StockMovement).where(StockMovement.business_id == business_id)
    if product_id:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if branch_id:
        stmt = stmt.where(StockMovement.branch_id == branch_id)
    if kind:
        stmt = stmt.where(StockMovement.kind == kind)
    rows = await db.scalars(stmt.order_by(StockMovement.occurred_at.desc()).limit(min(limit, 500)))
    return list(rows)


def parse_timestamp(value: str | datetime | None, field: str = "occurred_at") -> datetime | None:
    """Normalize a client-supplied timestamp to UTC, and refuse future-dating.

    The conversion is not cosmetic. SQLite's DATETIME has no offset in its storage
    format, so a value like `2026-12-14T00:30:00+01:00` is written as
    `2026-12-14 00:30:00` — the Lagos wall clock, read back as if it were UTC. A
    Postgres TIMESTAMPTZ column converts it instead. Normalizing here is what keeps
    the two engines (and two traders in two cities) holding the same instant.

    Back-dating is allowed, because a delivery recorded the next morning really
    happened the evening before. Forward-dating is not: it would let a trader count
    stock they have not received into a future period.
    """
    if value is None:
        return None
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail=f"{field} must be an ISO-8601 timestamp."
            ) from exc
    else:
        parsed = value
    if parsed.tzinfo is None:
        # No offset given: treat it as Lagos time, the product's operating timezone,
        # rather than silently assuming the client's clock.
        parsed = parsed.replace(tzinfo=LAGOS_TZ)
    parsed = parsed.astimezone(timezone.utc)
    if parsed > utc_now():
        raise HTTPException(
            status_code=422,
            detail=f"{field} cannot be in the future ({parsed.isoformat()} is ahead of now).",
        )
    return parsed
