"""Delivers receipts, notices, admin alerts and widget state updates (durable, idempotent, retried)."""
from __future__ import annotations

import logging
import time
from typing import Callable

from ..assets import format_amount, label as asset_label
from ..bot import texts as T
from ..bot.keyboards import btn, kb
from ..config import Settings
from ..i18n import set_lang, tr
from ..payments.engine import LINKED_FOR_REVIEW, PaymentEngine
from ..payments.states import label
from ..store.base import Store
from ..store.models import Intent, Notification
from ..telegram.client import BotApi, TelegramError

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 8


def refund_hint(it: Intent) -> str:
    """Extra admin guidance when part (overpaid) or all (duplicate) of a received amount is excess."""
    try:
        received = int(it.received_nano) if it.received_nano is not None else None
        amount = int(it.amount_nano or 0)
    except (TypeError, ValueError):
        return ""
    if it.status == "overpaid" and received is not None and received > amount:
        excess = format_amount(received - amount, it.asset)
    elif it.status == "duplicate" and received is not None and received > 0:
        excess = format_amount(received, it.asset)
    else:
        return ""
    return tr("\n💸 مبلغ اضافه: <b>{p0} {p1}</b>. سفارش دوباره تأیید نمیشود. ربات به کیف پولها دسترسی ندارد؛ بازگرداندن این مبلغ (در "
              "صورت لزوم) باید توسط دریافتکننده و خارج از ربات انجام شود.", p0=excess, p1=asset_label(it.asset))


class Notifier:
    def __init__(self, api: BotApi, store: Store, settings: Settings, clock: Callable[[], float] = time.time) -> None:
        self.api = api
        self.store = store
        self.s = settings
        self.clock = clock

    async def run_once(self, limit: int = 30) -> int:
        sent = 0
        for n in await self.store.due_notifications(self.clock(), limit):
            try:
                await self.deliver(n)
                await self.store.mark_notification(n.id, "sent", None, None)
                sent += 1
            except TelegramError as exc:
                if exc.blocked:
                    await self.store.mark_notification(n.id, "failed_blocked", exc.description[:300], None)
                    await self.store.set_bot_blocked(n.user_id, True)
                    await self.store.add_system_event("WARNING", "notifier",
                                                      f"{n.kind} to {n.user_id} failed: bot blocked/not started")
                elif n.attempts + 1 >= MAX_ATTEMPTS:
                    await self.store.mark_notification(n.id, "failed", exc.description[:300], None)
                    await self.store.add_system_event("ERROR", "notifier", f"{n.kind} to {n.user_id} gave up: {exc}")
                else:
                    delay = exc.retry_after or min(600, 5 * 2 ** n.attempts)
                    await self.store.mark_notification(n.id, "pending", exc.description[:300], self.clock() + delay)
            except Exception as exc:  # noqa: BLE001
                log.exception("notification %s failed", n.id)
                await self.store.mark_notification(n.id, "pending", str(exc)[:300],
                                                   self.clock() + min(600, 5 * 2 ** n.attempts))
        return sent

    async def deliver(self, n: Notification) -> None:
        recipient = await self.store.get_user(n.user_id)
        set_lang(recipient.language if recipient else None)  # each message in its reader's language
        it = await self.store.get_intent(n.intent_id)
        if it is None:
            return
        if n.kind == "widget_update":
            target = it
            if it.parent_id:  # duplicates update the parent's widget
                parent = await self.store.get_intent(it.parent_id)
                target = parent or it
            if target.widget_chat_id and target.widget_message_id:
                await self.api.edit_widget_data(target.widget_chat_id, target.widget_message_id,
                                                PaymentEngine.chat_data(target))
            return
        payer = await self.store.get_user(it.payer_user_id) if it.payer_user_id else None
        if n.kind == "admin_alert":
            text = (tr("🚨 <b>نیازمند توجه</b>: {p0}\nکد: <code>{p1}</code>\nعلت: {p2}",
                       p0=T.e(label(it.status)), p1=T.e(it.tracking_code), p2=T.e(it.status_reason or '—')))
            text += refund_hint(it)
            await self.api.send_message(n.user_id, text, reply_markup=kb([btn(tr("مشاهده در پنل"), f"ad:pv:{it.id}")]))
            return
        for_recipient = n.kind.startswith("recipient")
        body = T.receipt(it, for_recipient=for_recipient, explorer_tx_url=T.explorer_for(it, self.s), payer=payer)
        if it.status == "anonymous":
            body = (tr("📥 <b>واریز با پرداخت‌کنندهٔ ناشناس</b> به آدرس شما ثبت شد (بدون ارتباط قابل‌اثبات با حساب "
                    "تلگرام).\n") + body)
        elif it.status == "duplicate":
            body = tr("♻️ <b>پرداخت تکراری شناسایی شد</b> — سفارش دوباره تأیید نمی‌شود.\n") + body
        elif it.status == "manual_review" and (it.status_reason or "").startswith(LINKED_FOR_REVIEW):
            # v1.4.1: the transfer arrived for exactly this order but without the tracking code in the comment.
            body = (tr("🔎 <b>پرداخت رسید و به این سفارش وصل شد، اما در Comment کد پیگیری نبود.</b> مدیریت آن را بررسی و "
                       "تأیید می‌کند؛ نیازی به پرداخت دوباره نیست.\n") + body)
        url = T.explorer_url(it, self.s)
        markup = kb([btn(tr("🔍 مشاهدهٔ تراکنش در اکسپلورر"), url=url)]) if url else None
        await self.api.send_message(n.user_id, body, reply_markup=markup)
