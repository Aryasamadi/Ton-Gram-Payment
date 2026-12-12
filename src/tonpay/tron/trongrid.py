"""TronGrid client (read-only). Docs: developers.tron.network (TronGrid v1 API, Solidity HTTP API).

* Candidate discovery: ``GET /v1/accounts/{address}/transactions`` (TRX) and
  ``GET /v1/accounts/{address}/transactions/trc20`` (TRC-20), with ``only_confirmed=true``, ``only_to`` or
  ``only_from``, ``min_timestamp`` (ms), ``order_by=block_timestamp,asc``, ``limit`` (max 200) and
  ``fingerprint`` pagination (other parameters unchanged between pages).
* Evidence: ``POST /walletsolidity/gettransactionbyid`` and ``/walletsolidity/gettransactioninfobyid``;
  head: ``POST /walletsolidity/getnowblock``. Only solidified (irreversible) data is ever credited.
The API key (optional but strongly recommended) is sent in the ``TRON-PRO-API-KEY`` header.
"""
from __future__ import annotations

from typing import Any

import httpx

from ..assets import USDT_TRON_CONTRACT
from ..security.redact import register_secret
from ..ton.providers.base import AsyncTokenBucket, ProviderError
from ..ton.providers.http import request_json
from .address import canonical_or_none, hex_to_base58

PAGE = 200


class TronGrid:
    name = "trongrid"

    def __init__(self, base_url: str, api_key: str | None, *, rps: float = 3.0, transport: Any = None,
                 timeout: float = 15.0) -> None:
        headers = {"Accept": "application/json"}
        if api_key:
            register_secret(api_key)
            headers["TRON-PRO-API-KEY"] = api_key
        self.has_key = bool(api_key)
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(base_url=self.base_url, headers=headers, timeout=timeout,
                                        transport=transport)
        self.bucket = AsyncTokenBucket(rps)

    async def _get(self, path: str, params: dict[str, Any]) -> Any:
        await self.bucket.acquire()
        return await request_json(self.client, "GET", path, params=params)

    async def _post(self, path: str, body: dict[str, Any]) -> Any:
        await self.bucket.acquire()
        return await request_json(self.client, "POST", path, json_body=body)

    async def solid_head(self) -> tuple[int, int]:
        """(number, timestamp seconds) of the latest solidified block."""
        data = await self._post("/walletsolidity/getnowblock", {})
        raw = (((data or {}).get("block_header") or {}).get("raw_data") or {}) if isinstance(data, dict) else {}
        num, ts = raw.get("number"), raw.get("timestamp")
        if not isinstance(num, int) or not isinstance(ts, int) or num <= 0:
            raise ProviderError("TronGrid: malformed getnowblock answer")
        return num, ts // 1000

    async def tx_body(self, txid: str) -> dict[str, Any]:
        data = await self._post("/walletsolidity/gettransactionbyid", {"value": txid})
        return data if isinstance(data, dict) else {}

    async def tx_info(self, txid: str) -> dict[str, Any]:
        data = await self._post("/walletsolidity/gettransactioninfobyid", {"value": txid})
        return data if isinstance(data, dict) else {}

    async def _pages(self, path: str, params: dict[str, Any], max_pages: int) -> tuple[list[dict[str, Any]], bool]:
        items: list[dict[str, Any]] = []
        p = dict(params)
        for _ in range(max_pages):
            data = await self._get(path, p)
            if not isinstance(data, dict) or data.get("success") is False or not isinstance(data.get("data"), list):
                raise ProviderError("TronGrid: malformed list answer")
            items.extend(x for x in data["data"] if isinstance(x, dict))
            fp = (data.get("meta") or {}).get("fingerprint") if isinstance(data.get("meta"), dict) else None
            if not fp or len(data["data"]) < int(p.get("limit", PAGE)):
                return items, True
            p = {**params, "fingerprint": fp}
        return items, False  # more pages remain: the caller must not claim full coverage

    async def list_trx_in(self, address: str, since_ms: int, max_pages: int = 5) -> tuple[list[tuple[str, int]], bool]:
        """Confirmed incoming TRX transfers to ``address``: [(txid, block time seconds)], complete."""
        items, complete = await self._pages(f"/v1/accounts/{address}/transactions", {
            "only_confirmed": "true", "only_to": "true", "min_timestamp": max(0, int(since_ms)),
            "order_by": "block_timestamp,asc", "limit": PAGE}, max_pages)
        out = []
        for x in items:
            raw = x.get("raw_data") if isinstance(x.get("raw_data"), dict) else {}
            cs = raw.get("contract") if isinstance(raw.get("contract"), list) else []
            if len(cs) != 1 or not isinstance(cs[0], dict) or cs[0].get("type") != "TransferContract":
                continue
            val = ((cs[0].get("parameter") or {}).get("value") or {}) if isinstance(cs[0].get("parameter"), dict) else {}
            txid = str(x.get("txID") or "").lower()
            if hex_to_base58(val.get("to_address")) == address and len(txid) == 64:
                out.append((txid, int(x.get("block_timestamp") or 0) // 1000))
        return out, complete

    async def list_usdt(self, address: str, since_ms: int, direction: str = "to",
                        max_pages: int = 5) -> tuple[list[tuple[str, int]], bool]:
        """Confirmed TRC-20 transfers of the official USDT contract to/from ``address``."""
        flag = "only_to" if direction == "to" else "only_from"
        items, complete = await self._pages(f"/v1/accounts/{address}/transactions/trc20", {
            "only_confirmed": "true", flag: "true", "contract_address": USDT_TRON_CONTRACT,
            "min_timestamp": max(0, int(since_ms)), "order_by": "block_timestamp,asc", "limit": PAGE}, max_pages)
        out = []
        for x in items:
            token = x.get("token_info") if isinstance(x.get("token_info"), dict) else {}
            if x.get("type") != "Transfer" or token.get("address") != USDT_TRON_CONTRACT:
                continue  # Approval records, or another token: never a USDT payment
            side = canonical_or_none(x.get("to") if direction == "to" else x.get("from"))
            txid = str(x.get("transaction_id") or "").lower()
            if side == address and len(txid) == 64:
                out.append((txid, int(x.get("block_timestamp") or 0) // 1000))
        return out, complete

    async def ping(self) -> str:
        num, ts = await self.solid_head()
        return f"solidified block {num}"

    async def aclose(self) -> None:
        await self.client.aclose()


def make_tron(settings: Any, transport: Any = None) -> TronGrid | None:
    """Client for the configured TronGrid endpoint, or None when no TRON asset is enabled."""
    if not ({"TRX", "USDT_TRON"} & set(settings.enabled_assets)):
        return None
    return TronGrid(settings.trongrid_base_url, settings.trongrid_api_key, rps=settings.trongrid_rps,
                    transport=transport)
