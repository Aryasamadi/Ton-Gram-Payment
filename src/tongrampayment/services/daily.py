"""v1.7.0: daily income summary. Once a day (after midnight UTC) each user who received confirmed payments the day
before gets one short message: count and total per currency, with the USD value at payment time. A user with no
income that day gets nothing. Runs once per day across workers (the day is recorded in system settings).
"""
from __future__ import annotations

import calendar
import logging
import time
from collections import defaultdict
from decimal import Decimal
from typing import Callable

from ..assets import format_amount, label as asset_label
from ..i18n import set_lang, tr
from ..store.base import Store
from ..telegram.client import BotApi, TelegramError
from .prices import fmt_usd, usd_value

log = logging.getLogger(__name__)
SETTING = "daily_summary_last_day"


def day_bounds(now: float) -> tuple[str, float, float]:
    """(label, start, end) of the previous UTC day."""
    g = time.gmtime(now)
    end = calendar.timegm((g.tm_year, g.tm_mon, g.tm_mday, 0, 0, 0))
    start = end - 86400
    return time.strftime("%Y-%m-%d", time.gmtime(start)), float(start), float(end)


async def send_daily_summaries(store: Store, api: BotApi, now: float | None = None,
                               clock: Callable[[], float] = time.time) -> int:
    label, start, end = day_bounds(now if now is not None else clock())
    if not await store.claim_setting(SETTING, label):
        return 0  # another worker (or an earlier run) already took this day; claimed first so it is never sent twice
    per_user: dict[int, dict[str, list]] = defaultdict(lambda: defaultdict(lambda: [0, 0, Decimal(0), True]))
    for it in await store.daily_income(start, end):
        got = it.received_nano if it.received_nano is not None else it.amount_nano
        b = per_user[it.recipient_user_id][it.asset]  # type: ignore[index]
        b[0] += 1
        b[1] += int(got or 0)
        v = usd_value(got, it.asset, it.usd_rate)
        if v is None:
            b[3] = False
        else:
            b[2] += v
    sent = 0
    for uid, assets in per_user.items():
        if not any(b[1] > 0 for b in assets.values()):
            continue  # nothing received: no message
        user = await store.get_user(uid)
        if user is None or user.bot_blocked:
            continue
        set_lang(user.language)
        lines = [tr("📊 <b>خلاصهٔ دریافتیهای {p0}</b>", p0=label), ""]
        total = Decimal(0)
        for asset, (n, units, usd, known) in sorted(assets.items()):
            usd_txt = f" (≈ {fmt_usd(usd)})" if known else ""
            lines.append(tr("• {p0}: {p1} پرداخت · {p2}", p0=asset_label(asset), p1=n,
                            p2=format_amount(units, asset, symbol=True)) + usd_txt)
            total += usd
        lines.append(tr("\n<b>جمع دلاری:</b> {p0}", p0=fmt_usd(total)))
        try:
            await api.send_message(uid, "\n".join(lines))
            sent += 1
        except TelegramError as exc:
            if exc.blocked:
                await store.set_bot_blocked(uid, True)
            log.info("daily summary not delivered", extra={"ctx": {"user": uid, "error": exc.description[:100]}})
        finally:
            set_lang(None)
    log.info("daily summary sent", extra={"ctx": {"day": label, "users": sent}})
    return sent
