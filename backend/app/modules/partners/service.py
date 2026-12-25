import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from datetime import datetime

from app.modules.partners.providers import (
    RateParams,
    ShipmentParams,
    ShippingError,
    ShippingNotConfigured,
    provider_by_slug,
    regional_service_fee,
)
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.businesses.models import Business
from app.modules.marketplace.models import Order, OrderEvent, OrderStatus
from app.modules.partners.models import (
    BusinessPartner, DeliveryEvent, DeliveryRequest, Partner, PartnerCharge,
)

_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
SIGNATURE_TTL_SECONDS = 300
# status -> statuses it may move to. Repeating the current status is a harmless no-op.
FLOW = {
    "requested": {"accepted", "cancelled", "failed"},
    "accepted": {"picked_up", "cancelled", "failed"},
    "picked_up": {"delivered", "failed"},
    "delivered": set(), "failed": set(), "cancelled": set(),
}


def partner_out(p: Partner) -> dict[str, Any]:
    return {"id": p.id, "slug": p.slug, "name": p.name, "kind": p.kind, "is_active": p.is_active,
            "fee_flat_minor": p.fee_flat_minor, "fee_bps": p.fee_bps, "region": p.region}


async def create_partner(db: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    secret = secrets.token_hex(32)
    p = Partner(webhook_secret=secret, **payload)
    db.add(p)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A partner with that slug exists.") from exc
    return {**partner_out(p), "webhook_secret": secret}  # the only time it is shown


async def set_enabled(db: AsyncSession, business: Business, partner_id: str, enabled: bool) -> None:
    p = await db.get(Partner, partner_id)
    if p is None or not p.is_active:
        raise HTTPException(404, "Partner not found.")
    row = await db.scalar(select(BusinessPartner).where(
        BusinessPartner.business_id == business.id, BusinessPartner.partner_id == partner_id))
    if enabled and row is None:
        db.add(BusinessPartner(business_id=business.id, partner_id=partner_id))
    elif not enabled and row is not None:
        await db.delete(row)
    await db.commit()


async def business_partners(db: AsyncSession, business: Business) -> list[dict[str, Any]]:
    enabled = set(await db.scalars(select(BusinessPartner.partner_id).where(BusinessPartner.business_id == business.id)))
    return [{**partner_out(p), "enabled": p.id in enabled}
            for p in await db.scalars(select(Partner).where(Partner.is_active.is_(True)).order_by(Partner.name))]


def _delivery_out(d: DeliveryRequest, partner: Partner, events: list[DeliveryEvent]) -> dict[str, Any]:
    return {"id": d.id, "order_id": d.order_id, "partner": partner.name, "tracking_code": d.tracking_code,
            "status": d.status, "external_ref": d.external_ref,
            "pickup_address": d.pickup_address, "dropoff_address": d.dropoff_address,
            "pickup_lat": d.pickup_lat, "pickup_lng": d.pickup_lng,
            "dropoff_lat": d.dropoff_lat, "dropoff_lng": d.dropoff_lng,
            "fee_minor": d.fee_minor, "platform_fee_minor": d.platform_fee_minor,
            "total_fee_minor": (d.fee_minor or 0) + (d.platform_fee_minor or 0), "created_at": d.created_at,
            "history": [{"status": e.status, "note": e.note, "at": e.created_at} for e in sorted(events, key=lambda e: e.created_at)]}


async def _delivery_full(db: AsyncSession, d: DeliveryRequest) -> dict[str, Any]:
    events = list(await db.scalars(select(DeliveryEvent).where(DeliveryEvent.request_id == d.id)))
    return _delivery_out(d, await db.get(Partner, d.partner_id), events)


async def request_delivery(db: AsyncSession, business: Business, actor: User, payload: dict[str, Any]) -> dict[str, Any]:
    partner = await db.get(Partner, payload["partner_id"])
    link = await db.scalar(select(BusinessPartner.id).where(
        BusinessPartner.business_id == business.id, BusinessPartner.partner_id == payload["partner_id"]))
    if partner is None or not partner.is_active or partner.kind != "delivery" or link is None:
        raise HTTPException(404, "That delivery partner is not enabled for this business.")
    order = await db.scalar(select(Order).where(Order.id == payload["order_id"], Order.business_id == business.id))
    if order is None:
        raise HTTPException(404, "Order not found.")
    if order.status not in (OrderStatus.APPROVED, OrderStatus.SHIPPED):
        raise HTTPException(409, "Only an approved order can be sent for delivery.")
    busy = await db.scalar(select(DeliveryRequest.id).where(
        DeliveryRequest.order_id == order.id, DeliveryRequest.status.in_(["requested", "accepted", "picked_up"])))
    if busy:
        raise HTTPException(409, "This order already has a delivery in progress.")
    # TradeFair's flat service fee for this booking: priced per seller country
    # at the same local "don't-think-about-it" position (NGN 200 in Nigeria,
    # ZAR 20 / EUR 2 / USD 2 elsewhere), not FX-converted. See providers.py.
    platform_fee_minor, _fee_currency = regional_service_fee(business.country_code)
    # Saved coordinates, resolved once at signup/profile time by the Maps
    # picker: the seller's shop pin for pickup, the buyer's default delivery
    # address for drop-off. Passed straight to the courier API and snapshotted
    # on the job — addresses are never re-geocoded at booking time.
    buyer = await db.get(User, order.buyer_id)
    pickup_lat, pickup_lng = business.location_lat, business.location_lng
    dropoff_lat = buyer.default_delivery_lat if buyer else None
    dropoff_lng = buyer.default_delivery_lng if buyer else None
    tracking_code = "TFD-" + "".join(secrets.choice(_ALPHABET) for _ in range(10))
    external_ref: str | None = None
    courier_fee_minor: int | None = None
    booking_note = "Requested by seller"
    provider = provider_by_slug(partner.slug)
    if provider is not None and provider.configured:
        params = ShipmentParams(
            origin_country=business.country_code,
            destination_country=business.country_code,
            pickup_address=payload["pickup_address"], dropoff_address=payload["dropoff_address"],
            contact_phone=payload.get("contact_phone"),
            weight_kg=payload.get("weight_kg"),
            pickup_point_code=payload.get("pickup_point_code"),
            external_reference=tracking_code,
            pickup_lat=pickup_lat, pickup_lng=pickup_lng,
            dropoff_lat=dropoff_lat, dropoff_lng=dropoff_lng,
            courier_service=payload.get("courier_service"),
        )
        try:
            shipment = await provider.create_shipment(params)
            external_ref = shipment.external_id
            courier_fee_minor = shipment.amount_minor
            booking_note = f"Booked with {shipment.courier or partner.name} via {provider.slug}"
        except ShippingNotConfigured as exc:  # incl. Sendcloud live-label guard
            booking_note = f"{partner.name} not booked via API ({exc}); manual fulfilment"
        except ShippingError as exc:
            raise HTTPException(502, f"Delivery booking failed: {exc}") from exc
    d = DeliveryRequest(
        business_id=business.id, partner_id=partner.id, order_id=order.id, created_by=actor.id,
        tracking_code=tracking_code, external_ref=external_ref, fee_minor=courier_fee_minor,
        pickup_address=payload["pickup_address"], dropoff_address=payload["dropoff_address"],
        pickup_lat=pickup_lat, pickup_lng=pickup_lng, dropoff_lat=dropoff_lat, dropoff_lng=dropoff_lng,
        contact_phone=payload.get("contact_phone"),
        platform_fee_minor=platform_fee_minor)
    db.add(d)
    await db.flush()
    db.add(DeliveryEvent(request_id=d.id, status="requested", note=booking_note[:255] or None))
    await db.commit()
    return await _delivery_full(db, d)


async def business_deliveries(db: AsyncSession, business: Business) -> list[dict[str, Any]]:
    rows = list(await db.scalars(select(DeliveryRequest).where(DeliveryRequest.business_id == business.id)
                                 .order_by(DeliveryRequest.created_at.desc()).limit(100)))
    return [await _delivery_full(db, d) for d in rows]


def verify_signature(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    try:
        if abs(time.time() - int(timestamp)) > SIGNATURE_TTL_SECONDS:
            return False
    except ValueError:
        return False
    expected = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


async def apply_callback(db: AsyncSession, slug: str, timestamp: str, signature: str, body: bytes) -> dict[str, Any]:
    partner = await db.scalar(select(Partner).where(Partner.slug == slug, Partner.is_active.is_(True)))
    # One answer for unknown partner and bad signature: the route reveals nothing to probes.
    if partner is None or not verify_signature(partner.webhook_secret, timestamp, body, signature):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.")
    try:
        data = json.loads(body)
        code, new, note = data["tracking_code"], data["status"], data.get("note")
        external = data.get("external_ref")
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, "Body must be JSON with tracking_code and status.") from exc
    if new not in FLOW:
        raise HTTPException(422, "Unknown status.")
    d = await db.scalar(select(DeliveryRequest).where(
        DeliveryRequest.tracking_code == code, DeliveryRequest.partner_id == partner.id))
    if d is None:
        raise HTTPException(404, "Unknown tracking code.")
    return await _transition(db, partner, d, new, note, external)


async def _transition(db: AsyncSession, partner: Partner, d: DeliveryRequest,
                      new: str, note: str | None, external: str | None) -> dict[str, Any]:
    """Apply one status move (shared by the generic callback and provider webhooks)."""
    if new == d.status:
        return {"status": d.status, "changed": False}
    if new not in FLOW[d.status]:
        raise HTTPException(409, f"A {d.status} delivery cannot become {new}.")
    # Claim the transition so a duplicate callback racing this one cannot accrue a second charge.
    claimed = await db.execute(update(DeliveryRequest).where(
        DeliveryRequest.id == d.id, DeliveryRequest.status == d.status).values(
        status=new, updated_at=utc_now(), external_ref=external or d.external_ref))
    if claimed.rowcount != 1:
        await db.rollback()
        return {"status": new, "changed": False}
    db.add(DeliveryEvent(request_id=d.id, status=new, note=(note or "")[:255] or None))
    order = await db.get(Order, d.order_id)
    message = f"Delivery {d.tracking_code} is now {new.replace('_', ' ')}."
    if new == "picked_up" and order.status == OrderStatus.APPROVED:
        order.status, order.updated_at = OrderStatus.SHIPPED, utc_now()
        db.add(OrderEvent(order_id=order.id, status=OrderStatus.SHIPPED, actor_id=None, actor_role="seller",
                          note=f"Picked up by {partner.name}"))
    if new == "delivered":
        # An API booking carries the real courier rate from the provider; manual
        # partners still bill their configured flat + bps of the order total.
        fee = d.fee_minor if d.fee_minor is not None else (
            partner.fee_flat_minor + order.total_minor * partner.fee_bps // 10_000
        )
        await db.execute(update(DeliveryRequest).where(DeliveryRequest.id == d.id).values(fee_minor=fee))
        db.add(PartnerCharge(partner_id=partner.id, business_id=d.business_id, delivery_request_id=d.id,
                             amount_minor=fee, period=utc_now().strftime("%Y-%m")))
    await db.commit()
    from app.modules.communication import service as chat
    await chat.system_message(db, order.buyer_id, order.business_id, order.id, message)
    return {"status": new, "changed": True}


async def apply_provider_callback(db: AsyncSession, provider: Any, slug: str,
                                  body: bytes, headers: dict[str, str]) -> dict[str, Any]:
    """Provider-signed webhook (e.g. Shipbubble `x-ship-signature`).

    The provider authenticates its own payload; the delivery is then found by
    the external shipment id recorded at booking and moved through the same
    transition rules as the generic callback. One opaque 401 for unknown
    partner or bad signature, like the generic path.
    """
    partner = await db.scalar(select(Partner).where(Partner.slug == slug, Partner.is_active.is_(True)))
    if partner is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.")
    try:
        event = provider.verify_webhook(body, headers)
    except ShippingError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.") from exc
    if event is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.")
    new = event.get("status")
    if new not in FLOW:
        raise HTTPException(422, "Unknown status.")
    d = await db.scalar(select(DeliveryRequest).where(
        DeliveryRequest.external_ref == str(event["external_id"]), DeliveryRequest.partner_id == partner.id))
    if d is None:
        raise HTTPException(404, "Unknown shipment.")
    return await _transition(db, partner, d, new, event.get("note"), str(event["external_id"]))


async def delivery_rates(db: AsyncSession, business: Business, partner_id: str, *,
                         weight_kg: float | None = None, pickup_address: str = "",
                         dropoff_address: str = "", pickup_point_code: str | None = None) -> dict[str, Any]:
    """Live courier options for a route, when the partner is an API provider.

    Unconfigured/manual partners answer `configured: false` with no options —
    the booking flow still works, it just prices by the partner's own fee.
    """
    partner = await db.get(Partner, partner_id)
    link = await db.scalar(select(BusinessPartner.id).where(
        BusinessPartner.business_id == business.id, BusinessPartner.partner_id == partner_id))
    if partner is None or not partner.is_active or partner.kind != "delivery" or link is None:
        raise HTTPException(404, "That delivery partner is not enabled for this business.")
    fee_minor, fee_currency = regional_service_fee(business.country_code)
    out: dict[str, Any] = {
        "provider": partner.slug, "configured": False, "currency": fee_currency,
        "service_fee_minor": fee_minor, "options": [],
    }
    provider = provider_by_slug(partner.slug)
    if provider is None or not provider.configured:
        return out
    out["configured"] = True
    params = RateParams(
        origin_country=business.country_code, destination_country=business.country_code,
        pickup_address=pickup_address, dropoff_address=dropoff_address,
        weight_kg=weight_kg, pickup_point_code=pickup_point_code,
        pickup_lat=business.location_lat, pickup_lng=business.location_lng,
    )
    try:
        rates = await provider.get_rates(params)
    except ShippingError as exc:
        raise HTTPException(502, f"Rates unavailable: {exc}") from exc
    out["options"] = [
        {"courier": r.courier, "service": r.service, "amount_minor": r.amount_minor,
         "currency": r.currency, "eta_days": r.eta_days} for r in rates
    ]
    return out


async def billing(db: AsyncSession, *, partner_id: str | None, business_id: str | None, period: str) -> dict[str, Any]:
    stmt = select(PartnerCharge.business_id, PartnerCharge.status, func.count(), func.sum(PartnerCharge.amount_minor)).where(
        PartnerCharge.period == period).group_by(PartnerCharge.business_id, PartnerCharge.status)
    if partner_id:
        stmt = stmt.where(PartnerCharge.partner_id == partner_id)
    if business_id:
        stmt = stmt.where(PartnerCharge.business_id == business_id)
    rows = (await db.execute(stmt)).all()
    out: dict[str, dict[str, Any]] = {}
    for bid, st, n, total in rows:
        # int() on every money sum, not because SQLite needs it but because Postgres does: `sum(bigint)`
        # returns numeric there, which arrives as a Decimal and then serialises as the *string* "350000".
        # A kobo amount is an integer in this API everywhere else, and a billing figure the app cannot do
        # arithmetic with is the kind of difference that only shows up in production.
        amount = int(total or 0)
        b = out.setdefault(bid, {"business_id": bid, "deliveries": 0, "total_minor": 0, "by_status": {}})
        b["deliveries"] += n
        b["total_minor"] += amount
        b["by_status"][st] = amount
    # TradeFair's own flat booking fee for the same period (from the delivery
    # rows themselves, so it is owed even before a partner charge settles).
    try:
        start = datetime.strptime(period, "%Y-%m").replace(tzinfo=utc_now().tzinfo)
    except ValueError:
        start = None
    platform_total = 0
    if start is not None:
        year, month = start.year, start.month
        end = start.replace(year=year + (month == 12), month=month % 12 + 1, day=1)
        pf_stmt = select(func.coalesce(func.sum(DeliveryRequest.platform_fee_minor), 0)).where(
            DeliveryRequest.created_at >= start, DeliveryRequest.created_at < end)
        if partner_id:
            pf_stmt = pf_stmt.where(DeliveryRequest.partner_id == partner_id)
        if business_id:
            pf_stmt = pf_stmt.where(DeliveryRequest.business_id == business_id)
        platform_total = int(await db.scalar(pf_stmt) or 0)
    return {
        "period": period,
        "total_minor": sum(b["total_minor"] for b in out.values()),
        "platform_fees_minor": platform_total,
        "businesses": list(out.values()),
    }


async def settle(db: AsyncSession, partner_id: str, period: str, new_status: str) -> int:
    allowed = {"invoiced": "accrued", "paid": "invoiced"}
    res = await db.execute(update(PartnerCharge).where(
        PartnerCharge.partner_id == partner_id, PartnerCharge.period == period,
        PartnerCharge.status == allowed[new_status]).values(status=new_status))
    await db.commit()
    return res.rowcount
