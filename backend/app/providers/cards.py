"""Click and Payme: checkout links and the Click refund API (docs.click.uz, developer.help.paycom.uz)."""

import base64
import hashlib
import time
from typing import Any
from urllib.parse import quote, urlencode

import httpx
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import PaymentMethod
from app.core.timeutil import now_utc, tz
from app.models import CardTransaction, Payment

log = structlog.get_logger()
CLICK_API = "https://api.click.uz/v2/merchant"
PAYME_ACCOUNT_FIELD = "order_id"  # must match the account field configured in the Payme cabinet


def order_page_url(access_token: str) -> str:
    return f"{get_settings().webapp_url.rstrip('/')}/order/{access_token}"


def checkout_url(payment: Payment, access_token: str) -> str:
    s, back = get_settings(), order_page_url(access_token)
    amount = int(payment.amount)
    if payment.method == PaymentMethod.CLICK:
        query = {
            "service_id": s.click_service_id,
            "merchant_id": s.click_merchant_id,
            "amount": f"{amount}.00",
            "transaction_param": payment.public_id,
            "return_url": back,
        }
        return "https://my.click.uz/services/pay/?" + urlencode(query)
    host = "https://test.paycom.uz" if s.payme_test else "https://checkout.paycom.uz"
    params = f"m={s.payme_merchant_id};ac.{PAYME_ACCOUNT_FIELD}={payment.public_id};a={amount * 100};c={back}"
    return f"{host}/{base64.b64encode(params.encode()).decode()}"


class ClickRefunds:
    """payment/reversal. Click allows it for this month's payments only (last month's: on the 1st)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _headers() -> dict[str, str]:
        s, ts = get_settings(), int(time.time())
        digest = hashlib.sha1(f"{ts}{s.click_secret_key.get_secret_value()}".encode()).hexdigest()  # noqa: S324
        return {"Accept": "application/json", "Auth": f"{s.click_merchant_user_id}:{digest}:{ts}"}

    async def reverse(self, payment: Payment) -> bool:
        """True only when Click confirmed the reversal. Anything unclear is left to a person."""
        s = get_settings()
        paid = (
            await self.session.scalars(
                select(CardTransaction).where(CardTransaction.payment_id == payment.id, CardTransaction.state == 2)
            )
        ).all()
        if not s.click_merchant_user_id or len(paid) != 1:  # paid twice: which one to return is not our guess
            return False
        tx = paid[0]
        day = (tx.performed_at or now_utc()).astimezone(tz()).strftime("%Y-%m-%d")
        async with httpx.AsyncClient(timeout=30, headers=self._headers()) as c:
            found = await self._json(
                await c.get(f"{CLICK_API}/payment/status_by_mti/{s.click_service_id}/{quote(payment.public_id)}/{day}")
            )
            if int(found.get("error_code", -1)) != 0 or not found.get("payment_id"):
                log.warning("click_payment_lookup", payment=payment.public_id, answer=found)
                return False
            done = await self._json(
                await c.delete(f"{CLICK_API}/payment/reversal/{s.click_service_id}/{int(found['payment_id'])}")
            )
        if int(done.get("error_code", -1)) != 0:
            log.warning("click_reversal_refused", payment=payment.public_id, answer=done)
            return False
        tx.state, tx.cancelled_at, tx.reason = -2, now_utc(), 5
        return True

    @staticmethod
    async def _json(r: httpx.Response) -> dict[str, Any]:
        r.raise_for_status()
        return dict(r.json())
