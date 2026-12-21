from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext, get_current_user, require_admin, require_business_access
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.payments import paystack, service
from app.modules.payments.models import PayoutAccount

router = APIRouter(tags=["Payments"])


class PayoutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bank_code: str = Field(..., min_length=2, max_length=10, pattern=r"^[0-9A-Za-z-]+$")
    account_number: str = Field(..., pattern=r"^\d{10}$")  # NUBAN


@router.get("/payments/banks")
async def banks(_: User = Depends(get_current_user)) -> list[dict[str, str]]:
    return await service.banks()


@router.get("/businesses/{business_id}/payout-account")
async def get_payout(ctx: BusinessContext = Depends(require_business_access("financials:read")),
                     db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == ctx.business.id))
    return service.payout_out(row)


@router.put("/businesses/{business_id}/payout-account")
async def put_payout(payload: PayoutIn, ctx: BusinessContext = Depends(require_business_access(owner_only=True)),
                     db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.set_payout_account(db, ctx.business, payload.bank_code, payload.account_number)


@router.get("/businesses/{business_id}/payments")
async def my_payments(ctx: BusinessContext = Depends(require_business_access("financials:read")),
                      db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    if ctx.branch_pin is not None:
        raise HTTPException(403, "Branch-assigned staff cannot see business-wide payments.")
    return await service.business_payments(db, ctx.business.id)


@router.post("/marketplace/orders/{order_id}/pay", status_code=status.HTTP_201_CREATED)
async def pay(order_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Start an online payment. Open `authorization_url` to pay, then call `verify`."""
    return await service.start_payment(db, user, order_id)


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
    # Acknowledge everything signed; only charge.success changes anything. Paystack retries on non-2xx.
    if event.get("event") == "charge.success":
        data = event.get("data") or {}
        await service.confirm(db, str(data.get("reference", "")), data)
    return {"received": True}


@router.get("/admin/payments/summary")
async def summary(since: datetime | None = Query(default=None), _: User = Depends(require_admin),
                  db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.fee_summary(db, since)
