"""Live USD market prices, daily sparklines, and historical charts for the Top 15 global stocks.

Primary source: Yahoo Finance v8 chart endpoint (zero API key, returns current price, previous close,
intraday high/low, and intraday sparkline in a single request).
Fallback source: Stooq CSV quote endpoint (zero API key).
Cached in memory (60s for snapshot, 5m for historical charts) with backoff on upstream failure.
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import time
from collections.abc import Coroutine
from typing import Any, Callable

import httpx

log = logging.getLogger(__name__)

STOCK_CACHE_SECONDS = 60.0
STOCK_CHART_CACHE_SECONDS = 300.0
FAIL_BACKOFF_SECONDS = 20.0

# (symbol, company_name, stooq_symbol, sector)
TOP_STOCKS: tuple[tuple[str, str, str, str], ...] = (
    ("AAPL", "Apple", "aapl.us", "Tech"),
    ("MSFT", "Microsoft", "msft.us", "Tech"),
    ("NVDA", "NVIDIA", "nvda.us", "AI & Chips"),
    ("GOOGL", "Alphabet", "googl.us", "Tech"),
    ("AMZN", "Amazon", "amzn.us", "Commerce"),
    ("META", "Meta", "meta.us", "Social"),
    ("TSLA", "Tesla", "tsla.us", "Auto & EV"),
    ("BRK-B", "Berkshire", "brk-b.us", "Finance"),
    ("AVGO", "Broadcom", "avgo.us", "Chips"),
    ("JPM", "JPMorgan", "jpm.us", "Banking"),
    ("V", "Visa", "v.us", "Payments"),
    ("LLY", "Eli Lilly", "lly.us", "Health"),
    ("WMT", "Walmart", "wmt.us", "Retail"),
    ("ORCL", "Oracle", "orcl.us", "Cloud"),
    ("NFLX", "Netflix", "nflx.us", "Media"),
)
STOCK_BY_SYM: dict[str, tuple[str, str, str, str]] = {row[0]: row for row in TOP_STOCKS}

VALID_RANGES: dict[str, tuple[str, str]] = {
    "1d": ("1d", "15m"),
    "5d": ("5d", "1h"),
    "1mo": ("1mo", "1d"),
    "3mo": ("3mo", "1d"),
    "1y": ("1y", "1wk"),
}

_UA_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,text/plain,*/*",
}


def _downsample(vals: list[float], target: int = 20) -> list[float]:
    if len(vals) <= target:
        return [round(v, 4) for v in vals]
    step = (len(vals) - 1) / (target - 1)
    out = [round(vals[int(round(i * step))], 4) for i in range(target - 1)]
    out.append(round(vals[-1], 4))
    return out


def _fmt_stock_ts(ts: int, rng: str) -> str:
    g = time.gmtime(ts)
    if rng == "1d":
        return time.strftime("%H:%M", g)
    if rng == "5d":
        return time.strftime("%m-%d %H:00", g)
    return time.strftime("%Y-%m-%d", g) if rng == "1y" else time.strftime("%m-%d", g)


def _pos_float(v: Any) -> float | None:
    try:
        n = float(v)
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


class StockService:
    """Fetches and caches live Top-15 stock quotes, daily sparklines, and multi-range charts."""

    def __init__(self, timeout: float = 8.0, clock: Callable[[], float] = time.time,
                 client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=_UA_HEADERS)
        self._owns_client = client is None
        self._clock = clock
        self._snap_cache: tuple[float, list[dict[str, Any]]] | None = None
        self._snap_failed_at: float = float("-inf")
        self._chart_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
        self._chart_failed_at: dict[tuple[str, str], float] = {}
        self._inflight: dict[Any, asyncio.Task[Any]] = {}

    async def aclose(self) -> None:
        pending = [t for t in self._inflight.values() if not t.done()]
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._inflight.clear()
        if self._owns_client:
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

    async def stock_snapshot(
        self, *, force: bool = False, stale_while_revalidate: bool = False,
    ) -> list[dict[str, Any]]:
        now = self._clock()
        if not force and self._snap_cache and now - self._snap_cache[0] < STOCK_CACHE_SECONDS:
            return self._snap_cache[1]
        stale = self._snap_cache[1] if self._snap_cache and now - self._snap_cache[0] < 86400 else []
        if not force and now - self._snap_failed_at < FAIL_BACKOFF_SECONDS:
            return stale

        async def _load() -> list[dict[str, Any]]:
            t0 = self._clock()
            batch = await self._yahoo_spark_batch()
            sem = asyncio.Semaphore(3)

            async def _one(row: tuple[str, str, str, str]) -> dict[str, Any] | None:
                sym, name, stooq_sym, sector = row
                if sym in batch:
                    return batch[sym]
                async with sem:
                    res = await self._yahoo_quote(sym, name, sector)
                    if res is None:
                        res = await self._stooq_quote(sym, name, stooq_sym, sector)
                    return res

            raw_rows = await asyncio.gather(*(_one(r) for r in TOP_STOCKS), return_exceptions=True)
            items = [r for r in raw_rows if isinstance(r, dict)]
            if items:
                self._snap_cache = (t0, items)
                self._snap_failed_at = float("-inf")
                return items
            self._snap_failed_at = t0
            return stale

        if stale_while_revalidate and not force and stale:
            task = self._inflight.get("stock_snapshot")
            if task is None or task.done():
                bg = asyncio.create_task(_load())
                self._inflight["stock_snapshot"] = bg
                bg.add_done_callback(
                    lambda t: self._inflight.pop("stock_snapshot", None)
                    if self._inflight.get("stock_snapshot") is t else None
                )
            return stale

        snap_res: list[dict[str, Any]] = await self._singleflight("stock_snapshot", _load)
        return snap_res

    async def stock_chart(self, symbol: str, range_key: str = "1d") -> dict[str, Any] | None:
        sym = symbol.upper().strip()
        meta = STOCK_BY_SYM.get(sym)
        if meta is None:
            return None
        rk = range_key if range_key in VALID_RANGES else "1d"
        key = (sym, rk)
        now = self._clock()
        hit = self._chart_cache.get(key)
        if hit and now - hit[0] < STOCK_CHART_CACHE_SECONDS:
            return hit[1]
        stale = hit[1] if hit and now - hit[0] < 3600 else None
        if now - self._chart_failed_at.get(key, float("-inf")) < FAIL_BACKOFF_SECONDS:
            return stale

        _, name, stooq_sym, sector = meta
        y_range, y_int = VALID_RANGES[rk]

        async def _load() -> dict[str, Any] | None:
            t0 = self._clock()
            pts = await self._yahoo_chart_points(sym, y_range, y_int, rk)
            if not pts:
                pts = await self._stooq_chart_points(stooq_sym, rk)
            if pts and len(pts) >= 2:
                prices = [p["price"] for p in pts]
                first, last = prices[0], prices[-1]
                lo, hi = min(prices), max(prices)
                chg = round(((last - first) / first) * 100.0, 2) if first > 0 else 0.0
                vol = round(((hi - lo) / first) * 100.0, 2) if first > 0 else 0.0
                res = {
                    "symbol": sym,
                    "name": name,
                    "sector": sector,
                    "range": rk,
                    "points": pts,
                    "price": last,
                    "open": first,
                    "min": lo,
                    "max": hi,
                    "avg": round(sum(prices) / len(prices), 4),
                    "change_pct": chg,
                    "volatility_pct": vol,
                }
                self._chart_cache[key] = (t0, res)
                self._chart_failed_at.pop(key, None)
                return res
            self._chart_failed_at[key] = t0
            return stale

        chart_res: dict[str, Any] | None = await self._singleflight(("stock_chart", key), _load)
        return chart_res

    async def _yahoo_fetch(self, sym: str, y_range: str, y_int: str) -> dict[str, Any] | None:
        for host in ("query1", "query2"):
            url = (
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}"
                f"?range={y_range}&interval={y_int}&includePrePost=false"
            )
            try:
                r = await self._client.get(url)
                if r.status_code != 200:
                    continue
                data = r.json()
                result = ((data or {}).get("chart") or {}).get("result")
                if isinstance(result, list) and result:
                    return result[0]
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                log.debug("yahoo fetch failed for %s via %s: %s", sym, host, exc)
        return None

    async def _yahoo_spark_batch(self) -> dict[str, dict[str, Any]]:
        """One request for all symbols: far less likely to be rate limited than 15 parallel calls."""
        syms = ",".join(r[0] for r in TOP_STOCKS)
        out: dict[str, dict[str, Any]] = {}
        for host in ("query1", "query2"):
            try:
                r = await self._client.get(
                    f"https://{host}.finance.yahoo.com/v8/finance/spark?symbols={syms}&range=1d&interval=15m")
                if r.status_code != 200:
                    continue
                data = r.json()
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                log.debug("yahoo spark failed via %s: %s", host, exc)
                continue
            if not isinstance(data, dict):
                continue
            for sym, name, _st, sector in TOP_STOCKS:
                d = data.get(sym)
                if not isinstance(d, dict):
                    continue
                closes = [float(c) for c in (d.get("close") or []) if _pos_float(c) is not None]
                if not closes:
                    continue
                px = closes[-1]
                prev = _pos_float(d.get("chartPreviousClose")) or _pos_float(d.get("previousClose")) or closes[0]
                out[sym] = {
                    "symbol": sym, "name": name, "sector": sector, "price": round(px, 4),
                    "change_24h": round(((px - prev) / prev) * 100.0, 2),
                    "high_24h": round(max(closes), 4), "low_24h": round(min(closes), 4),
                    "prev_close": round(prev, 4),
                    "sparkline": _downsample(closes, 18) if len(closes) >= 2 else [round(prev, 4), round(px, 4)],
                }
            if out:
                break
        return out

    async def _yahoo_quote(self, sym: str, name: str, sector: str) -> dict[str, Any] | None:
        res = await self._yahoo_fetch(sym, "1d", "15m")
        if not isinstance(res, dict):
            return None
        raw_meta = res.get("meta")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        quote = (((res.get("indicators") or {}).get("quote") or [{}])[0]) or {}
        closes = [c for c in (quote.get("close") or []) if _pos_float(c) is not None]
        closes_f = [float(c) for c in closes]
        px = _pos_float(meta.get("regularMarketPrice")) or (closes_f[-1] if closes_f else None)
        if px is None:
            return None
        prev = _pos_float(meta.get("chartPreviousClose")) or _pos_float(meta.get("previousClose")) or (
            closes_f[0] if closes_f else px
        )
        chg = round(((px - prev) / prev) * 100.0, 2) if prev and prev > 0 else 0.0
        hi = _pos_float(meta.get("regularMarketDayHigh")) or (max(closes_f) if closes_f else px)
        lo = _pos_float(meta.get("regularMarketDayLow")) or (min(closes_f) if closes_f else px)
        spark = _downsample(closes_f, 18) if len(closes_f) >= 2 else [round(prev, 4), round(px, 4)]
        return {
            "symbol": sym,
            "name": name,
            "sector": sector,
            "price": round(px, 4),
            "change_24h": chg,
            "high_24h": round(hi, 4),
            "low_24h": round(lo, 4),
            "prev_close": round(prev, 4),
            "sparkline": spark,
        }

    async def _yahoo_chart_points(self, sym: str, y_range: str, y_int: str, rk: str) -> list[dict[str, Any]] | None:
        res = await self._yahoo_fetch(sym, y_range, y_int)
        if not isinstance(res, dict):
            return None
        ts_list = res.get("timestamp") or []
        quote = (((res.get("indicators") or {}).get("quote") or [{}])[0]) or {}
        closes = quote.get("close") or []
        if not isinstance(ts_list, list) or not isinstance(closes, list):
            return None
        pts: list[dict[str, Any]] = []
        for ts, c in zip(ts_list, closes, strict=False):
            p = _pos_float(c)
            if p is None:
                continue
            try:
                ti = int(ts)
            except (TypeError, ValueError):
                continue
            pts.append({"ts": ti, "label": _fmt_stock_ts(ti, rk), "price": round(p, 4)})
        if len(pts) > 56:
            step = max(1, len(pts) // 52)
            sampled = pts[::step]
            if sampled[-1] != pts[-1]:
                sampled.append(pts[-1])
            pts = sampled
        return pts if len(pts) >= 2 else None

    async def _stooq_quote(self, sym: str, name: str, stooq_sym: str, sector: str) -> dict[str, Any] | None:
        """Fallback: daily history CSV gives last close, previous close and a real sparkline."""
        url = f"https://stooq.com/q/d/l/?s={stooq_sym}&i=d"
        try:
            r = await self._client.get(url)
            if r.status_code != 200 or not r.text:
                return None
            rows = list(csv.DictReader(io.StringIO(r.text)))
            closes: list[float] = []
            for row in rows[-20:]:
                v = _pos_float(row.get("Close"))
                if v is not None:
                    closes.append(v)
            if len(closes) < 2:
                return None
            px, prev = closes[-1], closes[-2]
            last = rows[-1]
            hi = _pos_float(last.get("High")) or px
            lo = _pos_float(last.get("Low")) or px
            return {
                "symbol": sym,
                "name": name,
                "sector": sector,
                "price": round(px, 4),
                "change_24h": round(((px - prev) / prev) * 100.0, 2),
                "high_24h": round(hi, 4),
                "low_24h": round(lo, 4),
                "prev_close": round(prev, 4),
                "sparkline": _downsample(closes, 18),
            }
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            log.debug("stooq quote failed for %s: %s", sym, exc)
            return None

    async def _stooq_chart_points(self, stooq_sym: str, rk: str) -> list[dict[str, Any]] | None:
        interval = "w" if rk == "1y" else "d"
        url = f"https://stooq.com/q/d/l/?s={stooq_sym}&i={interval}"
        try:
            r = await self._client.get(url)
            if r.status_code != 200 or not r.text:
                return None
            rows = list(csv.DictReader(io.StringIO(r.text)))
            limit = {"1d": 7, "5d": 10, "1mo": 22, "3mo": 64, "1y": 52}.get(rk, 22)
            pts: list[dict[str, Any]] = []
            for row in rows[-limit:]:
                p = _pos_float(row.get("Close"))
                d = str(row.get("Date") or "").strip()
                if p is None or not d:
                    continue
                try:
                    ts = int(time.mktime(time.strptime(d, "%Y-%m-%d")))
                except ValueError:
                    ts = int(self._clock())
                pts.append({"ts": ts, "label": d[5:] if len(d) >= 10 and rk != "1y" else d, "price": round(p, 4)})
            return pts if len(pts) >= 2 else None
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            log.debug("stooq chart failed for %s: %s", stooq_sym, exc)
            return None
