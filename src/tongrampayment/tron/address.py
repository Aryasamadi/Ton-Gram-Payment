"""TRON addresses: base58check of 0x41 + 20 bytes (shown as 34 characters starting with "T").

Checksum = first 4 bytes of sha256(sha256(payload)) (developers.tron.network, account address format).
HTTP APIs return addresses as hex ("41" + 40 hex); event logs and topics carry only the 20-byte body.
The canonical form stored by the bot is the base58 string.
"""
from __future__ import annotations

import hashlib
import re

_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_INDEX = {c: i for i, c in enumerate(_ALPHABET)}
_B58_RE = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")
_HEX_RE = re.compile(r"^(41)?[0-9a-fA-F]{40}$")
PREFIX = 0x41


class TronAddressError(ValueError):
    """Raised when a TRON address is malformed."""


def _checksum(payload: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]


def b58encode(data: bytes) -> str:
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, rem = divmod(n, 58)
        out = _ALPHABET[rem] + out
    pad = len(data) - len(data.lstrip(b"\0"))
    return "1" * pad + out


def b58decode(text: str) -> bytes:
    n = 0
    for ch in text:
        if ch not in _INDEX:
            raise TronAddressError("invalid base58 character")
        n = n * 58 + _INDEX[ch]
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(text) - len(text.lstrip("1"))
    return b"\0" * pad + body


def from_payload(payload: bytes) -> str:
    if len(payload) != 21 or payload[0] != PREFIX:
        raise TronAddressError("TRON address payload must be 0x41 + 20 bytes")
    return b58encode(payload + _checksum(payload))


def validate_tron_address(value: str) -> str:
    """Return the canonical base58 address or raise TronAddressError (format, prefix and checksum)."""
    if not isinstance(value, str):
        raise TronAddressError("address must be a string")
    s = value.strip()
    if not _B58_RE.match(s):
        raise TronAddressError("not a TRON address (34 characters starting with T)")
    raw = b58decode(s)
    if len(raw) != 25 or raw[0] != PREFIX:
        raise TronAddressError("invalid TRON address length or prefix")
    if _checksum(raw[:21]) != raw[21:]:
        raise TronAddressError("TRON address checksum mismatch")
    return s


def is_tron_address(value: str | None) -> bool:
    try:
        validate_tron_address(value or "")
    except TronAddressError:
        return False
    return True


def canonical_or_none(value: str | None) -> str | None:
    try:
        return validate_tron_address(value or "")
    except TronAddressError:
        return None


def hex_to_base58(value: object) -> str | None:
    """'41' + 40 hex (or the 20-byte body alone, as in logs) -> base58; None when malformed."""
    if not isinstance(value, str) or not _HEX_RE.match(value):
        return None
    h = value.lower()
    if len(h) == 40:
        h = "41" + h
    return from_payload(bytes.fromhex(h))


def base58_to_hex(value: str) -> str:
    """Canonical base58 -> '41' + 40 lowercase hex."""
    return b58decode(validate_tron_address(value))[:21].hex()


def norm_hex(value: object) -> str | None:
    """Normalise a hex address from any TRON API field to '41' + 40 lowercase hex."""
    if not isinstance(value, str) or not _HEX_RE.match(value):
        return None
    h = value.lower()
    return h if len(h) == 42 else "41" + h
