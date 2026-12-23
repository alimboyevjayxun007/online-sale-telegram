"""Regressions for the ways real money could be lost: rates, Fragment, on-chain transfers, bot gifts, checkout."""

import base64
import json
import time
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import GetMe
from sqlalchemy import select, update
from ton_core import Cell, ContractState, begin_cell
from tonutils.types import ContractInfo

from app.api.runtime import Runtime, Services
from app.core.config import Settings, get_settings
from app.core.enums import OrderStatus, PaymentMethod, ProductType, ProviderCode, RecipientType
from app.core.errors import (
    AlreadyPremium,
    ProviderUnavailable,
    ProviderUncertain,
    RateUnavailable,
    RecipientInvalid,
)
from app.core.redis import get_redis
from app.core.timeutil import now_utc
from app.models import ExchangeRate, Order, PremiumPlan
from app.providers.fulfillment import fragment as fragment_module
from app.providers.fulfillment.bot_stars import BotStarsProvider
from app.providers.fulfillment.fragment import FragmentDirectProvider, FragmentWebClient
from app.providers.fulfillment.mock import MockProvider
from app.providers.rates.sources import CbuRates, CoinGeckoRates, TonApiRates
from app.providers.ton import wallet as wallet_module
from app.providers.ton.wallet import SentTransfer, TonUtilsSigner, decode_payload, generate_wallet_file
from app.services.admin_service import AdminService
from app.services.catalog_service import CatalogService
from app.services.checkout_service import CreateOrderRequest
from tests.factories import make_user
from tests.helpers import Env, fund, plan_id, seed

RAW_FRAGMENT = "0:" + "ab" * 32


# ---------------- rates ----------------
@respx.mock
async def test_rate_sources_accept_real_json_numbers():
    respx.get("https://tonapi.io/v2/rates").respond(
        text='{"rates":{"TON":{"prices":{"USD":0.7237979160214593},"diff_24h":{"USD":"+1.59%"}}}}'
    )
    respx.get("https://api.coingecko.com/api/v3/simple/price").respond(text='{"the-open-network":{"usd":0.7238}}')
    respx.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/USD/").respond(text='[{"Rate":"12058.04"}]')
    assert await TonApiRates().fetch("TON_USD") == D("0.7237979160214593")
    assert await CoinGeckoRates().fetch("TON_USD") == D("0.7238")
    assert await CbuRates().fetch("USD_UZS") == D("12058.04")


async def test_no_fresh_rate_means_no_sale(session):
    env = Env(session)
    session.add(PremiumPlan(months=3, price_stars=1100))
    await session.flush()
    plan = await session.scalar(select(PremiumPlan))
    with pytest.raises(RateUnavailable):  # a brand-new install must not guess
        await env.pricing.quote_premium(plan)
    assert (await CatalogService(session, env.settings, env.pricing, env.rates).catalog())["star_packages"] == []

    await env.rates.set_rate("TON_USD", D("0.72"), "t")
    assert (await env.pricing.quote_premium(plan)).price_ton > 16
    await get_redis().delete("rate:TON_USD")
    await session.flush()
    await session.execute(update(ExchangeRate).values(fetched_at=now_utc() - timedelta(hours=2)))
    with pytest.raises(RateUnavailable):  # stale
        await env.rates.ton_usd()
    assert await env.rates.last_ton_usd() == D("0.72")  # still fine for bookkeeping


# ---------------- Fragment against a mocked website ----------------
PREMIUM_HTML = """<script>{"apiUrl":"\\/api?hash=%s","logged_in":%s}</script>
<input type="radio" class="radio" name="months" value="12" checked><div class="tm-value icon-before icon-ton">40</div>
<div class="tm-radio-desc">&#036;28.99</div>
<input type="radio" class="radio" name="months" value="3"><div class="tm-radio-desc">&#036;11.99</div>"""
STARS_HTML = """<script>{"apiUrl":"\\/api?hash=%s","logged_in":%s}</script>
<input type="radio" class="radio" name="stars" value="50"><div class="tm-value icon-before icon-usd">0.75</div>
<input type="radio" class="radio" name="stars" value="1000"><div class="tm-value icon-before icon-usd">15</div>"""


def b64url(cell: Cell) -> str:
    return base64.urlsafe_b64encode(cell.to_boc()).decode().rstrip("=")


class Site:
    """Behaves like fragment.com: the API hash only works for the session that loaded the page."""

    def __init__(self, router, **answers):
        self.answers, self.calls, self.loads, self.hashes = answers, [], [], {}
        self.logged_in = True
        router.get("https://fragment.com/premium/gift").mock(side_effect=self.page)
        router.get("https://fragment.com/stars/buy").mock(side_effect=self.page)
        router.post(url__startswith="https://fragment.com/api").mock(side_effect=self.api)

    def page(self, request):
        self.loads.append(request.url.path)
        ssid = self.ssid(request) if "new" in self.ssid(request) else f"new{len(self.loads)}"
        self.hashes[f"{len(self.loads):04x}"] = ssid
        html = PREMIUM_HTML if "premium" in request.url.path else STARS_HTML
        body = html % (f"{len(self.loads):04x}", "true" if self.logged_in else "false")
        return httpx.Response(200, text=body, headers={"Set-Cookie": f"stel_ssid={ssid}; Path=/"})

    @staticmethod
    def ssid(request):
        values = [c.split("=")[1] for c in request.headers.get("Cookie", "").split("; ") if c.startswith("stel_ssid=")]
        assert len(values) <= 1, "duplicate session cookie"
        return values[0] if values else ""

    def api(self, request):
        form = {k: v[0] for k, v in parse_qs(request.content.decode(), keep_blank_values=True).items()}
        ok = self.hashes.get(request.url.params["hash"], "?") == self.ssid(request)
        if not ok:
            return httpx.Response(200, json={"error": "Bad request"})
        self.calls.append(form)
        answer = self.answers.get(form["method"], DEFAULT[form["method"]])
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json=answer)

    def methods(self):
        return [c["method"] for c in self.calls]


DEFAULT = {
    "searchPremiumGiftRecipient": {"ok": True, "found": {"recipient": "RCP1", "name": "Ali"}},
    "searchStarsRecipient": {"ok": True, "found": {"recipient": "RCP2", "name": "Ali"}},
    "updatePremiumState": {"mode": "done", "need_update": False},
    "updateStarsBuyState": {"mode": "done", "need_update": False},
    "initGiftPremiumRequest": {"req_id": "REQ9"},
    "initBuyStarsRequest": {"req_id": "REQ8"},
    "getGiftPremiumLink": {
        "ok": True,
        "transaction": {"messages": [{"address": "EQFragment", "amount": "16570000000", "payload": "te6cc"}]},
        "confirm_method": "confirmReq",
        "confirm_params": {"id": "REQ9"},
    },
    "getBuyStarsLink": {"ok": True, "transaction": {"messages": [{"address": "EQF", "amount": 1036500000}]}},
    "confirmReq": {"ok": True},
}


class RecordingSigner:
    address = "UQHot"

    def __init__(self, error=None):
        self.sent, self.error = [], error

    def account_info(self):
        return {"address": "0:hot", "chain": "-239", "publicKey": "pk", "walletStateInit": "si"}

    async def send(self, to, amount_nano, comment=None, body_b64=None, valid_until=None):
        if self.error:
            raise self.error
        self.sent.append((to, amount_nano, body_b64, valid_until))
        return SentTransfer("cd" * 32, "BOC")


def frag_order(product=ProductType.PREMIUM):
    premium = product == ProductType.PREMIUM
    return Order(
        public_id="PR-X",
        user_id=1,
        product_type=product,
        plan_months=3 if premium else None,
        stars_amount=None if premium else 50,
        recipient_username="durov_x",
        payment_method=PaymentMethod.TON,
    )


@respx.mock
async def test_fragment_full_purchase_in_one_session():
    site = Site(respx)
    signer = RecordingSigner()
    p = FragmentDirectProvider(FragmentWebClient({"stel_token": "x", "stel_ssid": "from-admin"}), signer)
    assert (await p.resolve_recipient("@durov_x")).name == "Ali"
    res = await p.deliver(frag_order())
    assert (res.cost_amount, res.cost_currency, res.provider_ref, res.warning) == (D("16.57"), "TON", "cd" * 32, None)
    assert signer.sent == [("EQFragment", 16_570_000_000, "te6cc", None)]
    assert site.loads == ["/premium/gift"]  # the page (and its hash) is loaded once, not on every call
    assert site.methods()[1:] == [
        "searchPremiumGiftRecipient",
        "updatePremiumState",
        "initGiftPremiumRequest",
        "getGiftPremiumLink",
        "confirmReq",
        "updatePremiumState",
    ]
    confirm = site.calls[-2]
    assert confirm["id"] == "REQ9" and confirm["boc"] == "BOC"
    assert json.loads(confirm["account"])["walletStateInit"] == "si"
    assert (await p.deliver(frag_order(ProductType.STARS))).cost_amount == D("1.0365")


@respx.mock
async def test_fragment_stale_hash_is_refreshed_once():
    site = Site(respx)
    client = FragmentWebClient({})
    client._hashes["/premium/gift"] = "dead"
    assert (await client.search_recipient("durov_x", "premium"))["recipient"] == "RCP1"
    assert site.loads == ["/premium/gift"]


@respx.mock
@pytest.mark.parametrize(
    ("method", "answer", "expected"),
    [
        ("searchPremiumGiftRecipient", {"error": "No Telegram users found."}, RecipientInvalid),
        ("searchPremiumGiftRecipient", {"error": "Please enter a username assigned to a user."}, RecipientInvalid),
        (
            "searchPremiumGiftRecipient",
            {"error": "This account is already subscribed to Telegram Premium."},
            AlreadyPremium,
        ),
        # none of these say anything about the recipient: retry later instead of refunding
        ("searchPremiumGiftRecipient", {"error": "Access denied"}, ProviderUnavailable),
        ("searchPremiumGiftRecipient", {"error": "server error"}, ProviderUnavailable),
        ("searchPremiumGiftRecipient", httpx.ConnectTimeout("t"), ProviderUnavailable),
        ("initGiftPremiumRequest", {"need_ton": True}, ProviderUnavailable),
        ("getGiftPremiumLink", {"need_verify": True}, ProviderUnavailable),
        ("getGiftPremiumLink", {"transaction": {"messages": [{}, {}]}}, ProviderUnavailable),
        ("getGiftPremiumLink", {"transaction": {"messages": [{"address": "EQ"}]}}, ProviderUnavailable),
    ],
)
async def test_fragment_errors_before_payment(method, answer, expected):
    Site(respx, **{method: answer})
    signer = RecordingSigner()
    with pytest.raises(expected):
        await FragmentDirectProvider(FragmentWebClient({}), signer).deliver(frag_order())
    assert signer.sent == []


@respx.mock
async def test_fragment_send_errors_and_missing_confirmation(monkeypatch):
    monkeypatch.setattr(fragment_module, "CONFIRM_TIMEOUT", 0.05)
    monkeypatch.setattr(fragment_module, "CONFIRM_POLL", 0.01)
    Site(respx, updatePremiumState={"mode": "processing", "need_update": True})
    for error, expected in (
        (RuntimeError("?"), ProviderUncertain),
        (ProviderUnavailable("not sent"), ProviderUnavailable),
        (ProviderUncertain("?"), ProviderUncertain),
    ):
        with pytest.raises(expected):
            await FragmentDirectProvider(FragmentWebClient({}), RecordingSigner(error)).deliver(frag_order())
    res = await FragmentDirectProvider(FragmentWebClient({}), RecordingSigner()).deliver(frag_order())
    assert res.warning  # paid on chain, admin is asked to have a look
    assert await FragmentDirectProvider(None, None).is_available() is False


@respx.mock
async def test_fragment_session_check():
    site = Site(respx)
    p = FragmentDirectProvider(FragmentWebClient({}), RecordingSigner())
    await p.check_session()
    site.logged_in = False
    with pytest.raises(ProviderUnavailable):
        await p.check_session()


@respx.mock
async def test_live_usd_prices_replace_costs_but_not_with_nonsense(session):
    await seed(session)
    env = Env(session)
    Site(respx)
    provider = FragmentDirectProvider(None, None)  # public pages: works without cookies
    prices = await provider.get_prices()
    assert prices.premium_usd == {12: D("28.99"), 3: D("11.99")} and prices.star_unit_usd == D("0.015")
    admin = AdminService(session, env.settings)
    assert await admin.refresh_provider_prices([provider]) == 3
    plan = await session.get(PremiumPlan, await plan_id(session, 3))
    assert plan.cost_ton is None  # a TON cost would go stale as soon as the coin price moves

    class Broken(FragmentDirectProvider):
        async def get_prices(self):
            prices.premium_usd, prices.star_unit_usd = {3: D("1.99")}, D("0.0001")
            return prices

    assert await admin.refresh_provider_prices([Broken(None, None)]) == 0
    assert (await env.settings.get("pricing.fallback_cost_usd"))["3"] == "11.99"


# ---------------- hot wallet ----------------
def test_fragment_payload_is_unpadded_base64url():
    for text in ("a", "ab", "abc", "Telegram Premium for 3 months \n\nRef#aZ9"):
        cell = begin_cell().store_uint(0, 32).store_snake_string(text).end_cell()
        assert decode_payload(b64url(cell)).hash == cell.hash


class FakeNode:
    """Chain state behind the signer; ``lands`` decides what happens to a broadcast message."""

    def __init__(self, lands=True, seqno=7, balance=100 * 10**9):
        self.lands, self.seqno_value, self.balance = lands, seqno, balance
        self.broadcast, self.broadcast_error = [], None

    async def get_info(self, address):
        return ContractInfo(balance=self.balance, state=ContractState.ACTIVE, last_transaction_lt=500)

    async def seqno(self):
        return self.seqno_value

    async def send_message(self, boc):
        self.broadcast.append(boc)
        if self.lands:
            self.seqno_value += 1
        if self.broadcast_error:
            raise self.broadcast_error

    async def find_outgoing(self, address, destination, amount_nano, after_lt):
        assert after_lt == 500 and destination == RAW_FRAGMENT
        return "ef" * 32 if self.lands is True and self.broadcast else None


@pytest.fixture
def make_signer(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet

    monkeypatch.setenv("ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("HOT_WALLET_MNEMONIC_FILE", str(tmp_path / "w.enc"))
    get_settings.cache_clear()
    generate_wallet_file()
    monkeypatch.setattr(wallet_module, "LANDING_POLL", 0.01)

    async def noop(*a, **k):
        return None

    def make(node):
        s = TonUtilsSigner()
        for name in ("connect", "close"):
            monkeypatch.setattr(s.client, name, noop)
        monkeypatch.setattr(s.client, "get_info", node.get_info)
        monkeypatch.setattr(s.client, "send_message", node.send_message)
        monkeypatch.setattr(s.wallet, "seqno", node.seqno)
        s.chain = node
        return s

    yield make
    get_settings.cache_clear()


async def test_transfer_returns_only_after_landing(make_signer):
    node = FakeNode()
    payload = b64url(begin_cell().store_uint(0, 32).store_snake_string("Ref#1").end_cell())
    signer = make_signer(node)
    sent = await signer.send(RAW_FRAGMENT, 10**9, body_b64=payload)
    assert sent.tx_hash == "ef" * 32 and sent.boc and len(node.broadcast) == 1
    info = signer.account_info()
    assert info["address"].startswith("0:") and info["chain"] == "-239" and len(info["publicKey"]) == 64
    assert Cell.one_from_boc(info["walletStateInit"])
    node.broadcast_error = TimeoutError()  # the answer was lost, but the chain shows the transfer
    assert (await signer.send(RAW_FRAGMENT, 10**9)).tx_hash == "ef" * 32


async def test_transfer_that_never_lands(make_signer, monkeypatch):
    monkeypatch.setattr(wallet_module, "MESSAGE_TTL", 6)
    monkeypatch.setattr(wallet_module, "LANDING_GRACE", -5.9)
    with pytest.raises(ProviderUnavailable, match="expired"):  # seqno unchanged: provably not executed
        await make_signer(FakeNode(lands=False)).send(RAW_FRAGMENT, 10**9)
    with pytest.raises(ProviderUncertain):  # seqno moved, but our transfer is nowhere to be seen
        await make_signer(FakeNode(lands="other")).send(RAW_FRAGMENT, 10**9)


async def test_transfer_refused_before_broadcast(make_signer):
    node = FakeNode(balance=10**9)
    with pytest.raises(ProviderUnavailable, match="balance too low"):
        await make_signer(node).send(RAW_FRAGMENT, 10**9)
    with pytest.raises(ProviderUnavailable, match="expired"):
        await make_signer(node).send(RAW_FRAGMENT, 10**8, valid_until=int(time.time()) - 1)
    with pytest.raises(ProviderUnavailable, match="bad transfer data"):
        await make_signer(node).send(RAW_FRAGMENT, 10**8, body_b64="garbage")
    assert node.broadcast == []


@respx.mock
async def test_find_outgoing_ignores_older_identical_transfer():
    def tx(lt, value, dest=RAW_FRAGMENT):
        return {"hash": f"h{lt}", "lt": lt, "out_msgs": [{"destination": {"address": dest}, "value": value}]}

    respx.get(url__regex=r"https://tonapi.io/v2/blockchain/accounts/.*/transactions").respond(
        json={"transactions": [tx(30, 5), tx(20, 7, "0:other"), tx(10, 7)]}
    )
    chain = wallet_module.TonApiChain()
    assert await chain.find_outgoing("0:me", RAW_FRAGMENT, 7, 9) == "h10"
    assert await chain.find_outgoing("0:me", RAW_FRAGMENT, 7, 10) is None


# ---------------- bot gifts ----------------
@pytest.mark.parametrize(
    ("error", "gifts", "status"),
    [
        (TelegramNetworkError(GetMe(), "Request timeout error"), 1, OrderStatus.NEEDS_REVIEW),
        (TelegramBadRequest(GetMe(), "Bad Request: BALANCE_TOO_LOW"), 1, OrderStatus.PAID),
        (TelegramBadRequest(GetMe(), "Bad Request: USER_NOT_FOUND"), 1, OrderStatus.REFUNDED),
    ],
)
async def test_bot_gift_is_never_sent_twice(session, error, gifts, status):
    await seed(session)
    env = Env(session)
    calls = []

    class Gateway:
        async def star_balance(self):
            return 9999

        async def gift_premium(self, *args):
            calls.append(args)
            raise error

    user = await make_user(session, 7)
    req = CreateOrderRequest(ProductType.PREMIUM, PaymentMethod.STARS, plan_id=await plan_id(session, 3))
    r = await env.checkout.create_order(user, req)
    await env.checkout.payments.handle_successful_stars_payment(r.payment.public_id, 7, "c", 1100)
    f = env.fulfillment({ProviderCode.BOT_STARS: BotStarsProvider(Gateway())})
    await f.process_next()
    await session.refresh(r.order)
    assert len(calls) == gifts and r.order.status == status
    if status == OrderStatus.NEEDS_REVIEW:
        assert await f.process_next() is False


async def test_unknown_provider_crash_goes_to_review_and_admin_hears_about_outages(session):
    await seed(session)
    env = Env(session)
    await env.settings.set("notify.log_chat_id", -100)
    user = await make_user(session, 5, username="valid_user")
    await fund(session, user, 100)

    class Crashing(MockProvider):
        async def deliver(self, order):
            raise KeyError("surprise")

    async def order():
        req = CreateOrderRequest(ProductType.PREMIUM, PaymentMethod.BALANCE, plan_id=await plan_id(session, 3))
        return (await env.checkout.create_order(user, req)).order

    first = await order()
    await env.fulfillment({ProviderCode.MOCK: Crashing()}).process_next()
    await session.refresh(first)
    assert first.status == OrderStatus.NEEDS_REVIEW
    second = await order()
    await env.fulfillment({ProviderCode.MOCK: MockProvider("unavailable")}).process_next()
    await session.refresh(second)
    assert second.status == OrderStatus.PAID
    assert any("mock down" in t and second.public_id in t for t in env.messenger.texts())


# ---------------- before taking money ----------------
async def test_recipient_is_checked_before_payment(session):
    await seed(session)
    svc = Services(session, Runtime(mock=MockProvider()))
    user = await make_user(session, 5, username="nopremium_user")
    pid = await plan_id(session, 3)

    def req(method=PaymentMethod.TON, product=ProductType.PREMIUM, username=None):
        kind = RecipientType.OTHER if username else RecipientType.SELF
        return CreateOrderRequest(product, method, plan_id=pid, recipient_type=kind, recipient_username=username)

    with pytest.raises(AlreadyPremium):
        await svc.check_recipient(user, req())
    with pytest.raises(RecipientInvalid):
        await svc.check_recipient(user, req(username="nouser_abc"))
    await svc.check_recipient(user, req(PaymentMethod.STARS))  # gifted by the bot itself
    await svc.check_recipient(user, req(username="good_user"))
    down = Services(session, Runtime(mock=MockProvider("down")))
    await down.check_recipient(user, req(username="good_user"))  # cannot check: do not block the sale


# ---------------- configuration ----------------
@pytest.mark.parametrize("path", [".env.example", "../deploy/env/backend.env.example"])
def test_example_env_files_load(path, monkeypatch):
    monkeypatch.delenv("BOT_TOKEN")
    s = Settings(_env_file=path)
    assert s.log_chat_id is None and "BOT_TOKEN" in s.validate_for_production()


def test_set_webhook_command_reaches_telegram(monkeypatch):
    from typer.testing import CliRunner

    from app import cli
    from app.bot import setup

    done = []

    class Bot:
        class session:  # noqa: N801
            @staticmethod
            async def close():
                done.append("close")

        async def get_webhook_info(self):
            return SimpleNamespace(url="https://x/tg/webhook")

    async def step(bot):
        done.append("step")

    monkeypatch.setattr(setup, "create_bot", Bot)
    monkeypatch.setattr(setup, "configure_bot", step)
    monkeypatch.setattr(setup, "set_webhook", step)
    res = CliRunner().invoke(cli.app, ["bot", "set-webhook"])
    assert res.exit_code == 0 and done == ["step", "step", "close"], res.output
    monkeypatch.setattr(setup, "create_bot", lambda: None)
    assert CliRunner().invoke(cli.app, ["bot", "set-webhook"]).exit_code == 1
