"""Online payments through Paystack.

TradeFair never holds the money: Paystack settles the seller's share to their subaccount and
TradeFair's fee to TradeFair's own account. These tables are the record of what was asked,
what Paystack confirmed, and whether it reached the seller's books.
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, UUIDPrimaryKeyMixin


class PayoutAccount(UUIDPrimaryKeyMixin, Base):
    """Where a business is paid. The full account number goes to Paystack and is not kept."""

    __tablename__ = "payout_accounts"

    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), unique=True, nullable=False)
    subaccount_code: Mapped[str] = mapped_column(String(40), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(80), nullable=False)
    bank_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    account_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    account_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Pending destination after a step-up-authorized change: payouts keep
    # routing to the current subaccount until hold_until passes, then the
    # pending fields promote (see payments.service.effective_payout).
    pending_subaccount_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pending_bank_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    pending_bank_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    pending_account_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    pending_account_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    hold_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pending_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Owner-reported compromise kill switch: while set, no payment may route
    # to this business's subaccount. Cleared only by an admin unfreeze.
    payouts_frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    freeze_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Cached Paystack transfer recipient for the *current* destination
    # (withdrawals). Cleared when a pending destination promotes, so money
    # can never be sent to a previous account's recipient record.
    transfer_recipient_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PayoutStepUp(UUIDPrimaryKeyMixin, Base):
    """One-time SMS code authorizing a single payout-account change.

    Only the SHA-256 hash is stored; a new request supersedes (consumes) all
    previous unconsumed codes for the same user+business. See
    payments.service.request_payout_stepup / _consume_payout_stepup.
    """

    __tablename__ = "payout_stepups"
    __table_args__ = (Index("ix_payout_stepups_user_business", "user_id", "business_id"),)

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)
    # What the code authorizes: payout-account change vs seller withdrawal.
    # A code minted for one purpose never satisfies the other.
    purpose: Mapped[str] = mapped_column(String(20), default="payout_change", nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Payment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (Index("ix_payments_order", "order_id"), Index("ix_payments_business_status", "business_id", "status"))

    reference: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    order_id: Mapped[str] = mapped_column(String(36), ForeignKey("marketplace_orders.id", ondelete="RESTRICT"), nullable=False)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False)
    buyer_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fee_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)       # TradeFair's share
    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="initialized", nullable=False)  # initialized | success
    channel: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Which provider took this payment. It decides `settlement`: Paystack splits at source, an OPay
    # cashier charge lands in TradeFair's account and still has to be paid out to the seller.
    provider: Mapped[str] = mapped_column(String(12), default="paystack", nullable=False)
    # Snapshot of the channel's settlement at payment time: decides whether
    # this payment's seller share is withdrawable TradeFair-held balance
    # (remit_by_tradefair) or already settled direct (at_source).
    settlement: Mapped[str] = mapped_column(String(20), default="at_source", nullable=False)
    # pending: confirmed, not yet in the seller's books | recorded | failed: needs a person to look
    ledger_status: Mapped[str] = mapped_column(String(10), default="pending", nullable=False)
    sale_payment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Withdrawal(UUIDPrimaryKeyMixin, Base):
    """Seller money-out of a remit_by_tradefair balance via Paystack Transfers.

    Balance accounting (payments.service.withdrawable_balance): successful
    remit payments' net (amount - fee) minus withdrawals in requested /
    processing / succeeded — a requested row reserves funds immediately, so
    concurrent withdrawals cannot double-spend the held balance. A failed
    transfer releases the reservation. `reference` is our idempotency key to
    Paystack; a crash between POST /transfer and the status write leaves the
    row 'processing' with funds sent — support reconciles by reference."""

    __tablename__ = "withdrawals"
    __table_args__ = (Index("ix_withdrawals_business_created", "business_id", "created_at"),)

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="RESTRICT"), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="requested", nullable=False)  # requested | processing | succeeded | failed
    reference: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    transfer_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recipient_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    destination_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
