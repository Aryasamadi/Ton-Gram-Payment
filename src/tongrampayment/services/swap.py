"""Non-custodial TON DEX swap quote simulator and transfer/swap deep-link builder (v2.2.0).

Never holds private keys, never custodies funds, and never charges a fee:
* Quotes TON <-> USDT (TON Jetton) via STON.fi public ``/v1/swap/simulate`` API with short
  timeout and automatic graceful fallback to live ``PriceService`` rates.
* Builds official universal deep links for Tonkeeper, MyTonWallet, STON.fi, and DeDust so
  users sign and execute every swap or transfer directly in their own wallet.
"""
from __future__ import annotations

import logging
import time
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from typing import Any, Callable
from urllib.parse import quote, urlencode

import httpx

from ..assets import USDT_TON_MASTER
from ..ton.address import parse_address

log = logging.getLogger(__name__)

STONFI_SIMULATE_URL = "https://api.ston.fi/v1/swap/simulate"
TON_NATIVE_ADDR = "EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c"
QUOTE_CACHE_SECONDS = 15

_DECIMALS = {"TON": 9, "USDT": 6}
_STONFI_ADDR = {"TON": TON_NATIVE_ADDR, "USDT": USDT_TON_MASTER}
_STONFI_PARAM = {"TON": "TON", "USDT": USDT_TON_MASTER}


def normalize_swap_asset(asset: str) -> str:
    a = (asset or "").strip().upper()
    if a in ("USDT", "USDT_TON"):
        return "USDT"
    if a == "TON":
        return "TON"
    raise ValueError(f"Unsupported swap asset: {asset}")


def _fmt_dec(val: Decimal, max_places: int = 6) -> str:
    q = Decimal(10) ** (-max_places)
    s = format(val.quantize(q, rounding=ROUND_DOWN), "f")
    return s.rstrip("0").rstrip(".") or "0"


def build_swap_links(from_asset: str, to_asset: str, amount_str: str) -> dict[str, str]:
    """Official non-custodial TON DEX swap URLs (STON.fi & DeDust)."""
    f_norm = normalize_swap_asset(from_asset)
    t_norm = normalize_swap_asset(to_asset)
    q = urlencode({
        "chartVisible": "false",
        "ft": _STONFI_PARAM[f_norm],
        "tt": _STONFI_PARAM[t_norm],
        "fa": amount_str,
    }, quote_via=quote)
    return {
        "stonfi": f"https://app.ston.fi/swap?{q}",
        "dedust": f"https://dedust.io/swap/{_STONFI_PARAM[f_norm]}/{_STONFI_PARAM[t_norm]}",
    }


def build_ton_send_links(
    to_address: str,
    asset_code: str,
    amount_units: int,
    comment: str = "",
) -> dict[str, str]:
    """Build universal non-custodial TON/USDT-Jetton transfer deep links."""
    addr_obj, _ = parse_address(to_address)
    friendly = addr_obj.friendly(bounceable=False)
    norm_asset = (asset_code or "TON").strip().upper()
    params: dict[str, str] = {"amount": str(int(amount_units))}
    if norm_asset in ("USDT", "USDT_TON"):
        params = {"jetton": USDT_TON_MASTER, **params}
    clean_comment = (comment or "").strip()[:120]
    if clean_comment:
        params["text"] = clean_comment
    q = urlencode(params, quote_via=quote)
    return {
        "tonkeeper": f"https://app.tonkeeper.com/transfer/{friendly}?{q}",
        "mytonwallet": f"https://mytonwallet.app/transfer/{friendly}?{q}",
        "ton": f"ton://transfer/{friendly}?{q}",
    }


class SwapService:
    """Lightweight non-custodial TON <-> USDT quote simulator with STON.fi + PriceService fallback."""

    def __init__(
        self,
        *,
        prices: Any = None,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._prices = prices
        self._client = client or httpx.AsyncClient(timeout=2.5)
        self._owns_client = client is None
        self._clock = clock
        self._cache: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def quote(self, from_asset: str, to_asset: str, amount_raw: str | Decimal) -> dict[str, Any]:
        f_norm = normalize_swap_asset(from_asset)
        t_norm = normalize_swap_asset(to_asset)
        if f_norm == t_norm:
            raise ValueError("Source and destination assets must differ")
        try:
            amt = amount_raw if isinstance(amount_raw, Decimal) else Decimal(str(amount_raw).strip())
        except InvalidOperation as exc:
            raise ValueError("Invalid amount") from exc
        if amt <= 0 or amt > Decimal("1000000"):
            raise ValueError("Amount out of range")

        amt_str = _fmt_dec(amt, _DECIMALS[f_norm])
        cache_key = (f_norm, t_norm, amt_str)
        now = self._clock()
        hit = self._cache.get(cache_key)
        if hit and now - hit[0] < QUOTE_CACHE_SECONDS:
            return dict(hit[1])

        links = build_swap_links(f_norm, t_norm, amt_str)
        result = await self._stonfi_quote(f_norm, t_norm, amt, amt_str, links)
        if result is None:
            result = await self._price_fallback_quote(f_norm, t_norm, amt, amt_str, links)
        self._cache[cache_key] = (now, result)
        return dict(result)

    async def _stonfi_quote(
        self,
        f_norm: str,
        t_norm: str,
        amt: Decimal,
        amt_str: str,
        links: dict[str, str],
    ) -> dict[str, Any] | None:
        units = int((amt * (Decimal(10) ** _DECIMALS[f_norm])).to_integral_value(rounding=ROUND_DOWN))
        if units <= 0:
            return None
        try:
            r = await self._client.post(
                STONFI_SIMULATE_URL,
                params={
                    "offer_address": _STONFI_ADDR[f_norm],
                    "ask_address": _STONFI_ADDR[t_norm],
                    "units": str(units),
                    "slippage_tolerance": "0.01",
                },
            )
            if r.status_code != 200:
                return None
            data = r.json()
            if not isinstance(data, dict) or not data.get("ask_units"):
                return None
            ask_units = Decimal(str(data["ask_units"]))
            out_dec = ask_units / (Decimal(10) ** _DECIMALS[t_norm])
            rate_dec = out_dec / amt if amt > 0 else Decimal(0)
            impact = str(data.get("price_impact") or "0")
            return {
                "ok": True,
                "from": f_norm,
                "to": t_norm,
                "amount_in": amt_str,
                "amount_out": _fmt_dec(out_dec, 4),
                "rate": _fmt_dec(rate_dec, 6),
                "price_impact": impact,
                "source": "ston.fi",
                "links": links,
            }
        except Exception as exc:  # noqa: BLE001
            log.debug("STON.fi swap simulate failed (%s->%s): %s", f_norm, t_norm, exc)
            return None

    async def _price_fallback_quote(
        self,
        f_norm: str,
        t_norm: str,
        amt: Decimal,
        amt_str: str,
        links: dict[str, str],
    ) -> dict[str, Any]:
        ton_usd: Decimal | None = None
        if self._prices is not None:
            try:
                ton_usd = await self._prices.usd_rate("TON")
            except Exception:  # noqa: BLE001
                ton_usd = None
        if ton_usd is not None and ton_usd > 0:
            # Apply 0.3% typical DEX pool fee estimate for conservative fallback display.
            if f_norm == "TON" and t_norm == "USDT":
                out_dec = amt * ton_usd * Decimal("0.997")
                rate_dec = ton_usd
            else:
                out_dec = (amt / ton_usd) * Decimal("0.997")
                rate_dec = Decimal(1) / ton_usd
            return {
                "ok": True,
                "from": f_norm,
                "to": t_norm,
                "amount_in": amt_str,
                "amount_out": _fmt_dec(out_dec, 4),
                "rate": _fmt_dec(rate_dec, 6),
                "price_impact": "~0.3%",
                "source": "market_estimate",
                "links": links,
            }
        return {
            "ok": True,
            "from": f_norm,
            "to": t_norm,
            "amount_in": amt_str,
            "amount_out": None,
            "rate": None,
            "price_impact": None,
            "source": "unavailable",
            "links": links,
        }
