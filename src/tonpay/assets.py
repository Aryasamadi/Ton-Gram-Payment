"""Supported assets. Amounts are always integers in the asset's smallest unit; floats are never used.

An asset is identified by a code stored with every link, payment and transaction. Authenticity of a token is
never decided by its name, symbol or picture:
* USDT on TON is accepted only when it arrives from the jetton wallet that the official master contract itself
  reports for the recipient (docs.ton.org, jetton payments).
* USDT on TRON (TRC-20) is accepted only from a Transfer event emitted by the official Tether contract
  (developers.tron.network: trust the receipt log of the token contract, not the call input).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# Official USDT master (minter) on TON mainnet, as published in docs.ton.org (jetton payments processing).
USDT_TON_MASTER = "EQCxE6mUtQJKFnGfaROTKOt1lZbDiiX1kCixRv7Nw2Id_sDs"
USDT_TON_MASTER_RAW = "0:b113a994b5024a16719f69139328eb759596c38a25f59028b146fecdc3621dfe"
# Official USDT (Tether) TRC-20 contract on TRON mainnet (developers.tron.network TRC-20 examples; tether.to).
USDT_TRON_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
USDT_TRON_CONTRACT_HEX = "41a614f803b6fd780986a42c78ec9c7f77e6ded13c"


# v1.3.2: no order below 0.1 of any asset. Smaller amounts are dominated by network fees and cannot be sent
# reliably from every wallet, so the bot refuses them (links, free amounts and payments alike).
MIN_ORDER_TON = 100_000_000  # 0.1 TON in nanoton


@dataclass(frozen=True)
class Asset:
    code: str  # stored in the database
    symbol: str  # shown to users
    network: str  # chain the asset lives on: ton | tron
    decimals: int
    kind: str  # native | jetton | trc20
    master_raw: str | None = None  # jetton master (raw form) for kind == "jetton"
    min_units: int = 1
    max_units: int = 10 ** 18
    contract: str | None = None  # TRC-20 contract (base58) for kind == "trc20"

    @property
    def unit(self) -> int:
        return 10 ** self.decimals


TON = Asset("TON", "TON", "ton", 9, "native", min_units=MIN_ORDER_TON, max_units=10_000 * 10 ** 9)
USDT_TON = Asset("USDT_TON", "USDT", "ton", 6, "jetton", USDT_TON_MASTER_RAW, min_units=100_000,
                 max_units=100_000 * 10 ** 6)
# TRX: 1 TRX = 10^6 sun. USDT TRC-20 has 6 decimals.
TRX = Asset("TRX", "TRX", "tron", 6, "native", min_units=100_000, max_units=1_000_000 * 10 ** 6)
USDT_TRON = Asset("USDT_TRON", "USDT", "tron", 6, "trc20", min_units=100_000, max_units=100_000 * 10 ** 6,
                  contract=USDT_TRON_CONTRACT)
ASSETS: dict[str, Asset] = {a.code: a for a in (TON, USDT_TON, TRX, USDT_TRON)}
DEFAULT_ENABLED = ("TON", "USDT_TON", "TRX", "USDT_TRON")
NETWORK_ASSETS: dict[str, tuple[str, ...]] = {"ton": ("TON", "USDT_TON"), "tron": ("TRX", "USDT_TRON")}


def get_asset(code: str | None) -> Asset:
    a = ASSETS.get(code or "TON")
    if a is None:
        raise KeyError(f"unknown asset {code!r}")
    return a


def is_tron_asset(code: str | None) -> bool:
    return get_asset(code).network == "tron"


def label(code: str | None) -> str:
    """Human label: 'TON', 'TRX', or 'USDT (TON)' / 'USDT (TRC-20)' when the network matters."""
    a = get_asset(code)
    if a.kind == "native":
        return a.symbol
    return f"{a.symbol} (TRC-20)" if a.network == "tron" else f"{a.symbol} ({a.network.upper()})"


class AmountError(ValueError):
    pass


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫,", "01234567890123456789..")


def parse_amount(text: str, asset: Asset) -> int:
    """User-typed amount (Latin, Persian or Arabic digits) -> smallest units of ``asset``."""
    s = text.strip().translate(_DIGITS).replace(" ", "")
    if not re.fullmatch(rf"\d{{1,12}}([.]\d{{1,{asset.decimals}}})?", s):
        raise AmountError("invalid amount format")
    try:
        units = Decimal(s) * asset.unit
    except InvalidOperation as exc:
        raise AmountError("invalid amount") from exc
    if units != units.to_integral_value():
        raise AmountError("too many decimal places")
    value = int(units)
    if value <= 0:
        raise AmountError("amount must be positive")
    return value


def format_amount(units: int | None, asset: Asset | str | None, *, symbol: bool = False) -> str:
    a = asset if isinstance(asset, Asset) else get_asset(asset)
    if units is None:
        return "—"
    sign = "-" if units < 0 else ""
    whole, frac = divmod(abs(int(units)), a.unit)
    text = f"{sign}{whole}" if frac == 0 else f"{sign}{whole}.{str(frac).rjust(a.decimals, '0').rstrip('0')}"
    return f"{text} {a.symbol}" if symbol else text
