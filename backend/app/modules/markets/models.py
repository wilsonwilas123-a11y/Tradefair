"""Markets and the prices people report from them.

There is no external price feed. Every price is a report from a trader, with who reported it
and when, and everything derived from them says how many reports it rests on.
"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, UUIDPrimaryKeyMixin


class Market(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "markets"
    __table_args__ = (UniqueConstraint("name", "city", name="uq_markets_name_city"),)

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    state: Mapped[str] = mapped_column(String(60), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class PriceReport(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "market_price_reports"
    __table_args__ = (Index("ix_price_reports_market_product", "market_id", "product_key", "observed_at"),)

    market_id: Mapped[str] = mapped_column(String(36), ForeignKey("markets.id", ondelete="CASCADE"), nullable=False)
    product_key: Mapped[str] = mapped_column(String(160), nullable=False)  # lower-cased, single-spaced
    product_name: Mapped[str] = mapped_column(String(160), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reporter_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
