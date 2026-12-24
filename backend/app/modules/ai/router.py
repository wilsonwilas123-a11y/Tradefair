"""Authenticated proxy to the co-located AI service."""

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.db.session import get_db
from app.modules.ai.schemas import (
    AssistantSettingsIn,
    AssistantSettingsOut,
    AskIn,
    UITranslationIn,
)
from app.modules.auth.models import User
from app.modules.perks.models import UserConsent

log = logging.getLogger(__name__)
router = APIRouter(tags=["AI assistant"])


@router.post("/ai/ui-translations")
async def translate_ui_catalog(payload: UITranslationIn) -> Response:
    """Translate app-owned catalog copy through the private AI service."""
    settings = get_settings()
    if not settings.AI_SERVICE_URL or not settings.AI_SERVICE_SHARED_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="UI translations are temporarily unavailable.",
        )

    try:
        async with httpx.AsyncClient(
            base_url=settings.AI_SERVICE_URL.rstrip("/"),
            timeout=httpx.Timeout(50.0, connect=3.0),
        ) as client:
            upstream = await client.post(
                "/translate-ui",
                json=payload.model_dump(),
                headers={"X-TradeFair-Service-Key": settings.AI_SERVICE_SHARED_SECRET},
            )
    except httpx.TimeoutException as exc:
        log.warning("UI translation service timed out")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="UI translations are temporarily unavailable.",
        ) from exc
    except httpx.HTTPError as exc:
        log.warning("UI translation service connection failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="UI translations are temporarily unavailable.",
        ) from exc

    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json").split(";")[0],
        headers={"Retry-After": upstream.headers["Retry-After"]}
        if "retry-after" in upstream.headers
        else None,
    )


async def _latest_ai_consent(user_id: str, db: AsyncSession) -> UserConsent | None:
    return await db.scalar(
        select(UserConsent)
        .where(UserConsent.user_id == user_id, UserConsent.kind == "ai_assistant")
        .order_by(UserConsent.created_at.desc())
        .limit(1)
    )


def _settings_response(user: User, consent: UserConsent | None) -> AssistantSettingsOut:
    setup_complete = bool(user.assistant_name and user.assistant_language)
    return AssistantSettingsOut(
        enabled=bool(consent and consent.granted and setup_complete),
        assistant_name=user.assistant_name,
        language=user.assistant_language,
        setup_complete=setup_complete,
        consent=(
            {
                "granted": consent.granted,
                "version": consent.version,
                "decided_at": consent.created_at,
            }
            if consent
            else None
        ),
    )


@router.get("/ai/settings", response_model=AssistantSettingsOut)
async def get_assistant_settings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssistantSettingsOut:
    """Return this account's private assistant preferences and latest consent."""
    consent = await _latest_ai_consent(user.id, db)
    return _settings_response(user, consent)


@router.put("/ai/settings", response_model=AssistantSettingsOut)
async def update_assistant_settings(
    payload: AssistantSettingsIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssistantSettingsOut:
    """Save assistant preferences only after explicit, current consent."""
    consent = await _latest_ai_consent(user.id, db)
    if consent is None or not consent.granted:
        raise HTTPException(status_code=403, detail={"code": "ai_consent_required"})

    user.assistant_name = payload.assistant_name
    user.assistant_language = payload.language
    await db.commit()
    return _settings_response(user, consent)


@router.post("/ai/ask")
async def ask_assistant(
    payload: AskIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Validate the caller's session and relay only through the private service URL."""
    consent = await _latest_ai_consent(user.id, db)
    if consent is None or not consent.granted:
        raise HTTPException(status_code=403, detail={"code": "ai_consent_required"})
    if not user.assistant_name or not user.assistant_language:
        raise HTTPException(status_code=409, detail={"code": "ai_setup_required"})

    settings = get_settings()
    if not settings.AI_SERVICE_URL or not settings.AI_SERVICE_SHARED_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is temporarily unavailable.",
        )

    authorization = request.headers.get("authorization")
    if not authorization:
        # get_current_user already verifies this, but never construct an upstream request without it.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    headers = {
        "Authorization": authorization,
        "X-TradeFair-Service-Key": settings.AI_SERVICE_SHARED_SECRET,
    }
    headers["Accept-Language"] = user.assistant_language
    upstream_payload = payload.model_dump(exclude_none=True)
    upstream_payload["language"] = user.assistant_language

    try:
        async with httpx.AsyncClient(
            base_url=settings.AI_SERVICE_URL.rstrip("/"),
            timeout=httpx.Timeout(30.0, connect=3.0),
        ) as client:
            upstream = await client.post(
                "/ask",
                json=upstream_payload,
                headers=headers,
            )
    except httpx.TimeoutException as exc:
        log.warning("AI service timed out")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is temporarily unavailable.",
        ) from exc
    except httpx.HTTPError as exc:
        log.warning("AI service connection failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is temporarily unavailable.",
        ) from exc

    response_headers = {}
    if "retry-after" in upstream.headers:
        response_headers["Retry-After"] = upstream.headers["Retry-After"]
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json").split(";")[0],
        headers=response_headers,
    )
