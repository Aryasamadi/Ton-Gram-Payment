"""Reading TRON evidence from solidified (irreversible) node data. Pure functions: fully unit-testable.

Sources (developers.tron.network):
* ``/walletsolidity/gettransactionbyid``: transaction body, only for transactions in a solidified block.
* ``/walletsolidity/gettransactioninfobyid``: execution receipt (block, result, event logs), solidified only.
  An empty object means "not found yet", never "failed".
A block is solidified (irreversible) once more than two thirds of the Super Representatives built on it.

Rules:
* TRX: a single ``TransferContract`` whose ``contractRet`` is SUCCESS.
* USDT TRC-20: a ``Transfer(from, to, value)`` event in the receipt log emitted BY the official Tether
  contract (the log address is set by the chain, so it cannot be faked), with receipt result SUCCESS.
  The call input is never trusted. Tokens named "USDT" from any other contract are ignored.
* ``owner_address`` is the account that authorised (signed) the transaction.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ..ton.models import ChainMsg, ChainTx
from .address import hex_to_base58, norm_hex

# keccak256("Transfer(address,address,uint256)")
TRANSFER_TOPIC = "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
_TXID_RE = re.compile(r"^[0-9a-f]{64}$")
_DATA_RE = re.compile(r"^[0-9a-fA-F]{1,64}$")


@dataclass(frozen=True)
class TronTransfer:
    txid: str
    asset: str  # TRX | USDT_TRON
    sender: str | None  # base58: TRX owner, or the Transfer event's "from"
    recipient: str  # base58
    amount: int  # sun (TRX) or 10^-6 USDT
    owner: str | None  # base58 account that signed the transaction
    success: bool
    block_number: int
    block_ts: int  # seconds
    memo: str | None = None
    trigger_contract: str | None = None  # contract the transaction called (TRC-20 only)
    parts: int = 1  # >1: several Transfer events to the same recipient in one transaction

    def chain_tx(self, provider: str) -> ChainTx:
        """Store representation (same record type as TON evidence; ``chain='tron'``)."""
        m = ChainMsg(self.txid, None, self.sender, self.recipient, self.amount, False, False, self.memo, None, False)
        # (account, lt) is unique in the transactions table: block number plus 20 bits of the txid (< 2^20 <
        # 10^7) keeps two transactions of the same block apart.
        lt = self.block_number * 10 ** 7 + int(self.txid[:5], 16)
        return ChainTx(provider, self.txid, self.recipient, lt, self.block_ts, self.block_number,
                       False, "solidified", not self.success, self.success, False, self.success, False,
                       self.amount, m, (), asset=self.asset, jetton_wallet_raw=self.trigger_contract, chain="tron")


def _int(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.isdigit():
        return int(v)
    return None


def _memo(raw: dict[str, Any]) -> str | None:
    data = raw.get("data")
    if not isinstance(data, str) or not data:
        return None
    try:
        return bytes.fromhex(data).decode("utf-8", errors="replace")[:120]
    except ValueError:
        return None


def parse_transfers(body: Any, info: Any, *, usdt_contract_hex: str) -> tuple[list[TronTransfer] | None, str]:
    """Return (transfers, status). ``None`` transfers means "not solidified / not readable yet" (retry later).

    status: ok | not_solidified | mismatch | unsupported | failed
    """
    if not isinstance(body, dict) or not isinstance(info, dict):
        return None, "not_solidified"
    txid = str(body.get("txID") or "").lower()
    if not _TXID_RE.match(txid) or not info.get("id"):
        return None, "not_solidified"
    if str(info.get("id")).lower() != txid:
        return [], "mismatch"
    block, ts_ms = _int(info.get("blockNumber")), _int(info.get("blockTimeStamp"))
    if block is None or ts_ms is None or block <= 0:
        return None, "not_solidified"
    raw_val = body.get("raw_data")
    raw: dict[str, Any] = raw_val if isinstance(raw_val, dict) else {}
    contracts = raw.get("contract")
    if not isinstance(contracts, list) or len(contracts) != 1 or not isinstance(contracts[0], dict):
        return [], "unsupported"
    c = contracts[0]
    param_val = c.get("parameter")
    param: dict[str, Any] = param_val if isinstance(param_val, dict) else {}
    val_val = param.get("value")
    val: dict[str, Any] = val_val if isinstance(val_val, dict) else {}
    ret = body.get("ret")
    contract_ret = ret[0].get("contractRet") if isinstance(ret, list) and ret and isinstance(ret[0], dict) else None
    body_ok = contract_ret == "SUCCESS" and info.get("result") != "FAILED"
    owner = hex_to_base58(val.get("owner_address"))
    ts = ts_ms // 1000
    if c.get("type") == "TransferContract":
        to, amount = hex_to_base58(val.get("to_address")), _int(val.get("amount"))
        if owner is None or to is None or amount is None or amount <= 0:
            return [], "unsupported"
        return [TronTransfer(txid, "TRX", owner, to, amount, owner, body_ok, block, ts, _memo(raw))], \
            "ok" if body_ok else "failed"
    if c.get("type") != "TriggerSmartContract":
        return [], "unsupported"
    receipt_val = info.get("receipt")
    receipt: dict[str, Any] = receipt_val if isinstance(receipt_val, dict) else {}
    exec_ok = body_ok and receipt.get("result") == "SUCCESS"
    if not exec_ok:
        return [], "failed"  # a reverted call emits no event and moves no tokens
    trigger = hex_to_base58(val.get("contract_address"))
    out: list[TronTransfer] = []
    for lg in info.get("log") or []:
        if not isinstance(lg, dict) or norm_hex(lg.get("address")) != usdt_contract_hex:
            continue  # emitted by another contract: never genuine USDT, whatever its name
        topics = lg.get("topics")
        data = lg.get("data")
        if (not isinstance(topics, list) or len(topics) != 3 or str(topics[0]).lower() != TRANSFER_TOPIC
                or not isinstance(data, str) or not _DATA_RE.match(data)):
            continue
        frm, to = hex_to_base58(str(topics[1])[-40:]), hex_to_base58(str(topics[2])[-40:])
        amount = int(data, 16)
        if frm is None or to is None or amount <= 0:
            continue
        out.append(TronTransfer(txid, "USDT_TRON", frm, to, amount, owner, True, block, ts, None, trigger))
    return out, "ok"


def merge_for(transfers: list[TronTransfer], account: str) -> TronTransfer | None:
    """The single credit to ``account`` in one transaction (several events are summed and flagged)."""
    mine = [t for t in transfers if t.recipient == account]
    if not mine:
        return None
    if len(mine) == 1:
        return mine[0]
    senders = {t.sender for t in mine}
    first = mine[0]
    return TronTransfer(first.txid, first.asset, first.sender if len(senders) == 1 else None, account,
                        sum(t.amount for t in mine), first.owner, all(t.success for t in mine), first.block_number,
                        first.block_ts, first.memo, first.trigger_contract, parts=len(mine))


async def fetch_transfers(tron: Any, txid: str, usdt_contract_hex: str) -> tuple[list[TronTransfer] | None, str]:
    body = await tron.tx_body(txid)
    if not isinstance(body, dict) or not body.get("txID"):
        return None, "not_solidified"
    info = await tron.tx_info(txid)
    return parse_transfers(body, info, usdt_contract_hex=usdt_contract_hex)
