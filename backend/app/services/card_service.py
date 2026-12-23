"""Server side of the two Uzbek card systems: Click SHOP API and Payme Merchant API.

Both call us; we never trust the amount or the order they send, only our own payment row. Every handler locks
that row first, so retries and parallel calls are processed one after another.
"""

import base64
import binascii
import hashlib
import hmac
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import OrderStatus, PaymentMethod, PaymentStatus, ProductType
from app.core.errors import InvalidState
from app.core.timeutil import now_utc
from app.models import CardTransaction, Order, Payment
from app.providers.cards import PAYME_ACCOUNT_FIELD, ClickRefunds
from app.services.order_service import OrderService
from app.services.payment_service import PaymentService
from app.services.settings_service import SettingsService

log = structlog.get_logger()
PAYME_TIMEOUT = timedelta(hours=12)  # fixed by the protocol
CLICK_HOLD = timedelta(hours=2)  # after Prepare the order must stay open: the card may already be debited
CREATED, PAID, CANCELLED, REFUNDED = 1, 2, -1, -2


def _ms(at: datetime | None) -> int:
    return int(at.timestamp() * 1000) if at else 0


class _CardBase:
    method: PaymentMethod

    def __init__(self, session: AsyncSession, settings: SettingsService, payments: PaymentService) -> None:
        self.session, self.settings, self.payments = session, settings, payments
        self.orders = OrderService(session)

    async def _payment(self, public_id: str) -> Payment | None:
        return await self.session.scalar(
            select(Payment)
            .where(Payment.public_id == public_id.strip().upper(), Payment.method == self.method)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def _transaction(self, ext_id: str) -> CardTransaction | None:
        """Lock the payment first (same order everywhere), then read its transaction."""
        q = select(CardTransaction).where(CardTransaction.provider == self.method, CardTransaction.ext_id == ext_id)
        tx = await self.session.scalar(q)
        if tx is None:
            return None
        await self.session.scalar(select(Payment.id).where(Payment.id == tx.payment_id).with_for_update())
        await self.session.refresh(tx)
        return tx

    async def _open_order(self, payment: Payment) -> Order | None:
        """The order when it can still be paid."""
        if payment.status != PaymentStatus.PENDING or payment.order_id is None:
            return None
        if payment.expires_at and payment.expires_at < now_utc():
            return None
        order = await self.session.get(Order, payment.order_id, populate_existing=True)
        return order if order is not None and order.status == OrderStatus.AWAITING_PAYMENT else None

    async def _reopen_window(self, payment: Payment) -> None:
        """A provider attempt ended without money: give the buyer the normal time to try again."""
        ttl = timedelta(minutes=int(await self.settings.get("payments.card.ttl_minutes")))
        if payment.status == PaymentStatus.PENDING:
            payment.expires_at = now_utc() + ttl


# ====================================================================== Click
class ClickShop(_CardBase):
    method = PaymentMethod.CLICK

    @staticmethod
    def sign(form: dict[str, str], secret: str) -> str:
        middle = form.get("merchant_prepare_id", "") if form.get("action") == "1" else ""
        parts = (
            form.get("click_trans_id", ""), form.get("service_id", ""), secret, form.get("merchant_trans_id", ""),
            middle, form.get("amount", ""), form.get("action", ""), form.get("sign_time", ""),
        )  # fmt: skip
        return hashlib.md5("".join(parts).encode()).hexdigest()  # noqa: S324 - required by Click

    async def handle(self, form: dict[str, str], action: str) -> dict[str, Any]:
        def answer(code: int, note: str, **extra: Any) -> dict[str, Any]:
            tid = form.get("click_trans_id", "")
            return {
                "click_trans_id": int(tid) if tid.isdigit() else tid,
                "merchant_trans_id": form.get("merchant_trans_id", ""),
                "error": code,
                "error_note": note,
                **extra,
            }

        s = get_settings()
        secret = s.click_secret_key.get_secret_value()
        expected = self.sign(form, secret)
        if not secret or not hmac.compare_digest(expected.encode(), form.get("sign_string", "").lower().encode()):
            return answer(-1, "SIGN CHECK FAILED!")
        if form.get("action") != action:
            return answer(-3, "Action not found")
        if form.get("service_id") != s.click_service_id or not form.get("click_trans_id"):
            return answer(-8, "Error in request from click")
        payment = await self._payment(form.get("merchant_trans_id", ""))
        if payment is None:
            return answer(-5, "User does not exist")
        try:
            amount_ok = Decimal(form.get("amount", "")) == payment.amount
        except InvalidOperation:
            amount_ok = False
        code, note, tx_id = await (self._prepare if action == "0" else self._complete)(form, payment, amount_ok)
        key = "merchant_prepare_id" if action == "0" else "merchant_confirm_id"
        return answer(code, note, **({key: tx_id} if tx_id else {}))

    async def _prepare(self, form: dict[str, str], payment: Payment, amount_ok: bool) -> tuple[int, str, int | None]:
        if not amount_ok:
            return -2, "Incorrect parameter amount", None
        if payment.status == PaymentStatus.CONFIRMED:
            return -4, "Already paid", None
        if await self._open_order(payment) is None:
            return -9, "Transaction cancelled", None
        tx = await self._transaction(form["click_trans_id"])
        if tx is not None and (tx.payment_id != payment.id or tx.state != CREATED):
            return -9, "Transaction cancelled", None
        if tx is None:
            tx = CardTransaction(
                provider=self.method,
                ext_id=form["click_trans_id"],
                payment_id=payment.id,
                amount_tiyin=int(payment.amount * 100),
                state=CREATED,
                ext_time=_ms(now_utc()),
                raw={"click_paydoc_id": form.get("click_paydoc_id", "")},
            )
            self.session.add(tx)
        payment.expires_at = now_utc() + CLICK_HOLD
        await self.session.flush()
        return 0, "Success", tx.id

    async def _complete(self, form: dict[str, str], payment: Payment, amount_ok: bool) -> tuple[int, str, int | None]:
        tx = await self._transaction(form["click_trans_id"])
        if tx is None or tx.payment_id != payment.id or str(tx.id) != form.get("merchant_prepare_id"):
            return -6, "Transaction does not exist", None
        if tx.state == PAID:
            return -4, "Already paid", tx.id
        if tx.state < 0:
            return -9, "Transaction cancelled", tx.id
        if not form.get("error", "").lstrip("-").isdigit():
            return -8, "Error in request from click", tx.id
        if int(form["error"]) < 0:  # the card was not debited
            tx.state, tx.cancelled_at = CANCELLED, now_utc()
            tx.raw = {**tx.raw, "error": form["error"], "note": form.get("error_note", "")[:200]}
            await self._reopen_window(payment)
            return -9, "Transaction cancelled", tx.id
        if not amount_ok:
            return -2, "Incorrect parameter amount", tx.id
        # The card has been debited. From here Click forbids answering with an error: accept, and if the order can no
        # longer be paid (expired, or already paid by another attempt) return the money afterwards.
        tx.state, tx.performed_at = PAID, now_utc()
        if await self._open_order(payment) is not None:
            await self.payments.confirm(payment, payment.amount, actor="click")
        else:
            tx.raw = {**tx.raw, "refund": "due"}
        await self.session.flush()
        return 0, "Success", tx.id


async def refund_orphans(session: AsyncSession, payments: PaymentService) -> int:
    """Return money that was accepted for an order which could no longer be paid."""
    rows = (
        await session.scalars(
            select(CardTransaction)
            .where(CardTransaction.state == PAID, CardTransaction.raw["refund"].astext == "due")
            .with_for_update(skip_locked=True)
        )
    ).all()
    for tx in rows:
        payment = await session.get(Payment, tx.payment_id)
        assert payment is not None
        try:
            ok = await ClickRefunds(session).reverse(payment)
        except Exception as exc:  # noqa: BLE001
            log.warning("orphan_refund_failed", payment=payment.public_id, error=str(exc))
            ok = False
        tx.raw = {**tx.raw, "refund": "done" if ok else "manual"}
        text = "avtomatik qaytarildi" if ok else f"Click kabinetida QO'LDA qaytaring (click_trans_id {tx.ext_id})"
        await payments.notifier.alert(
            f"💳 {payment.public_id}: yopilgan buyurtmaga {payment.amount:.0f} so'm tushdi, {text}.",
            "info" if ok else "crit",
        )
    return len(rows)


# ====================================================================== Payme
class PaymeError(Exception):
    def __init__(self, code: int, uz: str, ru: str, en: str, data: str | None = None) -> None:
        super().__init__(en)
        self.code, self.message, self.data = code, {"uz": uz, "ru": ru, "en": en}, data

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "data": self.data}


def _no_order(uz: str, ru: str, en: str, code: int = -31050) -> PaymeError:
    return PaymeError(code, uz, ru, en, PAYME_ACCOUNT_FIELD)


NOT_FOUND = ("Buyurtma topilmadi", "Заказ не найден", "Order not found")
CLOSED = ("Buyurtma yopilgan", "Заказ закрыт", "The order is closed")
BUSY = ("Buyurtma uchun to'lov kutilmoqda", "Заказ ожидает оплаты", "Another payment is in progress")
IMPOSSIBLE = ("Amalni bajarib bo'lmaydi", "Невозможно выполнить операцию", "The operation is impossible")
NO_TX = ("Tranzaksiya topilmadi", "Транзакция не найдена", "Transaction not found")


class PaymeMerchant(_CardBase):
    method = PaymentMethod.PAYME

    @staticmethod
    def authorized(header: str | None) -> bool:
        key = get_settings().payme_key.get_secret_value()
        if not key or not header or not header.startswith("Basic "):
            return False
        try:
            login, _, password = base64.b64decode(header[6:], validate=True).decode().partition(":")
        except (binascii.Error, UnicodeDecodeError):
            return False
        return login == "Paycom" and hmac.compare_digest(password.encode(), key.encode())

    async def handle(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        handlers = {
            "CheckPerformTransaction": self._check_perform,
            "CreateTransaction": self._create,
            "PerformTransaction": self._perform,
            "CancelTransaction": self._cancel,
            "CheckTransaction": self._check,
            "GetStatement": self._statement,
            "SetFiscalData": self._fiscal,
        }
        if method not in handlers:
            raise PaymeError(-32601, "Metod topilmadi", "Метод не найден", "Method not found", method)
        try:
            return await handlers[method](params)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise PaymeError(-32600, "Noto'g'ri so'rov", "Неверный запрос", "Invalid request", str(exc)[:100]) from exc

    async def _payable(self, params: dict[str, Any]) -> tuple[Payment, Order]:
        payment = await self._payment(str(params["account"].get(PAYME_ACCOUNT_FIELD) or ""))
        if payment is None:
            raise _no_order(*NOT_FOUND)
        if int(params["amount"]) != int(payment.amount * 100):
            raise PaymeError(-31001, "Noto'g'ri summa", "Неверная сумма", "Incorrect amount")
        order = await self._open_order(payment)
        if order is None:
            raise _no_order(*CLOSED, code=-31051)
        return payment, order

    async def _check_perform(self, params: dict[str, Any]) -> dict[str, Any]:
        payment, order = await self._payable(params)
        detail = await self._receipt(payment, order)
        return {"allow": True, **({"detail": detail} if detail else {})}

    async def _receipt(self, payment: Payment, order: Order) -> dict[str, Any] | None:
        """Fiscal receipt line; sent only when the owner has filled in the tax codes (IKPU and package)."""
        kind = order.product_type.value
        code = str(await self.settings.get(f"fiscal.{kind}_mxik") or "")
        package = str(await self.settings.get(f"fiscal.{kind}_package") or "")
        if not code or not package:
            return None
        premium = order.product_type == ProductType.PREMIUM
        title = f"Telegram Premium {order.plan_months} oy" if premium else f"Telegram Stars {order.stars_amount}"
        item = {
            "title": title,
            "price": int(payment.amount * 100),
            "count": 1,
            "code": code,
            "package_code": package,
            "vat_percent": int(await self.settings.get("fiscal.vat_percent") or 0),
        }
        return {"receipt_type": 0, "items": [item]}

    async def _create(self, params: dict[str, Any]) -> dict[str, Any]:
        ext_id, ext_time = str(params["id"]), int(params["time"])
        tx = await self._transaction(ext_id)
        if tx is None:
            payment, _ = await self._payable(params)
            active = await self.session.scalar(
                select(CardTransaction).where(
                    CardTransaction.payment_id == payment.id, CardTransaction.state == CREATED
                )
            )
            if active is not None and not await self._timed_out(active):
                raise _no_order(*BUSY, code=-31052)
            tx = CardTransaction(
                provider=self.method,
                ext_id=ext_id,
                payment_id=payment.id,
                amount_tiyin=int(params["amount"]),
                state=CREATED,
                ext_time=ext_time,
                created_at=now_utc(),
            )
            self.session.add(tx)
            payment.expires_at = now_utc() + PAYME_TIMEOUT
            await self.session.flush()
        elif tx.state != CREATED or await self._timed_out(tx):
            raise PaymeError(-31008, *IMPOSSIBLE)
        return {"create_time": _ms(tx.created_at), "transaction": str(tx.id), "state": tx.state}

    async def _timed_out(self, tx: CardTransaction) -> bool:
        if now_utc() - tx.created_at < PAYME_TIMEOUT:
            return False
        tx.state, tx.reason, tx.cancelled_at = CANCELLED, 4, now_utc()
        await self.session.flush()
        return True

    async def _require(self, params: dict[str, Any]) -> tuple[CardTransaction, Payment]:
        tx = await self._transaction(str(params["id"]))
        if tx is None:
            raise PaymeError(-31003, *NO_TX)
        payment = await self.session.get(Payment, tx.payment_id, populate_existing=True)
        assert payment is not None
        return tx, payment

    async def _perform(self, params: dict[str, Any]) -> dict[str, Any]:
        tx, payment = await self._require(params)
        if tx.state == CREATED:
            if await self._timed_out(tx):
                raise PaymeError(-31008, *IMPOSSIBLE)
            if await self._open_order(payment) is None:
                raise PaymeError(-31008, *IMPOSSIBLE)
            tx.state, tx.performed_at = PAID, now_utc()
            await self.payments.confirm(payment, payment.amount, actor="payme")
            await self.session.flush()
        elif tx.state != PAID:
            raise PaymeError(-31008, *IMPOSSIBLE)
        return {"transaction": str(tx.id), "perform_time": _ms(tx.performed_at), "state": tx.state}

    async def _cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        tx, payment = await self._require(params)
        if tx.state == CREATED:
            tx.state = CANCELLED
            await self._reopen_window(payment)
        elif tx.state == PAID:
            await self._refund_order(payment)
            tx.state = REFUNDED
        else:
            return {"transaction": str(tx.id), "cancel_time": _ms(tx.cancelled_at), "state": tx.state}
        tx.reason, tx.cancelled_at = int(params["reason"]), now_utc()
        await self.session.flush()
        return {"transaction": str(tx.id), "cancel_time": _ms(tx.cancelled_at), "state": tx.state}

    async def _refund_order(self, payment: Payment) -> None:
        """Payme returns the money only if we agree: never after (or while) the goods are being delivered."""
        assert payment.order_id is not None
        delivered = PaymeError(
            -31007, "Buyurtma bajarilgan", "Заказ выполнен, отмена невозможна", "The order has been delivered"
        )
        order = await self.session.get(Order, payment.order_id, populate_existing=True)
        if order is None or order.status not in (OrderStatus.PAID, OrderStatus.FAILED, OrderStatus.REFUND_PENDING):
            raise delivered
        try:
            await self.orders.transition(order, OrderStatus.REFUNDED, "payme", locked_at=None)
        except InvalidState as exc:  # a worker has just started the delivery
            raise delivered from exc
        payment.status = PaymentStatus.REFUNDED

    async def _check(self, params: dict[str, Any]) -> dict[str, Any]:
        tx, _ = await self._require(params)
        return self._times(tx)

    @staticmethod
    def _times(tx: CardTransaction) -> dict[str, Any]:
        return {
            "create_time": _ms(tx.created_at),
            "perform_time": _ms(tx.performed_at),
            "cancel_time": _ms(tx.cancelled_at),
            "transaction": str(tx.id),
            "state": tx.state,
            "reason": tx.reason,
        }

    async def _statement(self, params: dict[str, Any]) -> dict[str, Any]:
        rows = await self.session.execute(
            select(CardTransaction, Payment.public_id)
            .join(Payment, Payment.id == CardTransaction.payment_id)
            .where(
                CardTransaction.provider == self.method,
                CardTransaction.ext_time.between(int(params["from"]), int(params["to"])),
            )
            .order_by(CardTransaction.ext_time)
        )
        return {
            "transactions": [
                {
                    "id": tx.ext_id,
                    "time": tx.ext_time,
                    "amount": tx.amount_tiyin,
                    "account": {PAYME_ACCOUNT_FIELD: public_id},
                    **self._times(tx),
                }
                for tx, public_id in rows.all()
            ]
        }

    async def _fiscal(self, params: dict[str, Any]) -> dict[str, Any]:
        tx = await self._transaction(str(params["id"]))
        if tx is None:
            raise PaymeError(-32001, *NO_TX)
        kind = {"PERFORM": "perform_data", "CANCEL": "cancel_data"}.get(str(params["type"]))
        if kind is None or not isinstance(params["fiscal_data"], dict):
            raise PaymeError(-32602, "Noto'g'ri parametr", "Неверные параметры", "Invalid params", "type")
        tx.raw = {**tx.raw, "fiscal": {**tx.raw.get("fiscal", {}), kind: params["fiscal_data"]}}
        await self.session.flush()
        return {"success": True}
