"""v1.7.0: balances of a user's verified wallets, for «My profile» (read-only; the bot never moves money).

TON wallets: TON (Toncenter walletStates) and USDT on TON (Toncenter jetton wallets of the official master).
TRON wallets: TRX and USDT TRC-20 (TronGrid account). Each read is cached for a minute. A balance that cannot be
read is None and is shown as «—», never as 0.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable

import httpx

from ..assets import USDT_TON_MASTER, USDT_TRON_CONTRACT

log = logging.getLogger(__name__)
CACHE_SECONDS = 60


class BalanceService:
    def __init__(self, *, toncenter_url: str = "https://toncenter.com", toncenter_key: str | None = None,
                 trongrid_url: str = "https://api.trongrid.io", trongrid_key: str | None = None,
                 client: httpx.AsyncClient | None = None, clock: Callable[[], float] = time.time) -> None:
        self._tc, self._tg = toncenter_url.rstrip("/"), trongrid_url.rstrip("/")
        self._tc_h = {"X-API-Key": toncenter_key} if toncenter_key else {}
        self._tg_h = {"TRON-PRO-API-KEY": trongrid_key} if trongrid_key else {}
        self._client = client or httpx.AsyncClient(timeout=8.0)
        self._clock = clock
        self._cache: dict[tuple[str, str], tuple[float, dict[str, int | None]]] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, url: str, params: dict[str, Any], headers: dict[str, str]) -> Any:
        try:
            r = await self._client.get(url, params=params, headers=headers)
            return r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("balance read failed: %s", type(exc).__name__)
            return None

    async def wallet(self, chain: str, address: str) -> dict[str, int | None]:
        """{asset code: balance in smallest units or None}."""
        key = (chain, address)
        hit = self._cache.get(key)
        if hit and self._clock() - hit[0] < CACHE_SECONDS:
            return hit[1]
        out = await (self._tron(address) if chain == "tron" else self._ton(address))
        if any(v is not None for v in out.values()):
            self._cache[key] = (self._clock(), out)
        return out

    async def _ton(self, address: str) -> dict[str, int | None]:
        ton: int | None = None
        usdt: int | None = None
        data = await self._get(f"{self._tc}/api/v3/walletStates", {"address": address}, self._tc_h)
        if isinstance(data, dict) and isinstance(data.get("wallets"), list):
            ws = data["wallets"]
            ton = _int(ws[0].get("balance")) if ws and isinstance(ws[0], dict) else 0
        jw = await self._get(f"{self._tc}/api/v3/jetton/wallets",
                             {"owner_address": address, "jetton_address": USDT_TON_MASTER, "limit": 1}, self._tc_h)
        if isinstance(jw, dict) and isinstance(jw.get("jetton_wallets"), list):
            items = jw["jetton_wallets"]
            usdt = _int(items[0].get("balance")) if items and isinstance(items[0], dict) else 0
        return {"TON": ton, "USDT_TON": usdt}

    async def _tron(self, address: str) -> dict[str, int | None]:
        data = await self._get(f"{self._tg}/v1/accounts/{address}", {}, self._tg_h)
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            return {"TRX": None, "USDT_TRON": None}
        if not data["data"]:
            return {"TRX": 0, "USDT_TRON": 0}  # an account that never received anything
        acc = data["data"][0] if isinstance(data["data"][0], dict) else {}
        usdt = 0
        for item in acc.get("trc20") or []:
            if isinstance(item, dict) and USDT_TRON_CONTRACT in item:
                usdt = _int(item[USDT_TRON_CONTRACT]) or 0
        return {"TRX": _int(acc.get("balance", 0)), "USDT_TRON": usdt}


def _int(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    try:
        n = int(str(v))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None
