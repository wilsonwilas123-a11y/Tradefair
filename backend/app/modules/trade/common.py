"""Shared plumbing for the trade module: money, branches, numbering, stock, audit.

Two of these functions carry more weight than their size suggests
(`_money_from_quantity` and `_next_identifier`), so they are documented with the
reasoning rather than the mechanics.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.businesses.models import Branch
from app.modules.trade.models import (
    AuditEvent,
    MovementKind,
    Product,
    StockMovement,
)

MONEY_QUANT = Decimal("1")
QUANTITY_QUANT = Decimal("0.001")


def as_aware(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes for timezone-aware columns.

    Comparing one against `utc_now()` raises TypeError, which is exactly the kind
    of bug that only appears in production on the first range query, so every
    read-side comparison goes through here.
    """
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def to_decimal(quantity: Any, *, field: str = "quantity") -> Decimal:
    try:
        value = Decimal(str(quantity))
    except Exception as exc:  # noqa: BLE001 - pydantic already screened this
        raise HTTPException(status_code=422, detail=f"{field} is not a number.") from exc
    return value.quantize(QUANTITY_QUANT, rounding=ROUND_HALF_UP)


def money_from_quantity(quantity: Decimal, unit_minor: int) -> int:
    """Line total in minor units: qty × price, rounded half-up to the whole kobo.

    Rounding happens **once**, here, at write time, and the stored result is the
    authority from then on — the value is never recomputed on read. That matters:
    re-deriving 2.345 kg × ₦1,750.50 at display time can produce a kobo different
    from the one the customer was actually charged, and a receipt that disagrees
    with the ledger by one kobo is a trust problem no trader forgives.
    """
    if unit_minor < 0:
        raise HTTPException(status_code=422, detail="Unit price cannot be negative.")
    return int((Decimal(quantity) * Decimal(unit_minor)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))


async def default_branch(db: AsyncSession, business_id: str) -> Branch:
    branch = await db.scalar(
        select(Branch)
        .where(Branch.business_id == business_id, Branch.is_active.is_(True))
        .order_by(Branch.is_headquarters.desc(), Branch.created_at)
    )
    if branch is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This business has no branch to record stock against.",
        )
    return branch


async def resolve_branch(db: AsyncSession, business_id: str, branch_id: str | None) -> Branch:
    if branch_id is None:
        return await default_branch(db, business_id)
    branch = await db.scalar(
        select(Branch).where(Branch.id == branch_id, Branch.business_id == business_id)
    )
    if branch is None:
        # 404, never 403: another tenant's branch id must not be distinguishable
        # from one that simply does not exist.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found.")
    return branch


def _prefix_for(kind: str, seller_code: str) -> str:
    return f"{seller_code}-{kind}"


def prefix_pattern(term: str) -> str:
    r"""A `LIKE` pattern that matches the **start** of a value: `term%`, no leading wildcard.

    `like_pattern` is for search boxes, where "rice" should find "Rice 50kg Local". An
    autocomplete must be narrower: a trader typing "Ik" expects Ikeja, not every location that
    happens to contain those letters, and `%ik%` over a growing table returns noise at the exact
    moment the list is meant to save a thumb. Same escaping rules as `like_pattern`, so a typed
    `%` or `_` stays a literal.
    """
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped.lower()}%"


def like_pattern(term: str) -> str:
    r"""A `LIKE` pattern for a user-typed search string.

    The wildcards are escaped because the alternative is a search box whose meaning
    changes with the text: `100%` matched "100 bags" as well as "100% cotton", and a
    name containing an underscore searched like a single-character wildcard. The
    backslash is escaped first so the rest of the substitutions cannot re-arm it.
    """
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped.lower()}%"


LIKE_ESCAPE = "\\"


async def next_identifier(
    db: AsyncSession,
    *,
    table: Any,
    column: Any,
    business_id: str,
    seller_code: str,
    kind: str,
) -> str:
    """Allocate `TF-XXXXXXXX-SL-000123` style numbers, unique per business.

    Derived from the current highest number rather than a counter table: business
    writes are low-volume, and a counter row would be a second thing to keep in step
    (and a deadlock to reason about) inside a transaction that is already writing the
    sale. The unique constraint on (business_id, <column>) is the real guard, and this
    loop walks up from the highest existing number when it collides.

    Two things that were wrong here and are load-bearing now:

    * **The highest number is found by length then value, not by plain `max()`.**
      On a string column `max()` is lexicographic, so `-999999` outranks `-1000000`.
      The first invoice past a million would have re-allocated an existing number on
      every retry and then refused the sale with a 503 — permanently, for that
      business. Ordering by length first makes the comparison numeric again.
    * **A collision increments the candidate.** The old loop re-read the same maximum
      on every attempt, so a collision produced the same candidate five times and then
      gave up — the retry existed in form only.
    """
    prefix = _prefix_for(kind, seller_code)
    highest = (
        await db.execute(
            select(column)
            .where(table.business_id == business_id, column.like(f"{prefix}-%"))
            .order_by(func.length(column).desc(), column.desc())
            .limit(1)
        )
    ).scalar()
    serial = 1
    if highest:
        tail = highest.rsplit("-", 1)[-1]
        if tail.isdigit():
            serial = int(tail) + 1

    for _attempt in range(8):
        candidate = f"{prefix}-{serial:06d}"
        clash = await db.scalar(
            select(table.id).where(
                table.business_id == business_id, column == candidate
            )
        )
        if clash is None:
            return candidate
        serial += 1
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Could not allocate a document number, please retry.",
    )  # pragma: no cover - needs 8 collisions in one business


async def load_product(db: AsyncSession, business_id: str, product_id: str) -> Product:
    product = await db.scalar(
        select(Product).where(Product.id == product_id, Product.business_id == business_id)
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return product


async def stock_on_hand(
    db: AsyncSession,
    business_id: str,
    product_ids: list[str],
    *,
    branch_id: str | None = None,
) -> dict[str, Decimal]:
    """Derived from movements only. There is no quantity column to fall back on."""
    if not product_ids:
        return {}
    stmt = (
        select(StockMovement.product_id, func.coalesce(func.sum(StockMovement.quantity), 0))
        .where(
            StockMovement.business_id == business_id,
            StockMovement.product_id.in_(product_ids),
        )
        .group_by(StockMovement.product_id)
    )
    if branch_id is not None:
        stmt = stmt.where(StockMovement.branch_id == branch_id)
    rows = (await db.execute(stmt)).all()
    totals = {str(product_id): Decimal(str(total or 0)) for product_id, total in rows}
    for product_id in product_ids:
        totals.setdefault(product_id, Decimal("0.000"))
    return totals


async def write_movement(
    db: AsyncSession,
    *,
    business_id: str,
    product: Product,
    branch_id: str,
    kind: MovementKind,
    quantity: Decimal,
    unit_cost_minor: int | None = None,
    reference_type: str | None = None,
    reference_id: str | None = None,
    note: str | None = None,
    actor_id: str | None = None,
    occurred_at: datetime | None = None,
    reverses_movement_id: str | None = None,
    update_average_cost: bool = False,
    client_reference: str | None = None,
) -> StockMovement:
    """Insert one immutable movement, optionally re-deriving average cost.

    The sign rule is enforced here rather than in the schemas, because every
    caller — sale, void, purchase, transfer — must obey it and a mistake in one of
    them silently invents or destroys stock.
    """
    if quantity == 0:
        raise HTTPException(status_code=422, detail="Quantity cannot be zero.")
    if kind.is_inbound and quantity < 0:
        raise HTTPException(
            status_code=422, detail=f"{kind.value} must increase stock (positive quantity)."
        )
    if kind.is_outbound and quantity > 0:
        raise HTTPException(
            status_code=422, detail=f"{kind.value} must reduce stock (negative quantity)."
        )

    movement = StockMovement(
        business_id=business_id,
        product_id=product.id,
        branch_id=branch_id,
        kind=kind.value,
        quantity=quantity,
        unit_cost_minor=unit_cost_minor,
        reference_type=reference_type,
        reference_id=reference_id,
        note=note,
        actor_id=actor_id,
        occurred_at=occurred_at or utc_now(),
        reverses_movement_id=reverses_movement_id,
        client_reference=client_reference,
    )
    db.add(movement)
    await db.flush()

    if update_average_cost and unit_cost_minor is not None:
        await _rederive_average_cost(db, product, quantity, unit_cost_minor, branch_id)
    return movement


async def _rederive_average_cost(
    db: AsyncSession,
    product: Product,
    arriving: Decimal,
    unit_cost_minor: int,
    branch_id: str,
) -> None:
    """Weighted-average cost, recomputed from the movement that just landed.

    WAC is the method a small trader can verify by hand. `avg_cost_minor` is a
    derived convenience column — it is always rewritten from movements, never edited
    directly — and sales snapshot their own cost so a later delivery cannot re-price
    an invoice that already happened.

    The averaging is **business-wide, not branch-wide**, because the column lives on
    the product. Summing only the receiving branch's movements was wrong as soon as a
    second branch existed: goods moved into branch B would blend against B's own
    (often empty) history and overwrite the cost that branch A's deliveries had
    established. `branch_id` is kept in the signature because the caller's movement is
    branch-scoped; the derived price is not.
    """
    on_hand = await stock_on_hand(db, product.business_id, [product.id])
    after = on_hand[product.id]
    before = after - arriving
    if after <= 0:
        product.avg_cost_minor = int(unit_cost_minor)
        return
    stated_cost = product.cost_price_minor
    if product.avg_cost_minor is None:
        # Nothing has established an average yet, so the trader's stated cost is the
        # only available basis — and if there is no stated cost, this delivery is it.
        prior_cost = Decimal(stated_cost if stated_cost is not None else unit_cost_minor)
    else:
        prior_cost = Decimal(product.avg_cost_minor)
    blended = (before * prior_cost + arriving * Decimal(unit_cost_minor)) / after
    product.avg_cost_minor = int(blended.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))


async def write_audit(
    db: AsyncSession,
    *,
    business_id: str,
    entity_type: str,
    entity_id: str,
    action: str,
    actor: User | None,
    reason: str | None = None,
    detail: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append to the financial trail.

    `actor_label` snapshots the identity at the time of the action: an audit log
    whose actor disappears when the account is deleted is not an audit log.
    """
    event = AuditEvent(
        id=str(uuid.uuid4()),
        business_id=business_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        reason=reason,
        actor_id=actor.id if actor else None,
        actor_label=(actor.email or actor.full_name) if actor else None,
        detail=detail,
        created_at=utc_now(),
    )
    db.add(event)
    await db.flush()
    return event
