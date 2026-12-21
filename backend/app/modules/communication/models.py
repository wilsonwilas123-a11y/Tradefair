"""Chat tables. A conversation is always between one buyer and one business."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, UUIDPrimaryKeyMixin


class Conversation(UUIDPrimaryKeyMixin, Base):
    """`order_id` set means a deal room for that order; unset is a general enquiry.

    The seller side is not a list of participants: any active member of the business who may
    handle orders (and the owner) can read and answer, checked when they ask, so a new hire
    sees the history and a removed one loses it with no bookkeeping.
    """

    __tablename__ = "chat_conversations"
    __table_args__ = (
        UniqueConstraint("buyer_id", "business_id", "order_id", name="uq_chat_buyer_business_order"),
        Index("ix_chat_business_updated", "business_id", "last_message_at"),
    )

    buyer_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    business_id: Mapped[str] = mapped_column(String(36), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False)
    order_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("marketplace_orders.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ConversationRead(Base):
    __tablename__ = "chat_reads"

    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_conversations.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Attachment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "chat_attachments"

    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_conversations.id", ondelete="CASCADE"), index=True, nullable=False)
    uploader_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    filename: Mapped[str] = mapped_column(String(120), nullable=False)
    content_type: Mapped[str] = mapped_column(String(60), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Message(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_messages_conv_created", "conversation_id", "created_at"),)

    conversation_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False)
    sender_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(10), default="text", nullable=False)  # text | product | file | voice | system
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    listing_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("listings.id", ondelete="SET NULL"), nullable=True)
    attachment_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("chat_attachments.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
