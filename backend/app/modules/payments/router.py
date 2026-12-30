from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.age_policy import require_service_access
from app.core.attestation import (
    PAYMENT_CHECKOUT_ACTION,
    PAYOUT_ACCOUNT_ACTION,
    require_attestation,
)
from app.core.deps import (
    BusinessContext, get_current_session_id, get_current_user, require_admin, require_business_access,
    require_payout_step_up,
    require_trusted_session,
)
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.payments import channels, opay, paystack, service
from app.modules.payments.models import PayoutAccount

router = APIRouter(tags=["Payments"])


class PayIn(BaseModel):
    """Which rail to pay on. Body-less POSTs keep working and stay on Paystack."""
    model_config = ConfigDict(extra="forbid")
    channel: str = Field(default="paystack", min_length=2, max_length=20)


class PayoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bank_code: str = Field(..., min_length=2, max_length=10, pattern=r"^[0-9A-Za-z-]+$")
    account_number: str = Field(..., pattern=r"^\d{10}$")  # NUBAN
    # One-time SMS step-up code (payments.service.request_payout_stepup).
    # Required in effect: the service refuses without a valid, unconsumed code.
    step_up_code: str | None = Field(default=None, max_length=16)
    # Re-confirmation demanded after a recent password reset / phone change.
    password: str | None = Field(default=None, max_length=128)


class StepUpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Which money action the code authorizes. Codes are purpose-bound.
    purpose: str = Field(default="payout_change", pattern=r"^(payout_change|withdrawal)$")


class WithdrawIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_minor: int = Field(..., ge=1)
    # Re-entered full account number (never stored); last4 must match the
    # payout account on file.
    account_number: str = Field(..., pattern=r"^\d{10}$")
    step_up_code: str = Field(..., min_length=4, max_length=16)


@router.get("/payments/banks")
async def banks(_: User = Depends(get_current_user)) -> list[dict[str, str]]:
    return await service.banks()


@router.get("/businesses/{business_id}/payout-account", dependencies=[Depends(require_payout_step_up)])
async def get_payout(ctx: BusinessContext = Depends(require_business_access("financials:read")),
                     db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.load_payout_out(db, ctx.business.id)


# Payout routes need a full-trust session: an accessible sign-in must step up first.
@router.put("/businesses/{business_id}/payout-account", dependencies=[Depends(require_payout_step_up)])
async def put_payout(payload: PayoutIn, ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                     user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    # Directing money to a bank account is an adult service in
    # strict-age countries — 18+, or a verified parent/guardian consent.
    await require_service_access(db, user, "payout_account")
    # Redirecting payouts is the highest-value account-takeover target:
    # under enforcement it demands its own fresh device-attestation grant
    # (a checkout grant does not transfer). No-op until ATTESTATION_REQUIRED.
    await require_attestation(db, user, PAYOUT_ACCOUNT_ACTION)
    return await service.set_payout_account(db, user, ctx.business, payload.bank_code, payload.account_number,
                                                step_up_code=payload.step_up_code, password=payload.password)


@router.post("/businesses/{business_id}/payout-account/step-up")
async def request_payout_stepup(payload: StepUpIn = Body(default_factory=StepUpIn),
                                ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                                user: User = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Send the one-time SMS code that authorizes a payout-account change.
    Requires a verified phone; the code itself is verified (and burned) by
    the PUT, not here."""
    await require_service_access(db, user, "payout_account")
    return await service.request_payout_stepup(db, user, ctx.business, purpose=payload.purpose)


@router.post("/businesses/{business_id}/payout-account/cancel-pending")
async def cancel_pending_payout(ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                                user: User = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    await require_service_access(db, user, "payout_account")
    return await service.cancel_pending_payout(db, user, ctx.business)


# Step-up is required even though the report is a protective action. Without it, any session
# (including an accessible or OAuth sign-in) could freeze a business's payouts and sign its owner out
# everywhere. The owner can still report: a limited session may request its own SMS code (the
# step-up request route is open for exactly that), so the cost to a real owner is one code.
@router.post("/businesses/{business_id}/payout-account/report-compromise",
             dependencies=[Depends(require_payout_step_up)])
async def report_payout(ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                        user: User = Depends(get_current_user),
                        session_id: str = Depends(get_current_session_id),
                        db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """'This change wasn't me': freezes payouts, drops any pending change and
    revokes every other session (the reporter's own device stays signed in).
    No attestation or age friction: the person reporting may be locked out of their
    own device. The SMS step-up is the only extra requirement."""
    return await service.report_payout_compromise(db, user, ctx.business, keep_session_id=session_id)


@router.get("/businesses/{business_id}/withdrawals/balance", dependencies=[Depends(require_payout_step_up)])
async def withdrawal_balance(ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                             user: User = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Withdrawable remit_by_tradefair balance for this business."""
    await require_service_access(db, user, "payout_account")
    return await service.withdrawal_balance_out(db, ctx.business.id)


@router.get("/businesses/{business_id}/withdrawals", dependencies=[Depends(require_payout_step_up)])
async def list_withdrawals(ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                           user: User = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    await require_service_access(db, user, "payout_account")
    return await service.list_withdrawals(db, ctx.business.id)


@router.post("/businesses/{business_id}/withdrawals", dependencies=[Depends(require_payout_step_up)])
async def create_withdrawal(payload: WithdrawIn,
                            ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                            user: User = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Withdraw a remit_by_tradefair balance to the effective payout account.
    Step-up OTP (purpose=withdrawal) and device attestation both gate it,
    exactly like a payout-account change."""
    await require_service_access(db, user, "payout_account")
    await require_attestation(db, user, PAYOUT_ACCOUNT_ACTION)
    return await service.create_withdrawal(db, user, ctx.business, amount_minor=payload.amount_minor,
                                           account_number=payload.account_number,
                                           step_up_code=payload.step_up_code)


@router.get("/businesses/{business_id}/payments")
async def my_payments(ctx: BusinessContext = Depends(require_business_access("financials:read")),
                      db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    if ctx.branch_pin is not None:
        raise HTTPException(403, "Branch-assigned staff cannot see business-wide payments.")
    return await service.business_payments(db, ctx.business.id)


@router.get("/marketplace/orders/{order_id}/payment-channels")
async def payment_channels(order_id: str, user: User = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """What this buyer can actually pay with right now, and where the money goes on each option.

    Unconfigured rails are absent rather than listed-and-broken, and `settlement` is part of the
    answer because "paid into your bank" and "paid to TradeFair, to be paid out" are not the same
    promise to a trader waiting for cash.
    """
    await service.require_buyer_order(db, user, order_id)
    return {"items": [c.public() for c in channels.available()]}


@router.post("/marketplace/orders/{order_id}/pay", status_code=status.HTTP_201_CREATED)
async def pay(order_id: str, payload: PayIn | None = None, user: User = Depends(get_current_user),
              db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Start an online payment. Open `authorization_url` to pay, then call `verify`."""
    # Initiating a payment is checkout-equivalent money movement, so it
    # carries the same device-attestation gate as billing checkout (a
    # subscription grant and an order-payment grant are the same action
    # scope by design: "this device may move money now").
    await require_attestation(db, user, PAYMENT_CHECKOUT_ACTION)
    return await service.start_payment(db, user, order_id, payload.channel if payload else "paystack")


@router.get("/marketplace/orders/{order_id}/payments")
async def order_payments(order_id: str, user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return await service.buyer_payments(db, user, order_id)


@router.post("/marketplace/payments/{reference}/verify")
async def verify(reference: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.verify(db, user, reference)


@router.post("/webhooks/paystack")
async def paystack_webhook(request: Request, x_paystack_signature: str = Header(default=""),
                           db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    body = await request.body()
    if len(body) > 65536:
        raise HTTPException(413, "Body too large.")
    if not paystack.valid_signature(body, x_paystack_signature):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.")
    try:
        import json
        event = json.loads(body)
    except ValueError as exc:
        raise HTTPException(422, "Invalid body.") from exc
    # Acknowledge everything signed; only charge.success and transfer
    # outcomes change anything. Paystack retries on non-2xx.
    name = event.get("event")
    data = event.get("data") or {}
    if name == "charge.success":
        await service.confirm(db, str(data.get("reference", "")), data)
    elif name in ("transfer.success", "transfer.failed"):
        await service.apply_transfer_event(db, name, data)
    return {"received": True}


@router.post("/webhooks/opay")
async def opay_webhook(request: Request, authorization: str = Header(default=""),
                       db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    """OPay's asynchronous callback. Fail closed: bad signature, no confirmation.

    The signature is read from the `Authorization: Bearer` header OPay uses on its own API calls, or
    from a `signature` / `sign` field in the body. I could not confirm from the published docs which
    header a callback carries, so no header name is invented here: an unrecognised position fails the
    signature check and returns 401, which credits nothing and is retried. Confirm the real header
    against the merchant account's onboarding pack and add it in one line.
    """
    body = await request.body()
    if len(body) > 65536:
        raise HTTPException(413, "Body too large.")
    try:
        import json
        event = json.loads(body)
    except ValueError as exc:
        raise HTTPException(422, "Invalid body.") from exc
    if not isinstance(event, dict):
        raise HTTPException(422, "Invalid body.")
    signature = (authorization.removeprefix("Bearer ").strip() if authorization else "") \
        or str(event.get("signature") or event.get("sign") or "")
    if not opay.valid_callback_signature(body, signature):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.")
    data = event.get("data") if isinstance(event.get("data"), dict) else event
    amount = data.get("amount")
    amount_minor = amount.get("total") if isinstance(amount, dict) else amount
    currency = data.get("currency") or (amount.get("currency") if isinstance(amount, dict) else None)
    await service.confirm_opay(
        db, str(data.get("reference", "")), status_text=str(data.get("status", "")),
        amount_minor=amount_minor if isinstance(amount_minor, int) else None,
        currency=currency, method=str(data.get("payMethod") or data.get("payType") or "opay_wallet"))
    # Always 200 once signed, whatever matched: OPay retries on non-2xx and a duplicate is harmless,
    # while a retry storm for a payment we refused on purpose is not.
    return {"received": True}


_RETURN_PAGE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>TradeFair</title><body style="margin:0;background:#FFFFFF;color:#111F14;
font:16px/1.5 system-ui;display:grid;place-items:center;min-height:100vh">
<div style="max-width:30rem;padding:2rem;text-align:center">
<div style="width:52px;height:52px;border-radius:16px;background:#00D96F;margin:0 auto 1rem;
display:grid;place-items:center;color:#00210B;font-size:24px">&#10003;</div>
<h1 style="font-size:20px;margin:0 0 .5rem">{title}</h1>
<p style="margin:0 0 1.5rem;color:#263428">{body}</p>
<p style="font-size:14px;color:#263428">You can close this page and go back to TradeFair.</p>
</div>"""


@router.get("/checkout/opay/return/{reference}", response_class=HTMLResponse)
async def opay_return(reference: str) -> str:
    """Where OPay drops the buyer's browser. Deliberately public and deliberately says nothing.

    A browser redirect carries no session token, so an authenticated page would 401 on a buyer who
    has just paid — and a page that reads the payment by reference would put someone's purchase in a
    URL they can screenshot or leak. Neither. TradeFair's own callback, verified by signature, is what
    confirms the charge; the app asks `verify` when the buyer returns to it.
    """
    return _RETURN_PAGE.format(
        title="Back to TradeFair",
        body="Your payment is being confirmed. Open TradeFair to see the order — this page does not "
             "show the result, because a link alone never proves a payment went through.")


@router.get("/checkout/opay/cancel/{reference}", response_class=HTMLResponse)
async def opay_cancel(reference: str) -> str:
    return _RETURN_PAGE.format(title="Payment cancelled",
                               body="Nothing was charged. You can pay again from the order page.")


@router.get("/admin/payments/summary", dependencies=[Depends(require_trusted_session)])
async def summary(since: datetime | None = Query(default=None), _: User = Depends(require_admin),
                  db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.fee_summary(db, since)
