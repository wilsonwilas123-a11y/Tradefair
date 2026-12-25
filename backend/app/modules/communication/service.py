import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle, uploads
from app.core.entitlements import CHAT_PERSIST_FEATURE
from app.core.entitlements import evaluate as evaluate_entitlements
from app.core.time import utc_now
from app.modules.auth.models import User
from app.modules.businesses.models import Business, BusinessMembership
from app.modules.communication.hub import hub
from app.modules.communication.models import Attachment, Conversation, ConversationRead, Message
from app.modules.marketplace.models import Listing
from app.modules.trade.models import Product

SELLER_PERMISSION = "orders:manage"
# Free chats are ephemeral: messages older than this are cleared from view
# (and purged when neither side pays). The `chat:persist` plan feature keeps
# full history, WhatsApp-style.
CHAT_TTL_HOURS = 5
MAX_BODY = 2000
MAX_UPLOAD = uploads.MAX_UPLOAD
SEND_LIMIT, SEND_WINDOW = 30, 60


async def seller_business_ids(db: AsyncSession, user: User) -> list[str]:
    """Businesses where this user may answer buyers: owners, and staff with orders:manage."""
    rows = (await db.execute(
        select(BusinessMembership).where(BusinessMembership.user_id == user.id,
                                         BusinessMembership.is_active.is_(True))
    )).scalars().all()
    out = []
    for m in rows:
        if m.is_owner:
            out.append(m.business_id)
        else:
            await db.refresh(m, ["role"])
            if SELLER_PERMISSION in (m.role.permissions or []) and m.branch_id is None:
                out.append(m.business_id)
    return out


async def _access(db: AsyncSession, user: User, conversation_id: str) -> tuple[Conversation, str]:
    conv = await db.get(Conversation, conversation_id)
    if conv is not None:
        if conv.buyer_id == user.id:
            return conv, "buyer"
        if conv.business_id in await seller_business_ids(db, user):
            return conv, "seller"
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")


async def _recipients(db: AsyncSession, conv: Conversation) -> list[str]:
    ids = [conv.buyer_id]
    members = (await db.execute(
        select(BusinessMembership).where(BusinessMembership.business_id == conv.business_id,
                                         BusinessMembership.is_active.is_(True)))).scalars().all()
    for m in members:
        if m.is_owner:
            ids.append(m.user_id)
        else:
            await db.refresh(m, ["role"])
            if SELLER_PERMISSION in (m.role.permissions or []) and m.branch_id is None:
                ids.append(m.user_id)
    return ids


def _message_out(m: Message, buyer_id: str, listing: dict | None = None,
                 attachment: Attachment | None = None) -> dict[str, Any]:
    side = "system" if m.sender_id is None else "buyer" if m.sender_id == buyer_id else "seller"
    return {
        "id": m.id, "conversation_id": m.conversation_id, "sender_id": m.sender_id, "sender_side": side, "kind": m.kind,
        "body": m.body, "created_at": m.created_at, "listing": listing,
        "attachment": ({"id": attachment.id, "filename": attachment.filename,
                        "content_type": attachment.content_type, "size_bytes": attachment.size_bytes}
                       if attachment else None),
    }


async def _hydrate(db: AsyncSession, m: Message, buyer_id: str) -> dict[str, Any]:
    listing = attachment = None
    if m.listing_id:
        row = (await db.execute(select(Listing, Product).join(Product, Product.id == Listing.product_id)
                                .where(Listing.id == m.listing_id))).first()
        if row:
            listing = {"id": row[0].id, "name": row[1].name, "retail_price_minor": row[1].sale_price_minor}
    if m.attachment_id:
        attachment = await db.get(Attachment, m.attachment_id)
    return _message_out(m, buyer_id, listing, attachment)


async def open_conversation(db: AsyncSession, buyer: User, *, business_id: str,
                            order_id: str | None = None) -> Conversation:
    existing = await db.scalar(select(Conversation).where(
        Conversation.buyer_id == buyer.id, Conversation.business_id == business_id,
        Conversation.order_id.is_(order_id) if order_id is None else Conversation.order_id == order_id))
    if existing:
        return existing
    conv = Conversation(buyer_id=buyer.id, business_id=business_id, order_id=order_id)
    db.add(conv)
    await db.flush()
    return conv


async def start_with_seller(db: AsyncSession, buyer: User, seller_code: str) -> dict[str, Any]:
    business = await db.scalar(select(Business).where(
        Business.seller_code == seller_code.strip().upper(), Business.is_active.is_(True),
        Business.is_discoverable.is_(True)))
    if business is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Seller not found.")
    if business.id in await seller_business_ids(db, buyer):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You cannot message your own business.")
    conv = await open_conversation(db, buyer, business_id=business.id)
    await db.commit()
    return await conversation_out(db, buyer, conv, "buyer")


async def post_message(db: AsyncSession, user: User | None, conv: Conversation, *, kind: str = "text",
                       body: str | None = None, listing_id: str | None = None,
                       attachment_id: str | None = None) -> dict[str, Any]:
    msg = Message(conversation_id=conv.id, sender_id=user.id if user else None, kind=kind, body=body,
                  listing_id=listing_id, attachment_id=attachment_id)
    db.add(msg)
    conv.last_message_at = utc_now()
    await db.commit()
    out = await _hydrate(db, msg, conv.buyer_id)
    await hub.publish(await _recipients(db, conv), {"type": "message", "message": _jsonable(out)})
    return out


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    return value


async def system_message(db: AsyncSession, buyer_id: str, business_id: str, order_id: str, text: str) -> None:
    """Deal-room note for an order event. Never raises into the order flow."""
    try:
        buyer = await db.get(User, buyer_id)
        conv = await open_conversation(db, buyer, business_id=business_id, order_id=order_id)
        await post_message(db, None, conv, kind="system", body=text)
    except Exception:  # chat is a convenience; an order must not fail because of it
        await db.rollback()


async def send(db: AsyncSession, user: User, conversation_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    conv, _ = await _access(db, user, conversation_id)
    key = f"chat:{user.id}"
    wait = await throttle.retry_after(db, key)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "You are sending messages too fast.",
                            headers={"Retry-After": str(wait)})
    body = (payload.get("body") or "").strip() or None
    listing_id, attachment_id = payload.get("listing_id"), payload.get("attachment_id")
    if not (body or listing_id or attachment_id):
        raise HTTPException(422, "A message needs text, a product or a file.")
    if listing_id:
        # Only listings that are public can be shared; hidden ones would leak the catalogue.
        row = await db.scalar(select(Listing).join(Business, Business.id == Listing.business_id).where(
            Listing.id == listing_id, Listing.is_published.is_(True), Business.is_discoverable.is_(True)))
        if row is None:
            raise HTTPException(404, "That product is not available to share.")
    if attachment_id:
        att = await db.get(Attachment, attachment_id)
        if att is None or att.conversation_id != conv.id or att.uploader_id != user.id:
            raise HTTPException(404, "Attachment not found.")
    await throttle.record_failure(db, key, limit=SEND_LIMIT, window=SEND_WINDOW, block=SEND_WINDOW)
    kind = "product" if listing_id else "text"
    if attachment_id:
        # An audio attachment is a voice note; everything else is a file.
        kind = "voice" if att.content_type.startswith("audio/") else "file"
    return await post_message(db, user, conv, kind=kind, body=body, listing_id=listing_id,
                              attachment_id=attachment_id)


async def _has_chat_persist(db: AsyncSession, user: User) -> bool:
    decision = await evaluate_entitlements(db, user)
    return CHAT_PERSIST_FEATURE in decision.features


async def _visible_since(db: AsyncSession, user: User) -> datetime | None:
    """Oldest message `user` may still see. None = full history (paid persist)."""
    if await _has_chat_persist(db, user):
        return None
    # Naive UTC: stored timestamps come back naive from SQLite, and mixing
    # aware cutoffs into those comparisons is how windows silently misalign.
    return utc_now().replace(tzinfo=None) - timedelta(hours=CHAT_TTL_HOURS)


async def _purge_expired(db: AsyncSession, conv: Conversation, cutoff: datetime) -> None:
    """Delete this conversation's expired messages when neither side pays for persistence.

    Runs opportunistically on read (bounded to the one conversation opened),
    so expiry needs no scheduler. Attachments lose their rows with the
    messages that referenced them; the stored files are swept with the
    uploads volume.
    """
    buyer = await db.get(User, conv.buyer_id)
    business = await db.get(Business, conv.business_id)
    owner = await db.get(User, business.owner_id) if business else None
    if buyer is not None and await _has_chat_persist(db, buyer):
        return
    if owner is not None and await _has_chat_persist(db, owner):
        return
    expired = list(await db.scalars(
        select(Message).where(Message.conversation_id == conv.id, Message.created_at <= cutoff)
    ))
    if not expired:
        return
    attachment_ids = [m.attachment_id for m in expired if m.attachment_id]
    for message in expired:
        await db.delete(message)
    if attachment_ids:
        for attachment in await db.scalars(
            select(Attachment).where(Attachment.id.in_(attachment_ids))
        ):
            await db.delete(attachment)
    await db.commit()


async def messages(db: AsyncSession, user: User, conversation_id: str, *, after: datetime | None,
                   limit: int) -> list[dict[str, Any]]:
    conv, _ = await _access(db, user, conversation_id)
    cutoff = await _visible_since(db, user)
    if cutoff is not None:
        await _purge_expired(db, conv, cutoff)
    stmt = select(Message).where(Message.conversation_id == conv.id)
    if cutoff is not None:
        stmt = stmt.where(Message.created_at > cutoff)
    if after:
        stmt = stmt.where(Message.created_at > after).order_by(Message.created_at.asc())
    else:  # newest page, returned oldest-first
        stmt = stmt.order_by(Message.created_at.desc())
    rows = list(await db.scalars(stmt.limit(limit)))
    rows.sort(key=lambda m: m.created_at)
    return [await _hydrate(db, m, conv.buyer_id) for m in rows]


async def mark_read(db: AsyncSession, user: User, conversation_id: str) -> None:
    conv, _ = await _access(db, user, conversation_id)
    row = await db.get(ConversationRead, (conv.id, user.id))
    if row is None:
        db.add(ConversationRead(conversation_id=conv.id, user_id=user.id, last_read_at=utc_now()))
    else:
        row.last_read_at = utc_now()
    await db.commit()


async def conversation_out(db: AsyncSession, user: User, conv: Conversation, side: str) -> dict[str, Any]:
    read = await db.get(ConversationRead, (conv.id, user.id))
    since = read.last_read_at if read else datetime.min
    if since.tzinfo is not None:  # SQLite may hand back either flavour; compare naive UTC
        since = since.replace(tzinfo=None)
    cutoff = await _visible_since(db, user)
    if cutoff is not None and cutoff > since:
        since = cutoff
    unread = await db.scalar(select(func.count(Message.id)).where(
        Message.conversation_id == conv.id, Message.created_at > since,
        or_(Message.sender_id.is_(None), Message.sender_id != user.id)))
    last_stmt = select(Message).where(Message.conversation_id == conv.id)
    if cutoff is not None:
        last_stmt = last_stmt.where(Message.created_at > cutoff)
    last = await db.scalar(last_stmt.order_by(Message.created_at.desc()).limit(1))
    business, buyer = await db.get(Business, conv.business_id), await db.get(User, conv.buyer_id)
    return {"id": conv.id, "side": side, "order_id": conv.order_id,
            "business": {"seller_code": business.seller_code, "name": business.name},
            "buyer": {"name": buyer.full_name}, "unread": unread or 0,
            "last_message": (last.body or f"[{last.kind}]") if last else None,
            "last_message_at": last.created_at if last else None}


async def inbox(db: AsyncSession, user: User) -> list[dict[str, Any]]:
    mine = await seller_business_ids(db, user)
    convs = list(await db.scalars(
        select(Conversation).where(or_(Conversation.buyer_id == user.id, Conversation.business_id.in_(mine or [""])))
        .order_by(Conversation.last_message_at.desc()).limit(100)))
    return [await conversation_out(db, user, c, "buyer" if c.buyer_id == user.id else "seller") for c in convs]


# ------------------------------------------------------------- attachments ----


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name or "file").name)[:100] or "file"


async def save_attachment(db: AsyncSession, user: User, conversation_id: str, *, filename: str,
                          content_type: str, data: bytes) -> dict[str, Any]:
    conv, _ = await _access(db, user, conversation_id)
    uploads.validate(content_type, data, uploads.CHAT_TYPES)
    key = uploads.store(data)
    att = Attachment(conversation_id=conv.id, uploader_id=user.id, filename=_safe_name(filename),
                     content_type=content_type, size_bytes=len(data), storage_key=key)
    db.add(att)
    await db.commit()
    return {"id": att.id, "filename": att.filename, "content_type": att.content_type, "size_bytes": att.size_bytes}


async def load_attachment(db: AsyncSession, user: User, attachment_id: str) -> tuple[Attachment, bytes]:
    att = await db.get(Attachment, attachment_id)
    if att is None:
        raise HTTPException(404, "Attachment not found.")
    await _access(db, user, att.conversation_id)
    data = uploads.load(att.storage_key)
    if data is None:
        raise HTTPException(404, "Attachment not found.")
    return att, data
