"""Public website API: no Telegram login. A guest is recognised by a cookie, an order by its secret link."""

import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Cookie, Header, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Session
from app.api.runtime import Services, resolve_recipient
from app.api.v1.shop import rate_limit
from app.core.config import get_settings
from app.core.enums import CARD_METHODS, OrderStatus, PaymentMethod, PaymentStatus, ProductType, RecipientType
from app.core.errors import Maintenance, NotFound, RateUnavailable
from app.core.timeutil import now_utc
from app.models import CardTransaction, Order, Payment, PremiumPlan
from app.providers.cards import checkout_url
from app.services.catalog_service import CatalogService
from app.services.checkout_service import CreateOrderRequest, normalize_username
from app.services.guest_service import GuestService
from app.services.promo_service import PromoService

router = APIRouter(prefix="/web", tags=["website"])
COOKIE = "sm_guest"
Lang = Literal["uz", "ru", "en"]
SELLER_KEYS = ("name", "inn", "address", "phone", "email")


async def _guard(svc: Services, request: Request, bucket: str, limit: int) -> None:
    if await svc.settings.get("bot.maintenance"):
        raise Maintenance()
    # generous limits: mobile operators put many buyers behind one address
    await rate_limit(request.client.host if request.client else "?", f"web:{bucket}", limit)


async def _methods(svc: Services) -> dict[str, bool]:
    s = get_settings()
    ready = {"click": s.click_ready, "payme": s.payme_ready}
    return {m: ready[m] and bool(await svc.settings.get(f"payments.{m}.enabled")) for m in ready}


@router.get("/info")
async def info(session: Session) -> dict[str, Any]:
    svc = Services(session)
    return {
        "seller": {k: str(await svc.settings.get(f"seller.{k}") or "") for k in SELLER_KEYS},
        "support_username": str(await svc.settings.get("bot.support_username") or ""),
        "bot_username": get_settings().bot_username,
    }


@router.get("/catalog")
async def catalog(session: Session) -> dict[str, Any]:
    svc = Services(session)
    if await svc.settings.get("bot.maintenance"):
        raise Maintenance()
    out: dict[str, Any] = {
        "methods": await _methods(svc),
        "stars_max": int(await svc.settings.get("pricing.stars.max_amount")),
        "plans": [],
        "star_packages": [],
    }
    try:
        await svc.rates.require_usd_uzs()
    except RateUnavailable:
        return out  # nothing can be priced right now
    shop = CatalogService(session, svc.settings, svc.pricing, svc.rates)
    out["plans"] = [
        {"id": p["id"], "months": p["months"], "badge": p["badge"], "price_uzs": p["price_uzs"]}
        for p in await shop.plans()
        if p["available"]
    ]
    out["star_packages"] = [
        {"amount": p["amount"], "popular": p["popular"], "price_uzs": p["price_uzs"]}
        for p in await shop.star_packages()
    ]
    return out


class ItemIn(BaseModel):
    product: ProductType
    plan_id: int | None = None
    stars_amount: int | None = Field(default=None, ge=50)
    promo_code: str | None = Field(default=None, max_length=32)


@router.post("/quote")
async def quote(body: ItemIn, request: Request, session: Session, sm_guest: Annotated[str | None, Cookie()] = None) -> dict[str, Any]:  # fmt: skip
    svc = Services(session)
    await _guard(svc, request, "quote", 240)
    await svc.rates.require_usd_uzs()
    plan = await session.get(PremiumPlan, body.plan_id) if body.plan_id else None
    if body.product == ProductType.PREMIUM and plan is None:
        raise NotFound("plan")
    base = await (svc.pricing.quote_premium(plan) if plan else svc.pricing.quote_stars(body.stars_amount or 0))
    if not body.promo_code:
        return {"price_uzs": base.price_uzs, "full_price_uzs": base.price_uzs}
    guest = await GuestService(session).find(sm_guest)
    promo = await PromoService(session).validate(
        body.promo_code, guest.id if guest else 0, body.product, base.price_usd
    )
    q = await (
        svc.pricing.quote_premium(plan, promo) if plan else svc.pricing.quote_stars(body.stars_amount or 0, promo)
    )
    return {"price_uzs": q.price_uzs, "full_price_uzs": base.price_uzs}


class ResolveIn(BaseModel):
    username: str = Field(max_length=100)
    product: ProductType
    months: int = 3


@router.post("/resolve")
async def resolve(body: ResolveIn, request: Request, session: Session) -> dict[str, Any]:
    svc = Services(session)
    await _guard(svc, request, "resolve", 60)
    return await resolve_recipient(svc, normalize_username(body.username), body.product.value, body.months)


class OrderIn(ItemIn):
    username: str = Field(max_length=100)
    name: str | None = Field(default=None, max_length=128)
    method: Literal["click", "payme"]
    lang: Lang = "uz"


@router.post("/orders")
async def create_order(
    body: OrderIn,
    request: Request,
    response: Response,
    session: Session,
    sm_guest: Annotated[str | None, Cookie()] = None,
    idempotency_key: Annotated[str | None, Header(max_length=64)] = None,
) -> dict[str, Any]:
    svc = Services(session)
    await _guard(svc, request, "orders", 30)
    user, token = await GuestService(session).get_or_create(sm_guest, body.lang)
    req = CreateOrderRequest(
        product_type=body.product,
        payment_method=PaymentMethod(body.method),
        plan_id=body.plan_id,
        stars_amount=body.stars_amount,
        recipient_type=RecipientType.OTHER,
        recipient_username=body.username,
        recipient_name=body.name,
        promo_code=body.promo_code,
        idempotency_key=idempotency_key,
        access_token=secrets.token_urlsafe(24),
    )
    await svc.check_recipient(user, req)
    res = await svc.checkout.create_order(user, req)
    assert res.order is not None
    response.set_cookie(
        COOKIE, token, max_age=365 * 86400, httponly=True, samesite="lax",
        secure=get_settings().webapp_url.startswith("https://"), path="/api/v1/web",
    )  # fmt: skip
    return {"token": res.order.access_token, "pay_url": res.instructions.extra["pay_url"]}


async def _view(session: Session, order: Order) -> dict[str, Any]:
    payment = await session.scalar(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id.desc()))
    waiting = (
        payment is not None
        and payment.method in CARD_METHODS
        and payment.status == PaymentStatus.PENDING
        and order.status == OrderStatus.AWAITING_PAYMENT
        and payment.expires_at is not None
        and payment.expires_at > now_utc()
    )
    receipt = None
    if payment is not None:
        tx = await session.scalar(
            select(CardTransaction).where(CardTransaction.payment_id == payment.id, CardTransaction.state == 2)
        )
        url = str(((tx.raw.get("fiscal") or {}).get("perform_data") or {}).get("qr_code_url") or "") if tx else ""
        receipt = url if url.startswith("https://") else None
    bot = get_settings().bot_username
    return {
        "token": order.access_token,
        "public_id": order.public_id,
        "status": order.status.value,
        "product": order.product_type.value,
        "months": order.plan_months,
        "stars": order.stars_amount,
        "username": order.recipient_username,
        "amount_uzs": int(order.price_amount or 0),
        "method": order.payment_method.value,
        "pay_url": checkout_url(payment, order.access_token or "") if payment is not None and waiting else None,
        "receipt_url": receipt,
        "follow_url": f"https://t.me/{bot}?start=o_{order.access_token}" if bot and not order.notify_chat_id else None,
        "created_at": order.created_at.isoformat(),
    }


@router.get("/orders")
async def my_orders(session: Session, sm_guest: Annotated[str | None, Cookie()] = None) -> dict[str, Any]:
    guest = await GuestService(session).find(sm_guest)
    if guest is None:
        return {"items": []}
    rows = await session.scalars(
        select(Order).where(Order.user_id == guest.id).order_by(Order.created_at.desc()).limit(20)
    )
    return {"items": [await _view(session, o) for o in rows.all()]}


@router.get("/orders/{token}")
async def get_order(token: str, request: Request, session: Session) -> dict[str, Any]:
    await rate_limit(request.client.host if request.client else "?", "web:order", 300)
    order = await session.scalar(select(Order).where(Order.access_token == token))
    if order is None:
        raise NotFound("order")
    return await _view(session, order)
