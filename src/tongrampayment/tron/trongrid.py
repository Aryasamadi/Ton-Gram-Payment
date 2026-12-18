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

import base64
import logging
from typing import Any

import httpx

from ..assets import USDT_TRON_CONTRACT
from ..security.crypto import mask_secret
from ..security.redact import register_secret
from ..ton.providers.base import AsyncTokenBucket, ProviderError
from ..ton.providers.http import request_json
from .address import canonical_or_none, hex_to_base58

log = logging.getLogger(__name__)
PAGE = 200


class TronGrid:
    name = "trongrid"

    def __init__(self, base_url: str, api_key: str | None, *, rps: float = 3.0, transport: Any = None,
                 timeout: float = 15.0, fallback_api_key: str | None = None,
                 enable_public_fallback: bool = True) -> None:
        headers = {"Accept": "application/json"}
        if api_key:
            register_secret(api_key)
            headers["TRON-PRO-API-KEY"] = api_key
        self.has_key = bool(api_key)
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(base_url=self.base_url, headers=headers, timeout=timeout,
                                        transport=transport)
        self.bucket = AsyncTokenBucket(rps)
        # Fallback client: when the user's primary API key fails/rate-limits/401s, transparently fail over
        # to the system fallback key (if distinct) or the keyless public TronGrid endpoint.
        self.fallback_client: httpx.AsyncClient | None = None
        self.fallback_bucket: AsyncTokenBucket | None = None
        if self.has_key and (fallback_api_key or enable_public_fallback):
            fb_headers = {"Accept": "application/json"}
            if fallback_api_key and fallback_api_key != api_key:
                register_secret(fallback_api_key)
                fb_headers["TRON-PRO-API-KEY"] = fallback_api_key
                fb_rps = min(rps, 3.0)
            else:
                fb_rps = 1.0
            self.fallback_client = httpx.AsyncClient(base_url=self.base_url, headers=fb_headers,
                                                     timeout=timeout, transport=transport)
            self.fallback_bucket = AsyncTokenBucket(fb_rps)

    async def _call(self, method: str, path: str, *, params: dict[str, Any] | None = None,
                    json_body: dict[str, Any] | None = None) -> Any:
        await self.bucket.acquire()
        try:
            return await request_json(self.client, method, path, params=params, json_body=json_body)
        except ProviderError as primary_exc:
            if self.fallback_client is None or self.fallback_bucket is None:
                raise
            log.warning("TronGrid primary failed (%s); falling back to system endpoint", primary_exc)
            await self.fallback_bucket.acquire()
            return await request_json(self.fallback_client, method, path, params=params, json_body=json_body)

    async def _get(self, path: str, params: dict[str, Any]) -> Any:
        return await self._call("GET", path, params=params)

    async def _post(self, path: str, body: dict[str, Any]) -> Any:
        return await self._call("POST", path, json_body=body)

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
            raw_v = x.get("raw_data")
            raw: dict[str, Any] = raw_v if isinstance(raw_v, dict) else {}
            cs_v = raw.get("contract")
            cs: list[Any] = cs_v if isinstance(cs_v, list) else []
            if len(cs) != 1 or not isinstance(cs[0], dict) or cs[0].get("type") != "TransferContract":
                continue
            param_v = cs[0].get("parameter")
            param: dict[str, Any] = param_v if isinstance(param_v, dict) else {}
            val_v = param.get("value")
            val: dict[str, Any] = val_v if isinstance(val_v, dict) else {}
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
            tok_v = x.get("token_info")
            token: dict[str, Any] = tok_v if isinstance(tok_v, dict) else {}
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
        if self.fallback_client is not None:
            await self.fallback_client.aclose()


TRONGRID_KEY_SETTING = "trongrid_api_key_enc"  # v1.3.2: key set from the admin panel (AES-GCM, never plaintext)
TRONGRID_KEY_CONTEXT = "trongrid-api-key"


async def stored_trongrid_key(store: Any, box: Any) -> tuple[str | None, str | None]:
    """(key, hint) of the TronGrid key saved from the admin panel, or (None, None). The ciphertext is kept
    in system_settings as base64 next to a masked hint; a key that cannot be decrypted is ignored."""
    cfg = await store.get_setting(TRONGRID_KEY_SETTING)
    if not isinstance(cfg, dict) or not isinstance(cfg.get("enc"), str):
        return None, None
    try:
        key = box.decrypt(base64.b64decode(cfg["enc"]), TRONGRID_KEY_CONTEXT)
    except Exception:  # noqa: BLE001 - wrong master key or tampered row: fall back to the environment
        return None, None
    register_secret(key)
    return key, str(cfg.get("hint") or "")


async def save_trongrid_key(store: Any, box: Any, key: str | None, actor: int | None = None) -> None:
    if key:
        enc = base64.b64encode(box.encrypt(key, TRONGRID_KEY_CONTEXT)).decode("ascii")
        await store.set_setting(TRONGRID_KEY_SETTING, {"enc": enc, "hint": mask_secret(key)}, actor)
    else:
        await store.set_setting(TRONGRID_KEY_SETTING, {}, actor)


async def make_tron_from_store(settings: Any, store: Any, box: Any, transport: Any = None) -> TronGrid | None:
    """Like ``make_tron``, but a key saved from the admin panel wins over TRONGRID_API_KEY,
    with automatic fallback to the system/env key or keyless public TronGrid."""
    if not ({"TRX", "USDT_TRON"} & set(settings.enabled_assets)):
        return None
    key, _ = await stored_trongrid_key(store, box)
    primary = key or settings.trongrid_api_key
    fallback = settings.trongrid_api_key if (key and settings.trongrid_api_key and key != settings.trongrid_api_key) else None
    return TronGrid(settings.trongrid_base_url, primary, rps=settings.trongrid_rps,
                    transport=transport, fallback_api_key=fallback, enable_public_fallback=True)


def make_tron(settings: Any, transport: Any = None) -> TronGrid | None:
    """Client for the configured TronGrid endpoint, or None when no TRON asset is enabled."""
    if not ({"TRX", "USDT_TRON"} & set(settings.enabled_assets)):
        return None
    return TronGrid(settings.trongrid_base_url, settings.trongrid_api_key, rps=settings.trongrid_rps,
                    transport=transport, enable_public_fallback=True)
