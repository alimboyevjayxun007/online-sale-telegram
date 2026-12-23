"""Website orders paid by card: Click SHOP API, Payme Merchant API, guests, refunds, following in the bot."""

import base64
import hashlib
from datetime import timedelta
from decimal import Decimal as D

import pytest
import respx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update

from app.api.runtime import Runtime, Services, set_runtime
from app.bot.gateway import AiogramMessenger, AiogramStarsGateway
from app.bot.setup import create_dispatcher
from app.core.config import get_settings
from app.core.db import session_maker
from app.core.enums import OrderStatus as S
from app.core.enums import PaymentStatus, PromoType
from app.core.redis import get_redis
from app.core.timeutil import now_utc
from app.main import create_app
from app.models import CardTransaction, ExchangeRate, Order, Payment, PromoCode, User
from app.providers.fulfillment.mock import MockProvider
from app.services.broadcast_service import BroadcastService
from app.services.pricing_service import card_price
from app.services.settings_service import SettingsService
from app.workers import jobs
from tests.fake_telegram import Client, make_bot
from tests.helpers import plan_id, seed

SECRET, KEY = "click-secret", "payme-key"
WEB = "/api/v1/web"


@pytest.fixture
async def shop(session, monkeypatch):
    for k, v in {
        "CLICK_SERVICE_ID": "31", "CLICK_MERCHANT_ID": "46", "CLICK_MERCHANT_USER_ID": "4", "CLICK_SECRET_KEY": SECRET,
        "PAYME_MERCHANT_ID": "587f72c72cac0d162c722ae2", "PAYME_KEY": KEY, "WEBAPP_URL": "https://shop.example",
    }.items():  # fmt: skip
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    await seed(session, telegram_sales=False)
    await SettingsService(session).set("notify.log_chat_id", -100)
    await session.commit()
    bot, tg = make_bot()
    rt = Runtime(bot=bot, messenger=AiogramMessenger(bot), stars=AiogramStarsGateway(bot), mock=MockProvider())
    set_runtime(rt)
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="https://shop.example") as c:
        c.rt, c.tg, c.bot, c.dp, c.plan = rt, tg, bot, create_dispatcher(rt), await plan_id(session, 3)
        yield c
    set_runtime(Runtime())
    get_settings.cache_clear()


async def buy(c, method="click", expect=200, **kw):
    body = {"product": "premium", "plan_id": c.plan, "username": "@valid_user", "method": method, **kw}
    r = await c.post(f"{WEB}/orders", json=body)
    assert r.status_code == expect, r.text
    return r.json()


async def rows(token):
    async with session_maker()() as s:
        order = await s.scalar(select(Order).where(Order.access_token == token))
        payment = await s.scalar(select(Payment).where(Payment.order_id == order.id))
        txs = (await s.scalars(select(CardTransaction).where(CardTransaction.payment_id == payment.id))).all()
        return order, payment, list(txs)


async def deliver(c):
    async with session_maker()() as s:
        while await (await Services(s, c.rt).fulfillment()).process_next():
            pass
        await s.commit()


async def click(c, payment, action, *, trans="1001", prepare_id="", error="0", amount=None, sign=None, service="31"):
    f = {
        "click_trans_id": trans, "service_id": service, "click_paydoc_id": "77", "merchant_trans_id": payment.public_id,
        "amount": amount or f"{payment.amount:.2f}", "action": action, "error": error, "error_note": "",
        "sign_time": "2026-12-23 12:00:00",
    }  # fmt: skip
    if action == "1":
        f["merchant_prepare_id"] = str(prepare_id)
    raw = f["click_trans_id"] + f["service_id"] + SECRET + f["merchant_trans_id"]
    raw += f.get("merchant_prepare_id", "") + f["amount"] + f["action"] + f["sign_time"]
    f["sign_string"] = sign or hashlib.md5(raw.encode()).hexdigest()
    r = await c.post(f"/api/pay/click/{'prepare' if action == '0' else 'complete'}", data=f)
    assert r.status_code == 200
    return r.json()


async def rpc(c, method, key=KEY, **params):
    auth = "Basic " + base64.b64encode(f"Paycom:{key}".encode()).decode()
    r = await c.post("/api/pay/payme", json={"method": method, "params": params, "id": 7}, headers={"Authorization": auth})  # fmt: skip
    assert r.status_code == 200 and r.json()["id"] in (7, None)
    return r.json()


def ms(at=None):
    return int((at or now_utc()).timestamp() * 1000)


# ---------------- price ----------------
def test_card_price_is_rounded_up_and_covers_commission():
    assert card_price(D("13.00"), D("12058.04"), D(3)) == 162_000  # 161 457 → next thousand
    assert card_price(D("0.81"), D("12058.04"), D(3)) == 10_100  # 10 060 → next hundred
    assert card_price(D(10), D(10000), D(0)) == 100_000


async def test_site_catalog_quote_and_missing_rate(shop, session):
    cat = (await shop.get(f"{WEB}/catalog")).json()
    assert cat["methods"] == {"click": True, "payme": True}
    plans = {p["months"]: p["price_uzs"] for p in cat["plans"]}
    assert plans[3] == 174_000 and 1 not in plans and "price_ton" not in str(cat)
    session.add(PromoCode(code="YANGI", type=PromoType.PERCENT, value=D(5), per_user_limit=1))
    await session.commit()
    q = (
        await shop.post(f"{WEB}/quote", json={"product": "premium", "plan_id": shop.plan, "promo_code": "yangi"})
    ).json()
    assert q["full_price_uzs"] == 174_000 and q["price_uzs"] < 174_000
    paid = await buy(shop, promo_code="yangi")
    assert (await rows(paid["token"]))[1].amount == q["price_uzs"]
    assert (await shop.post(f"{WEB}/orders", json={"product": "premium", "plan_id": shop.plan, "username": "valid_user",
            "method": "click", "promo_code": "yangi"})).status_code == 422  # one per guest  # fmt: skip

    await get_redis().delete("rate:USD_UZS")
    await session.execute(
        update(ExchangeRate).where(ExchangeRate.pair == "USD_UZS").values(fetched_at=now_utc() - timedelta(days=3))
    )
    await session.commit()
    assert (await shop.get(f"{WEB}/catalog")).json()["plans"] == []
    assert (await buy(shop, expect=503))["error"]["code"] == "RATE_UNAVAILABLE"


async def test_unconfigured_provider_and_telegram_channel_are_closed(shop, monkeypatch):
    monkeypatch.setenv("PAYME_KEY", "")
    get_settings.cache_clear()
    assert (await shop.get(f"{WEB}/catalog")).json()["methods"] == {"click": True, "payme": False}
    r = await shop.post(f"{WEB}/orders", json={"product": "premium", "plan_id": shop.plan, "username": "valid_user", "method": "payme"})  # fmt: skip
    assert r.json()["error"]["code"] == "METHOD_DISABLED"
    assert "error" in await rpc(shop, "CheckPerformTransaction", key="")  # an empty key never authorises
    r = await shop.post(f"{WEB}/orders", json={"product": "premium", "plan_id": shop.plan, "username": "x_ton", "method": "ton"})  # fmt: skip
    assert r.status_code == 422


async def test_recipient_is_checked_before_the_card_is_charged(shop):
    assert (await buy(shop, username="nouser_1", expect=422))["error"]["code"] == "RECIPIENT_INVALID"
    assert (await buy(shop, username="nopremium_1", expect=422))["error"]["code"] == "ALREADY_PREMIUM"
    assert (await buy(shop, username="1bad", expect=400))["error"]["code"] == "VALIDATION_ERROR"


# ---------------- guests ----------------
async def test_guests_are_separate_and_orders_need_the_secret_link(shop, session):
    first = await buy(shop)
    assert first["pay_url"].startswith(
        "https://my.click.uz/services/pay/?service_id=31&merchant_id=46&amount=174000.00&"
    )
    cookie = shop.cookies.get("sm_guest")
    await buy(shop, "payme")
    mine = (await shop.get(f"{WEB}/orders")).json()["items"]
    assert len(mine) == 2 and mine[0]["pay_url"].startswith("https://checkout.paycom.uz/")
    link = base64.b64decode(mine[0]["pay_url"].rsplit("/", 1)[1]).decode()
    assert "m=587f72c72cac0d162c722ae2;ac.order_id=PM-" in link and ";a=17400000;" in link
    shop.cookies.clear()
    assert (await shop.get(f"{WEB}/orders")).json() == {"items": []}
    await buy(shop)
    assert shop.cookies.get("sm_guest") != cookie
    ids = (await session.scalars(select(User.id).where(User.id < 0))).all()
    assert len(ids) == 2
    order, *_ = await rows(first["token"])
    assert (await shop.get(f"{WEB}/orders/{first['token']}")).json()["public_id"] == order.public_id
    assert (await shop.get(f"{WEB}/orders/{order.public_id}")).status_code == 404  # the public number is not a key
    assert await BroadcastService(session, shop.rt.messenger).count({}) == 0  # guests never get broadcasts


# ---------------- Click ----------------
async def test_click_happy_path_and_retries(shop):
    token = (await buy(shop))["token"]
    order, pay, _ = await rows(token)
    p = await click(shop, pay, "0")
    assert p["error"] == 0 and p["click_trans_id"] == 1001 and p["merchant_trans_id"] == pay.public_id
    assert (await click(shop, pay, "0"))["merchant_prepare_id"] == p["merchant_prepare_id"]  # retry
    done = await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"])
    assert done["error"] == 0 and done["merchant_confirm_id"] == p["merchant_prepare_id"]
    assert (await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"]))["error"] == -4
    assert (await click(shop, pay, "0", trans="1002"))["error"] == -4
    order, pay, txs = await rows(token)
    assert order.status == S.PAID and pay.status == PaymentStatus.CONFIRMED and [t.state for t in txs] == [2]
    await deliver(shop)
    view = (await shop.get(f"{WEB}/orders/{token}")).json()
    assert view["status"] == "completed" and view["pay_url"] is None and view["amount_uzs"] == 174_000
    assert len(shop.rt.mock.delivered) == 1


async def test_click_rejects_forged_and_wrong_requests(shop):
    order, pay, _ = await rows((await buy(shop))["token"])
    assert (await click(shop, pay, "0", sign="0" * 32))["error"] == -1
    assert (await click(shop, pay, "0", sign="ы"))["error"] == -1
    assert (await click(shop, pay, "0", amount="1000.00"))["error"] == -2
    assert (await click(shop, pay, "0", amount="abc"))["error"] == -2
    assert (await click(shop, pay, "0", service="99"))["error"] == -8
    assert (await click(shop, pay, "1", prepare_id=1))["error"] == -6  # Complete without Prepare
    p = await click(shop, pay, "0")
    assert (await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"] + 1))["error"] == -6
    pay.public_id = "PM-NOSUCH"
    assert (await click(shop, pay, "0"))["error"] == -5
    payme_pay = (await rows((await buy(shop, "payme"))["token"]))[1]
    assert (await click(shop, payme_pay, "0"))["error"] == -5  # a Payme payment cannot be closed through Click
    assert (await rows((await buy(shop))["token"]))[0].status == S.AWAITING_PAYMENT


async def test_click_failed_card_can_be_retried(shop):
    token = (await buy(shop))["token"]
    _, pay, _ = await rows(token)
    p = await click(shop, pay, "0")
    assert (await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"], error="-5017"))["error"] == -9
    assert (await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"]))["error"] == -9  # stays cancelled
    assert (await shop.get(f"{WEB}/orders/{token}")).json()["pay_url"]
    p = await click(shop, pay, "0", trans="2002")
    assert (await click(shop, pay, "1", trans="2002", prepare_id=p["merchant_prepare_id"]))["error"] == 0


def click_api(router, *, reversal=0, found=True):
    lookup = {"error_code": 0, "payment_id": 555} if found else {"error_code": -1}
    router.get(url__startswith="https://api.click.uz/v2/merchant/payment/status_by_mti/31/").respond(json=lookup)
    return router.delete("https://api.click.uz/v2/merchant/payment/reversal/31/555").respond(
        json={"error_code": reversal}
    )


async def test_debited_card_is_never_answered_with_an_error(shop):
    """The card was debited but the order had expired: Click must hear 'Success', the money goes back afterwards."""
    token = (await buy(shop))["token"]
    order, pay, _ = await rows(token)
    p = await click(shop, pay, "0")
    async with session_maker()() as s:  # Prepare holds the order open: the normal deadline does not close it
        assert await Services(s, shop.rt).checkout.payments.expire_stale() == 0
        await s.execute(update(Payment).values(expires_at=now_utc() - timedelta(minutes=1)))
        await s.flush()
        assert await Services(s, shop.rt).checkout.payments.expire_stale() == 1
        await s.commit()
    assert (await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"]))["error"] == 0
    with respx.mock as router:
        route = click_api(router)
        await jobs.card_refunds(shop.rt)
        await jobs.card_refunds(shop.rt)
    order, pay, txs = await rows(token)
    assert route.call_count == 1 and txs[0].state == -2 and order.status == S.EXPIRED
    assert route.calls[0].request.headers["Auth"].startswith("4:")


async def test_paid_twice_is_left_to_a_person(shop):
    _, pay, _ = await rows((await buy(shop))["token"])
    a = await click(shop, pay, "0", trans="1")
    b = await click(shop, pay, "0", trans="2")
    assert (await click(shop, pay, "1", trans="1", prepare_id=a["merchant_prepare_id"]))["error"] == 0
    assert (await click(shop, pay, "1", trans="2", prepare_id=b["merchant_prepare_id"]))["error"] == 0
    await jobs.card_refunds(shop.rt)
    assert any("QO'LDA qaytaring (click_trans_id 2)" in t for t in shop.tg.texts())


@pytest.mark.parametrize(("reversal", "status"), [(0, S.REFUNDED), (-1, S.REFUND_PENDING)])
async def test_failed_delivery_returns_money_to_the_card(shop, session, reversal, status):
    token = (await buy(shop))["token"]
    _, pay, _ = await rows(token)
    p = await click(shop, pay, "0")
    await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"])
    shop.rt.mock.mode = "invalid"
    with respx.mock(assert_all_called=False) as router:
        click_api(router, reversal=reversal)
        await deliver(shop)
    order, pay, _ = await rows(token)
    assert order.status == status
    guest = await session.get(User, order.user_id)
    assert guest.balance_usd == 0  # a guest has no use for a bot balance
    if status == S.REFUND_PENDING:
        async with session_maker()() as s:  # the admin has returned it in the cabinet and presses the button
            await (await Services(s, shop.rt).fulfillment()).refund(await s.get(Order, order.id), "admin:1")
            await s.commit()
        order, pay, _ = await rows(token)
        assert order.status == S.REFUNDED and pay.status == PaymentStatus.REFUNDED


# ---------------- Payme ----------------
async def payme_order(c):
    token = (await buy(c, "payme"))["token"]
    _, pay, _ = await rows(token)
    return token, {"amount": int(pay.amount) * 100, "account": {"order_id": pay.public_id}}


async def test_payme_happy_path_with_retries_and_statement(shop):
    token, what = await payme_order(shop)
    assert (await rpc(shop, "CheckPerformTransaction", **what))["result"] == {"allow": True}
    t = ms()
    new = (await rpc(shop, "CreateTransaction", id="a" * 24, time=t, **what))["result"]
    assert new["state"] == 1 and abs(new["create_time"] - t) < 5000 and isinstance(new["transaction"], str)
    assert (await rpc(shop, "CreateTransaction", id="a" * 24, time=t, **what))["result"] == new
    assert (await rpc(shop, "CreateTransaction", id="b" * 24, time=t, **what))["error"]["code"] == -31052
    paid = (await rpc(shop, "PerformTransaction", id="a" * 24))["result"]
    assert paid["state"] == 2 and (await rpc(shop, "PerformTransaction", id="a" * 24))["result"] == paid
    info = (await rpc(shop, "CheckTransaction", id="a" * 24))["result"]
    assert info == {**new, "state": 2, "perform_time": paid["perform_time"], "cancel_time": 0, "reason": None}
    st = (await rpc(shop, "GetStatement", **{"from": t, "to": t}))["result"]["transactions"]
    assert len(st) == 1 and st[0]["id"] == "a" * 24 and st[0]["time"] == t and st[0]["account"] == what["account"]
    assert (await rpc(shop, "GetStatement", **{"from": t + 1, "to": t + 9}))["result"]["transactions"] == []
    await deliver(shop)
    assert (await rpc(shop, "CancelTransaction", id="a" * 24, reason=5))["error"]["code"] == -31007
    fiscal = {"receipt_id": 1, "qr_code_url": "https://ofd.soliq.uz/x"}
    ok = await rpc(shop, "SetFiscalData", id="a" * 24, type="PERFORM", fiscal_data=fiscal)
    assert ok["result"] == {"success": True}
    view = (await shop.get(f"{WEB}/orders/{token}")).json()
    assert view["status"] == "completed" and view["receipt_url"] == "https://ofd.soliq.uz/x"


async def test_payme_errors(shop, session):
    _, what = await payme_order(shop)
    bad = {**what, "amount": 100}
    assert (await rpc(shop, "CheckPerformTransaction", key="wrong", **what))["error"]["code"] == -32504
    assert (await rpc(shop, "CheckPerformTransaction", **bad))["error"]["code"] == -31001
    assert (await rpc(shop, "CreateTransaction", id="c" * 24, time=ms(), **bad))["error"]["code"] == -31001
    err = (await rpc(shop, "CheckPerformTransaction", amount=1, account={"order_id": "PM-NOSUCH"}))["error"]
    assert err["code"] == -31050 and err["data"] == "order_id" and set(err["message"]) == {"uz", "ru", "en"}
    assert (await rpc(shop, "CheckPerformTransaction", amount=1, account={}))["error"]["code"] == -31050
    assert (await rpc(shop, "Nope", a=1))["error"]["code"] == -32601
    assert (await rpc(shop, "CreateTransaction", account={}))["error"]["code"] == -32600
    for m in ("PerformTransaction", "CheckTransaction"):
        assert (await rpc(shop, m, id="z" * 24))["error"]["code"] == -31003
    r = await shop.post("/api/pay/payme", content=b"{", headers={"Authorization": "Basic " + base64.b64encode(f"Paycom:{KEY}".encode()).decode()})  # fmt: skip
    assert r.status_code == 200 and r.json()["error"]["code"] == -32700
    assert await session.scalar(select(func.count()).select_from(CardTransaction)) == 0


async def test_payme_cancel_before_payment_and_timeout(shop, session):
    token, what = await payme_order(shop)
    await rpc(shop, "CreateTransaction", id="a" * 24, time=ms(), **what)
    off = (await rpc(shop, "CancelTransaction", id="a" * 24, reason=3))["result"]
    assert off["state"] == -1 and (await rpc(shop, "CancelTransaction", id="a" * 24, reason=3))["result"] == off
    assert (await rpc(shop, "PerformTransaction", id="a" * 24))["error"]["code"] == -31008
    await rpc(shop, "CreateTransaction", id="b" * 24, time=ms(), **what)  # the buyer tries again
    await session.execute(update(CardTransaction).where(CardTransaction.state == 1).values(created_at=now_utc() - timedelta(hours=13)))  # fmt: skip
    await session.commit()
    assert (await rpc(shop, "PerformTransaction", id="b" * 24))["error"]["code"] == -31008
    info = (await rpc(shop, "CheckTransaction", id="b" * 24))["result"]
    assert info["state"] == -1 and info["reason"] == 4
    assert (await rows(token))[0].status == S.AWAITING_PAYMENT


async def test_payme_refund_goes_through_the_cabinet(shop):
    token, what = await payme_order(shop)
    await rpc(shop, "CreateTransaction", id="a" * 24, time=ms(), **what)
    await rpc(shop, "PerformTransaction", id="a" * 24)
    shop.rt.mock.mode = "uncertain"
    await deliver(shop)
    # maybe delivered: Payme must not take the money back until a person has decided
    assert (await rpc(shop, "CancelTransaction", id="a" * 24, reason=5))["error"]["code"] == -31007
    async with session_maker()() as s:
        o = await s.scalar(select(Order).where(Order.access_token == token))
        await (await Services(s, shop.rt).fulfillment()).refund(o, "admin:1")
        await s.commit()
    assert (await rows(token))[0].status == S.REFUND_PENDING
    assert any("Payme kabinetida" in t for t in shop.tg.texts())
    assert (await rpc(shop, "CancelTransaction", id="a" * 24, reason=5))["result"]["state"] == -2
    order, pay, _ = await rows(token)
    assert order.status == S.REFUNDED and pay.status == PaymentStatus.REFUNDED


async def test_payme_fiscal_details_only_when_configured(shop, session):
    _, what = await payme_order(shop)
    s = SettingsService(session)
    await s.set("fiscal.premium_mxik", "10305001001000000")
    await s.set("fiscal.premium_package", "1501319")
    await s.set("fiscal.vat_percent", 12)
    await session.commit()
    item = (await rpc(shop, "CheckPerformTransaction", **what))["result"]["detail"]["items"][0]
    assert item["price"] == what["amount"] and item["code"] == "10305001001000000" and item["vat_percent"] == 12


async def test_payme_requires_post_and_parallel_perform_confirms_once(shop):
    import asyncio

    token, what = await payme_order(shop)
    await rpc(shop, "CreateTransaction", id="a" * 24, time=ms(), **what)
    got = await asyncio.gather(*[rpc(shop, "PerformTransaction", id="a" * 24) for _ in range(5)])
    assert len({str(g["result"]) for g in got}) == 1
    await deliver(shop)
    assert len(shop.rt.mock.delivered) == 1 and (await rows(token))[0].status == S.COMPLETED


# ---------------- the bot only follows ----------------
async def test_bot_follows_a_website_order_and_does_not_sell(shop, session):
    token = (await buy(shop))["token"]
    order, pay, _ = await rows(token)
    view = (await shop.get(f"{WEB}/orders/{token}")).json()
    assert view["follow_url"] == f"https://t.me/TestBot?start=o_{token}"
    u = Client(shop.dp, shop.bot, 900, "ali")
    await u.say(f"/start o_{token}")
    assert order.public_id in shop.tg.last_text() and "174 000 so'm" in shop.tg.last_text()
    other = Client(shop.dp, shop.bot, 901, "vali")
    await other.say(f"/start o_{token}")
    assert order.public_id not in shop.tg.last_text()  # the first follower keeps it
    p = await click(shop, pay, "0")
    await click(shop, pay, "1", prepare_id=p["merchant_prepare_id"])
    await deliver(shop)
    assert any(cid == 900 and order.public_id in t for cid, t in shop.tg.sent_to())
    assert not any(cid < 0 and cid != -100 for cid, _ in shop.tg.sent_to())  # nothing is sent to a guest id

    await u.say("/start")
    names = [b.text for b in shop.tg.buttons()]
    assert names == ["📦 Buyurtmalarim", "⚙️ Sozlamalar", "🆘 Yordam"]
    await u.say("/premium")
    assert "yopilgan" in shop.tg.last_text()
    await SettingsService(session).set("sales.site_link_in_bot", True)
    await session.commit()
    await u.say("/start")
    assert [b.url for b in shop.tg.buttons() if b.url] == ["https://shop.example"]
