from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.security import decode_token
from app.db.session import get_db
from app.modules.auth.models import User, UserSession
from app.modules.communication import service
from app.modules.communication.hub import hub

router = APIRouter(prefix="/chat", tags=["Chat"])


class StartChat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seller_code: str = Field(..., min_length=3, max_length=20)


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str | None = Field(default=None, max_length=service.MAX_BODY)
    listing_id: str | None = Field(default=None, max_length=36)
    attachment_id: str | None = Field(default=None, max_length=36)


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def start(payload: StartChat, user: User = Depends(get_current_user),
                db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.start_with_seller(db, user, payload.seller_code)


@router.get("/conversations")
async def inbox(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return await service.inbox(db, user)


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(conversation_id: str, after: datetime | None = None,
                        limit: int = Query(default=50, ge=1, le=100),
                        user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return await service.messages(db, user, conversation_id, after=after, limit=limit)


@router.post("/conversations/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
async def send(conversation_id: str, payload: SendMessage, user: User = Depends(get_current_user),
               db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.send(db, user, conversation_id, payload.model_dump())


@router.post("/conversations/{conversation_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def read(conversation_id: str, user: User = Depends(get_current_user),
               db: AsyncSession = Depends(get_db)) -> None:
    await service.mark_read(db, user, conversation_id)


@router.post("/conversations/{conversation_id}/attachments", status_code=status.HTTP_201_CREATED)
async def upload(conversation_id: str, file: UploadFile = File(...), user: User = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    data = await file.read(service.MAX_UPLOAD + 1)
    return await service.save_attachment(db, user, conversation_id, filename=file.filename or "file",
                                         content_type=file.content_type or "", data=data)


@router.get("/attachments/{attachment_id}")
async def download(attachment_id: str, user: User = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)) -> Response:
    att, data = await service.load_attachment(db, user, attachment_id)
    return Response(data, media_type=att.content_type, headers={
        "Content-Disposition": f'attachment; filename="{att.filename}"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.websocket("/ws")
async def live(ws: WebSocket, db: AsyncSession = Depends(get_db)) -> None:
    """Send `{"type":"auth","token":"<access token>"}` first; the token never goes in the URL."""
    await ws.accept()
    user_id = None
    try:
        first = await ws.receive_json()
        claims = decode_token(first.get("token", "")) if first.get("type") == "auth" else {}
        session = await db.scalar(select(UserSession).where(UserSession.id == claims.get("sid")))
        if claims.get("type") != "access" or session is None or session.revoked_at is not None \
                or session.user_id != claims.get("sub"):
            raise ValueError("bad auth")
        user_id = session.user_id
    except Exception:
        await ws.close(code=4401)
        return
    hub.add(user_id, ws)
    await ws.send_json({"type": "ready"})
    try:
        while True:
            await ws.receive_text()  # clients only listen; sending goes through the REST route
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(user_id, ws)
