"""USD prices of the supported assets (v1.7.0).

Used for two things only: the USD value shown on receipts (the rate at the moment the payment was confirmed is
stored on the payment, never recomputed later) and links priced in USD (converted into the asset when the order is
created). Prices never decide whether a payment is confirmed. USDT is a dollar stablecoin and counts as 1 USD.
A rate that cannot be read is None: the bot then shows no USD value instead of a guessed one.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Coroutine
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

import httpx

from ..assets import get_asset

log = logging.getLogger(__name__)

CACHE_SECONDS = 60
MARKET_CACHE_SECONDS = 30
CHART_CACHE_SECONDS = 180
SPARK_CACHE_SECONDS = 300
# v2.0.0: after every source failed, do not ask again for this long. Without it each screen that shows a USD
# value re-tried both sources in turn (8 s timeout each), so one rate-limited source delayed every reply.
FAIL_BACKOFF_SECONDS = 30
# Reject exchange tickers whose orderbook is empty (bid/ask = 0) or whose last update is older than 1 hour.
MAX_TICKER_STALE_MS = 3_600_000
STABLE = frozenset({"USDT_TON", "USDT_TRON"})
_BINANCE_HOST = "https://data-api.binance.vision"
_STONFI_TON_URL = "https://api.ston.fi/v1/assets/EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c"
_COINGECKO_IDS = {"TON": "the-open-network", "TRX": "tron"}
_BINANCE_SYMBOLS = {"TON": "TONUSDT", "TRX": "TRXUSDT"}
_OKX_INSTS = {"TON": "TON-USDT", "TRX": "TRX-USDT"}
# Sanity bounds for gateway assets: protects USD-priced invoices from delisted/wrong-ticker oracle poisoning.
_PRICE_BOUNDS: dict[str, tuple[Decimal, Decimal]] = {
    "TON": (Decimal("0.05"), Decimal("10000")),
    "TRX": (Decimal("0.001"), Decimal("1000")),
}

# Supported gateway assets + 14 major market benchmarks (display order).
# Tuple: (symbol, display_name, binance_symbol, okx_inst_id, coingecko_id, supported_in_gateway)
MARKET_COINS: tuple[tuple[str, str, str, str, str, bool], ...] = (
    ("TON", "Toncoin", "TONUSDT", "TON-USDT", "the-open-network", True),
    ("TRX", "TRON", "TRXUSDT", "TRX-USDT", "tron", True),
    ("USDT", "Tether", "", "", "tether", True),
    ("BTC", "Bitcoin", "BTCUSDT", "BTC-USDT", "bitcoin", False),
    ("ETH", "Ethereum", "ETHUSDT", "ETH-USDT", "ethereum", False),
    ("SOL", "Solana", "SOLUSDT", "SOL-USDT", "solana", False),
    ("BNB", "BNB", "BNBUSDT", "BNB-USDT", "binancecoin", False),
    ("XRP", "XRP", "XRPUSDT", "XRP-USDT", "ripple", False),
    ("DOGE", "Dogecoin", "DOGEUSDT", "DOGE-USDT", "dogecoin", False),
    ("ADA", "Cardano", "ADAUSDT", "ADA-USDT", "cardano", False),
    ("AVAX", "Avalanche", "AVAXUSDT", "AVAX-USDT", "avalanche-2", False),
    ("LINK", "Chainlink", "LINKUSDT", "LINK-USDT", "chainlink", False),
    ("SUI", "Sui", "SUIUSDT", "SUI-USDT", "sui", False),
    ("LTC", "Litecoin", "LTCUSDT", "LTC-USDT", "litecoin", False),
    ("DOT", "Polkadot", "DOTUSDT", "DOT-USDT", "polkadot", False),
    ("UNI", "Uniswap", "UNIUSDT", "UNI-USDT", "uniswap", False),
    ("NEAR", "NEAR", "NEARUSDT", "NEAR-USDT", "near", False),
)
_MARKET_BY_SYM = {row[0]: row for row in MARKET_COINS}


class PriceService:
    def __init__(self, *, client: httpx.AsyncClient | None = None, clock: Callable[[], float] = time.time) -> None:
        self._client = client or httpx.AsyncClient(timeout=2.5)
        self._clock = clock
        self._cache: dict[str, tuple[float, Decimal]] = {}
        self._failed_at: dict[str, float] = {}
        self._market_cache: tuple[float, list[dict[str, Any]]] | None = None
        self._market_failed_at: float = float("-inf")
        self._chart_cache: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}
        self._chart_failed_at: dict[tuple[str, int], float] = {}
        self._spark_cache: dict[str, tuple[float, list[float]]] = {}
        self._inflight: dict[Any, asyncio.Task[Any]] = {}

    async def aclose(self) -> None:
        pending = [t for t in self._inflight.values() if not t.done()]
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._inflight.clear()
        await self._client.aclose()

    async def _singleflight(self, key: Any, factory: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
        task = self._inflight.get(key)
        if task is None or task.done():
            task = asyncio.create_task(factory())
            self._inflight[key] = task

            def _clear(t: asyncio.Task[Any]) -> None:
                if self._inflight.get(key) is t:
                    self._inflight.pop(key, None)

            task.add_done_callback(_clear)
        return await asyncio.shield(task)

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

        async def _load() -> Decimal | None:
            t0 = self._clock()
            rate = None
            for fetcher in (self._coingecko, self._tonapi, self._stonfi, self._binance, self._okx):
                cand = await fetcher(asset)
                if cand is not None and _in_price_bounds(asset, cand):
                    rate = cand
                    break
            if rate is not None:
                self._cache[asset] = (t0, rate)
                self._failed_at.pop(asset, None)
                return rate
            self._failed_at[asset] = t0
            return stale

        res: Decimal | None = await self._singleflight(("rate", asset), _load)
        return res

    async def market_snapshot(
        self, *, force: bool = False, stale_while_revalidate: bool = False,
    ) -> list[dict[str, Any]]:
        """Live USD prices + 24h change + daily sparklines for gateway assets and major cryptos (cached 30s)."""
        now = self._clock()
        if not force and self._market_cache and now - self._market_cache[0] < MARKET_CACHE_SECONDS:
            return self._market_cache[1]
        stale = self._market_cache[1] if self._market_cache and now - self._market_cache[0] < 600 else []
        if not force and now - self._market_failed_at < FAIL_BACKOFF_SECONDS:
            return stale

        async def _load() -> list[dict[str, Any]]:
            t0 = self._clock()
            items = await self._market_binance() or await self._market_okx() or await self._market_coingecko()
            if items:
                # Drop any gateway asset whose reported exchange price violates sanity bounds (e.g. halted/renamed ticker).
                items = [
                    r for r in items
                    if r["symbol"] not in _PRICE_BOUNDS or _in_price_bounds(r["symbol"], _positive(r.get("price")))
                ]
                # If TON was skipped on an exchange (e.g. pair halt/rename), fill from TonAPI/STON.fi so TON is always accurate.
                if not any(r["symbol"] == "TON" for r in items):
                    ton_row = await self._tonapi_market_row()
                    if ton_row is not None and _in_price_bounds("TON", _positive(ton_row.get("price"))):
                        items = [ton_row, *items]
                await self._attach_sparklines(items, t0)
                self._market_cache = (t0, items)
                self._market_failed_at = float("-inf")
                for row in items:
                    if row["symbol"] in _BINANCE_SYMBOLS and row.get("price"):
                        p = _positive(row["price"])
                        if p is not None and _in_price_bounds(row["symbol"], p):
                            self._cache[row["symbol"]] = (t0, p)
                return items
            self._market_failed_at = t0
            return stale

        if stale_while_revalidate and not force and stale:
            task = self._inflight.get("market_snapshot")
            if task is None or task.done():
                bg = asyncio.create_task(_load())
                self._inflight["market_snapshot"] = bg
                bg.add_done_callback(
                    lambda t: self._inflight.pop("market_snapshot", None)
                    if self._inflight.get("market_snapshot") is t else None
                )
            return stale

        res: list[dict[str, Any]] = await self._singleflight("market_snapshot", _load)
        return res

    async def _attach_sparklines(self, items: list[dict[str, Any]], now: float) -> None:
        """Populate compact 24h price sparklines (cached 5m, with fast bounded fetch and graceful fallback)."""
        missing: list[dict[str, Any]] = []
        for row in items:
            sym = str(row.get("symbol") or "")
            if sym == "USDT":
                row["sparkline"] = [1.0, 1.0, 1.0, 1.0, 1.0]
                continue
            hit = self._spark_cache.get(sym)
            if hit and now - hit[0] < SPARK_CACHE_SECONDS:
                row["sparkline"] = hit[1]
                continue
            ch_hit = self._chart_cache.get((sym, 1))
            if ch_hit and now - ch_hit[0] < SPARK_CACHE_SECONDS:
                pts = [float(p["price"]) for p in (ch_hit[1].get("points") or [])]
                if len(pts) >= 2:
                    self._spark_cache[sym] = (now, pts)
                    row["sparkline"] = pts
                    continue
            missing.append(row)

        if missing:
            sem = asyncio.Semaphore(6)

            async def _fetch_one(row: dict[str, Any]) -> None:
                sym = str(row.get("symbol") or "")
                meta = _MARKET_BY_SYM.get(sym)
                if not meta:
                    return
                _, _, bsym, okx_id, _, _ = meta
                async with sem:
                    pts = (await self._chart_binance(bsym, 1) if bsym else None) or (
                        await self._chart_okx(okx_id, 1) if okx_id else None
                    )
                if pts and len(pts) >= 2:
                    vals = [round(float(p["price"]), 6) for p in pts]
                    self._spark_cache[sym] = (now, vals)
                    row["sparkline"] = vals

            try:
                await asyncio.wait_for(
                    asyncio.gather(*(_fetch_one(r) for r in missing), return_exceptions=True),
                    timeout=1.4,
                )
            except TimeoutError:
                pass

        for row in items:
            if not row.get("sparkline"):
                row["sparkline"] = _fallback_sparkline(row)

    async def coin_chart(self, symbol: str, days: int = 1) -> dict[str, Any] | None:
        """Historical USD price points for ``symbol`` over 1H(0), 1, 7, 30, 90, or 365 days (cached 3m)."""
        sym = symbol.upper().strip()
        meta = _MARKET_BY_SYM.get(sym)
        if meta is None:
            return None
        d = days if days in (0, 1, 7, 30, 90, 365) else 1
        key = (sym, d)
        now = self._clock()
        hit = self._chart_cache.get(key)
        if hit and now - hit[0] < CHART_CACHE_SECONDS:
            return hit[1]
        stale = hit[1] if hit and now - hit[0] < 1800 else None
        if now - self._chart_failed_at.get(key, float("-inf")) < FAIL_BACKOFF_SECONDS:
            return stale
        _, name, bsym, okx_id, cid, _ = meta

        async def _load() -> dict[str, Any] | None:
            t0 = self._clock()
            pts = (
                (await self._chart_binance(bsym, d) if bsym else None)
                or (await self._chart_okx(okx_id, d) if okx_id else None)
                or await self._chart_coingecko(cid, d if d > 0 else 1)
            )
            if not pts and sym == "USDT":
                # Stablecoin fallback: clean $1.00 reference curve when CoinGecko is rate-limited.
                step_map = {0: 300, 1: 3600, 7: 14400, 30: 86400, 90: 86400 * 3, 365: 86400 * 7}
                cnt_map = {0: 12, 1: 24, 7: 42, 30: 30, 90: 30, 365: 52}
                step_s = step_map.get(d, 3600)
                count = cnt_map.get(d, 24)
                end_ts = int(t0)
                pts = [
                    {"ts": end_ts - (count - 1 - i) * step_s,
                     "label": _fmt_chart_ts(end_ts - (count - 1 - i) * step_s, d), "price": 1.0}
                    for i in range(count)
                ]
            if pts and len(pts) >= 2:
                prices = [p["price"] for p in pts]
                first, last = prices[0], prices[-1]
                lo, hi = min(prices), max(prices)
                chg = round(((last - first) / first) * 100.0, 2) if first > 0 else 0.0
                vol = round(((hi - lo) / first) * 100.0, 2) if first > 0 else 0.0
                res = {
                    "symbol": sym,
                    "name": name,
                    "days": d,
                    "points": pts,
                    "price": last,
                    "open": first,
                    "min": lo,
                    "max": hi,
                    "avg": round(sum(prices) / len(prices), 6),
                    "change_pct": chg,
                    "volatility_pct": vol,
                }
                self._chart_cache[key] = (t0, res)
                self._chart_failed_at.pop(key, None)
                if d == 1:
                    self._spark_cache[sym] = (t0, [round(float(x), 6) for x in prices])
                return res
            self._chart_failed_at[key] = t0
            return stale

        chart_res: dict[str, Any] | None = await self._singleflight(("chart", key), _load)
        return chart_res

    async def _market_binance(self) -> list[dict[str, Any]] | None:
        syms = [b for _, _, b, _, _, _ in MARKET_COINS if b]
        encoded = "%5B" + ",".join(f"%22{s}%22" for s in syms) + "%5D"
        data = await self._get(f"{_BINANCE_HOST}/api/v3/ticker/24hr?symbols={encoded}")
        if not isinstance(data, list) or not data:
            return None
        by_sym = {str(x.get("symbol") or ""): x for x in data if isinstance(x, dict)}
        now_ms = self._clock() * 1000.0
        out: list[dict[str, Any]] = []
        for sym, name, bsym, _, _, supported in MARKET_COINS:
            if sym == "USDT":
                out.append({
                    "symbol": sym, "name": name, "supported": supported,
                    "price": 1.0, "change_24h": 0.0, "high_24h": 1.0, "low_24h": 1.0,
                })
                continue
            row = by_sym.get(bsym)
            if not row or not _is_live_binance_row(row, now_ms):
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

    async def _market_okx(self) -> list[dict[str, Any]] | None:
        data = await self._get("https://www.okx.com/api/v5/market/tickers?instType=SPOT")
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list) or not rows:
            return None
        by_inst = {str(x.get("instId") or ""): x for x in rows if isinstance(x, dict)}
        out: list[dict[str, Any]] = []
        for sym, name, _, okx_id, _, supported in MARKET_COINS:
            if sym == "USDT":
                out.append({
                    "symbol": sym, "name": name, "supported": supported,
                    "price": 1.0, "change_24h": 0.0, "high_24h": 1.0, "low_24h": 1.0,
                })
                continue
            row = by_inst.get(okx_id)
            if not row:
                continue
            price = _positive(row.get("last"))
            if price is None:
                continue
            op = _positive(row.get("open24h"))
            chg = round(float((price - op) / op * 100), 2) if op else 0.0
            hi = _positive(row.get("high24h"))
            lo = _positive(row.get("low24h"))
            out.append({
                "symbol": sym, "name": name, "supported": supported,
                "price": float(price), "change_24h": chg,
                "high_24h": float(hi) if hi else None,
                "low_24h": float(lo) if lo else None,
            })
        return out if len(out) >= 3 else None

    async def _market_coingecko(self) -> list[dict[str, Any]] | None:
        ids = ",".join(cid for _, _, _, _, cid, _ in MARKET_COINS)
        data = await self._get(
            f"https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd&include_24hr_change=true"
        )
        if not isinstance(data, dict) or not data:
            return None
        out: list[dict[str, Any]] = []
        for sym, name, _, _, cid, supported in MARKET_COINS:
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

    async def _tonapi_market_row(self) -> dict[str, Any] | None:
        data = await self._get("https://tonapi.io/v2/rates?tokens=ton&currencies=usd")
        try:
            ton = data["rates"]["TON"]  # type: ignore[index]
            price = _positive(ton["prices"]["USD"])
            if price is None:
                return None
            raw_chg = str((ton.get("diff_24h") or {}).get("USD") or "0").replace("−", "-").replace("%", "").strip()
            try:
                chg = round(float(raw_chg), 2)
            except ValueError:
                chg = 0.0
            return {
                "symbol": "TON", "name": "Toncoin", "supported": True,
                "price": float(price), "change_24h": chg, "high_24h": None, "low_24h": None,
            }
        except (KeyError, TypeError, AttributeError):
            p = await self._stonfi("TON")
            if p is None:
                return None
            return {
                "symbol": "TON", "name": "Toncoin", "supported": True,
                "price": float(p), "change_24h": 0.0, "high_24h": None, "low_24h": None,
            }

    async def _chart_binance(self, bsym: str, days: int) -> list[dict[str, Any]] | None:
        cfg = {0: ("5m", 12), 1: ("1h", 24), 7: ("4h", 42), 30: ("1d", 30), 90: ("1d", 90), 365: ("1w", 52)}
        interval, limit = cfg.get(days, ("1h", 24))
        data = await self._get(f"{_BINANCE_HOST}/api/v3/klines?symbol={bsym}&interval={interval}&limit={limit}")
        if not isinstance(data, list) or len(data) < 2:
            return None
        # Reject frozen/delisted klines whose latest close time is > 3 days behind current clock.
        try:
            last_close_ms = float(data[-1][6])
            if last_close_ms > 0 and (self._clock() * 1000.0 - last_close_ms) > 3 * 86_400_000:
                return None
        except (IndexError, TypeError, ValueError):
            pass
        pts: list[dict[str, Any]] = []
        for row in data:
            if not isinstance(row, list) or len(row) < 5:
                continue
            p = _positive(row[4])
            if p is None:
                continue
            try:
                ts = int(int(row[0]) / 1000)
            except (TypeError, ValueError):
                continue
            pts.append({"ts": ts, "label": _fmt_chart_ts(ts, days), "price": float(p)})
        return pts if len(pts) >= 2 else None

    async def _chart_okx(self, okx_id: str, days: int) -> list[dict[str, Any]] | None:
        cfg = {0: ("5m", 12), 1: ("1H", 24), 7: ("4H", 42), 30: ("1D", 30), 90: ("1D", 90), 365: ("1W", 52)}
        bar, limit = cfg.get(days, ("1H", 24))
        data = await self._get(f"https://www.okx.com/api/v5/market/candles?instId={okx_id}&bar={bar}&limit={limit}")
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list) or len(rows) < 2:
            return None
        pts: list[dict[str, Any]] = []
        for row in reversed(rows):
            if not isinstance(row, list) or len(row) < 5:
                continue
            p = _positive(row[4])
            if p is None:
                continue
            try:
                ts = int(int(row[0]) / 1000)
            except (TypeError, ValueError):
                continue
            pts.append({"ts": ts, "label": _fmt_chart_ts(ts, days), "price": float(p)})
        return pts if len(pts) >= 2 else None

    async def _chart_coingecko(self, cid: str, days: int) -> list[dict[str, Any]] | None:
        data = await self._get(f"https://api.coingecko.com/api/v3/coins/{cid}/market_chart?vs_currency=usd&days={days}")
        raw = data.get("prices") if isinstance(data, dict) else None
        if not isinstance(raw, list) or len(raw) < 2:
            return None
        # Downsample evenly to <= 48 points so SVG charts stay light and crisp.
        step = max(1, len(raw) // 48)
        sampled = raw[::step]
        if sampled[-1] != raw[-1]:
            sampled.append(raw[-1])
        pts: list[dict[str, Any]] = []
        for row in sampled:
            if not isinstance(row, list) or len(row) < 2:
                continue
            p = _positive(row[1])
            if p is None:
                continue
            try:
                ts = int(float(row[0]) / 1000.0)
            except (TypeError, ValueError):
                continue
            pts.append({"ts": ts, "label": _fmt_chart_ts(ts, days), "price": float(p)})
        return pts if len(pts) >= 2 else None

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

    async def _stonfi(self, asset: str) -> Decimal | None:
        if asset != "TON":
            return None
        data = await self._get(_STONFI_TON_URL)
        try:
            return _positive(data["asset"]["dex_price_usd"])  # type: ignore[index]
        except (KeyError, TypeError):
            return None

    async def _binance(self, asset: str) -> Decimal | None:
        sym = _BINANCE_SYMBOLS.get(asset)
        if not sym:
            return None
        data = await self._get(f"{_BINANCE_HOST}/api/v3/ticker/24hr?symbol={sym}")
        if not isinstance(data, dict) or not _is_live_binance_row(data, self._clock() * 1000.0):
            return None
        return _positive(data.get("lastPrice") or data.get("price"))

    async def _okx(self, asset: str) -> Decimal | None:
        inst = _OKX_INSTS.get(asset)
        if not inst:
            return None
        data = await self._get(f"https://www.okx.com/api/v5/market/ticker?instId={inst}")
        try:
            return _positive(data["data"][0]["last"])  # type: ignore[index]
        except (KeyError, IndexError, TypeError):
            return None


def _is_live_binance_row(row: dict[str, Any], now_ms: float) -> bool:
    """Reject delisted/halted Binance tickers (empty orderbook or stale closeTime)."""
    if "bidPrice" in row and _positive(row.get("bidPrice")) is None:
        return False
    if "askPrice" in row and _positive(row.get("askPrice")) is None:
        return False
    if "closeTime" in row:
        try:
            ct = float(row["closeTime"])
            if ct > 0 and (now_ms - ct) > MAX_TICKER_STALE_MS:
                return False
        except (TypeError, ValueError):
            return False
    return True


def _fmt_chart_ts(ts: int, days: int) -> str:
    g = time.gmtime(ts)
    if days in (0, 1):
        return f"{g.tm_hour:02d}:{g.tm_min:02d}"
    if days == 7:
        return f"{g.tm_mon:02d}-{g.tm_mday:02d} {g.tm_hour:02d}:00"
    if days >= 365:
        return f"{g.tm_year:04d}-{g.tm_mon:02d}"
    return f"{g.tm_mon:02d}-{g.tm_mday:02d}"


def _fallback_sparkline(row: dict[str, Any]) -> list[float]:
    """Build a compact smooth 24h fallback curve from price/change/high/low when klines are unavailable."""
    px = float(row.get("price") or 0.0)
    if px <= 0:
        return []
    chg = float(row.get("change_24h") or 0.0)
    denom = 1.0 + chg / 100.0
    op = px / denom if denom > 0.05 else px
    hi = float(row.get("high_24h") or max(op, px))
    lo = float(row.get("low_24h") or min(op, px))
    mid = (op + px) / 2.0
    if chg >= 0:
        pts = [op, (op + lo) / 2.0, lo, mid, hi, px]
    else:
        pts = [op, hi, (op + hi) / 2.0, mid, lo, px]
    return [round(v, 6) for v in pts]


def _positive(v: Any) -> Decimal | None:
    if isinstance(v, bool) or not isinstance(v, int | float | str):
        return None
    try:
        d = Decimal(str(v))
    except ArithmeticError:
        return None
    return d if d.is_finite() and d > 0 else None


def _in_price_bounds(asset: str, price: Decimal | None) -> bool:
    if price is None:
        return False
    bounds = _PRICE_BOUNDS.get(asset)
    if bounds is None:
        return True
    lo, hi = bounds
    return lo <= price <= hi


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
