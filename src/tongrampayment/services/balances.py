"""v1.7.0: balances of a user's verified wallets, for «My profile» (read-only; the bot never moves money).

TON wallets: TON (Toncenter walletStates) and USDT on TON (Toncenter jetton wallets of the official master).
TRON wallets: TRX and USDT TRC-20 (TronGrid account). Each read is cached for a minute. A balance that cannot be
read is None and is shown as «—», never as 0.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

import httpx

from ..assets import USDT_TON_MASTER, USDT_TON_MASTER_RAW, USDT_TRON_CONTRACT
from ..security.crypto import CryptoError, SecretBox
from ..security.redact import register_secret
from ..store.base import Store
from ..ton.address import AddressError, same_address
from ..ton.providers.registry import key_context
from ..tron.trongrid import stored_trongrid_key

log = logging.getLogger(__name__)
CACHE_SECONDS = 60
FAIL_BACKOFF_SECONDS = 15
MAX_CACHE_ENTRIES = 2000


class BalanceService:
    def __init__(self, *, toncenter_url: str = "https://toncenter.com", toncenter_key: str | None = None,
                 trongrid_url: str = "https://api.trongrid.io", trongrid_key: str | None = None,
                 client: httpx.AsyncClient | None = None, clock: Callable[[], float] = time.time) -> None:
        self._tc, self._tg = toncenter_url.rstrip("/"), trongrid_url.rstrip("/")
        if toncenter_key:
            register_secret(toncenter_key)
        if trongrid_key:
            register_secret(trongrid_key)
        self._tc_h = {"X-API-Key": toncenter_key} if toncenter_key else {}
        self._tg_h = {"TRON-PRO-API-KEY": trongrid_key} if trongrid_key else {}
        self._client = client or httpx.AsyncClient(timeout=6.0)
        self._clock = clock
        self._cache: dict[tuple[str, str], tuple[float, dict[str, int | None]]] = {}
        self._failed_at: dict[tuple[str, str], float] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, url: str, params: dict[str, Any], headers: dict[str, str]) -> Any:
        try:
            r = await self._client.get(url, params=params, headers=headers)
            return r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("balance read failed: %s", type(exc).__name__)
            return None

    def _empty(self, chain: str) -> dict[str, int | None]:
        return {"TRX": None, "USDT_TRON": None} if chain == "tron" else {"TON": None, "USDT_TON": None}

    async def wallet(self, chain: str, address: str, *, force: bool = False) -> dict[str, int | None]:
        """{asset code: balance in smallest units or None}."""
        key = (chain, address)
        now = self._clock()
        hit = self._cache.get(key)
        if not force and hit:
            ttl = CACHE_SECONDS if all(v is not None for v in hit[1].values()) else 5
            if now - hit[0] < ttl:
                return hit[1]
        failed = self._failed_at.get(key)
        if not force and failed is not None and now - failed < FAIL_BACKOFF_SECONDS:
            return hit[1] if hit else self._empty(chain)
        out = await (self._tron(address) if chain == "tron" else self._ton(address))
        # Preserve recently known non-None balances if one sub-request hit a transient rate limit.
        if hit and now - hit[0] < 600:
            for k, v in list(out.items()):
                if v is None and hit[1].get(k) is not None:
                    out[k] = hit[1][k]
        if any(v is not None for v in out.values()):
            if len(self._cache) >= MAX_CACHE_ENTRIES and key not in self._cache:
                oldest = min(self._cache.items(), key=lambda kv: kv[1][0])[0]
                self._cache.pop(oldest, None)
            self._cache[key] = (self._clock(), out)
            self._failed_at.pop(key, None)
            return out
        if len(self._failed_at) >= MAX_CACHE_ENTRIES:
            self._failed_at.clear()
        self._failed_at[key] = self._clock()
        return hit[1] if hit else out

    async def _ton(self, address: str) -> dict[str, int | None]:
        ton: int | None = None
        usdt: int | None = None
        data, jw = await asyncio.gather(
            self._get(f"{self._tc}/api/v3/walletStates", {"address": address}, self._tc_h),
            self._get(f"{self._tc}/api/v3/jetton/wallets",
                      {"owner_address": address, "jetton_address": USDT_TON_MASTER, "limit": 10}, self._tc_h),
        )
        if isinstance(data, dict) and isinstance(data.get("wallets"), list):
            ws = data["wallets"]
            if ws and isinstance(ws[0], dict):
                ton = _int(ws[0].get("balance"))
            else:
                # Some W5 / Telegram Wallet or uninitialized accounts return empty from walletStates;
                # fall back to accountStates so real TON balances are never misread as 0.
                acc = await self._get(f"{self._tc}/api/v3/accountStates", {"address": address}, self._tc_h)
                if isinstance(acc, dict) and isinstance(acc.get("accounts"), list):
                    accs = acc["accounts"]
                    ton = _int(accs[0].get("balance")) if accs and isinstance(accs[0], dict) else 0
                else:
                    ton = None
        if isinstance(jw, dict) and isinstance(jw.get("jetton_wallets"), list):
            usdt = 0
            for item in jw["jetton_wallets"]:
                if not isinstance(item, dict):
                    continue
                master = item.get("jetton") or item.get("jetton_master")
                if master is not None:
                    try:
                        if not same_address(str(master), USDT_TON_MASTER_RAW):
                            continue
                    except AddressError:
                        continue
                owner = item.get("owner")
                if owner is not None:
                    try:
                        if not same_address(str(owner), address):
                            continue
                    except AddressError:
                        continue
                bal = _int(item.get("balance"))
                if bal is not None:
                    usdt = bal
                    break

        # TonAPI fallback whenever Toncenter rate-limits (429) or fails on TON or USDT.
        fb_tasks: list[tuple[str, Any]] = []
        if ton is None:
            fb_tasks.append(("ton", self._get(f"https://tonapi.io/v2/accounts/{address}", {}, {})))
        if usdt is None:
            fb_tasks.append(("usdt", self._get(f"https://tonapi.io/v2/accounts/{address}/jettons", {}, {})))
        if fb_tasks:
            fb_res = await asyncio.gather(*(t for _, t in fb_tasks))
            for (kind, _), body in zip(fb_tasks, fb_res, strict=True):
                if kind == "ton" and isinstance(body, dict):
                    ton = _int(body.get("balance"))
                elif kind == "usdt" and isinstance(body, dict) and isinstance(body.get("balances"), list):
                    usdt = 0
                    for item in body["balances"]:
                        if not isinstance(item, dict):
                            continue
                        jet = item.get("jetton")
                        jaddr = jet.get("address") if isinstance(jet, dict) else None
                        if not jaddr:
                            continue
                        try:
                            if not same_address(str(jaddr), USDT_TON_MASTER_RAW):
                                continue
                        except AddressError:
                            continue
                        bal = _int(item.get("balance"))
                        if bal is not None:
                            usdt = bal
                            break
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


async def make_balance_service_from_store(settings: Any, store: Store, box: SecretBox) -> BalanceService:
    """Build BalanceService using the latest admin-configured Toncenter and TronGrid keys (with env fallback)."""
    tc_url = settings.toncenter_base_url
    tc_key = settings.toncenter_bootstrap_key
    for row in await store.list_providers():
        if row.enabled and row.kind == "toncenter_v3":
            tc_url = row.base_url
            if row.api_key_enc:
                try:
                    tc_key = box.decrypt(row.api_key_enc, key_context(row.name))
                except CryptoError:
                    pass
            break
    tg_key, _ = await stored_trongrid_key(store, box)
    return BalanceService(toncenter_url=tc_url, toncenter_key=tc_key, trongrid_url=settings.trongrid_base_url,
                          trongrid_key=tg_key or settings.trongrid_api_key)


def _int(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    try:
        n = int(str(v))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None
