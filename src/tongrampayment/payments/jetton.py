"""USDT-on-TON (jetton) payments: decode and authenticate ``transfer_notification`` (TEP-74).

A jetton transfer reaches the recipient's TON wallet as an internal message from the recipient's *jetton
wallet* with body ``transfer_notification#7362d09c query_id:uint64 amount:(VarUInteger 16) sender:MsgAddress
forward_payload:(Either Cell ^Cell)`` (docs.ton.org, jetton messages). Anyone can send such a message, so a
notification is accepted only when its source is exactly the jetton wallet that the trusted master contract
returns from ``get_wallet_address(recipient)`` (docs.ton.org, jetton payments: master-wallet verification).

The verified notification is turned into a *view* of the recipient transaction in which the incoming message
carries the jetton amount, the original sender (the payer's TON wallet) and the forward-payload comment. The
ordinary verifier then applies exactly the same rules as for TON (finality, recipient, sender, comment,
underpaid/overpaid, duplicates), so no rule is weakened for tokens.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from ..assets import USDT_TON
from ..ton.address import Address
from ..ton.cell import BitReader, Cell, CellBuilder, CellError, boc_from_base64
from ..ton.comment import parse_comment_cell
from ..ton.models import ChainMsg, ChainTx

OP_TRANSFER_NOTIFICATION = 0x7362D09C


@dataclass(frozen=True)
class Notification:
    query_id: int
    amount: int
    sender_raw: str | None
    comment: str | None


def _read_var_uint16(r: BitReader) -> int:
    n = r.read_uint(4)  # VarUInteger 16: 4-bit byte length, then that many bytes
    return r.read_uint(8 * n) if n else 0


def _read_address(r: BitReader) -> str | None:
    tag = r.read_uint(2)
    if tag == 0:  # addr_none
        return None
    if tag != 2:  # only addr_std is valid for jetton owners
        raise CellError("unsupported address type")
    if r.read_uint(1):  # anycast is not used by wallets
        raise CellError("anycast address not supported")
    wc = r.read_uint(8)
    wc = wc - 256 if wc > 127 else wc
    return Address(wc, r.read_bytes(32)).raw


def _payload_comment(r: BitReader, cell: Cell) -> str | None:
    """forward_payload: Either Cell ^Cell. A text comment starts with op 0 (TEP-74)."""
    if r.remaining_bits < 1:
        return None
    if r.read_uint(1):
        if r.ref_pos >= len(cell.refs):
            return None
        return parse_comment_cell(r.read_ref())
    rest = r.remaining_bits
    if rest < 32:
        return None
    b = CellBuilder()
    for _ in range(rest):
        b.store_bit(r.read_bit())
    for ref in cell.refs[r.ref_pos:]:
        b.store_ref(ref)
    return parse_comment_cell(b.end())


def parse_notification(body_b64: str | None) -> Notification | None:
    """Decode a transfer_notification body. Anything malformed returns None (never a payment)."""
    if not body_b64:
        return None
    try:
        cell = boc_from_base64(body_b64)
        r = cell.reader()
        if r.remaining_bits < 32 or r.read_uint(32) != OP_TRANSFER_NOTIFICATION:
            return None
        query_id = r.read_uint(64)
        amount = _read_var_uint16(r)
        sender = _read_address(r)
        comment = _payload_comment(r, cell)
        return Notification(query_id, amount, sender, comment)
    except (CellError, ValueError, IndexError):
        return None


def jetton_view(tx: ChainTx, *, expected_jetton_wallet_raw: str) -> ChainTx | None:
    """If ``tx`` is a genuine USDT notification to its account, return the USDT view of it; else None.

    ``expected_jetton_wallet_raw`` must come from the official master's ``get_wallet_address(account)``.
    Rejected (None): wrong source, wrong opcode, bounced, malformed body, no sender, or zero amount.
    """
    m = tx.in_msg
    if m is None or m.is_external_in or m.bounced or m.source_raw is None:
        return None
    if m.source_raw != expected_jetton_wallet_raw:
        return None
    n = parse_notification(m.body_b64)
    if n is None or n.sender_raw is None or n.amount <= 0:
        return None
    view_msg = ChainMsg(m.hash_hex, m.hash_norm_hex, n.sender_raw, m.destination_raw, n.amount, m.bounce, m.bounced,
                        n.comment, OP_TRANSFER_NOTIFICATION, False, m.body_b64)
    # The TON value of the notification (forward amount) is not the payment: the credit is the jetton amount.
    return replace(tx, in_msg=view_msg, credit_nano=n.amount, asset=USDT_TON.code,
                   jetton_wallet_raw=m.source_raw)


def looks_like_notification(m: ChainMsg | None) -> bool:
    return bool(m and m.opcode == OP_TRANSFER_NOTIFICATION)


def build_notification_body(*, amount: int, sender_raw: str | None, comment: str | None, query_id: int = 0,
                            payload_in_ref: bool = False) -> Cell:
    """TEP-74 transfer_notification body (used by tests and fakes)."""
    b = CellBuilder().store_uint(OP_TRANSFER_NOTIFICATION, 32).store_uint(query_id, 64)
    nbytes = (amount.bit_length() + 7) // 8
    b.store_uint(nbytes, 4)
    if nbytes:
        b.store_uint(amount, 8 * nbytes)
    _store_address(b, sender_raw)
    if comment is None:
        b.store_bit(0)
    elif payload_in_ref:
        b.store_bit(1).store_ref(CellBuilder().store_uint(0, 32).store_bytes(comment.encode()).end())
    else:
        b.store_bit(0).store_uint(0, 32).store_bytes(comment.encode())
    return b.end()


def _store_address(b: CellBuilder, raw: str | None) -> None:
    if raw is None:
        b.store_uint(0, 2)
        return
    wc_s, _, hx = raw.partition(":")
    wc = int(wc_s)
    b.store_uint(2, 2).store_uint(0, 1).store_uint(wc & 0xFF, 8).store_bytes(bytes.fromhex(hx))


def build_jetton_transfer_body(*, amount: int, destination_raw: str, response_raw: str, comment: str | None,
                               forward_ton_amount: int = 1, query_id: int = 0) -> Cell:
    """TEP-74 ``transfer#0f8a7ea5`` sent by the payer to *their own* jetton wallet."""
    b = CellBuilder().store_uint(0x0F8A7EA5, 32).store_uint(query_id, 64)
    nbytes = (amount.bit_length() + 7) // 8
    b.store_uint(nbytes, 4)
    if nbytes:
        b.store_uint(amount, 8 * nbytes)
    _store_address(b, destination_raw)
    _store_address(b, response_raw)
    b.store_bit(0)  # no custom_payload
    fbytes = (forward_ton_amount.bit_length() + 7) // 8
    b.store_uint(fbytes, 4)
    if fbytes:
        b.store_uint(forward_ton_amount, 8 * fbytes)
    if comment is None:
        b.store_bit(0)
    else:
        b.store_bit(1).store_ref(CellBuilder().store_uint(0, 32).store_bytes(comment.encode()).end())
    return b.end()
