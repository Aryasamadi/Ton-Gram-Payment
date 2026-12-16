"""SIMULATED TRON data for tests: shaped exactly like the documented TronGrid v1 list records and the
/walletsolidity/gettransactionbyid + gettransactioninfobyid answers. No network traffic."""
from __future__ import annotations

import hashlib
import os

from tongrampayment.assets import USDT_TRON_CONTRACT, USDT_TRON_CONTRACT_HEX
from tongrampayment.ton.providers.base import ProviderError
from tongrampayment.tron.address import base58_to_hex, from_payload
from tongrampayment.tron.transfers import TRANSFER_TOPIC


def tron_addr(seed: str | None = None) -> str:
    body = hashlib.sha256((seed or os.urandom(8).hex()).encode()).digest()[:20]
    return from_payload(b"\x41" + body)


def txid(seed: str | None = None) -> str:
    return hashlib.sha256((seed or os.urandom(8).hex()).encode()).hexdigest()


class FakeTron:
    """Fake TronGrid. ``pending`` txids are listed (confirmed list) but not yet in the solidified view."""

    name = "trongrid"

    def __init__(self, clock) -> None:
        self.clock = clock
        self.records: dict[str, dict] = {}
        self.pending: set[str] = set()
        self.down = False
        self.calls: list[str] = []
        self.block = 70_000_000

    def _chk(self, op: str) -> None:
        self.calls.append(op)
        if self.down:
            raise ProviderError("simulated TronGrid outage")

    # ------------------------------------------------------------ building simulated transactions
    def _add(self, body: dict, info: dict, ts: int, kind: str, frm: str, to: str, contract: str | None) -> str:
        self.block += 1
        info.update({"id": body["txID"], "blockNumber": self.block, "blockTimeStamp": ts * 1000})
        self.records[body["txID"]] = {"body": body, "info": info, "ts": ts, "kind": kind, "from": frm, "to": to,
                                      "contract": contract}
        return body["txID"]

    def trx(self, frm: str, to: str, amount: int, memo: str | None = None, ok: bool = True,
            ts: int | None = None) -> str:
        tid = txid()
        raw = {"contract": [{"type": "TransferContract", "parameter": {"value": {
            "owner_address": base58_to_hex(frm), "to_address": base58_to_hex(to), "amount": amount}}}]}
        if memo is not None:
            raw["data"] = memo.encode().hex()
        body = {"txID": tid, "ret": [{"contractRet": "SUCCESS" if ok else "REVERT"}], "raw_data": raw}
        return self._add(body, {} if ok else {"result": "FAILED"}, ts or int(self.clock()), "trx", frm, to, None)

    def usdt(self, frm: str, to: str, amount: int, *, contract_hex: str = USDT_TRON_CONTRACT_HEX,
             signer: str | None = None, ok: bool = True, ts: int | None = None, events: int = 1) -> str:
        tid = txid()
        signer = signer or frm
        body = {"txID": tid, "ret": [{"contractRet": "SUCCESS" if ok else "REVERT"}], "raw_data": {"contract": [{
            "type": "TriggerSmartContract", "parameter": {"value": {
                "owner_address": base58_to_hex(signer), "contract_address": contract_hex,
                "data": "a9059cbb" + "00" * 64}}}]}}
        log = [{"address": contract_hex[2:], "topics": [TRANSFER_TOPIC, "0" * 24 + base58_to_hex(frm)[2:],
                                                        "0" * 24 + base58_to_hex(to)[2:]],
                "data": format(amount, "064x")} for _ in range(events)]
        info = {"receipt": {"result": "SUCCESS" if ok else "REVERT"}, "log": log if ok else []}
        listed = USDT_TRON_CONTRACT if contract_hex == USDT_TRON_CONTRACT_HEX else "TOTHERtokenXXXXXXXXXXXXXXXXXXXXXXX"
        return self._add(body, info, ts or int(self.clock()), "usdt", frm, to, listed)

    # ------------------------------------------------------------ TronGrid interface used by the bot
    async def solid_head(self):
        self._chk("head")
        return self.block, int(self.clock())

    async def tx_body(self, tid: str) -> dict:
        self._chk("body")
        r = self.records.get(tid)
        return {} if r is None or tid in self.pending else r["body"]

    async def tx_info(self, tid: str) -> dict:
        self._chk("info")
        r = self.records.get(tid)
        return {} if r is None or tid in self.pending else r["info"]

    async def list_trx_in(self, address: str, since_ms: int, max_pages: int = 5):
        self._chk("list_trx")
        return [(t, r["ts"]) for t, r in self.records.items()
                if r["kind"] == "trx" and r["to"] == address and r["ts"] * 1000 >= since_ms], True

    async def list_usdt(self, address: str, since_ms: int, direction: str = "to", max_pages: int = 5):
        self._chk("list_usdt")
        side = "to" if direction == "to" else "from"
        return [(t, r["ts"]) for t, r in self.records.items()
                if r["kind"] == "usdt" and r["contract"] == USDT_TRON_CONTRACT and r[side] == address
                and r["ts"] * 1000 >= since_ms], True

    async def aclose(self) -> None:
        return None
