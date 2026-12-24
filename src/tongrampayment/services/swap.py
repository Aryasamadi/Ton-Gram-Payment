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
from collections import OrderedDict
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from typing import Any, Callable
from urllib.parse import quote, urlencode

import httpx

from ..assets import USDT_TON_MASTER
from ..ton.address import AddressError, parse_address
from ..ton.cell import Cell, CellBuilder, boc_to_base64
from ..ton.comment import build_comment_cell, build_comment_payload

log = logging.getLogger(__name__)

STONFI_API_BASE = "https://api.ston.fi"
STONFI_SIMULATE_URL = f"{STONFI_API_BASE}/v1/swap/simulate"
STONFI_ROUTER_V1 = "EQB3ncyBUTjZUA5EnFKR5_EnOMI9V1tTEAAPaiU71gc4TiUt"
STONFI_PTON_V1_WALLET = "EQARULUYsmJq1RiZ-YiH-IJLcAZUVkVff-KBPwEmmaQGH6aC"
TON_NATIVE_ADDR = "EQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAM9c"
QUOTE_CACHE_SECONDS = 15
ROUTER_CACHE_SECONDS = 3600

# Standard opcodes (TEP-74 Jetton Transfer & STON.fi DEX v1 Router Swap)
OP_JETTON_TRANSFER = 0x0F8A7EA5
OP_STONFI_V1_SWAP = 0x25938561

# Recommended STON.fi v1 & TEP-74 gas reserves (excess TON is automatically refunded on-chain).
JETTON_SEND_TON_NANO = 50_000_000          # 0.05 TON for standard USDT transfer
TON_SEND_FEE_BUFFER_NANO = 15_000_000      # ~0.015 TON safety margin for native TON send
STONFI_V1_TON_TO_JETTON_FWD = 185_000_000  # 0.185 TON forward gas (TON -> USDT)
STONFI_V1_JETTON_TO_TON_GAS = 200_000_000  # 0.20 TON attached gas (USDT -> TON; 0.05 TON jetton + 0.15 fwd)
STONFI_V1_JETTON_TO_TON_FWD = 150_000_000  # 0.15 TON forward gas (USDT -> TON)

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


def build_jetton_transfer_cell(
    jetton_amount: int,
    destination: str,
    response_destination: str,
    *,
    forward_ton_amount: int = 1,
    forward_payload: Cell | None = None,
    query_id: int = 0,
) -> Cell:
    """Build a standard TEP-74 Jetton ``transfer#0f8a7ea5`` message body cell."""
    b = (
        CellBuilder()
        .store_uint(OP_JETTON_TRANSFER, 32)
        .store_uint(query_id & ((1 << 64) - 1), 64)
        .store_coins(int(jetton_amount))
        .store_address(destination)
        .store_address(response_destination)
        .store_bit(0)  # custom_payload:(Maybe ^Cell) = nothing
        .store_coins(int(forward_ton_amount))
    )
    if forward_payload is not None:
        b.store_bit(1).store_ref(forward_payload)
    else:
        b.store_bit(0)
    return b.end()


def build_stonfi_v1_swap_body(
    ask_router_wallet: str,
    min_out_units: int,
    receiver_address: str,
) -> Cell:
    """Build STON.fi DEX v1 Router swap ``ref_msg_data`` cell (op 0x25938561, no referral fee)."""
    return (
        CellBuilder()
        .store_uint(OP_STONFI_V1_SWAP, 32)
        .store_address(ask_router_wallet)
        .store_coins(int(min_out_units))
        .store_address(receiver_address)
        .store_bit(0)  # has_ref = 0 (0% bot fee)
        .end()
    )


def build_ton_transfer_tx(
    to_address: str,
    amount_nano: int,
    comment: str = "",
    *,
    valid_seconds: int = 600,
    now: float | None = None,
) -> dict[str, Any]:
    """Build a TON Connect 2.0 ``SendTransactionRequest`` for native TON transfer."""
    addr_obj, _ = parse_address(to_address)
    msg: dict[str, Any] = {
        "address": addr_obj.friendly(bounceable=False),
        "amount": str(int(amount_nano)),
    }
    clean = (comment or "").strip()[:120]
    if clean:
        msg["payload"] = build_comment_payload(clean)
    ts = int((time.time() if now is None else now) + valid_seconds)
    return {"validUntil": ts, "messages": [msg]}


def build_jetton_transfer_tx(
    sender_jetton_wallet: str,
    to_address: str,
    response_address: str,
    jetton_amount: int,
    comment: str = "",
    *,
    valid_seconds: int = 600,
    query_id: int = 0,
    now: float | None = None,
) -> dict[str, Any]:
    """Build a TON Connect 2.0 ``SendTransactionRequest`` for TEP-74 Jetton (USDT) transfer."""
    jw_addr, _ = parse_address(sender_jetton_wallet)
    clean = (comment or "").strip()[:120]
    fwd_cell = build_comment_cell(clean) if clean else None
    body = build_jetton_transfer_cell(
        jetton_amount=jetton_amount,
        destination=to_address,
        response_destination=response_address,
        forward_ton_amount=1,
        forward_payload=fwd_cell,
        query_id=query_id,
    )
    ts = int((time.time() if now is None else now) + valid_seconds)
    return {
        "validUntil": ts,
        "messages": [{
            "address": jw_addr.friendly(bounceable=True),
            "amount": str(JETTON_SEND_TON_NANO),
            "payload": boc_to_base64(body),
        }],
    }


def build_stonfi_v1_swap_tx(
    from_asset: str,
    offer_units: int,
    min_out_units: int,
    user_address: str,
    router_address: str,
    pton_wallet_address: str,
    router_ask_wallet: str,
    *,
    user_offer_jetton_wallet: str | None = None,
    valid_seconds: int = 600,
    query_id: int = 0,
    now: float | None = None,
) -> dict[str, Any]:
    """Build a TON Connect 2.0 ``SendTransactionRequest`` for a STON.fi DEX v1 swap."""
    f_norm = normalize_swap_asset(from_asset)
    swap_body = build_stonfi_v1_swap_body(router_ask_wallet, min_out_units, user_address)
    if f_norm == "TON":
        target_addr, _ = parse_address(pton_wallet_address)
        outer = build_jetton_transfer_cell(
            jetton_amount=offer_units,
            destination=router_address,
            response_destination=user_address,
            forward_ton_amount=STONFI_V1_TON_TO_JETTON_FWD,
            forward_payload=swap_body,
            query_id=query_id,
        )
        attached = int(offer_units) + STONFI_V1_TON_TO_JETTON_FWD
    else:
        if not user_offer_jetton_wallet:
            raise ValueError("user_offer_jetton_wallet is required for Jetton -> TON swaps")
        target_addr, _ = parse_address(user_offer_jetton_wallet)
        outer = build_jetton_transfer_cell(
            jetton_amount=offer_units,
            destination=router_address,
            response_destination=user_address,
            forward_ton_amount=STONFI_V1_JETTON_TO_TON_FWD,
            forward_payload=swap_body,
            query_id=query_id,
        )
        attached = STONFI_V1_JETTON_TO_TON_GAS
    ts = int((time.time() if now is None else now) + valid_seconds)
    return {
        "validUntil": ts,
        "messages": [{
            "address": target_addr.friendly(bounceable=True),
            "amount": str(attached),
            "payload": boc_to_base64(outer),
        }],
    }


class SwapService:
    """Lightweight non-custodial TON <-> USDT quote simulator & STON.fi v1 TON Connect tx builder."""

    _MAX_QUOTE_CACHE = 512
    _MAX_ROUTER_CACHE = 64
    _MAX_JW_CACHE = 4096

    def __init__(
        self,
        *,
        prices: Any = None,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._prices = prices
        self._client = client or httpx.AsyncClient(timeout=3.0)
        self._owns_client = client is None
        self._clock = clock
        self._cache: OrderedDict[tuple[str, str, str], tuple[float, dict[str, Any]]] = OrderedDict()
        self._router_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._jw_cache: OrderedDict[tuple[str, str], str] = OrderedDict()

    @staticmethod
    def _lru_put(cache: OrderedDict[Any, Any], key: Any, val: Any, limit: int) -> None:
        cache[key] = val
        cache.move_to_end(key)
        while len(cache) > limit:
            cache.popitem(last=False)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def resolve_jetton_wallet(self, jetton_master: str, owner_address: str) -> str | None:
        """Resolve a Jetton wallet address via STON.fi public API (cached in memory)."""
        try:
            m_raw = parse_address(jetton_master)[0].raw
            o_obj = parse_address(owner_address)[0]
        except AddressError:
            return None
        key = (m_raw, o_obj.raw)
        cached = self._jw_cache.get(key)
        if cached:
            self._jw_cache.move_to_end(key)
            return cached
        try:
            r = await self._client.get(
                f"{STONFI_API_BASE}/v1/jetton/{jetton_master}/address",
                params={"owner_address": o_obj.friendly(bounceable=True)},
            )
            if r.status_code != 200:
                return None
            data = r.json()
            addr = data.get("address") if isinstance(data, dict) else None
            if isinstance(addr, str) and addr.strip():
                parse_address(addr)
                clean = addr.strip()
                self._lru_put(self._jw_cache, key, clean, self._MAX_JW_CACHE)
                return clean
        except Exception as exc:  # noqa: BLE001
            log.debug("STON.fi jetton wallet lookup failed: %s", exc)
        return None

    async def _router_info(self, router_address: str) -> dict[str, Any] | None:
        now = self._clock()
        hit = self._router_cache.get(router_address)
        if hit and now - hit[0] < ROUTER_CACHE_SECONDS:
            self._router_cache.move_to_end(router_address)
            return hit[1]
        try:
            r = await self._client.get(f"{STONFI_API_BASE}/v1/routers/{router_address}")
            if r.status_code == 200:
                data = r.json()
                info = data.get("router") if isinstance(data, dict) and isinstance(data.get("router"), dict) else data
                if isinstance(info, dict) and info.get("pton_wallet_address"):
                    self._lru_put(self._router_cache, router_address, (now, info), self._MAX_ROUTER_CACHE)
                    return info
        except Exception as exc:  # noqa: BLE001
            log.debug("STON.fi router info failed: %s", exc)
        return None

    async def quote(self, from_asset: str, to_asset: str, amount_raw: str | Decimal,
                    *, dex_v2: bool | None = None) -> dict[str, Any]:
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
        cache_key = (f_norm, t_norm, f"{amt_str}:{dex_v2}")
        now = self._clock()
        hit = self._cache.get(cache_key)
        if hit and now - hit[0] < QUOTE_CACHE_SECONDS:
            self._cache.move_to_end(cache_key)
            return dict(hit[1])

        links = build_swap_links(f_norm, t_norm, amt_str)
        result = await self._stonfi_quote(f_norm, t_norm, amt, amt_str, links, dex_v2=dex_v2)
        if result is None:
            result = await self._price_fallback_quote(f_norm, t_norm, amt, amt_str, links)
        self._lru_put(self._cache, cache_key, (now, result), self._MAX_QUOTE_CACHE)
        return dict(result)

    async def build_swap_tx(
        self,
        from_asset: str,
        to_asset: str,
        amount_raw: str | Decimal,
        user_address: str,
        *,
        jetton_wallet_resolver: Callable[[str], Any] | None = None,
    ) -> dict[str, Any]:
        """Simulate a STON.fi v1 swap and build a ready-to-sign TON Connect 2.0 transaction."""
        f_norm = normalize_swap_asset(from_asset)
        t_norm = normalize_swap_asset(to_asset)
        if f_norm == t_norm:
            raise ValueError("Source and destination assets must differ")
        user_obj, _ = parse_address(user_address)
        user_friendly = user_obj.friendly(bounceable=False)

        q = await self.quote(f_norm, t_norm, amount_raw, dex_v2=False)
        if q.get("source") != "ston.fi" or not q.get("offer_units") or not q.get("min_ask_units"):
            raise ValueError("swap_quote_unavailable")

        router_addr = str(q.get("router_address") or STONFI_ROUTER_V1)
        info = await self._router_info(router_addr)
        if info is not None and int(info.get("major_version") or 1) != 1:
            raise ValueError("unsupported_router_version")
        pton_wallet = str((info or {}).get("pton_wallet_address") or STONFI_PTON_V1_WALLET)

        async def _usdt_wallet(owner: str) -> str | None:
            if jetton_wallet_resolver is not None:
                try:
                    raw = await jetton_wallet_resolver(parse_address(owner)[0].raw)
                    if raw:
                        return str(raw)
                except Exception:  # noqa: BLE001
                    pass
            return await self.resolve_jetton_wallet(USDT_TON_MASTER, owner)

        if f_norm == "TON":
            router_ask_wallet = await _usdt_wallet(router_addr)
            if not router_ask_wallet:
                raise ValueError("router_wallet_unavailable")
            user_offer_jw = None
        else:
            router_ask_wallet = pton_wallet
            user_offer_jw = await _usdt_wallet(user_friendly)
            if not user_offer_jw:
                raise ValueError("sender_jetton_wallet_unavailable")

        tx = build_stonfi_v1_swap_tx(
            from_asset=f_norm,
            offer_units=int(q["offer_units"]),
            min_out_units=int(q["min_ask_units"]),
            user_address=user_friendly,
            router_address=router_addr,
            pton_wallet_address=pton_wallet,
            router_ask_wallet=router_ask_wallet,
            user_offer_jetton_wallet=user_offer_jw,
            query_id=int(self._clock() * 1000) & ((1 << 64) - 1),
            now=self._clock(),
        )
        return {
            "ok": True,
            "tx": tx,
            "quote": q,
            "dex": "stonfi_v1",
            "router_address": router_addr,
        }

    async def _stonfi_quote(
        self,
        f_norm: str,
        t_norm: str,
        amt: Decimal,
        amt_str: str,
        links: dict[str, str],
        *,
        dex_v2: bool | None = None,
    ) -> dict[str, Any] | None:
        units = int((amt * (Decimal(10) ** _DECIMALS[f_norm])).to_integral_value(rounding=ROUND_DOWN))
        if units <= 0:
            return None
        params: dict[str, str] = {
            "offer_address": _STONFI_ADDR[f_norm],
            "ask_address": _STONFI_ADDR[t_norm],
            "units": str(units),
            "slippage_tolerance": "0.01",
        }
        if dex_v2 is not None:
            params["dex_v2"] = "true" if dex_v2 else "false"
        try:
            r = await self._client.post(STONFI_SIMULATE_URL, params=params)
            if r.status_code != 200:
                return None
            data = r.json()
            if not isinstance(data, dict) or not data.get("ask_units"):
                return None
            ask_units_int = int(str(data["ask_units"]))
            min_ask_int = int(str(data.get("min_ask_units") or int(ask_units_int * 99 // 100)))
            if ask_units_int <= 0 or min_ask_int <= 0:
                return None
            out_dec = Decimal(ask_units_int) / (Decimal(10) ** _DECIMALS[t_norm])
            min_dec = Decimal(min_ask_int) / (Decimal(10) ** _DECIMALS[t_norm])
            rate_dec = out_dec / amt if amt > 0 else Decimal(0)
            impact = str(data.get("price_impact") or "0")
            gas_nano = STONFI_V1_TON_TO_JETTON_FWD if f_norm == "TON" else STONFI_V1_JETTON_TO_TON_GAS
            return {
                "ok": True,
                "from": f_norm,
                "to": t_norm,
                "amount_in": amt_str,
                "amount_out": _fmt_dec(out_dec, 4),
                "min_amount_out": _fmt_dec(min_dec, 4),
                "offer_units": units,
                "ask_units": ask_units_int,
                "min_ask_units": min_ask_int,
                "router_address": str(data.get("router_address") or ""),
                "rate": _fmt_dec(rate_dec, 6),
                "price_impact": impact,
                "gas_nano": gas_nano,
                "gas_ton": _fmt_dec(Decimal(gas_nano) / Decimal(10**9), 3),
                "pool_fee": "~0.3%",
                "bot_fee": "0%",
                "slippage_pct": "1%",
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
        gas_nano = STONFI_V1_TON_TO_JETTON_FWD if f_norm == "TON" else STONFI_V1_JETTON_TO_TON_GAS
        gas_ton = _fmt_dec(Decimal(gas_nano) / Decimal(10**9), 3)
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
            min_dec = out_dec * Decimal("0.99")
            return {
                "ok": True,
                "from": f_norm,
                "to": t_norm,
                "amount_in": amt_str,
                "amount_out": _fmt_dec(out_dec, 4),
                "min_amount_out": _fmt_dec(min_dec, 4),
                "rate": _fmt_dec(rate_dec, 6),
                "price_impact": "~0.3%",
                "gas_nano": gas_nano,
                "gas_ton": gas_ton,
                "pool_fee": "~0.3%",
                "bot_fee": "0%",
                "slippage_pct": "1%",
                "source": "market_estimate",
                "links": links,
            }
        return {
            "ok": True,
            "from": f_norm,
            "to": t_norm,
            "amount_in": amt_str,
            "amount_out": None,
            "min_amount_out": None,
            "rate": None,
            "price_impact": None,
            "gas_nano": gas_nano,
            "gas_ton": gas_ton,
            "pool_fee": "~0.3%",
            "bot_fee": "0%",
            "slippage_pct": "1%",
            "source": "unavailable",
            "links": links,
        }
