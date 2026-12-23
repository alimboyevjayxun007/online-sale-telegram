"""Fragment.com adapters.

Fragment has no official public API. ``FragmentWebClient`` talks to the same JSON endpoint the website uses
(POST /api?hash=...) with the owner's session cookies, then the transfer is signed locally by the hot wallet.
The page markup, the session-bound hash, the recipient search and the price calls were checked against the live
site; the steps that need a logged-in, KYC-verified account (init → link → confirm) follow the open-source
``pyfragment`` client and are covered by mocked tests only (see ISH_REJASI.md §23).
"""

import asyncio
import json
import random
import re
import time
from decimal import Decimal
from typing import Any

import httpx
import structlog

from app.core.enums import ProductType, ProviderCode
from app.core.errors import AlreadyPremium, ProviderUnavailable, ProviderUncertain, RecipientInvalid
from app.core.money import D
from app.models import Order
from app.providers.fulfillment.base import DeliveryResult, ProviderPrices, RecipientInfo
from app.providers.ton.wallet import TonSigner

log = structlog.get_logger()
BASE = "https://fragment.com"
PAGES = {"premium": "/premium/gift", "stars": "/stars/buy"}
STATE_METHOD = {"premium": "updatePremiumState", "stars": "updateStarsBuyState"}
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
DEVICE = {
    "platform": "iphone",
    "appName": "Tonkeeper",
    "appVersion": "26.10.1",
    "maxProtocolVersion": 2,
    "features": [
        {"name": "SendTransaction", "maxMessages": 255, "extraCurrencySupported": True},
        {"name": "SignData", "types": ["text", "binary", "cell"]},
    ],
}
CONFIRM_TIMEOUT = 45.0
CONFIRM_POLL = 2.0

_HASH_RE = re.compile(r"api\?hash=([0-9a-f]+)")
_LOGGED_IN_RE = re.compile(r'"logged_in"\s*:\s*true')
_PREMIUM_USD_RE = re.compile(r'name="months"\s+value="(\d+)".*?tm-radio-desc">\s*(?:&#036;|\$)([\d.,]+)', re.S)
_STARS_USD_RE = re.compile(r'name="stars"\s+value="(\d+)".*?icon-usd">\s*([\d.,]+)', re.S)


def parse_premium_usd(html: str) -> dict[int, Decimal]:
    return {int(m): D(usd.replace(",", "")) for m, usd in _PREMIUM_USD_RE.findall(html)}


def parse_star_unit_usd(html: str) -> Decimal | None:
    """Price of one star, from the 1000-star package (small packages are rounded to whole cents)."""
    packages = {int(n): D(usd.replace(",", "")) for n, usd in _STARS_USD_RE.findall(html)}
    return packages[1000] / 1000 if 1000 in packages else None


def _error(data: dict[str, Any]) -> str:
    return str(data.get("error") or "")


class FragmentWebClient:
    """One browser-like session. The API hash is bound to the session cookie, so the connection must be reused."""

    def __init__(self, cookies: dict[str, str]) -> None:
        jar = httpx.Cookies()
        for name, value in cookies.items():  # bound to the domain, so the site's Set-Cookie replaces, not duplicates
            jar.set(name, value, domain="fragment.com")
        self._http = httpx.AsyncClient(timeout=30, cookies=jar, headers={"User-Agent": USER_AGENT})
        self._hashes: dict[str, str] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    async def fetch_page(self, path: str) -> str:
        try:
            r = await self._http.get(f"{BASE}{path}")
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"fragment unreachable: {type(exc).__name__}") from exc
        if r.status_code != 200:
            raise ProviderUnavailable(f"fragment http {r.status_code}")
        return r.text

    async def _api_hash(self, path: str) -> str:
        if path not in self._hashes:
            m = _HASH_RE.search(await self.fetch_page(path))
            if not m:
                raise ProviderUnavailable("fragment: api hash not found")
            self._hashes[path] = m.group(1)
        return self._hashes[path]

    async def _post(self, path: str, data: dict[str, str]) -> dict[str, Any]:
        url = f"{BASE}/api?hash={await self._api_hash(path)}"
        headers = {
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Origin": BASE,
            "Referer": f"{BASE}{path}",
            "X-Requested-With": "XMLHttpRequest",
        }
        try:
            r = await self._http.post(url, data=data, headers=headers)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"fragment unreachable: {type(exc).__name__}") from exc
        if r.status_code != 200:
            raise ProviderUnavailable(f"fragment http {r.status_code}")
        try:
            return dict(r.json())
        except (ValueError, TypeError) as exc:
            raise ProviderUnavailable("fragment: bad json") from exc

    async def call(self, product: str, method: str, **data: str) -> dict[str, Any]:
        """One API call. Everything raised here is ProviderUnavailable: no money has moved yet."""
        path, form = PAGES[product], {"method": method, **data}
        result = await self._post(path, form)
        if "bad request" in _error(result).lower():  # stale hash: refresh once
            self._hashes.pop(path, None)
            result = await self._post(path, form)
            if "bad request" in _error(result).lower():
                self._hashes.pop(path, None)
                raise ProviderUnavailable(f"fragment: {method} rejected (bad request)")
        if "access denied" in _error(result).lower():
            raise ProviderUnavailable("fragment: session expired, update the cookies")
        return result

    async def check_session(self) -> None:
        if not _LOGGED_IN_RE.search(await self.fetch_page(PAGES["premium"])):
            raise ProviderUnavailable("fragment: session expired, update the cookies")

    async def search_recipient(self, username: str, product: str, months: int = 3) -> dict[str, Any]:
        """Return Fragment's ``found`` object; raise AlreadyPremium / RecipientInvalid when it answers so."""
        if product == "premium":
            data = await self.call(product, "searchPremiumGiftRecipient", query=username, months=str(months))
        else:
            data = await self.call(product, "searchStarsRecipient", query=username, quantity="")
        found = data.get("found")
        if isinstance(found, dict) and found.get("recipient"):
            return found
        error = _error(data)
        if "already subscribed" in error.lower():
            raise AlreadyPremium(error)
        if "no telegram users found" in error.lower() or "assigned to a user" in error.lower():
            raise RecipientInvalid(error)
        # anything else (rate limit, server error) says nothing about the recipient
        raise ProviderUnavailable(f"fragment search: {error or 'empty answer'}")

    async def open_page(self, product: str, mode: str = "new", nonce: str | None = None) -> dict[str, Any]:
        return await self.call(product, STATE_METHOD[product], mode=mode, lv="false", dh=nonce or _nonce())

    async def init_purchase(self, recipient: str, product: str, qty: int) -> str:
        if product == "premium":
            method, extra = "initGiftPremiumRequest", {"months": str(qty)}
        else:
            method, extra = "initBuyStarsRequest", {"quantity": str(qty)}
        data = await self.call(product, method, recipient=recipient, payment_method="ton", **extra)
        if "already subscribed" in _error(data).lower():
            raise AlreadyPremium(_error(data))
        if data.get("need_ton"):
            raise ProviderUnavailable("fragment: no wallet linked to the account")
        if not data.get("req_id"):
            raise ProviderUnavailable(f"fragment init: {_error(data) or 'no request id'}")
        return str(data["req_id"])

    async def get_transaction(self, req_id: str, product: str) -> dict[str, Any]:
        method = "getGiftPremiumLink" if product == "premium" else "getBuyStarsLink"
        data = await self.call(product, method, transaction="1", id=req_id, show_sender="0")
        if data.get("need_verify"):
            raise ProviderUnavailable("fragment: the account must pass KYC verification")
        messages = (data.get("transaction") or {}).get("messages") or []
        if len(messages) != 1:
            raise ProviderUnavailable(f"fragment link: {_error(data) or f'{len(messages)} messages'}")
        return data

    async def confirm(self, product: str, tx: dict[str, Any], account: dict[str, str], boc: str) -> bool:
        """Report the sent transfer and wait for Fragment's own confirmation (best effort, never raises)."""
        nonce, mode, deadline = _nonce(), "new", time.monotonic() + CONFIRM_TIMEOUT
        try:
            if tx.get("confirm_method"):
                params = {k: str(v) for k, v in (tx.get("confirm_params") or {}).items()}
                form = {"account": json.dumps(account), "device": json.dumps(DEVICE), "boc": boc, **params}
                await self.call(product, str(tx["confirm_method"]), **form)
            while time.monotonic() < deadline:
                state = await self.open_page(product, mode, nonce)
                mode = str(state.get("mode") or mode)
                if not state.get("need_update", True):
                    return True
                await asyncio.sleep(CONFIRM_POLL)
        except Exception as exc:  # noqa: BLE001 - the money is already out, the caller only needs yes/no
            log.warning("fragment_confirm_failed", error=str(exc))
        return False


def _nonce() -> str:
    return str(random.randint(100_000_000, 2_147_483_647))  # noqa: S311 - not a secret


class FragmentDirectProvider:
    code = ProviderCode.FRAGMENT_DIRECT

    def __init__(self, client: FragmentWebClient | None, signer: TonSigner | None) -> None:
        self.client, self.signer = client, signer

    async def supports(self, order: Order) -> bool:
        return bool(order.recipient_username) and (
            order.plan_months in (3, 6, 12) or order.product_type == ProductType.STARS
        )

    async def is_available(self) -> bool:
        return self.client is not None and self.signer is not None

    async def get_prices(self) -> ProviderPrices:
        """Fragment sells at fixed USD prices, shown on public pages (no login needed)."""
        client = FragmentWebClient({})
        try:
            return ProviderPrices(
                premium_usd=parse_premium_usd(await client.fetch_page(PAGES["premium"])),
                star_unit_usd=parse_star_unit_usd(await client.fetch_page(PAGES["stars"])),
            )
        finally:
            await client.aclose()

    async def check_session(self) -> None:
        if self.client is not None:
            await self.client.check_session()

    async def resolve_recipient(self, username: str, product: str = "premium", months: int = 3) -> RecipientInfo:
        if self.client is None:
            raise ProviderUnavailable("fragment not configured")
        try:
            found = await self.client.search_recipient(username.lstrip("@"), product, months)
        except AlreadyPremium:
            return RecipientInfo(True, can_receive=False, reason="already_premium")
        except RecipientInvalid as exc:
            return RecipientInfo(False, reason=str(exc))
        return RecipientInfo(True, name=found.get("name"), photo_url=found.get("photo"), token=found.get("recipient"))

    async def deliver(self, order: Order) -> DeliveryResult:
        if self.client is None or self.signer is None:
            raise ProviderUnavailable("fragment not configured")
        product = order.product_type.value
        qty = order.plan_months if order.product_type == ProductType.PREMIUM else order.stars_amount
        assert qty and order.recipient_username
        username = order.recipient_username.lstrip("@")
        found = await self.client.search_recipient(username, product, qty if product == "premium" else 3)
        await self.client.open_page(product)
        req_id = await self.client.init_purchase(str(found["recipient"]), product, qty)
        tx = await self.client.get_transaction(req_id, product)
        try:
            msg = tx["transaction"]["messages"][0]
            address, amount_nano = str(msg["address"]), int(msg["amount"])
            raw_until = tx["transaction"].get("validUntil")
            valid_until = int(raw_until) if raw_until is not None else None
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderUnavailable("fragment link: malformed transaction") from exc
        # From here on money may leave the wallet. The signer says "unavailable" only when it is certain that
        # nothing was sent; every other failure is UNCERTAIN and is never retried automatically.
        try:
            sent = await self.signer.send(address, amount_nano, body_b64=msg.get("payload"), valid_until=valid_until)
        except (ProviderUnavailable, ProviderUncertain):
            raise
        except Exception as exc:  # noqa: BLE001
            raise ProviderUncertain(f"send failed: {exc}") from exc
        confirmed = await self.client.confirm(product, tx, self.signer.account_info(), sent.boc)
        return DeliveryResult(
            sent.tx_hash,
            D(amount_nano) / Decimal(10**9),
            "TON",
            warning=None if confirmed else "to'lov blokcheynda o'tdi, lekin Fragment yakuniy tasdiq bermadi",
        )


class FragmentApiProvider:
    """Third-party REST vendor (fallback). Not wired to a vendor yet — reports itself unavailable."""

    code = ProviderCode.FRAGMENT_API

    async def supports(self, order: Order) -> bool:
        return False

    async def is_available(self) -> bool:
        return False

    async def get_prices(self) -> ProviderPrices:
        return ProviderPrices()

    async def resolve_recipient(self, username: str, product: str = "premium", months: int = 3) -> RecipientInfo:
        raise ProviderUnavailable("fragment_api not configured")

    async def deliver(self, order: Order) -> DeliveryResult:
        raise ProviderUnavailable("fragment_api not configured")
