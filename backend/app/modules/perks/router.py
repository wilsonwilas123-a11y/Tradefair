from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_trusted_session
from app.core.deps import get_current_user, require_admin
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.perks.models import Perk, PerkClick, UserConsent

router = APIRouter(tags=["Perks and consent"])

DISCLOSURE = "Partner offers. TradeFair may earn a commission if you sign up. It never costs you extra."
CONSENT_KINDS = (
    "bandwidth_sharing",
    "marketing",
    "terms_of_service",
    "privacy_policy",
    "ai_assistant",
)
AI_ASSISTANT_CONSENT_VERSION = "ai_v1"


class PerkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=3, max_length=120)
    description: str = Field(..., min_length=3, max_length=1000)
    partner_name: str = Field(..., min_length=2, max_length=80)
    category: Literal["payments", "banking", "loans", "logistics", "tools"]
    url: str = Field(..., max_length=512)
    cta: str = Field(default="Learn more", max_length=40)
    sort_order: int = Field(default=100, ge=0, le=10000)

    @field_validator("url")
    @classmethod
    def _https(cls, v: str) -> str:
        if not v.startswith("https://"):
            raise ValueError("Partner links must be https URLs.")
        return v


class PerkPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    url: str | None = Field(default=None, max_length=512)

    @field_validator("url")
    @classmethod
    def _https(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("https://"):
            raise ValueError("Partner links must be https URLs.")
        return v


class ConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    granted: bool
    version: str = Field(..., min_length=1, max_length=20)  # the wording version the person saw


def _perk_out(p: Perk) -> dict[str, Any]:
    return {"id": p.id, "title": p.title, "description": p.description, "partner_name": p.partner_name,
            "category": p.category, "cta": p.cta}   # the URL is only given out by the click route


@router.get("/perks")
async def list_perks(_: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    rows = await db.scalars(select(Perk).where(Perk.is_active.is_(True)).order_by(Perk.sort_order, Perk.title))
    return {"disclosure": DISCLOSURE, "items": [_perk_out(p) for p in rows]}


@router.post("/perks/{perk_id}/click")
async def click(perk_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    perk = await db.get(Perk, perk_id)
    if perk is None or not perk.is_active:
        raise HTTPException(404, "Offer not found.")
    db.add(PerkClick(perk_id=perk.id, user_id=user.id))
    await db.commit()
    return {"url": perk.url}


@router.post("/admin/perks", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_trusted_session)])
async def add_perk(payload: PerkIn, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    p = Perk(**payload.model_dump())
    db.add(p)
    await db.commit()
    return _perk_out(p)


@router.patch("/admin/perks/{perk_id}", dependencies=[Depends(require_trusted_session)])
async def edit_perk(perk_id: str, payload: PerkPatch, _: User = Depends(require_admin),
                    db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    p = await db.get(Perk, perk_id)
    if p is None:
        raise HTTPException(404, "Offer not found.")
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    await db.commit()
    return _perk_out(p)


@router.get("/admin/perks/stats", dependencies=[Depends(require_trusted_session)])
async def stats(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(Perk.id, Perk.title, Perk.partner_name, Perk.is_active, func.count(PerkClick.id))
        .outerjoin(PerkClick, PerkClick.perk_id == Perk.id).group_by(Perk.id).order_by(Perk.title))
    return [{"id": i, "title": t, "partner": n, "is_active": a, "clicks": c} for i, t, n, a, c in rows.all()]


# ----------------------------------------------------------------- consent ----


@router.get("/me/consents")
async def my_consents(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for kind in CONSENT_KINDS:
        row = await db.scalar(select(UserConsent).where(UserConsent.user_id == user.id, UserConsent.kind == kind)
                              .order_by(UserConsent.created_at.desc()).limit(1))
        out[kind] = {"granted": row.granted, "version": row.version, "at": row.created_at} if row else None
    return out


@router.put("/me/consents/{kind}")
async def set_consent(kind: str, payload: ConsentIn, user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    if kind not in CONSENT_KINDS:
        raise HTTPException(404, "Unknown consent type.")
    if kind == "ai_assistant" and payload.version != AI_ASSISTANT_CONSENT_VERSION:
        raise HTTPException(
            status_code=422,
            detail=f"AI assistant consent version must be {AI_ASSISTANT_CONSENT_VERSION}.",
        )
    row = UserConsent(user_id=user.id, kind=kind, granted=payload.granted, version=payload.version)
    db.add(row)
    await db.commit()
    return {"kind": kind, "granted": row.granted, "version": row.version, "at": row.created_at}
