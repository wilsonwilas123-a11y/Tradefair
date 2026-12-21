import logging
import secrets
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle
from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.businesses.models import Business, BusinessMembership
from app.modules.marketplace.models import Order, OrderStatus
from app.modules.payments import paystack
from app.modules.payments.models import Payment, PayoutAccount
from app.modules.trade import sales as trade_sales

logger = logging.getLogger(__name__)
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
INIT_LIMIT, INIT_WINDOW = 20, 3600


def platform_fee(amount_minor: int) -> int:
    s = get_settings()
    share = amount_minor * s.PLATFORM_FEE_BPS // 10_000
    return min(max(share, s.PLATFORM_FEE_MIN_MINOR), s.PLATFORM_FEE_MAX_MINOR, amount_minor)


# ------------------------------------------------------------- seller setup ----


async def banks() -> list[dict[str, str]]:
    data = await paystack.call("GET", "/bank", params={"country": "nigeria", "perPage": 200})
    return [{"code": b["code"], "name": b["name"]} for b in data if isinstance(b, dict)]  # type: ignore[union-attr]


async def set_payout_account(db: AsyncSession, business: Business, bank_code: str, account_number: str) -> dict[str, Any]:
    data = await paystack.call("POST", "/subaccount", json={
        "business_name": business.name, "settlement_bank": bank_code, "account_number": account_number,
        # TradeFair's fee is taken per transaction (transaction_charge), so the percentage here is 0.
        "percentage_charge": 0})
    row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == business.id))
    if row is None:
        row = PayoutAccount(business_id=business.id, subaccount_code="", bank_name="", account_last4="")
        db.add(row)
    row.subaccount_code = data["subaccount_code"]
    row.bank_name = data.get("settlement_bank") or bank_code
    row.account_last4 = account_number[-4:]
    row.account_name = data.get("account_name")
    await db.commit()
    return payout_out(row)


def payout_out(row: PayoutAccount | None) -> dict[str, Any]:
    if row is None:
        return {"configured": False}
    return {"configured": True, "bank_name": row.bank_name, "account_last4": row.account_last4,
            "account_name": row.account_name}


# --------------------------------------------------------------- buyer: pay ----


async def _paid(db: AsyncSession, order_id: str) -> int:
    return int(await db.scalar(select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
        Payment.order_id == order_id, Payment.status == "success")) or 0)


def _payment_out(p: Payment) -> dict[str, Any]:
    return {"id": p.id, "reference": p.reference, "order_id": p.order_id, "amount_minor": p.amount_minor,
            "fee_minor": p.fee_minor, "status": p.status, "channel": p.channel,
            "ledger_status": p.ledger_status, "created_at": p.created_at, "paid_at": p.paid_at}


async def start_payment(db: AsyncSession, buyer: User, order_id: str) -> dict[str, Any]:
    paystack.require_configured()
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.buyer_id == buyer.id))
    if order is None:
        raise HTTPException(404, "Order not found.")
    if order.status not in (OrderStatus.APPROVED, OrderStatus.SHIPPED, OrderStatus.COMPLETED):
        raise HTTPException(409, "You can pay once the seller has approved the order.")
    due = order.total_minor - await _paid(db, order.id)
    if due <= 0:
        raise HTTPException(409, "This order is already paid.")
    account = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == order.business_id))
    if account is None:
        raise HTTPException(409, "This seller has not set up online payments. Arrange payment with them directly.")
    key = f"pay:{buyer.id}"
    if wait := await throttle.retry_after(db, key):
        raise HTTPException(429, "Too many payment attempts. Try again later.", headers={"Retry-After": str(wait)})
    await throttle.record_failure(db, key, limit=INIT_LIMIT, window=INIT_WINDOW, block=INIT_WINDOW)

    fee = platform_fee(due)
    reference = "TFP-" + "".join(secrets.choice(_ALPHABET) for _ in range(14))
    payment = Payment(reference=reference, order_id=order.id, business_id=order.business_id, buyer_id=buyer.id,
                      amount_minor=due, fee_minor=fee, currency=order.currency)
    db.add(payment)
    await db.commit()
    email = buyer.email or f"{(buyer.phone or buyer.id).lstrip('+')}@pay.tradefair.app"
    data = await paystack.call("POST", "/transaction/initialize", json={
        "email": email, "amount": due, "currency": order.currency, "reference": reference,
        "subaccount": account.subaccount_code,
        "transaction_charge": fee,       # flat amount to TradeFair; the rest settles to the seller
        "bearer": "subaccount",          # the seller's side bears Paystack's processing fee
        "metadata": {"order_id": order.id, "order_number": order.order_number, "payment_id": payment.id}})
    return {**_payment_out(payment), "authorization_url": data["authorization_url"]}


# ------------------------------------------------- confirmation and ledger ----


async def _seller_actor(db: AsyncSession, business_id: str) -> User | None:
    return await db.scalar(
        select(User).join(BusinessMembership, BusinessMembership.user_id == User.id)
        .where(BusinessMembership.business_id == business_id, BusinessMembership.is_owner.is_(True),
               BusinessMembership.is_active.is_(True)).limit(1))


async def confirm(db: AsyncSession, reference: str, data: dict[str, Any]) -> bool:
    """Apply a Paystack-confirmed charge exactly once. True if this call did the work."""
    payment = await db.scalar(select(Payment).where(Payment.reference == reference))
    if payment is None:
        return False
    if data.get("status") != "success" or data.get("amount") != payment.amount_minor \
            or (data.get("currency") or payment.currency) != payment.currency:
        logger.error("paystack confirmation does not match payment %s", payment.id)  # never trust a mismatch
        return False
    claimed = await db.execute(update(Payment).where(Payment.id == payment.id, Payment.status != "success").values(
        status="success", paid_at=utc_now(), channel=(data.get("channel") or "")[:20] or None))
    if claimed.rowcount != 1:
        await db.rollback()
        return False  # a duplicate webhook or a verify call got here first
    await db.commit()
    await _record_in_books(db, payment)
    from app.modules.communication import service as chat
    order = await db.get(Order, payment.order_id)
    await chat.system_message(db, order.buyer_id, order.business_id, order.id,
                              f"Payment of {payment.amount_minor / 100:,.2f} {payment.currency} received for order {order.order_number}.")
    return True


async def _record_in_books(db: AsyncSession, payment: Payment) -> None:
    """If the order is already a sale, add the payment to it. Otherwise completion picks it up."""
    order = await db.get(Order, payment.order_id)
    if not order.sale_id:
        return
    actor = await _seller_actor(db, order.business_id)
    try:
        if actor is None:
            raise RuntimeError("no owner to attribute the payment to")
        result = await trade_sales.record_sale_payment(
            db, order.business_id, order.sale_id, actor,
            {"amount_minor": payment.amount_minor, "method": "transfer" if payment.channel == "bank_transfer" else "card",
             "reference": payment.reference, "note": "Paid through TradeFair (Paystack)"}, branch_pin=None)
        payment.ledger_status, payment.sale_payment_id = "recorded", (result or {}).get("id")
    except Exception:
        await db.rollback()
        payment = await db.get(Payment, payment.id)
        payment.ledger_status = "failed"   # the money arrived; the books need a person to look
        logger.exception("could not record payment %s in the ledger", payment.id)
    await db.commit()


async def online_payments_for_order(db: AsyncSession, order_id: str) -> list[Payment]:
    return list(await db.scalars(select(Payment).where(Payment.order_id == order_id, Payment.status == "success")
                                 .order_by(Payment.paid_at)))


async def mark_recorded(db: AsyncSession, payments: list[Payment], sale_id: str) -> None:
    for p in payments:
        p.ledger_status = "recorded"
    await db.commit()


async def verify(db: AsyncSession, buyer: User, reference: str) -> dict[str, Any]:
    """The buyer came back from the payment page: ask Paystack rather than trust the browser."""
    payment = await db.scalar(select(Payment).where(Payment.reference == reference, Payment.buyer_id == buyer.id))
    if payment is None:
        raise HTTPException(404, "Payment not found.")
    if payment.status != "success":
        data = await paystack.call("GET", f"/transaction/verify/{reference}")
        await confirm(db, reference, data)
        await db.refresh(payment)
    return _payment_out(payment)


async def buyer_payments(db: AsyncSession, buyer: User, order_id: str) -> list[dict[str, Any]]:
    rows = await db.scalars(select(Payment).where(Payment.order_id == order_id, Payment.buyer_id == buyer.id)
                            .order_by(Payment.created_at.desc()))
    return [_payment_out(p) for p in rows]


async def business_payments(db: AsyncSession, business_id: str) -> list[dict[str, Any]]:
    rows = await db.scalars(select(Payment).where(Payment.business_id == business_id, Payment.status == "success")
                            .order_by(Payment.paid_at.desc()).limit(200))
    return [_payment_out(p) for p in rows]


async def fee_summary(db: AsyncSession, since: datetime | None) -> dict[str, Any]:
    stmt = select(func.count(Payment.id), func.coalesce(func.sum(Payment.amount_minor), 0),
                  func.coalesce(func.sum(Payment.fee_minor), 0)).where(Payment.status == "success")
    if since:
        stmt = stmt.where(Payment.paid_at >= since)
    n, gross, fees = (await db.execute(stmt)).one()
    stuck = await db.scalar(select(func.count(Payment.id)).where(Payment.ledger_status == "failed"))
    return {"payments": n, "gross_minor": int(gross), "platform_fees_minor": int(fees), "ledger_failures": stuck or 0}
