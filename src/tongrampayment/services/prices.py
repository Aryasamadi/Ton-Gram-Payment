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
MARKET_CACHE_SECONDS = 30
# v2.0.0: after every source failed, do not ask again for this long. Without it each screen that shows a USD
# value re-tried both sources in turn (8 s timeout each), so one rate-limited source delayed every reply.
FAIL_BACKOFF_SECONDS = 30
STABLE = frozenset({"USDT_TON", "USDT_TRON"})
_COINGECKO_IDS = {"TON": "the-open-network", "TRX": "tron"}
_BINANCE_SYMBOLS = {"TON": "TONUSDT", "TRX": "TRXUSDT"}

# Supported gateway assets + flagship market benchmarks (display order).
MARKET_COINS: tuple[tuple[str, str, str, str, bool], ...] = (
    ("TON", "Toncoin", "TONUSDT", "the-open-network", True),
    ("TRX", "TRON", "TRXUSDT", "tron", True),
    ("USDT", "Tether", "", "tether", True),
    ("BTC", "Bitcoin", "BTCUSDT", "bitcoin", False),
    ("ETH", "Ethereum", "ETHUSDT", "ethereum", False),
    ("SOL", "Solana", "SOLUSDT", "solana", False),
    ("BNB", "BNB", "BNBUSDT", "binancecoin", False),
)


class PriceService:
    def __init__(self, *, client: httpx.AsyncClient | None = None, clock: Callable[[], float] = time.time) -> None:
        self._client = client or httpx.AsyncClient(timeout=2.2)
        self._clock = clock
        self._cache: dict[str, tuple[float, Decimal]] = {}
        self._failed_at: dict[str, float] = {}
        self._market_cache: tuple[float, list[dict[str, Any]]] | None = None
        self._market_failed_at: float = float("-inf")

    async def aclose(self) -> None:
        await self._client.aclose()

    async def usd_rate(self, asset: str, *, force: bool = False) -> Decimal | None:
        """USD per one whole unit of ``asset`` (e.g. per 1 TON), or None when no source answered."""
        if asset in STABLE:
            return Decimal(1)
        hit = self._cache.get(asset)
        now = self._clock()
        if not force and hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
        stale = hit[1] if hit and now - hit[0] < 10 * CACHE_SECONDS else None
        if not force and now - self._failed_at.get(asset, float("-inf")) < FAIL_BACKOFF_SECONDS:
            return stale
        rate = await self._coingecko(asset) or await self._tonapi(asset) or await self._binance(asset)
        if rate is not None:
            self._cache[asset] = (now, rate)
            self._failed_at.pop(asset, None)
            return rate
        self._failed_at[asset] = now
        return stale

    async def market_snapshot(self, *, force: bool = False) -> list[dict[str, Any]]:
        """Live USD prices + 24h change for gateway assets and major cryptos (cached 30s, zero API key)."""
        now = self._clock()
        if not force and self._market_cache and now - self._market_cache[0] < MARKET_CACHE_SECONDS:
            return self._market_cache[1]
        stale = self._market_cache[1] if self._market_cache and now - self._market_cache[0] < 600 else []
        if not force and now - self._market_failed_at < FAIL_BACKOFF_SECONDS:
            return stale
        items = await self._market_binance() or await self._market_coingecko()
        if items:
            self._market_cache = (now, items)
            self._market_failed_at = float("-inf")
            for row in items:
                if row["symbol"] in _BINANCE_SYMBOLS and row.get("price"):
                    p = _positive(row["price"])
                    if p is not None:
                        self._cache[row["symbol"]] = (now, p)
            return items
        self._market_failed_at = now
        return stale

    async def _market_binance(self) -> list[dict[str, Any]] | None:
        syms = [b for _, _, b, _, _ in MARKET_COINS if b]
        encoded = "%5B" + ",".join(f"%22{s}%22" for s in syms) + "%5D"
        data = await self._get(f"https://api.binance.com/api/v3/ticker/24hr?symbols={encoded}")
        if not isinstance(data, list) or not data:
            return None
        by_sym = {str(x.get("symbol") or ""): x for x in data if isinstance(x, dict)}
        out: list[dict[str, Any]] = []
        for sym, name, bsym, _, supported in MARKET_COINS:
            if sym == "USDT":
                out.append({
                    "symbol": sym, "name": name, "supported": supported,
                    "price": 1.0, "change_24h": 0.0, "high_24h": 1.0, "low_24h": 1.0,
                })
                continue
            row = by_sym.get(bsym)
            if not row:
                continue
            price = _positive(row.get("lastPrice"))
            if price is None:
                continue
            try:
                chg = round(float(row.get("priceChangePercent") or 0.0), 2)
            except (ValueError, TypeError):
                chg = 0.0
            hi = _positive(row.get("highPrice"))
            lo = _positive(row.get("lowPrice"))
            out.append({
                "symbol": sym, "name": name, "supported": supported,
                "price": float(price), "change_24h": chg,
                "high_24h": float(hi) if hi else None,
                "low_24h": float(lo) if lo else None,
            })
        return out if len(out) >= 3 else None

    async def _market_coingecko(self) -> list[dict[str, Any]] | None:
        ids = ",".join(cid for _, _, _, cid, _ in MARKET_COINS)
        data = await self._get(
            f"https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd&include_24hr_change=true"
        )
        if not isinstance(data, dict) or not data:
            return None
        out: list[dict[str, Any]] = []
        for sym, name, _, cid, supported in MARKET_COINS:
            if sym == "USDT":
                out.append({
                    "symbol": sym, "name": name, "supported": supported,
                    "price": 1.0, "change_24h": 0.0, "high_24h": 1.0, "low_24h": 1.0,
                })
                continue
            rec = data.get(cid)
            if not isinstance(rec, dict):
                continue
            price = _positive(rec.get("usd"))
            if price is None:
                continue
            try:
                chg = round(float(rec.get("usd_24h_change") or 0.0), 2)
            except (ValueError, TypeError):
                chg = 0.0
            out.append({
                "symbol": sym, "name": name, "supported": supported,
                "price": float(price), "change_24h": chg,
                "high_24h": None, "low_24h": None,
            })
        return out if len(out) >= 3 else None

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
