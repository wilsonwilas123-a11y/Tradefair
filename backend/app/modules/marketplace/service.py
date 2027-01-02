"""Discovery (public) and orders (buyer and seller sides).

Public reads expose only what a seller chose to publish: no cost, no exact stock, no branch.
A listing is visible only while the listing is published, the product is active and the
business is active *and* discoverable, so switching the storefront off hides everything at
once.
"""

import secrets
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import uploads
from app.core.entitlements import SELLER_VERIFIED_FEATURE
from app.core.entitlements import verified_owner_ids
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.businesses.models import Business, BusinessMembership
from app.modules.marketplace.models import (
    Listing, ListingPhoto, ListingPriceTier, Order, OrderEvent, OrderItem, OrderStatus, SellerFollow,
)
from app.modules.billing.models import Plan, PlanFeature, Subscription
from app.modules.payments import service as pay_service
from app.modules.trade import sales as trade_sales
from app.modules.trade.common import LIKE_ESCAPE, like_pattern, stock_on_hand, write_audit
from app.modules.trade.models import Customer, Product, Sale, StockMovement

MAX_OPEN_ORDERS_PER_BUYER = 20
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def _q(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.001"))


def _money(qty: Decimal, unit_minor: int) -> int:
    return int((qty * unit_minor).quantize(Decimal("1"), ROUND_HALF_UP))


def unit_price(product: Product, tiers: list[ListingPriceTier], qty: Decimal) -> int | None:
    """The best wholesale tier the quantity reaches, else the retail price."""
    best = None
    for tier in sorted(tiers, key=lambda t: t.min_quantity):
        if qty >= tier.min_quantity:
            best = tier.unit_price_minor
    return best if best is not None else product.sale_price_minor


# ---------------------------------------------------------------- discovery ----


def _visible():
    return (
        Listing.is_published.is_(True),
        Product.is_active.is_(True),
        Business.is_active.is_(True),
        Business.is_discoverable.is_(True),
    )


PHOTO_URL = "/api/v1/marketplace/photos/{}"
MAX_PHOTOS = 6


async def _photos(db: AsyncSession, listing_ids: list[str]) -> dict[str, list[dict[str, str]]]:
    out: dict[str, list[dict[str, str]]] = {}
    if listing_ids:
        for p in await db.scalars(select(ListingPhoto).where(ListingPhoto.listing_id.in_(listing_ids))
                                  .order_by(ListingPhoto.created_at)):
            out.setdefault(p.listing_id, []).append({"id": p.id, "url": PHOTO_URL.format(p.id)})
    return out


def _listing_out(listing: Listing, product: Product, business: Business,
                 tiers: list[ListingPriceTier], on_hand: Decimal | None,
                 photos: list[dict[str, str]] | None = None,
                 verified: bool = False) -> dict[str, Any]:
    return {
        "id": listing.id,
        "name": product.name,
        "category": product.category,
        "unit": product.unit,
        "description": listing.description,
        "photos": photos or [],
        "retail_price_minor": product.sale_price_minor,
        "min_order_quantity": float(listing.min_order_quantity),
        "wholesale_tiers": [
            {"min_quantity": float(t.min_quantity), "unit_price_minor": t.unit_price_minor}
            for t in sorted(tiers, key=lambda t: t.min_quantity)
        ],
        "in_stock": (not product.track_stock) or (on_hand or 0) > 0,
        "currency": business.currency,
        "seller": {"seller_code": business.seller_code, "name": business.name,
                   "city": business.city, "state": business.state, "verified": verified},
    }


async def search_listings(
    db: AsyncSession, *, q: str | None, category: str | None, state: str | None,
    city: str | None, seller_code: str | None, min_price: int | None, max_price: int | None,
    wholesale: bool | None, in_stock: bool | None, sort: str, limit: int, offset: int,
    product_only: bool = False,
) -> dict[str, Any]:
    stock = (
        select(StockMovement.product_id.label("pid"), func.sum(StockMovement.quantity).label("qty"))
        .group_by(StockMovement.product_id).subquery()
    )
    # Verified sellers (paid badge) sort to the top of the default browse.
    verified_owners = (
        select(Subscription.user_id.label("uid"))
        .join(Plan, Plan.id == Subscription.plan_id)
        .join(PlanFeature, PlanFeature.plan_id == Plan.id)
        .where(
            PlanFeature.feature_key == SELLER_VERIFIED_FEATURE,
            Plan.status == "active",
            Subscription.status.in_(("active", "trialing")),
            or_(
                Subscription.current_period_end.is_(None),
                Subscription.current_period_end > utc_now(),
            ),
        )
        .distinct()
        .subquery()
    )
    stmt = (
        select(Listing, Product, Business, stock.c.qty)
        .join(Product, Product.id == Listing.product_id)
        .join(Business, Business.id == Listing.business_id)
        .outerjoin(stock, stock.c.pid == Product.id)
        .outerjoin(verified_owners, verified_owners.c.uid == Business.owner_id)
        .where(*_visible())
    )
    if q:
        pat = like_pattern(q.strip())
        terms = [
            Product.name.ilike(pat, escape=LIKE_ESCAPE),
            Product.category.ilike(pat, escape=LIKE_ESCAPE),
            Listing.description.ilike(pat, escape=LIKE_ESCAPE),
        ]
        if not product_only:
            terms.extend((Business.name.ilike(pat, escape=LIKE_ESCAPE),
                          Business.city.ilike(pat, escape=LIKE_ESCAPE),
                          Business.state.ilike(pat, escape=LIKE_ESCAPE)))
        stmt = stmt.where(or_(*terms))
    if category:
        stmt = stmt.where(func.lower(Product.category) == category.strip().lower())
    if state:
        stmt = stmt.where(func.lower(Business.state) == state.strip().lower())
    if city:
        stmt = stmt.where(func.lower(Business.city) == city.strip().lower())
    if seller_code:
        stmt = stmt.where(Business.seller_code == seller_code.strip().upper())
    if min_price is not None:
        stmt = stmt.where(Product.sale_price_minor >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.sale_price_minor <= max_price)
    has_tiers = select(ListingPriceTier.id).where(ListingPriceTier.listing_id == Listing.id).exists()
    if wholesale is True:
        stmt = stmt.where(has_tiers)
    elif wholesale is False:
        stmt = stmt.where(~has_tiers)
    if in_stock is True:
        stmt = stmt.where(or_(Product.track_stock.is_(False), func.coalesce(stock.c.qty, 0) > 0))

    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {
        "price_asc": (Product.sale_price_minor.asc(), Product.name.asc()),
        "price_desc": (Product.sale_price_minor.desc(), Product.name.asc()),
        "name": (Product.name.asc(),),
    }.get(sort, (verified_owners.c.uid.is_(None).asc(), Listing.created_at.desc(), Listing.id.asc()))
    rows = (await db.execute(stmt.order_by(*order).limit(limit).offset(offset))).all()
    tiers: dict[str, list[ListingPriceTier]] = {}
    if rows:
        for t in await db.scalars(
            select(ListingPriceTier).where(ListingPriceTier.listing_id.in_([r[0].id for r in rows]))
        ):
            tiers.setdefault(t.listing_id, []).append(t)
    photos = await _photos(db, [r[0].id for r in rows])
    verified = await verified_owner_ids(db, [b.owner_id for _l, _p, b, _q in rows])
    return {
        "total": total or 0, "limit": limit, "offset": offset,
        "items": [_listing_out(l, p, b, tiers.get(l.id, []),
                               Decimal(str(qty)) if qty is not None else Decimal(0), photos.get(l.id),
                               verified=b.owner_id in verified)
                  for l, p, b, qty in rows],
    }


async def get_listing(db: AsyncSession, listing_id: str) -> dict[str, Any]:
    row = (await db.execute(
        select(Listing, Product, Business)
        .join(Product, Product.id == Listing.product_id)
        .join(Business, Business.id == Listing.business_id)
        .where(Listing.id == listing_id, *_visible())
    )).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Listing not found.")
    listing, product, business = row
    tiers = list(await db.scalars(select(ListingPriceTier).where(ListingPriceTier.listing_id == listing.id)))
    on_hand = (await stock_on_hand(db, business.id, [product.id]))[product.id] if product.track_stock else None
    verified = await verified_owner_ids(db, [business.owner_id])
    return _listing_out(listing, product, business, tiers, on_hand,
                        (await _photos(db, [listing.id])).get(listing.id),
                        verified=business.owner_id in verified)


async def categories(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(func.lower(Product.category), func.count(Listing.id))
        .join(Product, Product.id == Listing.product_id)
        .join(Business, Business.id == Listing.business_id)
        .where(*_visible(), Product.category.is_not(None))
        .group_by(func.lower(Product.category)).order_by(func.lower(Product.category))
    )
    return [{"category": c, "listings": n} for c, n in rows.all()]


def _seller_out(b: Business, count: int, detail: bool = False) -> dict[str, Any]:
    out = {"seller_code": b.seller_code, "name": b.name, "category": b.category,
           "operating_type": b.operating_type, "city": b.city, "state": b.state,
           "tagline": b.tagline, "logo_url": b.logo_url, "listings": count,
           "location_lat": b.location_lat, "location_lng": b.location_lng,
           "location_address": b.location_address,
           "verified": b.verification_status == "verified"}
    if detail:
        out.update(description=b.description, cover_image_url=b.cover_image_url,
                   announcement=b.announcement, contact_whatsapp=b.contact_whatsapp,
                   operating_hours=b.operating_hours)
    return out


def _published_count():
    return (select(func.count(Listing.id))
            .join(Product, Product.id == Listing.product_id)
            .where(Listing.business_id == Business.id, Listing.is_published.is_(True),
                   Product.is_active.is_(True)).scalar_subquery())


async def search_sellers(db: AsyncSession, *, q: str | None, state: str | None, city: str | None,
                         category: str | None, operating_type: str | None,
                         limit: int, offset: int) -> dict[str, Any]:
    count = _published_count()
    stmt = select(Business, count).where(Business.is_active.is_(True), Business.is_discoverable.is_(True))
    if q:
        pat = like_pattern(q.strip())
        stmt = stmt.where(or_(Business.name.ilike(pat, escape=LIKE_ESCAPE),
                              Business.tagline.ilike(pat, escape=LIKE_ESCAPE),
                              Business.seller_code.ilike(pat, escape=LIKE_ESCAPE),
                              Business.category.ilike(pat, escape=LIKE_ESCAPE),
                              Business.city.ilike(pat, escape=LIKE_ESCAPE),
                              Business.state.ilike(pat, escape=LIKE_ESCAPE)))
    if state:
        stmt = stmt.where(func.lower(Business.state) == state.strip().lower())
    if city:
        stmt = stmt.where(func.lower(Business.city) == city.strip().lower())
    if category:
        stmt = stmt.where(func.lower(Business.category) == category.strip().lower())
    if operating_type:
        stmt = stmt.where(Business.operating_type.in_([operating_type, "both"]))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.execute(stmt.order_by(Business.name).limit(limit).offset(offset))).all()
    return {"total": total or 0, "limit": limit, "offset": offset,
            "items": [_seller_out(b, n or 0) for b, n in rows]}


async def get_seller(db: AsyncSession, seller_code: str) -> dict[str, Any]:
    row = (await db.execute(
        select(Business, _published_count()).where(
            Business.seller_code == seller_code.strip().upper(),
            Business.is_active.is_(True), Business.is_discoverable.is_(True))
    )).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seller not found.")
    out = _seller_out(row[0], row[1] or 0, detail=True)
    cats = await db.execute(
        select(func.lower(Product.category), func.count(Listing.id))
        .join(Product, Product.id == Listing.product_id)
        .where(Listing.business_id == row[0].id, Listing.is_published.is_(True),
               Product.is_active.is_(True), Product.category.is_not(None))
        .group_by(func.lower(Product.category)).order_by(func.lower(Product.category)))
    out["categories"] = [{"category": c, "listings": n} for c, n in cats.all()]
    out["followers_count"] = await _followers(db, row[0].id)
    return out


async def _followers(db: AsyncSession, business_id: str) -> int:
    return int(await db.scalar(select(func.count(SellerFollow.id)).where(
        SellerFollow.business_id == business_id)) or 0)


# ------------------------------------------------------------ buyer follows ----


async def _discoverable_shop(db: AsyncSession, seller_code: str) -> Business:
    business = await db.scalar(select(Business).where(
        Business.seller_code == seller_code.strip().upper(),
        Business.is_active.is_(True), Business.is_discoverable.is_(True)))
    if business is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seller not found.")
    return business


async def _follow_state(db: AsyncSession, business_id: str, user_id: str) -> dict[str, Any]:
    followed = await db.scalar(select(SellerFollow.id).where(
        SellerFollow.business_id == business_id, SellerFollow.user_id == user_id))
    return {"is_followed": followed is not None, "followers_count": await _followers(db, business_id)}


async def follow_state(db: AsyncSession, user: User, seller_code: str) -> dict[str, Any]:
    business = await _discoverable_shop(db, seller_code)
    return await _follow_state(db, business.id, user.id)


async def set_follow(db: AsyncSession, user: User, seller_code: str, follow: bool) -> dict[str, Any]:
    """Follow or unfollow a shop. Both directions are idempotent: repeating one is not an error."""
    business = await _discoverable_shop(db, seller_code)
    existing = await db.scalar(select(SellerFollow).where(
        SellerFollow.business_id == business.id, SellerFollow.user_id == user.id))
    if follow and existing is None:
        db.add(SellerFollow(user_id=user.id, business_id=business.id, created_at=utc_now()))
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()  # a double tap won the race: the follow exists, which is the goal
    elif not follow and existing is not None:
        await db.delete(existing)
        await db.commit()
    return await _follow_state(db, business.id, user.id)


# --------------------------------------------------------- seller: listings ----


async def upsert_listing(db: AsyncSession, business: Business, product_id: str,
                         payload: dict[str, Any]) -> dict[str, Any]:
    product = await db.scalar(select(Product).where(
        Product.id == product_id, Product.business_id == business.id))
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found.")
    tiers = sorted(payload["price_tiers"], key=lambda t: t["min_quantity"])
    last_price = product.sale_price_minor
    for t in tiers:
        if last_price is not None and t["unit_price_minor"] > last_price:
            raise HTTPException(422, "Wholesale prices must not rise as quantity grows.")
        last_price = t["unit_price_minor"]
    if len({t["min_quantity"] for t in tiers}) != len(tiers):
        raise HTTPException(422, "Two wholesale tiers start at the same quantity.")
    if payload["is_published"] and product.sale_price_minor is None and not tiers:
        raise HTTPException(422, "Set a selling price or a wholesale tier before publishing.")

    listing = await db.scalar(select(Listing).where(Listing.product_id == product_id))
    if listing is None:
        listing = Listing(business_id=business.id, product_id=product_id)
        db.add(listing)
    listing.description = (payload["description"] or "").strip() or None
    listing.min_order_quantity = payload["min_order_quantity"]
    # Legacy external image links are purged on the next save; the column
    # stays only so older rows migrate cleanly (docs/IMAGE_UPLOAD_POLICY.md).
    listing.image_urls = None
    listing.is_published = payload["is_published"]
    await db.flush()
    for old in await db.scalars(select(ListingPriceTier).where(ListingPriceTier.listing_id == listing.id)):
        await db.delete(old)
    await db.flush()
    for t in tiers:
        db.add(ListingPriceTier(listing_id=listing.id, min_quantity=t["min_quantity"],
                                unit_price_minor=t["unit_price_minor"]))
    await db.commit()
    return await seller_listing(db, business, product_id)


async def seller_listing(db: AsyncSession, business: Business, product_id: str) -> dict[str, Any]:
    row = (await db.execute(
        select(Listing, Product).join(Product, Product.id == Listing.product_id)
        .where(Listing.product_id == product_id, Listing.business_id == business.id)
    )).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Listing not found.")
    listing, product = row
    tiers = list(await db.scalars(select(ListingPriceTier).where(ListingPriceTier.listing_id == listing.id)))
    out = _listing_out(listing, product, business, tiers, None,
                       (await _photos(db, [listing.id])).get(listing.id))
    out.update(product_id=product.id, is_published=listing.is_published,
               publicly_visible=listing.is_published and product.is_active and business.is_discoverable)
    return out


async def seller_listings(db: AsyncSession, business: Business) -> list[dict[str, Any]]:
    ids = list(await db.scalars(select(Listing.product_id).where(Listing.business_id == business.id)))
    return [await seller_listing(db, business, pid) for pid in ids]


async def unpublish(db: AsyncSession, business: Business, product_id: str) -> None:
    listing = await db.scalar(select(Listing).where(
        Listing.product_id == product_id, Listing.business_id == business.id))
    if listing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Listing not found.")
    await db.delete(listing)
    await db.commit()


# ------------------------------------------------------------------- orders ----


async def _deal_room(db: AsyncSession, order: Order, text: str) -> None:
    from app.modules.communication import service as chat

    await chat.system_message(db, order.buyer_id, order.business_id, order.id, text)


def _order_number() -> str:
    return "TFO-" + "".join(secrets.choice(_ALPHABET) for _ in range(10))


def _order_out(order: Order, items: list[OrderItem], events: list[OrderEvent],
               business: Business | None = None, buyer: User | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": order.id, "order_number": order.order_number, "status": order.status,
        "currency": order.currency, "total_minor": order.total_minor,
        "buyer_note": order.buyer_note, "seller_note": order.seller_note,
        "created_at": order.created_at, "updated_at": order.updated_at,
        "invoice_number": None,
        "items": [{"description": i.description, "unit": i.unit, "quantity": float(i.quantity),
                   "unit_price_minor": i.unit_price_minor, "line_total_minor": i.line_total_minor}
                  for i in items],
        "history": [{"status": e.status, "by": e.actor_role, "note": e.note, "at": e.created_at}
                    for e in sorted(events, key=lambda e: e.created_at)],
    }
    if business is not None:
        out["seller"] = {"seller_code": business.seller_code, "name": business.name}
    if buyer is not None:
        out["buyer"] = {"name": buyer.full_name}
    return out


async def _load(db: AsyncSession, order: Order):
    items = list(await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
    events = list(await db.scalars(select(OrderEvent).where(OrderEvent.order_id == order.id)))
    business = await db.get(Business, order.business_id)
    buyer = await db.get(User, order.buyer_id)
    return items, events, business, buyer


async def _event(db: AsyncSession, order: Order, new_status: str, actor: User, role: str,
                 note: str | None) -> None:
    order.status = new_status
    order.updated_at = utc_now()
    db.add(OrderEvent(order_id=order.id, status=new_status, actor_id=actor.id,
                      actor_role=role, note=note))


async def create_order(db: AsyncSession, buyer: User, payload: dict[str, Any]) -> dict[str, Any]:
    reference = payload.get("client_reference")
    if reference:
        existing = await db.scalar(select(Order).where(
            Order.buyer_id == buyer.id, Order.client_reference == reference))
        if existing:
            raise HTTPException(status.HTTP_409_CONFLICT, detail={
                "message": "This order was already placed.", "order_id": existing.id})
    open_orders = await db.scalar(select(func.count(Order.id)).where(
        Order.buyer_id == buyer.id, Order.status == OrderStatus.REQUESTED))
    if (open_orders or 0) >= MAX_OPEN_ORDERS_PER_BUYER:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many orders are waiting for sellers. Wait for replies first.")

    wanted: dict[str, Decimal] = {}
    for line in payload["lines"]:
        wanted[line["listing_id"]] = wanted.get(line["listing_id"], Decimal(0)) + line["quantity"]
    rows = (await db.execute(
        select(Listing, Product, Business)
        .join(Product, Product.id == Listing.product_id)
        .join(Business, Business.id == Listing.business_id)
        .where(Listing.id.in_(wanted), *_visible())
    )).all()
    if len(rows) != len(wanted):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "One of those items is no longer for sale.")
    businesses = {b.id for _, _, b in rows}
    if len(businesses) != 1:
        raise HTTPException(422, "An order is placed with one seller at a time.")
    business = rows[0][2]
    if await db.scalar(select(BusinessMembership.id).where(
            BusinessMembership.business_id == business.id,
            BusinessMembership.user_id == buyer.id, BusinessMembership.is_active.is_(True))):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot order from your own business.")

    tiers: dict[str, list[ListingPriceTier]] = {}
    for t in await db.scalars(select(ListingPriceTier).where(ListingPriceTier.listing_id.in_(wanted))):
        tiers.setdefault(t.listing_id, []).append(t)
    items: list[OrderItem] = []
    total = 0
    for listing, product, _ in rows:
        qty = _q(wanted[listing.id])
        if qty < listing.min_order_quantity:
            raise HTTPException(422, f"{product.name}: the minimum order is {listing.min_order_quantity:g} {product.unit}.")
        price = unit_price(product, tiers.get(listing.id, []), qty)
        if price is None:
            raise HTTPException(422, f"{product.name} has no price yet. Message the seller.")
        if product.track_stock:
            have = (await stock_on_hand(db, business.id, [product.id]))[product.id]
            if have < qty:
                raise HTTPException(status.HTTP_409_CONFLICT, f"{product.name}: only {have:g} {product.unit} in stock.")
        line = _money(qty, price)
        total += line
        items.append(OrderItem(product_id=product.id, description=product.name, unit=product.unit,
                               quantity=qty, unit_price_minor=price, line_total_minor=line))

    order = Order(order_number=_order_number(), buyer_id=buyer.id, business_id=business.id,
                  currency=business.currency, total_minor=total, buyer_note=payload.get("note"),
                  client_reference=reference)
    db.add(order)
    try:
        await db.flush()
        for item in items:
            item.order_id = order.id
            db.add(item)
        await _event(db, order, OrderStatus.REQUESTED, buyer, "buyer", payload.get("note"))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Could not place the order. Try again.") from exc
    await _deal_room(db, order, f"Order {order.order_number} requested.")
    return await buyer_order(db, buyer, order.id)


async def _buyer_row(db: AsyncSession, buyer: User, order_id: str) -> Order:
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.buyer_id == buyer.id))
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found.")
    return order


async def buyer_order(db: AsyncSession, buyer: User, order_id: str) -> dict[str, Any]:
    order = await _buyer_row(db, buyer, order_id)
    items, events, business, _ = await _load(db, order)
    return _order_out(order, items, events, business=business)


async def buyer_orders(db: AsyncSession, buyer: User, *, status_filter: str | None,
                       limit: int, offset: int) -> dict[str, Any]:
    stmt = select(Order).where(Order.buyer_id == buyer.id)
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    orders = list(await db.scalars(stmt.order_by(Order.created_at.desc()).limit(limit).offset(offset)))
    out = []
    for o in orders:
        items, events, business, _ = await _load(db, o)
        out.append(_order_out(o, items, events, business=business))
    return {"total": total or 0, "limit": limit, "offset": offset, "items": out}


async def buyer_cancel(db: AsyncSession, buyer: User, order_id: str, note: str | None) -> dict[str, Any]:
    order = await _buyer_row(db, buyer, order_id)
    if order.status != OrderStatus.REQUESTED:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Only an order the seller has not answered yet can be cancelled here. Message the seller.")
    await _event(db, order, OrderStatus.CANCELLED, buyer, "buyer", note)
    await db.commit()
    await _deal_room(db, order, f"Order {order.order_number} was cancelled by the buyer.")
    return await buyer_order(db, buyer, order_id)


async def buyer_confirm(db: AsyncSession, buyer: User, order_id: str) -> dict[str, Any]:
    """The buyer says it arrived. The order stays `shipped` until the seller completes it,
    because completing is what records the sale in the seller's books."""
    order = await _buyer_row(db, buyer, order_id)
    if order.status != OrderStatus.SHIPPED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a shipped order can be confirmed as received.")
    db.add(OrderEvent(order_id=order.id, status=order.status, actor_id=buyer.id, actor_role="buyer",
                      note="Buyer confirmed receipt"))
    await db.commit()
    await _deal_room(db, order, f"The buyer confirmed receipt of order {order.order_number}.")
    return await buyer_order(db, buyer, order_id)


async def invoice(db: AsyncSession, order: Order) -> dict[str, Any]:
    items, _, business, buyer = await _load(db, order)
    sale_number = None
    if order.sale_id:
        sale = await db.get(Sale, order.sale_id)
        sale_number = sale.receipt_number if sale else None
    approved = order.status in (OrderStatus.APPROVED, OrderStatus.SHIPPED, OrderStatus.COMPLETED)
    return {
        "invoice_number": sale_number or order.order_number,
        "order_number": order.order_number, "order_status": order.status,
        "is_final": approved, "currency": order.currency,
        "seller": {"name": business.name, "city": business.city, "state": business.state,
                   "phone": business.phone if approved else None},
        "bill_to": {"name": buyer.full_name},
        "lines": [{"description": i.description, "unit": i.unit, "quantity": float(i.quantity),
                   "unit_price_minor": i.unit_price_minor, "line_total_minor": i.line_total_minor}
                  for i in items],
        "total_minor": order.total_minor, "issued_at": order.created_at,
    }


async def buyer_invoice(db: AsyncSession, buyer: User, order_id: str) -> dict[str, Any]:
    return await invoice(db, await _buyer_row(db, buyer, order_id))


# -------------------------------------------------------- seller: order desk ----


async def _seller_row(db: AsyncSession, business_id: str, order_id: str) -> Order:
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.business_id == business_id))
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found.")
    return order


async def seller_orders(db: AsyncSession, business: Business, *, status_filter: str | None,
                        limit: int, offset: int) -> dict[str, Any]:
    stmt = select(Order).where(Order.business_id == business.id)
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    orders = list(await db.scalars(stmt.order_by(Order.created_at.desc()).limit(limit).offset(offset)))
    out = []
    for o in orders:
        items, events, _, buyer = await _load(db, o)
        out.append(_order_out(o, items, events, buyer=buyer))
    return {"total": total or 0, "limit": limit, "offset": offset, "items": out}


async def seller_order(db: AsyncSession, business: Business, order_id: str) -> dict[str, Any]:
    order = await _seller_row(db, business.id, order_id)
    items, events, _, buyer = await _load(db, order)
    return _order_out(order, items, events, buyer=buyer)


async def seller_invoice(db: AsyncSession, business: Business, order_id: str) -> dict[str, Any]:
    return await invoice(db, await _seller_row(db, business.id, order_id))


async def _buyer_as_customer(db: AsyncSession, business_id: str, buyer: User) -> Customer:
    marker = f"tradefair-buyer:{buyer.id}"
    customer = await db.scalar(select(Customer).where(Customer.business_id == business_id, Customer.note == marker))
    if customer is None:
        customer = Customer(business_id=business_id, name=buyer.full_name, note=marker, created_by=None)
        db.add(customer)
        await db.flush()
    return customer


async def _record_sale(db: AsyncSession, business: Business, actor: User, order: Order,
                       paid_method: str | None) -> None:
    """Completion is the sale: invoice, stock movements and (optionally) the payment.

    If stock has since run short the sale refuses and the order stays where it was, so the
    seller fixes the shelf instead of the books drifting from the shelf.
    """
    items = list(await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)))
    buyer = await db.get(User, order.buyer_id)
    customer = await _buyer_as_customer(db, business.id, buyer)
    # Money the buyer already paid through TradeFair goes on the invoice as it was received; the
    # seller's own "paid_method" then covers only what is left (cash on delivery, a transfer).
    online = await pay_service.online_payments_for_order(db, order.id)
    payments = [{"amount_minor": p.amount_minor, "reference": p.reference,
                 "method": "transfer" if p.channel == "bank_transfer" else "card"} for p in online]
    remainder = order.total_minor - sum(p.amount_minor for p in online)
    if paid_method and remainder > 0:
        payments.append({"amount_minor": remainder, "method": paid_method})
    await db.commit()
    sale = await trade_sales.create_sale(
        db, business.id, business.seller_code, business.currency, actor,
        {"customer_id": customer.id, "client_reference": f"order-{order.id}"[:60],
         "notes": f"Marketplace order {order.order_number}",
         "lines": [{"product_id": i.product_id, "quantity": float(i.quantity),
                    "unit_price_minor": i.unit_price_minor} for i in items],
         "payments": payments},
    )
    order.sale_id = sale["id"]
    await pay_service.mark_recorded(db, online, sale["id"])


async def seller_decide(db: AsyncSession, business: Business, actor: User, order_id: str,
                        action: str, note: str | None,
                        paid_method: str | None = None) -> dict[str, Any]:
    order = await _seller_row(db, business.id, order_id)
    allowed = {
        "approve": ({OrderStatus.REQUESTED}, OrderStatus.APPROVED),
        "reject": ({OrderStatus.REQUESTED}, OrderStatus.REJECTED),
        "ship": ({OrderStatus.APPROVED}, OrderStatus.SHIPPED),
        "complete": ({OrderStatus.APPROVED, OrderStatus.SHIPPED}, OrderStatus.COMPLETED),
        "cancel": ({OrderStatus.APPROVED, OrderStatus.SHIPPED}, OrderStatus.CANCELLED),
    }
    sources, target = allowed[action]
    if order.status not in sources:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {order.status} order cannot be {action}d.")

    if action == "approve":
        # Approval is a promise, not a sale: nothing is written to the ledger until the order
        # is completed. It does check the shelf, so a seller cannot promise what they lack.
        for item in await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)):
            product = await db.get(Product, item.product_id)
            if product.track_stock:
                have = (await stock_on_hand(db, business.id, [product.id]))[product.id]
                if have < item.quantity:
                    raise HTTPException(status.HTTP_409_CONFLICT,
                                        f"Not enough {product.name} in stock: {have:g} {product.unit} left.")
    elif action == "complete":
        await _record_sale(db, business, actor, order, paid_method)
    if action in ("approve", "reject", "cancel"):
        order.seller_note = note
    await _event(db, order, target, actor, "seller", note)
    await write_audit(db, business_id=business.id, entity_type="marketplace_order",
                      entity_id=order.id, action=f"order.{action}", actor=actor, reason=note)
    await db.commit()
    await _deal_room(db, order, f"Order {order.order_number} is now {order.status}." + (f" Note: {note}" if note else ""))
    return await seller_order(db, business, order_id)



# ----------------------------------------------------------------- photos ----


async def add_photo(db: AsyncSession, business: Business, product_id: str, *, content_type: str,
                    data: bytes, captured_at: str | None = None,
                    exif_make: str | None = None, exif_model: str | None = None) -> dict[str, str]:
    """Add a product photo: a fresh camera JPEG, re-encoded before storage.

    Anti-scam policy (docs/IMAGE_UPLOAD_POLICY.md): product pictures may only
    be taken with the camera in the app — no gallery uploads, no screenshots,
    no downloaded or hotlinked images. The server enforces what it can see:
    JPEG only, a camera timestamp (in-file EXIF, or the picker's reported
    capture time) at most 7 days old, and every stored byte re-encoded so no
    EXIF/GPS from the seller's phone ever reaches buyers.
    """
    listing = await db.scalar(select(Listing).where(Listing.product_id == product_id,
                                                    Listing.business_id == business.id))
    if listing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Publish the product before adding photos.")
    uploads.validate(content_type, data, ("image/jpeg",))
    uploads.reject_editor_stamped(data)
    uploads.require_fresh_camera_capture(data, captured_at, exif_make=exif_make, exif_model=exif_model)
    count = await db.scalar(select(func.count(ListingPhoto.id)).where(ListingPhoto.listing_id == listing.id))
    if (count or 0) >= MAX_PHOTOS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A listing can have at most {MAX_PHOTOS} photos.")
    cleaned, served_type = uploads.clean_image(data, content_type)
    digest = uploads.perceptual_hash(cleaned)
    # The copied-photo barrier EXIF cannot give: if another seller's listing
    # already carries this picture (near-identical hash, however it was
    # re-saved), refuse before it is stored. The same seller reusing their
    # own shot across their listings is allowed — it harms no one else.
    others = await db.scalars(
        select(ListingPhoto.phash).join(Listing, Listing.id == ListingPhoto.listing_id)
        .where(Listing.business_id != business.id, ListingPhoto.phash.is_not(None)))
    if any(uploads.hash_distance(digest, other) <= uploads.DUPLICATE_HASH_THRESHOLD
           for other in others if other):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "That photo matches a product photo already listed by another seller. "
            "Take a fresh photo of your own product.",
        )
    model_name = uploads.device_model(data) or \
        " ".join(p for p in ((exif_make or "").strip(), (exif_model or "").strip()) if p) or None
    photo = ListingPhoto(listing_id=listing.id, content_type=served_type, size_bytes=len(cleaned),
                         storage_key=uploads.store(cleaned), phash=digest,
                         device_model=model_name[:120] if model_name else None)
    db.add(photo)
    await db.commit()
    return {"id": photo.id, "url": PHOTO_URL.format(photo.id)}


async def remove_photo(db: AsyncSession, business: Business, product_id: str, photo_id: str) -> None:
    photo = await db.scalar(
        select(ListingPhoto).join(Listing, Listing.id == ListingPhoto.listing_id)
        .where(ListingPhoto.id == photo_id, Listing.product_id == product_id,
               Listing.business_id == business.id))
    if photo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found.")
    storage_key = photo.storage_key
    await db.delete(photo)
    await db.commit()
    uploads.delete(storage_key)


async def public_photo(db: AsyncSession, photo_id: str) -> tuple[ListingPhoto, bytes]:
    row = (await db.execute(
        select(ListingPhoto).join(Listing, Listing.id == ListingPhoto.listing_id)
        .join(Product, Product.id == Listing.product_id)
        .join(Business, Business.id == Listing.business_id)
        .where(ListingPhoto.id == photo_id, *_visible())
    )).scalar_one_or_none()
    data = uploads.load(row.storage_key) if row else None
    if row is None or data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Photo not found.")
    return row, data
