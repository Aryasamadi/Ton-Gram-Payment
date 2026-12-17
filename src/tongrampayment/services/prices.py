"""USD prices of the supported assets (v1.7.0).

Used for two things only: the USD value shown on receipts (the rate at the moment the payment was confirmed is
stored on the payment, never recomputed later) and links priced in USD (converted into the asset when the order is
created). Prices never decide whether a payment is confirmed. USDT is a dollar stablecoin and counts as 1 USD.
A rate that cannot be read is None: the bot then shows no USD value instead of a guessed one.
"""
from __future__ import annotations

import logging
import time
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

import httpx

from ..assets import get_asset

log = logging.getLogger(__name__)

CACHE_SECONDS = 60
# v2.0.0: after every source failed, do not ask again for this long. Without it each screen that shows a USD
# value re-tried both sources in turn (8 s timeout each), so one rate-limited source delayed every reply.
FAIL_BACKOFF_SECONDS = 30
STABLE = frozenset({"USDT_TON", "USDT_TRON"})
_COINGECKO_IDS = {"TON": "the-open-network", "TRX": "tron"}
_BINANCE_SYMBOLS = {"TON": "TONUSDT", "TRX": "TRXUSDT"}


class PriceService:
    def __init__(self, *, client: httpx.AsyncClient | None = None, clock: Callable[[], float] = time.time) -> None:
        self._client = client or httpx.AsyncClient(timeout=1.8)
        self._clock = clock
        self._cache: dict[str, tuple[float, Decimal]] = {}
        self._failed_at: dict[str, float] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def usd_rate(self, asset: str) -> Decimal | None:
        """USD per one whole unit of ``asset`` (e.g. per 1 TON), or None when no source answered."""
        if asset in STABLE:
            return Decimal(1)
        hit = self._cache.get(asset)
        now = self._clock()
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
        stale = hit[1] if hit and now - hit[0] < 10 * CACHE_SECONDS else None
        if now - self._failed_at.get(asset, float("-inf")) < FAIL_BACKOFF_SECONDS:
            return stale
        rate = await self._coingecko(asset) or await self._tonapi(asset) or await self._binance(asset)
        if rate is not None:
            self._cache[asset] = (now, rate)
            self._failed_at.pop(asset, None)
            return rate
        self._failed_at[asset] = now
        return stale

    async def _get(self, url: str) -> Any:
        try:
            r = await self._client.get(url)
            return r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("price source failed: %s", type(exc).__name__)
            return None

    async def _coingecko(self, asset: str) -> Decimal | None:
        cid = _COINGECKO_IDS.get(asset)
        if not cid:
            return None
        data = await self._get(f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd")
        return _positive((data or {}).get(cid, {}).get("usd") if isinstance(data, dict) else None)

    async def _tonapi(self, asset: str) -> Decimal | None:
        if asset != "TON":
            return None
        data = await self._get("https://tonapi.io/v2/rates?tokens=ton&currencies=usd")
        try:
            return _positive(data["rates"]["TON"]["prices"]["USD"])  # type: ignore[index]
        except (KeyError, TypeError):
            return None

    async def _binance(self, asset: str) -> Decimal | None:
        sym = _BINANCE_SYMBOLS.get(asset)
        if not sym:
            return None
        data = await self._get(f"https://api.binance.com/api/v3/ticker/price?symbol={sym}")
        return _positive(data.get("price") if isinstance(data, dict) else None)


def _positive(v: Any) -> Decimal | None:
    if isinstance(v, bool) or not isinstance(v, int | float | str):
        return None
    try:
        d = Decimal(str(v))
    except ArithmeticError:
        return None
    return d if d.is_finite() and d > 0 else None


def usd_value(units: int | None, asset: str, rate: Decimal | str | None) -> Decimal | None:
    """USD value of ``units`` (smallest units of ``asset``) at ``rate``, rounded to cents."""
    if units is None or rate is None:
        return None
    r = Decimal(str(rate))
    return (Decimal(units) / get_asset(asset).unit * r).quantize(Decimal("0.01"), ROUND_HALF_UP)


def units_for_usd(usd_cents: int, asset: str, rate: Decimal) -> int:
    """Smallest units of ``asset`` worth ``usd_cents`` at ``rate``, rounded UP to a whole smallest unit so the payer
    never pays less than the price."""
    a = get_asset(asset)
    exact = Decimal(usd_cents) / 100 / rate * a.unit
    return int(exact.to_integral_value(rounding="ROUND_CEILING"))


def fmt_usd(v: Decimal | None) -> str:
    return "—" if v is None else f"${v:,.2f}"
