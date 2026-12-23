import asyncio
from decimal import Decimal as Dc

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.runtime import Runtime, Services, set_runtime
from app.core.db import session_maker
from app.core.enums import OrderStatus as S
from app.core.enums import PaymentMethod as M
from app.core.enums import ProductType
from app.main import create_app
from app.models import Order
from app.providers.fulfillment.mock import MockProvider
from app.providers.ton.chain import IncomingTx
from app.services.checkout_service import CreateOrderRequest
from app.services.settings_service import SettingsService
from app.workers import jobs
from app.workers.runner import SCHEDULES, supervise
from tests.factories import make_user
from tests.helpers import FakeMessenger, FakeStars, fund, plan_id, seed


class ScriptedChain:
    def __init__(self):
        self.txs: list[IncomingTx] = []
        self.asked_after: list[int] = []

    async def get_incoming(self, address, after_lt=0):
        self.asked_after.append(after_lt)
        return [t for t in self.txs if t.lt > after_lt]

    async def get_balance(self, address):
        return Dc(5)


@pytest.fixture
async def rt(session):
    await seed(session)
    await SettingsService(session).set("hot_wallet.address", "UQHot")
    await session.commit()
    r = Runtime(messenger=FakeMessenger(), stars=FakeStars(), mock=MockProvider(), chain=ScriptedChain())
    set_runtime(r)
    yield r
    set_runtime(Runtime())


async def test_ton_watcher_job_confirms_then_fulfillment_job_delivers(session, rt):
    u = await make_user(session, 7)
    svc = Services(session, rt)
    res = await svc.checkout.create_order(
        u, CreateOrderRequest(ProductType.PREMIUM, M.TON, plan_id=await plan_id(session, 3))
    )
    await session.commit()
    rt.chain.txs.append(IncomingTx("a" * 64, 100, res.payment.amount, res.payment.ton_comment, "UQs"))
    await jobs.ton_watcher(rt)
    await jobs.ton_watcher(rt)  # second tick: cursor moved, nothing re-processed
    assert rt.chain.asked_after == [0, 100]
    await jobs.fulfillment(rt)
    async with session_maker()() as s:
        order = await s.scalar(select(Order))
        assert order.status == S.COMPLETED
    assert any("Tayyor" in t for t in rt.messenger.texts(7))
    # low balance alert goes to the owner/log chat once per hour
    await jobs.hot_wallet(rt)
    await jobs.hot_wallet(rt)
    low = [t for _, t in rt.messenger.sent if "Hot wallet balansi past" in t]
    assert len(low) == 1


async def test_stats_job_expirer_reconciliation_heartbeat_reports(session, rt):
    u = await make_user(session, 8)
    await fund(session, u, 100)
    svc = Services(session, rt)
    await svc.checkout.create_order(
        u, CreateOrderRequest(ProductType.PREMIUM, M.BALANCE, plan_id=await plan_id(session, 3))
    )
    await session.commit()
    await jobs.fulfillment(rt)
    await jobs.stats(rt)
    await jobs.expirer(rt)
    await jobs.reconciliation(rt)
    await jobs.heartbeat(rt)
    await jobs.reports(rt)
    from app.core.redis import get_redis

    assert await get_redis().get("worker:heartbeat")
    assert not [t for _, t in rt.messenger.sent if "mos emas" in t]  # ledger reconciles
    async with session_maker()() as s:
        from app.models import DailyStats

        rows = (await s.scalars(select(DailyStats))).all()
        assert len(rows) == 2 and max(r.orders_completed for r in rows) == 1


async def test_supervisor_survives_failing_job_and_alerts(session, rt):
    calls = {"n": 0}

    async def bad(_):
        calls["n"] += 1
        raise RuntimeError("boom")

    from app.workers.runner import Schedule

    stop = asyncio.Event()
    task = asyncio.create_task(supervise(Schedule("bad", bad, 0.001), rt, stop))
    for _ in range(300):
        await asyncio.sleep(0.02)
        if calls["n"] >= 3:
            break
    stop.set()
    await asyncio.wait_for(task, 5)
    assert calls["n"] >= 3
    assert any("3 marta yiqildi" in t for _, t in rt.messenger.sent)
    assert {s.name for s in SCHEDULES} >= {"ton_watcher", "fulfillment", "broadcast", "heartbeat"}


async def test_telegram_webhook_secret_and_dispatch(session, rt, monkeypatch):
    from app.bot.setup import create_dispatcher
    from app.core.config import get_settings
    from tests.fake_telegram import make_bot

    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret")
    get_settings.cache_clear()
    bot, tg = make_bot()
    app = create_app()
    app.state.bot, app.state.dp = bot, create_dispatcher(Runtime(bot=bot, messenger=rt.messenger, stars=rt.stars))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        upd = {"update_id": 1, "message": {"message_id": 1, "date": 1700000000, "chat": {"id": 55, "type": "private"},
               "from": {"id": 55, "is_bot": False, "first_name": "W", "language_code": "uz"}, "text": "/start"}}  # fmt: skip
        assert (await c.post("/tg/webhook", json=upd)).status_code == 401
        assert (
            await c.post("/tg/webhook", json=upd, headers={"X-Telegram-Bot-Api-Secret-Token": "bad"})
        ).status_code == 401
        r = await c.post("/tg/webhook", json=upd, headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"})
        assert r.status_code == 200
    assert "Tilni tanlang" in tg.last_text()
    get_settings.cache_clear()
