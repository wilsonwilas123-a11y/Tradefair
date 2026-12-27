import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle
from app.core.config import get_settings
from app.core.rate_limit import otp_request_limiter
from app.core.security import verify_secret
from app.core.notify import notify_user
from app.core.sms import SmsDeliveryError, send_sms
from app.core.time import as_utc, utc_now
from app.modules.admin.models import SecurityEvent
from app.modules.auth.models import User
from app.modules.businesses.models import Business, BusinessMembership
from app.modules.marketplace.models import Order, OrderStatus
from app.modules.payments import channels, opay, paystack
from app.modules.payments.models import Payment, PayoutAccount, PayoutStepUp, Withdrawal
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


# ------------------------------------------------- payout-account lifecycle ----
# Changing where money lands is the highest-value account-takeover target, so
# a change is never instant: step-up SMS OTP to a verified phone (+ password
# re-confirmation after recent credential changes), the new destination sits
# pending through the hold while payouts keep routing to the current account,
# immediate owner notification, and a compromise report that freezes payouts
# and revokes sessions. Owner decisions 2026-12-24: 48h hold, uniform
# (first account included), verified phone required for payout changes.

_STEPUP_GENERIC = "Payout change confirmation failed. Request a new code and try again."
STEPUP_PURPOSE_PAYOUT_CHANGE = "payout_change"
STEPUP_PURPOSE_WITHDRAWAL = "withdrawal"
_STEPUP_PURPOSES = (STEPUP_PURPOSE_PAYOUT_CHANGE, STEPUP_PURPOSE_WITHDRAWAL)


def _iso(dt: datetime | None) -> str | None:
    aware = as_utc(dt)
    return aware.isoformat() if aware is not None else None


def _recent_sensitive(user: User) -> bool:
    """Password reset or phone change inside the recent window: step-up then
    also demands the account password, so a hijacked session alone (even with
    the new phone's SMS) cannot redirect payouts right after a pivot."""
    settings = get_settings()
    now = utc_now()
    window = settings.PAYOUT_STEPUP_RECENT_SENSITIVE_HOURS * 3600
    for ts in (user.password_changed_at, user.phone_changed_at):
        aware = as_utc(ts)
        if aware is not None and (now - aware).total_seconds() < window:
            return True
    return False


async def _audit_payout(db: AsyncSession, reason: str, business_id: str, actor_id: str | None) -> None:
    db.add(SecurityEvent(
        reason=reason, method="PUT", path=f"/businesses/{business_id}/payout-account",
        user_id=actor_id, ip_address="",
    ))


async def _notify_owner(db: AsyncSession, user: User | None, subject: str, body: str) -> None:
    """Best-effort owner notification across SMS + email + push (fan-out in
    core.notify; each leg fail-soft). The SMS leg deliberately goes through
    this module's ``send_sms`` reference. A delivery failure on any channel
    never fails the money operation itself."""
    if user is None:
        return
    try:
        await notify_user(db, user, sms_text=body, sms_sender=send_sms,
                          email_subject=subject, email_text=body,
                          push_title=subject, push_body=body)
    except Exception:
        logger.warning("payout owner notification failed", exc_info=True)


def _assert_verified_phone(user: User) -> None:
    if not user.phone or not user.is_phone_verified:
        raise HTTPException(403, "Verify your phone number before changing the payout account.")


async def request_payout_stepup(db: AsyncSession, user: User, business: Business, *,
                                purpose: str = STEPUP_PURPOSE_PAYOUT_CHANGE) -> dict[str, Any]:
    """Issue a one-time SMS code authorizing a single sensitive money action
    (payout-account change, or seller withdrawal). Codes are purpose-bound:
    a payout-change code never authorizes a withdrawal and vice versa."""
    if purpose not in _STEPUP_PURPOSES:
        raise HTTPException(422, "Unknown confirmation purpose.")
    settings = get_settings()
    _assert_verified_phone(user)
    now = utc_now()
    latest = await db.scalar(
        select(PayoutStepUp.created_at)
        .where(PayoutStepUp.user_id == user.id, PayoutStepUp.business_id == business.id,
               PayoutStepUp.purpose == purpose)
        .order_by(PayoutStepUp.created_at.desc())
        .limit(1)
    )
    latest_at = as_utc(latest)
    if latest_at is not None:
        elapsed = (now - latest_at).total_seconds()
        if elapsed < settings.OTP_RESEND_SECONDS:
            wait = int(settings.OTP_RESEND_SECONDS - elapsed) + 1
            raise HTTPException(429, f"Please wait {wait} seconds before requesting another code.", headers={"Retry-After": str(wait)})
    key = f"payout-stepup:{user.id}:{purpose}"
    if not await otp_request_limiter.allow(key, settings.OTP_REQUESTS_PER_WINDOW, settings.OTP_REQUEST_WINDOW_SECONDS):
        retry = await otp_request_limiter.retry_after(key, settings.OTP_REQUEST_WINDOW_SECONDS)
        raise HTTPException(429, "Too many confirmation requests. Please try again later.", headers={"Retry-After": str(retry)})
    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        label = "the payout account change" if purpose == STEPUP_PURPOSE_PAYOUT_CHANGE else "the withdrawal"
        await send_sms(user.phone, f"TradeFair: use code {code} to confirm {label} for {business.name}. It expires in {settings.OTP_TTL_SECONDS // 60} minutes. If you did not request this, ignore this message and review your account security.")
    except SmsDeliveryError:
        raise HTTPException(503, "SMS verification is unavailable right now. Try again later.")
    prior = await db.scalars(select(PayoutStepUp).where(
        PayoutStepUp.user_id == user.id, PayoutStepUp.business_id == business.id,
        PayoutStepUp.purpose == purpose,
        PayoutStepUp.consumed_at.is_(None)))
    for row in prior:
        row.consumed_at = now
    db.add(PayoutStepUp(
        user_id=user.id, business_id=business.id, purpose=purpose,
        code_hash=hashlib.sha256(code.encode()).hexdigest(),
        expires_at=now + timedelta(seconds=settings.OTP_TTL_SECONDS),
    ))
    await db.commit()
    return {"sent": True, "purpose": purpose, "extra_verification_required": _recent_sensitive(user),
            "expires_in_seconds": settings.OTP_TTL_SECONDS}


async def _consume_payout_stepup(db: AsyncSession, user: User, business: Business,
                                 code: str | None, password: str | None, *,
                                 purpose: str = STEPUP_PURPOSE_PAYOUT_CHANGE) -> None:
    """Verify (and burn) the step-up code. Every failure is the same generic
    403; wrong guesses increment attempts and burn the code at the cap."""
    settings = get_settings()
    generic = HTTPException(403, _STEPUP_GENERIC)
    if not code:
        raise generic
    row = await db.scalar(
        select(PayoutStepUp)
        .where(PayoutStepUp.user_id == user.id, PayoutStepUp.business_id == business.id,
               PayoutStepUp.purpose == purpose,
               PayoutStepUp.consumed_at.is_(None))
        .order_by(PayoutStepUp.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    now = utc_now()
    if row is None or row.attempts >= settings.OTP_MAX_ATTEMPTS or as_utc(row.expires_at) <= now:
        raise generic
    ok = hmac.compare_digest(hashlib.sha256(code.encode()).hexdigest(), row.code_hash)
    if ok and _recent_sensitive(user):
        ok = bool(password) and bool(user.password_hash) and verify_secret(password, user.password_hash)
    if not ok:
        row.attempts += 1
        if row.attempts >= settings.OTP_MAX_ATTEMPTS:
            row.consumed_at = now
        await db.commit()
        raise generic
    row.consumed_at = now
    await db.flush()


async def set_payout_account(db: AsyncSession, user: User, business: Business, bank_code: str,
                             account_number: str, step_up_code: str | None = None,
                             password: str | None = None) -> dict[str, Any]:
    """Queue a payout-destination change behind step-up + hold.

    The new subaccount is created and validated with Paystack now, but stored
    as *pending*: payouts keep routing to the current destination until
    hold_until, then effective_payout() promotes it. A repeat change simply
    replaces the pending destination and restarts the hold.
    """
    settings = get_settings()
    _assert_verified_phone(user)
    frozen_at = await db.scalar(select(PayoutAccount.payouts_frozen_at).where(PayoutAccount.business_id == business.id))
    if frozen_at is not None:
        raise HTTPException(409, "Payouts for this business are frozen. Contact support.")
    await _consume_payout_stepup(db, user, business, step_up_code, password)
    data = await paystack.call("POST", "/subaccount", json={
        "business_name": business.name, "settlement_bank": bank_code, "account_number": account_number,
        # TradeFair's fee is taken per transaction (transaction_charge), so the percentage here is 0.
        "percentage_charge": 0})
    row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == business.id).with_for_update())
    if row is None:
        row = PayoutAccount(business_id=business.id, subaccount_code="", bank_name="", account_last4="")
        db.add(row)
        await db.flush()
    if row.payouts_frozen_at is not None:
        raise HTTPException(409, "Payouts for this business are frozen. Contact support.")
    now = utc_now()
    row.pending_subaccount_code = data["subaccount_code"]
    row.pending_bank_name = data.get("settlement_bank") or bank_code
    row.pending_bank_code = bank_code
    row.pending_account_last4 = account_number[-4:]
    row.pending_account_name = data.get("account_name")
    row.hold_until = now + timedelta(hours=settings.PAYOUT_CHANGE_HOLD_HOURS)
    row.pending_reminded_at = None
    await _audit_payout(db, "payout_account_change_requested", business.id, user.id)
    await db.commit()
    await _notify_owner(db, user, "Payout account change requested",
                        f"TradeFair: a payout account change was requested for {business.name}. New account ending {row.pending_account_last4} takes effect {_iso(row.hold_until)}; until then payouts still go to your current account. If this was not you, open TradeFair immediately and use Report problem in Payout settings.")
    return payout_out(row)


def payout_out(row: PayoutAccount | None) -> dict[str, Any]:
    if row is None:
        return {"configured": False, "bank_name": "", "account_last4": "", "account_name": None,
                "pending": None, "frozen": False}
    configured = bool(row.subaccount_code)
    return {
        "configured": configured,
        "bank_name": row.bank_name if configured else "",
        "account_last4": row.account_last4 if configured else "",
        "account_name": row.account_name if configured else None,
        "pending": (
            {"bank_name": row.pending_bank_name, "account_last4": row.pending_account_last4,
             "account_name": row.pending_account_name, "effective_at": _iso(row.hold_until)}
            if row.pending_subaccount_code else None
        ),
        "frozen": row.payouts_frozen_at is not None,
    }


async def effective_payout(db: AsyncSession, business_id: str) -> tuple[str | None, bool, PayoutAccount | None]:
    """The destination payouts may route to *now*: (subaccount_code, frozen, row).

    Applies lazy pending promotion once the hold passes, and arms the
    pre-expiry reminder once. Flushes only — the caller commits (start_payment
    commits its Payment in the same transaction; the GET endpoint commits).
    """
    settings = get_settings()
    row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == business_id).with_for_update())
    if row is None:
        return None, False, None
    if row.payouts_frozen_at is not None:
        return None, True, row
    event: str | None = None
    now = utc_now()
    if row.pending_subaccount_code and row.hold_until is not None:
        hold_until = as_utc(row.hold_until)
        if hold_until <= now:
            row.subaccount_code = row.pending_subaccount_code
            row.bank_name = row.pending_bank_name or ""
            row.bank_code = row.pending_bank_code
            row.transfer_recipient_code = None  # previous destination's recipient must never be reused
            row.account_last4 = row.pending_account_last4 or ""
            row.account_name = row.pending_account_name
            row.pending_subaccount_code = None
            row.pending_bank_name = None
            row.pending_account_last4 = None
            row.pending_account_name = None
            row.hold_until = None
            row.pending_reminded_at = None
            event = "promoted"
        elif row.pending_reminded_at is None and (hold_until - now).total_seconds() <= settings.PAYOUT_HOLD_REMINDER_HOURS * 3600:
            row.pending_reminded_at = now
            event = "reminder"
    if event:
        actor = await _seller_actor(db, business_id)
        await _audit_payout(db, f"payout_account_{event}", business_id, actor.id if actor else None)
        await db.flush()
        if actor is not None:
            if event == "promoted":
                await _notify_owner(db, actor, "New payout account active",
                                    "TradeFair: your new payout account is now active. Future payouts will settle there.")
            else:
                await _notify_owner(db, actor, "Payout account change takes effect soon",
                                    f"TradeFair: your payout account change for this business takes effect {_iso(row.hold_until)}. If you did not request it, open Payout settings and tap Report problem before then.")
    return (row.subaccount_code or None), False, row


async def remind_due_payout_changes(db: AsyncSession) -> int:
    """Arm the pre-expiry reminder for pending payout changes whose hold ends
    inside the reminder window. Run periodically by the app lifespan loop;
    the lazy check in effective_payout() remains as a backstop. Returns how
    many owners were reminded. One row's failure never stops the sweep."""
    settings = get_settings()
    now = utc_now()
    window_end = now + timedelta(hours=settings.PAYOUT_HOLD_REMINDER_HOURS)
    rows = (await db.scalars(
        select(PayoutAccount).where(
            PayoutAccount.pending_subaccount_code.is_not(None),
            PayoutAccount.pending_reminded_at.is_(None),
            PayoutAccount.hold_until.is_not(None),
            PayoutAccount.hold_until > now,
            PayoutAccount.hold_until <= window_end,
            PayoutAccount.payouts_frozen_at.is_(None),
        )
    )).all()
    reminded = 0
    for row in rows:
        try:
            actor = await _seller_actor(db, row.business_id)
            row.pending_reminded_at = now
            await _audit_payout(db, "payout_account_reminder", row.business_id,
                                actor.id if actor else None)
            await db.flush()
            await _notify_owner(db, actor, "Payout account change takes effect soon",
                                f"TradeFair: your payout account change takes effect {_iso(row.hold_until)}. "
                                "If you did not request it, open Payout settings and tap Report problem before then.")
            reminded += 1
        except Exception:
            logger.warning("payout reminder sweep failed for business %s", row.business_id, exc_info=True)
            await db.rollback()
    await db.commit()
    return reminded


async def load_payout_out(db: AsyncSession, business_id: str) -> dict[str, Any]:
    """GET helper: apply due promotion/reminder, commit it, shape the row."""
    _code, _frozen, row = await effective_payout(db, business_id)
    await db.commit()
    return payout_out(row)


async def _seller_actor(db: AsyncSession, business_id: str) -> User | None:
    """Owner of the business (promotion/reminder recipient); falls back to any
    active member so the notification still reaches a person with access."""
    membership = await db.scalar(
        select(BusinessMembership)
        .where(BusinessMembership.business_id == business_id, BusinessMembership.status == "active")
        .order_by(BusinessMembership.role != "owner", BusinessMembership.created_at)
        .limit(1)
    )
    if membership is None:
        return None
    return await db.get(User, membership.user_id)


def _clear_pending(row: PayoutAccount) -> None:
    row.pending_subaccount_code = None
    row.pending_bank_name = None
    row.pending_bank_code = None
    row.pending_account_last4 = None
    row.pending_account_name = None
    row.hold_until = None
    row.pending_reminded_at = None


async def cancel_pending_payout(db: AsyncSession, user: User, business: Business) -> dict[str, Any]:
    """Owner cancels their own pending change (e.g. mistyped account)."""
    row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == business.id).with_for_update())
    if row is None or not row.pending_subaccount_code:
        raise HTTPException(409, "There is no pending payout account change to cancel.")
    _clear_pending(row)
    await _audit_payout(db, "payout_account_change_cancelled", business.id, user.id)
    await db.commit()
    await _notify_owner(db, user, "Payout account change cancelled",
                        f"TradeFair: the pending payout account change for {business.name} was cancelled. Your current payout account is unchanged.")
    return payout_out(row)


async def report_payout_compromise(db: AsyncSession, user: User, business: Business,
                                   keep_session_id: str | None = None) -> dict[str, Any]:
    """Owner reports 'this change wasn't me': freeze payouts, drop any
    pending destination, revoke every other session, pending review."""
    from app.modules.auth.service import revoke_other_sessions

    row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == business.id).with_for_update())
    if row is None:
        row = PayoutAccount(business_id=business.id, subaccount_code="", bank_name="", account_last4="")
        db.add(row)
        await db.flush()
    row.payouts_frozen_at = utc_now()
    row.freeze_reason = "reported_by_owner"
    _clear_pending(row)
    await _audit_payout(db, "payout_compromise_reported", business.id, user.id)
    await db.commit()
    revoked = await revoke_other_sessions(db, user.id, keep_session_id)
    logger.warning("payout compromise reported for business %s by user %s (%d sessions revoked)",
                   business.id, user.id, revoked)
    await _notify_owner(db, user, "Payouts frozen after your report",
                        f"TradeFair: payouts for {business.name} are frozen after your report and your other sessions were signed out. Support will review; payouts stay frozen until then.")
    return {"frozen": True, "sessions_revoked": revoked}


# --------------------------------------------------------------- buyer: pay ----


async def _paid(db: AsyncSession, order_id: str) -> int:
    return int(await db.scalar(select(func.coalesce(func.sum(Payment.amount_minor), 0)).where(
        Payment.order_id == order_id, Payment.status == "success")) or 0)


def _payment_out(p: Payment) -> dict[str, Any]:
    return {"id": p.id, "reference": p.reference, "order_id": p.order_id, "amount_minor": p.amount_minor,
            "fee_minor": p.fee_minor, "status": p.status, "channel": p.channel, "provider": p.provider,
            "settlement": channels.settlement_for(p.provider),
            "ledger_status": p.ledger_status, "created_at": p.created_at, "paid_at": p.paid_at}


async def admin_unfreeze_payout(db: AsyncSession, actor: User, business_id: str, *, reason: str,
                                activate_pending: bool, override_hold: bool,
                                exception_reference: str | None) -> dict[str, Any]:
    """Support action: clear a compromise freeze, optionally activating the
    pending destination. Shortening the hold is possible only under a logged,
    approved exception — the reference is mandatory and everything lands in
    the platform audit log. There is no silent shortcut."""
    from app.modules.admin.service import append_audit

    if await db.get(Business, business_id) is None:
        raise HTTPException(404, "Business not found.")
    if override_hold and not (exception_reference and exception_reference.strip()):
        raise HTTPException(400, "Shortening the payout hold requires the reference of a logged, approved exception.")
    row = await db.scalar(select(PayoutAccount).where(PayoutAccount.business_id == business_id).with_for_update())
    if row is None:
        raise HTTPException(409, "No payout account exists for this business.")
    activated = False
    if activate_pending and row.pending_subaccount_code:
        hold_until = as_utc(row.hold_until)
        if hold_until is not None and hold_until > utc_now() and not override_hold:
            raise HTTPException(409, "A payout change is still inside its hold. Shortening it requires override_hold with an approved exception reference.")
        row.subaccount_code = row.pending_subaccount_code
        row.bank_name = row.pending_bank_name or ""
        row.bank_code = row.pending_bank_code
        row.transfer_recipient_code = None
        row.account_last4 = row.pending_account_last4 or ""
        row.account_name = row.pending_account_name
        _clear_pending(row)
        activated = True
    was_frozen = row.payouts_frozen_at is not None
    row.payouts_frozen_at = None
    row.freeze_reason = None
    await append_audit(db, actor, action="payout_unfreeze", entity_type="business",
                       entity_id=business_id,
                       detail={"reason": reason, "activate_pending": activate_pending,
                               "override_hold": override_hold,
                               "exception_reference": exception_reference,
                               "was_frozen": was_frozen, "activated_pending": activated})
    await db.commit()
    return {"business_id": business_id, "frozen": False, "pending_activated": activated}


# ---------------------------------------------------------- seller withdrawals ----
# Money-out for remit_by_tradefair balances only: those are the payments where
# TradeFair collected the seller's share (OPay rail) instead of Paystack
# splitting it to the seller's subaccount at source. At-source payments are
# already settled direct — counting them here would double-pay the seller.

_RESERVING_WITHDRAWAL_STATUSES = ("requested", "processing", "succeeded")


def _ngn(amount_minor: int) -> str:
    return f"NGN {amount_minor / 100:,.2f}"


def withdrawal_out(w: Withdrawal) -> dict[str, Any]:
    return {"id": w.id, "amount_minor": w.amount_minor, "currency": w.currency,
            "status": w.status, "reference": w.reference,
            "destination_last4": w.destination_last4, "failure_reason": w.failure_reason,
            "created_at": _iso(w.created_at), "completed_at": _iso(w.completed_at)}


async def _withdrawal_totals(db: AsyncSession, business_id: str) -> tuple[int, int]:
    """(credited, reserved): remit-rail seller net receipts vs withdrawals
    already claiming them (requested/processing reserve immediately, so
    concurrent withdrawals cannot double-spend the held balance)."""
    credited = await db.scalar(
        select(func.coalesce(func.sum(Payment.amount_minor - Payment.fee_minor), 0)).where(
            Payment.business_id == business_id, Payment.status == "success",
            Payment.settlement == "remit_by_tradefair")) or 0
    reserved = await db.scalar(
        select(func.coalesce(func.sum(Withdrawal.amount_minor), 0)).where(
            Withdrawal.business_id == business_id,
            Withdrawal.status.in_(_RESERVING_WITHDRAWAL_STATUSES))) or 0
    return int(credited), int(reserved)


async def withdrawal_balance_out(db: AsyncSession, business_id: str) -> dict[str, Any]:
    code, frozen, row = await effective_payout(db, business_id)
    credited, reserved = await _withdrawal_totals(db, business_id)
    await db.commit()
    live = row is not None and bool(code)
    return {"credited_minor": credited, "reserved_minor": reserved,
            "available_minor": credited - reserved, "currency": "NGN",
            "min_withdrawal_minor": get_settings().WITHDRAWAL_MIN_MINOR,
            "destination_last4": row.account_last4 if live else None,
            "destination_bank_name": row.bank_name if live else None,
            "frozen": frozen}


async def list_withdrawals(db: AsyncSession, business_id: str) -> list[dict[str, Any]]:
    rows = (await db.scalars(
        select(Withdrawal).where(Withdrawal.business_id == business_id)
        .order_by(Withdrawal.created_at.desc()).limit(50))).all()
    return [withdrawal_out(w) for w in rows]


async def create_withdrawal(db: AsyncSession, user: User, business: Business, *, amount_minor: int,
                            account_number: str, step_up_code: str | None) -> dict[str, Any]:
    """Pay a remit_by_tradefair balance out to the *effective* payout account
    via Paystack Transfers. Step-up OTP (purpose=withdrawal) required; the
    full account number is re-entered and must match the account on file by
    last4 — the number itself is used only to create the transfer recipient
    and is never stored. Foreseeable refusals happen before the code burns."""
    settings = get_settings()
    _assert_verified_phone(user)
    code, frozen, row = await effective_payout(db, business.id)
    if frozen:
        raise HTTPException(409, "Payouts for this business are frozen. Contact support.")
    if not code or row is None:
        raise HTTPException(409, "Set up a payout account before withdrawing.")
    if not row.bank_code:
        raise HTTPException(409, "Your payout account predates withdrawals — please save it again so withdrawals can be enabled.")
    if amount_minor < settings.WITHDRAWAL_MIN_MINOR:
        raise HTTPException(400, f"Minimum withdrawal is {_ngn(settings.WITHDRAWAL_MIN_MINOR)}.")
    if account_number[-4:] != row.account_last4:
        raise HTTPException(400, "That account number does not match the payout account on file.")
    await _consume_payout_stepup(db, user, business, step_up_code, None, purpose=STEPUP_PURPOSE_WITHDRAWAL)
    credited, reserved = await _withdrawal_totals(db, business.id)
    if amount_minor > credited - reserved:
        raise HTTPException(409, "Insufficient withdrawable balance.")
    reference = "TFW-" + "".join(secrets.choice(_ALPHABET) for _ in range(20))
    withdrawal = Withdrawal(user_id=user.id, business_id=business.id, amount_minor=amount_minor,
                            currency="NGN", status="processing", reference=reference,
                            destination_last4=row.account_last4)
    db.add(withdrawal)
    await db.flush()
    try:
        if not row.transfer_recipient_code:
            recipient = await paystack.call("POST", "/transferrecipient", json={
                "type": "nuban", "name": row.account_name or business.name,
                "account_number": account_number, "bank_code": row.bank_code, "currency": "NGN"})
            row.transfer_recipient_code = recipient["recipient_code"]
        withdrawal.recipient_code = row.transfer_recipient_code
        transfer = await paystack.call("POST", "/transfer", json={
            "source": "balance", "amount": amount_minor, "recipient": withdrawal.recipient_code,
            "reference": reference, "reason": f"TradeFair withdrawal for {business.name}"})
        withdrawal.transfer_code = transfer.get("transfer_code")
    except HTTPException:
        withdrawal.status = "failed"
        withdrawal.failure_reason = "Payout provider could not start the transfer."
        await db.commit()
        raise HTTPException(502, "The payout provider could not start this withdrawal. No money was sent; your balance is unchanged.")
    await db.commit()
    await _notify_owner(db, user, "Withdrawal initiated",
                        f"TradeFair: a withdrawal of {_ngn(amount_minor)} to your account ending {row.account_last4} has been initiated. We'll confirm once it completes.")
    return withdrawal_out(withdrawal)


async def apply_transfer_event(db: AsyncSession, event: str, data: dict[str, Any]) -> bool:
    """Apply a Paystack transfer webhook exactly once (idempotent on replay;
    terminal states never flip). True when this call did the transition."""
    query = select(Withdrawal).with_for_update()
    if data.get("transfer_code"):
        query = query.where(Withdrawal.transfer_code == str(data["transfer_code"]))
    elif data.get("reference"):
        query = query.where(Withdrawal.reference == str(data["reference"]))
    else:
        return False
    w = await db.scalar(query)
    if w is None or w.status in ("succeeded", "failed"):
        return False
    if event == "transfer.success":
        w.status = "succeeded"
    else:
        w.status = "failed"
        w.failure_reason = str(data.get("reason") or data.get("message") or "Transfer failed")[:255]
    w.completed_at = utc_now()
    owner = await db.get(User, w.user_id)
    await db.commit()
    if owner is not None:
        if w.status == "succeeded":
            await _notify_owner(db, owner, "Withdrawal completed",
                                f"TradeFair: your withdrawal of {_ngn(w.amount_minor)} has completed.")
        else:
            await _notify_owner(db, owner, "Withdrawal failed",
                                f"TradeFair: your withdrawal of {_ngn(w.amount_minor)} could not be completed ({w.failure_reason}). The amount is back in your withdrawable balance.")
    return True


async def start_payment(db: AsyncSession, buyer: User, order_id: str,
                        channel_id: str = "paystack") -> dict[str, Any]:
    """Begin an online payment. `channel_id` decides who takes the money and where it lands."""
    order = await db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.buyer_id == buyer.id)
        .with_for_update()
    )
    if order is None:
        raise HTTPException(404, "Order not found.")
    # Channel health is reported only to the buyer of this order: a
    # stranger probing ids gets the same 404 as for a nonexistent order,
    # never a 503 that confirms the order (or its owner's rail) exists.
    channel = channels.resolve(channel_id)
    if order.status not in (OrderStatus.APPROVED, OrderStatus.SHIPPED, OrderStatus.COMPLETED):
        raise HTTPException(409, "You can pay once the seller has approved the order.")
    due = order.total_minor - await _paid(db, order.id)
    if due <= 0:
        raise HTTPException(409, "This order is already paid.")
    existing = await db.scalar(
        select(Payment.id).where(
            Payment.order_id == order.id,
            Payment.status == "initialized",
        )
    )
    if existing is not None:
        raise HTTPException(409, "A payment checkout is already in progress.")
    # Both rails need to know the seller's bank: Paystack to route the split, and OPay because the
    # money arrives with TradeFair and someone has to be paid out.
    subaccount_code, frozen, _account_row = await effective_payout(db, order.business_id)
    if frozen:
        raise HTTPException(409, "Online payments are unavailable for this seller right now.")
    if not subaccount_code:
        raise HTTPException(409, "This seller has not set up online payments. Arrange payment with them directly.")
    key = f"pay:{buyer.id}"
    if wait := await throttle.retry_after(db, key):
        raise HTTPException(429, "Too many payment attempts. Try again later.", headers={"Retry-After": str(wait)})
    await throttle.record_failure(db, key, limit=INIT_LIMIT, window=INIT_WINDOW, block=INIT_WINDOW)

    fee = platform_fee(due)
    reference = "TFP-" + "".join(secrets.choice(_ALPHABET) for _ in range(14))
    payment = Payment(reference=reference, order_id=order.id, business_id=order.business_id, buyer_id=buyer.id,
                      amount_minor=due, fee_minor=fee, currency=order.currency, provider=channel.id,
                      settlement=channel.settlement)
    db.add(payment)
    await db.commit()
    if channel.id == "opay":
        # No sub-account, no `bearer`: OPay credits TradeFair's merchant wallet and the seller's
        # share is paid out afterwards. `settlement` on the response is what tells the UI so.
        urls = channels.urls_for(reference)
        data = await opay.initialize(
            reference=reference, amount_minor=due, currency=order.currency,
            product_name=f"TradeFair order {order.order_number}",
            customer_name=buyer.full_name, customer_phone=buyer.phone, **urls)
        return {**_payment_out(payment), "authorization_url": data["checkout_url"], "checkout_url": data["checkout_url"]}
    email = buyer.email or f"{(buyer.phone or buyer.id).lstrip('+')}@pay.tradefair.app"
    data = await paystack.call("POST", "/transaction/initialize", json={
        "email": email, "amount": due, "currency": order.currency, "reference": reference,
        "subaccount": subaccount_code,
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
    return await _mark_success(db, payment, data.get("channel"))


async def _mark_success(db: AsyncSession, payment: Payment, channel: Any) -> bool:
    """Flip a payment to success exactly once, then do the follow-on work. Shared by both providers
    so a duplicate webhook can credit an order twice on one rail and not the other."""
    claimed = await db.execute(update(Payment).where(Payment.id == payment.id, Payment.status != "success").values(
        status="success", paid_at=utc_now(), channel=(str(channel or ""))[:20] or None))
    if claimed.rowcount != 1:
        await db.rollback()
        return False  # a duplicate webhook or a verify call got here first
    await db.commit()
    await _record_in_books(db, payment)
    from app.modules.communication import service as chat
    order = await db.get(Order, payment.order_id)
    await chat.system_message(db, order.buyer_id, order.business_id, order.id,
                              f"Payment of {payment.amount_minor / 100:,.2f} {payment.currency} received for order {order.order_number}."
                              + ("" if channels.settlement_for(payment.provider) == "at_source"
                                 else " TradeFair is holding it and will pay the seller out."))
    return True


async def confirm_opay(db: AsyncSession, reference: str, *, status_text: str, amount_minor: int | None,
                       currency: str | None, method: str | None = None) -> bool:
    """Apply an OPay callback, once. True if this call did the work.

    A verified signature proves OPay sent the body; it does not prove the amount. So the amount and
    currency must still agree with the payment we asked for, and a callback that names no amount is
    refused rather than credited. Failures are left as `initialized` on purpose: the buyer can try
    again, and a row nobody has to explain later is worth more than a status nobody can undo.
    """
    payment = await db.scalar(select(Payment).where(Payment.reference == reference))
    if payment is None:
        return False
    state = (status_text or "").upper()
    if state != opay.TERMINAL_SUCCESS:
        if state not in opay.TERMINAL_FAILURES:
            logger.error("unknown opay status %r for payment %s", status_text, payment.id)
        return False
    if amount_minor is None or amount_minor != payment.amount_minor \
            or (currency or payment.currency) != payment.currency:
        logger.error("opay confirmation does not match payment %s", payment.id)   # never trust a mismatch
        return False
    return await _mark_success(db, payment, method or "opay_wallet")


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
    if payment.status != "success" and payment.provider == "paystack":
        data = await paystack.call("GET", f"/transaction/verify/{reference}")
        await confirm(db, reference, data)
        await db.refresh(payment)
    elif payment.status != "success":
        # There is no status-query path I could confirm for the OPay account family this deployment is
        # issued on, so the signed callback decides. Reporting "pending" is the honest answer; a
        # browser redirect back from a checkout page has never proved anything was paid.
        await db.refresh(payment)
    return _payment_out(payment)


async def require_buyer_order(db: AsyncSession, buyer: User, order_id: str) -> None:
    """404 unless this order is the caller's purchase — the uniform
    not-found contract every sibling order route already honours."""
    found = await db.scalar(
        select(Order.id).where(Order.id == order_id, Order.buyer_id == buyer.id))
    if found is None:
        raise HTTPException(404, "Order not found.")


async def buyer_payments(db: AsyncSession, buyer: User, order_id: str) -> list[dict[str, Any]]:
    await require_buyer_order(db, buyer, order_id)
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
