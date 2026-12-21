"""Online payments through Paystack.

TradeFair never holds the money: Paystack settles the seller's share to their subaccount and
TradeFair's fee to TradeFair's own account. These tables are the record of what was asked,
what Paystack confirmed, and whether it reached the seller's books.
"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, UUIDPrimaryKeyMixin


class PayoutAccount(UUIDPrimaryKeyMixin, Base):
    """Where a business is paid. The full account number goes to Paystack and is not kept."""

    __tablename__ = "payout_accounts"

    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), unique=True, nullable=False)
    subaccount_code: Mapped[str] = mapped_column(String(40), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(80), nullable=False)
    account_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    account_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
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
    # pending: confirmed, not yet in the seller's books | recorded | failed: needs a person to look
    ledger_status: Mapped[str] = mapped_column(String(10), default="pending", nullable=False)
    sale_payment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
