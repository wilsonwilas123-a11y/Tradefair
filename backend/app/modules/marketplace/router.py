"""Marketplace routes.

* `/marketplace/...` discovery is public; buyer order routes need a signed-in account.
* `/businesses/{id}/listings` and `/businesses/{id}/orders` are the seller's desk, gated by
  the `listings:manage` and `orders:manage` permissions.
"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.age_policy import require_service_access
from app.core.deps import BusinessContext, get_current_user, require_business_access
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.marketplace import service
from app.modules.marketplace.schemas import (
    ListingUpsert, OrderComplete, OrderCreate, OrderDecision, OrderReject, OrderStatusFilter,
)

public_router = APIRouter(prefix="/marketplace", tags=["Marketplace"])
seller_router = APIRouter(prefix="/businesses/{business_id}", tags=["Marketplace seller"])


@public_router.get("/listings")
async def search_listings(
    q: str | None = Query(default=None, max_length=80),
    product_only: bool = False,
    category: str | None = Query(default=None, max_length=80),
    state: str | None = Query(default=None, max_length=60),
    city: str | None = Query(default=None, max_length=80),
    seller_code: str | None = Query(default=None, max_length=20),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    wholesale: bool | None = None,
    in_stock: bool | None = None,
    sort: Literal["new", "price_asc", "price_desc", "name"] = "new",
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10_000),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await service.search_listings(
        db, q=q, product_only=product_only, category=category, state=state, city=city, seller_code=seller_code,
        min_price=min_price, max_price=max_price, wholesale=wholesale, in_stock=in_stock,
        sort=sort, limit=limit, offset=offset)


@public_router.get("/listings/{listing_id}")
async def get_listing(listing_id: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.get_listing(db, listing_id)


@public_router.get("/categories")
async def categories(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return await service.categories(db)


@public_router.get("/sellers")
async def search_sellers(
    q: str | None = Query(default=None, max_length=80),
    state: str | None = Query(default=None, max_length=60),
    city: str | None = Query(default=None, max_length=80),
    category: str | None = Query(default=None, max_length=80),
    operating_type: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10_000),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await service.search_sellers(
        db, q=q, state=state, city=city, category=category, operating_type=operating_type,
        limit=limit, offset=offset)


@public_router.get("/sellers/{seller_code}")
async def get_seller(seller_code: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.get_seller(db, seller_code)


@public_router.get("/sellers/{seller_code}/follow")
async def seller_follow_state(seller_code: str, user: User = Depends(get_current_user),
                              db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.follow_state(db, user, seller_code)


@public_router.put("/sellers/{seller_code}/follow")
async def follow_seller(seller_code: str, user: User = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.set_follow(db, user, seller_code, True)


@public_router.delete("/sellers/{seller_code}/follow")
async def unfollow_seller(seller_code: str, user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.set_follow(db, user, seller_code, False)


@public_router.get("/photos/{photo_id}")
async def get_photo(photo_id: str, db: AsyncSession = Depends(get_db)) -> Response:
    photo, data = await service.public_photo(db, photo_id)
    return Response(data, media_type=photo.content_type, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=3600"})


# ------------------------------------------------------------------ buyers ----


@public_router.post("/orders", status_code=status.HTTP_201_CREATED)
async def place_order(payload: OrderCreate, user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.create_order(db, user, payload.model_dump())


@public_router.get("/orders")
async def my_orders(
    status_filter: OrderStatusFilter | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10_000),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await service.buyer_orders(db, user, status_filter=status_filter, limit=limit, offset=offset)


@public_router.get("/orders/{order_id}")
async def my_order(order_id: str, user: User = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.buyer_order(db, user, order_id)


@public_router.get("/orders/{order_id}/invoice")
async def my_order_invoice(order_id: str, user: User = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.buyer_invoice(db, user, order_id)


@public_router.post("/orders/{order_id}/cancel")
async def cancel_my_order(order_id: str, payload: OrderDecision, user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.buyer_cancel(db, user, order_id, payload.note)


@public_router.post("/orders/{order_id}/received")
async def confirm_received(order_id: str, user: User = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.buyer_confirm(db, user, order_id)


# ----------------------------------------------------------------- sellers ----


@seller_router.get("/listings")
async def list_my_listings(ctx: BusinessContext = Depends(require_business_access("listings:manage")),
                           db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    return await service.seller_listings(db, ctx.business)


@seller_router.put("/listings/{product_id}")
async def publish_listing(product_id: str, payload: ListingUpsert,
                          ctx: BusinessContext = Depends(require_business_access("listings:manage")),
                          user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    # Below the country's digital-consent age, selling needs a verified
    # parent/guardian consent (no-op outside strict-age countries).
    await require_service_access(db, user, "publish_listing")
    return await service.upsert_listing(db, ctx.business, product_id, payload.model_dump())


@seller_router.delete("/listings/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_listing(product_id: str,
                         ctx: BusinessContext = Depends(require_business_access("listings:manage")),
                         db: AsyncSession = Depends(get_db)) -> None:
    await service.unpublish(db, ctx.business, product_id)


@seller_router.post("/listings/{product_id}/photos", status_code=status.HTTP_201_CREATED)
async def add_listing_photo(product_id: str, file: UploadFile = File(...),
                            captured_at: str | None = Form(default=None),
                            exif_make: str | None = Form(default=None),
                            exif_model: str | None = Form(default=None),
                            ctx: BusinessContext = Depends(require_business_access("listings:manage")),
                            db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    # `captured_at`/`exif_make`/`exif_model` are what the phone's camera
    # picker reported; they are only a fallback for pickers that re-encode
    # the file and drop its EXIF (see uploads.require_fresh_camera_capture).
    data = await file.read(service.uploads.MAX_UPLOAD + 1)
    return await service.add_photo(db, ctx.business, product_id, content_type=file.content_type or "",
                                   data=data, captured_at=captured_at,
                                   exif_make=exif_make, exif_model=exif_model)


@seller_router.delete("/listings/{product_id}/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_listing_photo(product_id: str, photo_id: str,
                               ctx: BusinessContext = Depends(require_business_access("listings:manage")),
                               db: AsyncSession = Depends(get_db)) -> None:
    await service.remove_photo(db, ctx.business, product_id, photo_id)


def _business_wide(ctx: BusinessContext) -> BusinessContext:
    # Orders move stock and write invoices for the whole business.
    if ctx.branch_pin is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Branch-assigned staff cannot handle business-wide orders.")
    return ctx


@seller_router.get("/orders")
async def seller_orders(
    status_filter: OrderStatusFilter | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10_000),
    ctx: BusinessContext = Depends(require_business_access("orders:manage")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _business_wide(ctx)
    return await service.seller_orders(db, ctx.business, status_filter=status_filter, limit=limit, offset=offset)


@seller_router.get("/orders/{order_id}")
async def seller_order(order_id: str, ctx: BusinessContext = Depends(require_business_access("orders:manage")),
                       db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    _business_wide(ctx)
    return await service.seller_order(db, ctx.business, order_id)


@seller_router.get("/orders/{order_id}/invoice")
async def seller_order_invoice(order_id: str, ctx: BusinessContext = Depends(require_business_access("orders:manage")),
                               db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    _business_wide(ctx)
    return await service.seller_invoice(db, ctx.business, order_id)


def _decision(action: str, body_type):
    async def route(order_id: str, payload: body_type,
                    ctx: BusinessContext = Depends(require_business_access("orders:manage")),
                    user: User = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
        _business_wide(ctx)
        return await service.seller_decide(db, ctx.business, user, order_id, action, payload.note,
                                           getattr(payload, "paid_method", None))
    route.__name__ = f"order_{action}"
    return route


for _action, _body in (("approve", OrderDecision), ("reject", OrderReject), ("ship", OrderDecision),
                       ("complete", OrderComplete), ("cancel", OrderReject)):
    seller_router.add_api_route(f"/orders/{{order_id}}/{_action}", _decision(_action, _body),
                                methods=["POST"])
