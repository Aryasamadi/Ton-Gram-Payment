"""v1.7.0: the user's Excel payment report for a period (received and sent payments of this user only).

Sheet 1 «Summary»: totals per asset of confirmed income (count, amount, USD at payment time), the same for sent
payments, and the period. Sheet 2 «Payments»: one row per payment with date, direction, status, the other side
(Telegram name, name in the bot, @username, Telegram ID), amount, received amount, USD value at payment time,
tracking code, transaction ID and sender wallet. USD values use the rate stored on each payment.
"""
from __future__ import annotations

import time
from collections import defaultdict
from decimal import Decimal

from ..assets import format_amount, get_asset, label as asset_label
from ..bot.texts import friendly
from ..i18n import tr
from ..payments.states import PAID, label
from ..store.base import Store
from ..store.models import Intent
from .prices import usd_value
from .xlsx import Cell, build_xlsx

MAX_ROWS = 20000
_PAID = {s.value for s in PAID}


def _day(t: float | int | None) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(float(t))) if t else ""


def _amount(units: int | None, asset: str) -> Decimal | None:
    return None if units is None else Decimal(units) / get_asset(asset).unit


async def build_report(store: Store, user_id: int, since: float, until: float) -> tuple[bytes, int, dict[str, Decimal]]:
    """(xlsx bytes, number of payments, confirmed income per asset)."""
    items = await store.user_report_rows(user_id, since, until, MAX_ROWS)
    names: dict[int, tuple[str | None, str | None]] = {}

    async def bot_name(uid: int | None) -> str | None:
        if not uid:
            return None
        if uid not in names:
            u = await store.get_user(uid)
            names[uid] = (u.display_name, u.tg_name) if u else (None, None)
        return names[uid][0]

    income: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0)])  # count, amount, usd
    spent: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0)])
    usd_known = True
    rows: list[list[Cell]] = [[tr("تاریخ (UTC)"), tr("جهت"), tr("وضعیت"), tr("طرف مقابل: نام تلگرام"),
                               tr("طرف مقابل: نام در ربات"), tr("نام کاربری"), "Telegram ID", tr("ارز"), tr("مبلغ سفارش"),
                               tr("مبلغ دریافتشده"), tr("معادل دلاری (زمان پرداخت)"), tr("کد پیگیری"),
                               tr("شناسهٔ تراکنش"), tr("کیف پول فرستنده")]]
    for it in items:
        incoming = it.recipient_user_id == user_id
        if incoming:
            tg = it.payer_name_snapshot
            bn = await bot_name(it.payer_user_id)
            uname = f"@{it.payer_username_snapshot}" if it.payer_username_snapshot else None
            other_id: int | None = it.payer_user_id
        else:
            tg, bn, uname, other_id = None, it.recipient_name_snapshot, None, it.recipient_user_id
        got = it.received_nano
        usd = usd_value(got, it.asset, it.usd_rate) if got is not None else None
        if it.status in _PAID:
            bucket = income if incoming else spent
            b = bucket[it.asset]
            b[0] += 1
            b[1] += _amount(got if got is not None else it.amount_nano, it.asset) or 0
            if usd is None:
                usd_known = False
            else:
                b[2] += usd
        rows.append([_day(it.chain_time or it.created_at), tr("دریافت") if incoming else tr("پرداخت"),
                     tr(label(it.status)), tg, bn, uname, other_id, asset_label(it.asset),
                     _amount(it.amount_nano, it.asset), _amount(got, it.asset), usd, it.tracking_code,
                     it.matched_tx_hash, friendly(it.sender_address_raw, bounceable=False) if it.sender_address_raw else None])
    summary: list[list[Cell]] = [[tr("گزارش پرداختها"), ""],
                                 [tr("از (UTC)"), _day(since)], [tr("تا (UTC)"), _day(until)],
                                 [tr("تعداد پرداختها"), len(items)], ["", ""],
                                 [tr("دریافتیهای تأییدشده"), tr("تعداد"), tr("مبلغ"), tr("معادل دلاری")]]
    total_usd = Decimal(0)
    for asset, (n, amount, usd) in sorted(income.items()):
        summary.append([asset_label(asset), int(n), amount, usd])
        total_usd += usd
    summary.append([tr("جمع کل دلاری"), "", "", total_usd])
    if spent:
        summary += [["", ""], [tr("پرداختهای تأییدشدهٔ من"), tr("تعداد"), tr("مبلغ"), tr("معادل دلاری")]]
        for asset, (n, amount, usd) in sorted(spent.items()):
            summary.append([asset_label(asset), int(n), amount, usd])
    if not usd_known:
        summary += [["", ""], [tr("برخی پرداختها نرخ دلار ذخیرهشده ندارند و در جمع دلاری حساب نشدهاند."), ""]]
    data = build_xlsx([(tr("خلاصه"), summary), (tr("پرداختها"), rows)])
    return data, len(items), {a: v[1] for a, v in income.items()}


def income_caption(n: int, income: dict[str, Decimal]) -> str:
    parts = [f"{format_amount(int(v * get_asset(a).unit), a, symbol=True)}" for a, v in sorted(income.items())]
    return tr("📊 گزارش پرداختها: {p0} پرداخت\nدریافتی تأییدشده: {p1}", p0=n, p1="، ".join(parts) or "—")
