"""Webhooks called by Click and Payme. Payme expects HTTP 200 for every answer, errors included."""

import json
from typing import Any
from urllib.parse import parse_qsl

import structlog
from fastapi import APIRouter, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Session
from app.api.runtime import Services
from app.services.card_service import ClickShop, PaymeError, PaymeMerchant

log = structlog.get_logger()
router = APIRouter(prefix="/api/pay", tags=["card webhooks"])


async def _click(request: Request, session: AsyncSession, action: str) -> dict[str, Any]:
    form = dict(parse_qsl((await request.body()).decode("utf-8", "replace"), keep_blank_values=True))
    svc = Services(session)
    answer = await ClickShop(session, svc.settings, svc.checkout.payments).handle(form, action)
    await session.commit()
    log.info("click", action=action, trans=form.get("click_trans_id"), payment=form.get("merchant_trans_id"),
             error=answer["error"])  # fmt: skip
    return answer


@router.post("/click/prepare")
async def click_prepare(request: Request, session: Session) -> dict[str, Any]:
    return await _click(request, session, "0")


@router.post("/click/complete")
async def click_complete(request: Request, session: Session) -> dict[str, Any]:
    return await _click(request, session, "1")


@router.post("/payme")
async def payme(request: Request, session: Session) -> dict[str, Any]:
    rpc_id = None
    try:
        if not PaymeMerchant.authorized(request.headers.get("Authorization")):
            raise PaymeError(-32504, "Ruxsat yo'q", "Недостаточно привилегий", "Insufficient privileges")
        try:
            body = json.loads(await request.body())
        except ValueError as exc:
            raise PaymeError(-32700, "JSON xato", "Ошибка парсинга JSON", "Parse error") from exc
        if not isinstance(body, dict) or not isinstance(body.get("params"), dict) or not body.get("method"):
            raise PaymeError(-32600, "Noto'g'ri so'rov", "Неверный запрос", "Invalid request")
        rpc_id = body.get("id")
        svc = Services(session)
        merchant = PaymeMerchant(session, svc.settings, svc.checkout.payments)
        result = await merchant.handle(str(body["method"]), body["params"])
        await session.commit()
        return {"result": result, "id": rpc_id}
    except PaymeError as exc:
        await session.commit()  # keeps a transaction that has just been cancelled by timeout
        log.info("payme_error", code=exc.code, error=str(exc))
        return {"error": exc.as_dict(), "id": rpc_id}
    except Exception:
        log.exception("payme_crashed")
        await session.rollback()
        error = PaymeError(-32400, "Tizim xatosi", "Системная ошибка", "Internal error")
        return {"error": error.as_dict(), "id": rpc_id}
