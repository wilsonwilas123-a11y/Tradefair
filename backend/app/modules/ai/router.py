"""Authenticated proxy to the co-located AI service."""

import json
import logging

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.core.entitlements import ai_daily_limit
from app.core.entitlements import evaluate as evaluate_entitlements
from app.db.session import get_db
from app.modules.ai.context import build_live_context
from app.core.risk import evaluate_risk, record_risk_signal
from app.core.security import create_relay_token, decode_token
from app.modules.ai.guards import (
    CHAT_CACHE_TTL_SECONDS,
    GENERIC_SAFE_REPLY,
    answer_cache,
    answer_is_clean,
    check_chat_limits,
    detect_injection,
    filter_answer,
)
from app.modules.ai.schemas import (
    AssistantSettingsIn,
    AssistantSettingsOut,
    AskIn,
    ChatAskIn,
    ChatOut,
    UITranslationIn,
)
from app.modules.auth.models import User
from app.modules.businesses.models import BusinessMembership
from app.modules.perks.models import UserConsent

log = logging.getLogger(__name__)
router = APIRouter(tags=["AI assistant"])


@router.post("/ai/ui-translations")
async def translate_ui_catalog(
    payload: UITranslationIn,
    user: User = Depends(get_current_user),
) -> Response:
    """Translate app-owned catalog copy through the private AI service.

    Authentication is not decoration here. Without it, this route is an anonymous door into a model, on a
    server whose free-tier quota is finite and whose provider keys are paid for by the business: anyone who
    found the URL could spend that quota, and could push text of their choosing through it. Requiring a session
    also means the per-user limits that the platform already enforces apply to it.
    """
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


# ---------------------------------------------------------------- the marketplace assistant


_RATE_LIMIT_MESSAGES = {
    "burst": "You are asking very fast. Wait a moment and try again.",
    "daily": "You have reached today's AI limit on your plan. Upgrade for a higher daily limit.",
}


async def _enforce_ai_quota(user: User, db: AsyncSession) -> JSONResponse | None:
    """The plan's daily AI allowance, enforced identically on every answer route.

    Returns a ready 429 response when the allowance is spent, else None. The
    allowance comes from entitlements (`ai:daily:*` features, free floor 20),
    never from anything the request claims.
    """
    decision = await evaluate_entitlements(db, user)
    limit = await check_chat_limits(user.id, ai_daily_limit(decision.features))
    if limit is None:
        return None
    return JSONResponse(
        status_code=429,
        content={
            "error": "RATE_LIMIT",
            "message": _RATE_LIMIT_MESSAGES.get(limit.kind, _RATE_LIMIT_MESSAGES["burst"]),
            "retry_after_seconds": limit.retry_after,
        },
        headers={"Retry-After": str(max(1, limit.retry_after))},
    )


async def _require_ai_consent(user: User, db: AsyncSession) -> None:
    consent = await _latest_ai_consent(user.id, db)
    if consent is None or not consent.granted:
        raise HTTPException(status_code=403, detail={"code": "ai_consent_required"})


async def _require_assistant_ready(user: User, db: AsyncSession) -> UserConsent:
    """The gate both answer routes share: current consent, then completed setup.

    Voice asks the same questions of the same account, so it takes the same gate — a recording is a
    question with a louder voice, not a way around either check.
    """
    consent = await _latest_ai_consent(user.id, db)
    if consent is None or not consent.granted:
        raise HTTPException(status_code=403, detail={"code": "ai_consent_required"})
    if not user.assistant_name or not user.assistant_language:
        raise HTTPException(status_code=409, detail={"code": "ai_setup_required"})
    return consent


def _relay_authorization(request: Request, user_id: str) -> str:
    """The Authorization value forwarded upstream: a 2-minute relay token
    (AI Stage 5, F1), never the caller's session JWT. The session id is
    carried through when the caller's token has one, so the provider can
    still key limits/logs to the session; decoding here is best-effort
    because get_current_user has already verified the token."""
    session_id: str | None = None
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        try:
            claims = decode_token(auth[7:].strip())
            sid = claims.get("sid")
            session_id = str(sid) if sid else None
        except Exception:  # noqa: BLE001 - identity assertion only; verified upstream already
            session_id = None
    return f"Bearer {create_relay_token(user_id, session_id)}"


async def _require_business_entitled(
    db: AsyncSession, user: User, business_id: str | None
) -> None:
    """F2: a relayed business_id is an authorization claim - checked like
    one. Unknown business and non-member get the same refusal, so the
    relay leaks no existence oracle."""
    if not business_id:
        return
    member = await db.scalar(
        select(BusinessMembership.id).where(
            BusinessMembership.user_id == user.id,
            BusinessMembership.business_id == business_id,
            BusinessMembership.is_active.is_(True),
        )
    )
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "ai_business_forbidden"},
        )


def _service_unavailable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)


async def _record_ai_filter(db: AsyncSession, user_id: str) -> None:
    """Record a filtered answer as a risk signal (best-effort, feed-backed)."""
    await record_risk_signal(
        db, reason="ai_output_filtered", user_id=user_id, path="/api/v1/ai/chat")


def _risk_refusal() -> JSONResponse:
    """Generic refusal while an account's risk score is at/over threshold."""
    return JSONResponse(
        status_code=403,
        content={"detail": "The assistant is paused for this account due to "
                           "unusual activity. Please try again later."},
    )


def _filtered_relay(content: bytes) -> bytes:
    """Scan a relayed AI-service JSON body: any string value tripping the
    leak scan is replaced with the generic reply; structure, non-string
    values and clean bodies pass through byte-identical. Non-JSON bodies
    (e.g. binary) are returned untouched."""
    try:
        payload = json.loads(content)
    except (ValueError, UnicodeDecodeError):
        return content

    changed = False

    def walk(node):
        nonlocal changed
        if isinstance(node, str):
            if not answer_is_clean(node):
                changed = True
                return GENERIC_SAFE_REPLY
            return node
        if isinstance(node, list):
            return [walk(item) for item in node]
        if isinstance(node, dict):
            return {key: walk(value) for key, value in node.items()}
        return node

    cleaned = walk(payload)
    if not changed:
        return content
    log.warning("AI relayed answer filtered before reaching the client")
    return json.dumps(cleaned).encode()


@router.post("/ai/chat", response_model=ChatOut)
async def chat_with_assistant(
    payload: ChatAskIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatOut:
    """A marketplace question, answered from live TradeFair data by the provider pool.

    The order is the whole design: **limit → cache → context → router**. Limits run before anything expensive
    so a refusal costs no database work and no tokens; the cache is consulted before the context is built,
    because the expensive part of a repeated question is the queries, not the model; and the context builder
    runs last so the model only ever sees rows this caller is entitled to.

    Consent is mandatory here and is checked first. This route forwards a question, and the facts around it, to
    third-party inference providers — which is precisely the processing the consent screen exists to cover. A
    trader who never opted in gets a 403 and no network call of any kind.
    """
    await _require_ai_consent(user, db)
    settings = get_settings()
    if not settings.AI_SERVICE_URL or not settings.AI_SERVICE_SHARED_SECRET:
        raise _service_unavailable("AI assistant is temporarily unavailable.")

    # Risk evaluation BEFORE quota/context so a refusal costs nothing and
    # the signal lands even when quota would have refused anyway: an
    # injection fingerprint is recorded, then the unified score decides
    # allow / degraded (public-only context) / refuse for this very call.
    if detect_injection(payload.message):
        await record_risk_signal(
            db, reason="ai_injection_attempt", user_id=user.id, path="/api/v1/ai/chat")
    risk_score, decision = await evaluate_risk(db, user.id)
    if decision == "block":
        log.warning("AI chat blocked for user %s (risk score %s)", user.id, risk_score)
        return _risk_refusal()
    degraded = decision == "step_up"

    refused = await _enforce_ai_quota(user, db)
    if refused is not None:
        return refused

    language = payload.user_language or user.assistant_language or "English"
    key = answer_cache.key(payload.message, language, payload.region or "")
    hit = answer_cache.get(key)
    if hit is not None:
        return ChatOut(**{**hit, "cached": True})

    context = await build_live_context(
        db,
        message=payload.message,
        user_id=user.id,
        region=payload.region or "",
        # Step-up (degraded): a risky account keeps the assistant for
        # public/marketplace questions but loses its private context
        # until the score decays — the data at stake is its own.
        include_private=not degraded,
    )

    try:
        async with httpx.AsyncClient(
            base_url=settings.AI_SERVICE_URL.rstrip("/"),
            timeout=httpx.Timeout(30.0, connect=3.0),
        ) as client:
            upstream = await client.post(
                "/chat",
                json={
                    "question": payload.message,
                    "user_language": language,
                    "live_context": context,
                    **({"client_reference": payload.client_reference} if payload.client_reference else {}),
                },
                headers={"X-TradeFair-Service-Key": settings.AI_SERVICE_SHARED_SECRET},
            )
    except httpx.TimeoutException as exc:
        log.warning("AI chat provider chain timed out")
        raise _service_unavailable("The assistant took too long to answer. Please try again.") from exc
    except httpx.HTTPError as exc:
        log.warning("AI chat service connection failed: %s", type(exc).__name__)
        raise _service_unavailable("AI assistant is temporarily unavailable.") from exc

    if upstream.status_code >= 400:
        log.warning("AI chat upstream rejected the request: %s", upstream.status_code)
        raise _service_unavailable("AI assistant is temporarily unavailable.")

    try:
        body = upstream.json()
    except (ValueError, TypeError) as exc:
        log.warning("AI chat upstream returned non-JSON payload")
        raise _service_unavailable("AI assistant is temporarily unavailable.") from exc
    if not isinstance(body, dict):
        raise _service_unavailable("AI assistant is temporarily unavailable.")
    answer = str(body.get("answer") or "").strip()
    if not answer:
        raise _service_unavailable("The assistant returned nothing useful. Please try again.")

    # Output backstop: the context builder keeps other people's data out
    # of the prompt; this catches a model that leaks or fabricates anyway
    # (identifiers, SQL, tool names, prompt echoes) before it reaches
    # the client — and records the trip.
    if not answer_is_clean(answer):
        log.warning("AI answer filtered for user %s", user.id)
        await _record_ai_filter(db, user.id)
        answer = filter_answer(answer)

    includes_private = bool(body.get("includes_private") or context.get("includes_private"))
    result = {
        "answer": answer,
        "language": language,
        "provider": body.get("provider"),
        "model": body.get("model"),
        "cached": False,
        "includes_private": includes_private,
        "latency_ms": body.get("latency_ms"),
    }
    if not includes_private:
        # Only a reply built purely from public rows may be handed to the next caller. This test is the difference
        # between a cache and a leak.
        answer_cache.put(key, result)
    return ChatOut(**result)


@router.post("/ai/ask")
async def ask_assistant(
    payload: AskIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Validate the caller's session and relay only through the private service URL."""
    await _require_assistant_ready(user, db)

    settings = get_settings()
    if not settings.AI_SERVICE_URL or not settings.AI_SERVICE_SHARED_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is temporarily unavailable.",
        )

    refused = await _enforce_ai_quota(user, db)
    if refused is not None:
        return refused

    # Same risk gate as /ai/chat (relays cannot degrade context, so any
    # non-allow decision refuses).
    if detect_injection(payload.question):
        await record_risk_signal(
            db, reason="ai_injection_attempt", user_id=user.id, path="/api/v1/ai/ask")
    _score, _decision = await evaluate_risk(db, user.id)
    if _decision != "allow":
        return _risk_refusal()

    if not request.headers.get("authorization"):
        # get_current_user already verifies this, but never construct an upstream request without it.
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    await _require_business_entitled(db, user, payload.business_id)
    headers = {
        "Authorization": _relay_authorization(request, user.id),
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
        content=_filtered_relay(upstream.content),
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json").split(";")[0],
        headers=response_headers,
    )

#: Mirrors the AI service's default upload ceiling (``AI_MAX_AUDIO_BYTES`` there). The app records at most
#: 25 seconds — a few hundred kB — so this only ever refuses a client that ignores the app's own limit, and
#: it refuses *before* the bytes are held in memory here.
MAX_VOICE_ASK_BYTES = 4_000_000


@router.post("/ai/voice-ask")
async def voice_ask_assistant(
    request: Request,
    audio: UploadFile = File(...),
    business_id: str | None = Form(default=None, max_length=64),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Recorded question → transcript → the same answer pipeline as ``/ai/ask``.

    The audio is only ever inside this call: it is read under a running cap, forwarded to the private AI
    service (which transcribes it locally and deletes its copy), and never written to this app's storage,
    logs or errors. Consent and setup gate it exactly as they gate typed questions, and identity crosses only as a short-lived relay token - never the
    caller's session JWT (AI Stage 5, F1): the AI service resolves the
    account from its claims, so a recording can only ever be answered
    with data that account may see, and a caller-claimed business_id is
    entitlement-checked here before it is relayed (F2).
    """
    await _require_assistant_ready(user, db)

    settings = get_settings()
    if not settings.AI_SERVICE_URL or not settings.AI_SERVICE_SHARED_SECRET:
        raise _service_unavailable("AI assistant is temporarily unavailable.")

    refused = await _enforce_ai_quota(user, db)
    if refused is not None:
        return refused

    if not request.headers.get("authorization"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    await _require_business_entitled(db, user, business_id)

    # Audio cannot be fingerprinted server-side (the AI service
    # transcribes it), but the account's accumulated score still gates.
    _score, _decision = await evaluate_risk(db, user.id)
    if _decision != "allow":
        return _risk_refusal()

    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await audio.read(65_536)
        if not chunk:
            break
        size += len(chunk)
        if size > MAX_VOICE_ASK_BYTES:
            return JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={
                    "answer": "That recording is bigger than 4000 kB I can take. "
                              "Try a shorter one, or type the question.",
                    "code": "audio_too_large",
                },
            )
        chunks.append(chunk)

    headers = {
        "Authorization": _relay_authorization(request, user.id),
        "X-TradeFair-Service-Key": settings.AI_SERVICE_SHARED_SECRET,
        "Accept-Language": user.assistant_language,
    }
    files = {
        "audio": (
            audio.filename or "voice-question.m4a",
            b"".join(chunks),
            audio.content_type or "audio/mp4",
        )
    }
    data = {"language": user.assistant_language}
    if business_id:
        data["business_id"] = business_id

    try:
        async with httpx.AsyncClient(
            base_url=settings.AI_SERVICE_URL.rstrip("/"),
            # Transcription is the slow step (a queued decode can take tens of seconds on the shop box),
            # so this leg waits longer than the text one. The phone gives up at 120s.
            timeout=httpx.Timeout(90.0, connect=3.0),
        ) as client:
            upstream = await client.post("/voice-ask", files=files, data=data, headers=headers)
    except httpx.TimeoutException as exc:
        log.warning("AI voice service timed out")
        raise _service_unavailable("The assistant took too long to answer. Please try again.") from exc
    except httpx.HTTPError as exc:
        log.warning("AI voice service connection failed: %s", type(exc).__name__)
        raise _service_unavailable("AI assistant is temporarily unavailable.") from exc

    response_headers = {}
    if "retry-after" in upstream.headers:
        response_headers["Retry-After"] = upstream.headers["Retry-After"]
    return Response(
        content=_filtered_relay(upstream.content),
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json").split(";")[0],
        headers=response_headers,
    )
