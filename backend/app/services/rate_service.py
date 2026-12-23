from datetime import timedelta
from decimal import Decimal

import structlog
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import RateUnavailable
from app.core.money import D
from app.core.timeutil import now_utc
from app.models import ExchangeRate
from app.providers.rates.sources import CbuRates, CoinGeckoRates, RateSource, TonApiRates

log = structlog.get_logger()
SOURCES: dict[str, list[RateSource]] = {
    "TON_USD": [TonApiRates(), CoinGeckoRates()],
    "USD_UZS": [CbuRates()],
}
USD_UZS_FALLBACK = Decimal("12050")  # display only, never used to charge a card
MAX_AGE = timedelta(hours=1)
UZS_MAX_AGE = timedelta(hours=48)  # the central bank rate changes once a day


class RateService:
    def __init__(self, session: AsyncSession, redis: Redis | None) -> None:
        self.session = session
        self.redis = redis

    async def _get(self, pair: str, max_age: timedelta | None = None) -> Decimal | None:
        if self.redis is not None:
            cached = await self.redis.get(f"rate:{pair}")
            if cached:
                return D(cached)
        q = select(ExchangeRate.rate).where(ExchangeRate.pair == pair)
        if max_age is not None:
            q = q.where(ExchangeRate.fetched_at >= now_utc() - max_age)
        return await self.session.scalar(q.order_by(ExchangeRate.fetched_at.desc()).limit(1))

    async def ton_usd(self) -> Decimal:
        """Fresh rate for pricing. Refuses to guess: a wrong rate means every sale loses money."""
        rate = await self._get("TON_USD", MAX_AGE)
        if rate is None:
            raise RateUnavailable("no fresh TON/USD rate")
        return rate

    async def last_ton_usd(self) -> Decimal:
        """Last known rate of any age (0 if there never was one) — for bookkeeping and display only."""
        return await self._get("TON_USD") or Decimal(0)

    async def require_usd_uzs(self) -> Decimal:
        """Fresh official rate for card payments; refuses to guess like ton_usd()."""
        rate = await self._get("USD_UZS", UZS_MAX_AGE)
        if rate is None:
            raise RateUnavailable("no fresh USD/UZS rate")
        return rate

    async def usd_uzs(self) -> Decimal:
        return await self._get("USD_UZS") or USD_UZS_FALLBACK

    async def set_rate(self, pair: str, rate: Decimal, source: str) -> None:
        self.session.add(ExchangeRate(pair=pair, rate=rate, source=source))
        if self.redis is not None:
            await self.redis.set(f"rate:{pair}", str(rate), ex=3600)

    async def refresh(self, pairs: list[str] | None = None) -> dict[str, Decimal]:
        """Fetch fresh rates; try each source in order, keep the old value if all fail."""
        out: dict[str, Decimal] = {}
        for pair in pairs or list(SOURCES):
            for src in SOURCES[pair]:
                try:
                    rate = await src.fetch(pair)
                except Exception as exc:  # noqa: BLE001 - any failure → try next source
                    log.warning("rate_source_failed", pair=pair, source=src.name, error=str(exc))
                    continue
                if rate > 0:
                    await self.set_rate(pair, rate, src.name)
                    out[pair] = rate
                    break
        return out
