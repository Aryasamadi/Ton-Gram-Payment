"""Delivers receipts, notices, admin alerts and widget state updates (durable, idempotent, retried)."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from ..assets import format_amount, label as asset_label
from ..bot import texts as T
from ..bot.keyboards import btn, kb
from ..config import Settings
from ..i18n import set_lang, tr
from ..payments.engine import PaymentEngine
from ..payments.states import label
from ..store.base import Store
from .prices import PriceService
from ..store.models import Intent, Notification
from ..telegram.client import BotApi, TelegramError

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 8
# Outcomes a user is told about. Intermediate states (submitted, pending verification) are shown on the widget and
# in «My payments», not as a separate chat message.
USD_STATUSES = frozenset({"confirmed", "overpaid", "underpaid", "duplicate", "anonymous"})
FINAL_MESSAGE_STATUSES = frozenset({"confirmed", "overpaid", "underpaid", "duplicate", "bounced", "failed", "expired",
                                    "manual_review", "anonymous"})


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
    def __init__(self, api: BotApi, store: Store, settings: Settings, clock: Callable[[], float] = time.time,
                 prices: PriceService | None = None, webhooks: object = None) -> None:
        self.api = api
        self.store = store
        self.s = settings
        self.clock = clock
        self.prices = prices  # v1.7.0: USD rate captured at confirmation time (None: no USD value shown)
        self.webhooks: Any = webhooks  # v2.1.0: WebhookDispatcher for outgoing merchant webhooks

    async def run_once(self, limit: int = 30) -> int:
        due = await self.store.due_notifications(self.clock(), limit)
        if not due:
            return 0
        sem = asyncio.Semaphore(5)

        async def _send_one(n: Notification) -> int:
            async with sem:
                try:
                    await self.deliver(n)
                    await self.store.mark_notification(n.id, "sent", None, None)
                    return 1
                except TelegramError as exc:
                    if exc.blocked:
                        await self.store.mark_notification(n.id, "failed_blocked", exc.description[:300], None)
                        await self.store.set_bot_blocked(n.user_id, True)
                        await self.store.add_system_event("WARNING", "notifier",
                                                          f"{n.kind} to {n.user_id} failed: bot blocked/not started")
                    elif n.attempts + 1 >= MAX_ATTEMPTS:
                        await self.store.mark_notification(n.id, "failed", exc.description[:300], None)
                        await self.store.add_system_event("ERROR", "notifier",
                                                          f"{n.kind} to {n.user_id} gave up: {exc}")
                    else:
                        delay = exc.retry_after or min(600, 5 * 2 ** n.attempts)
                        await self.store.mark_notification(n.id, "pending", exc.description[:300],
                                                           self.clock() + delay)
                except Exception as exc:  # noqa: BLE001
                    log.exception("notification %s failed", n.id)
                    await self.store.mark_notification(n.id, "pending", str(exc)[:300],
                                                       self.clock() + min(600, 5 * 2 ** n.attempts))
                return 0

        results = await asyncio.gather(*(_send_one(n) for n in due))
        return sum(results)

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
            log.info("notification sent", extra={"ctx": {"intent": it.tracking_code, "user": n.user_id, "kind": n.kind,
                                                         "status": it.status, "reason": (it.status_reason or "")[:200]}})
            return
        for_recipient = n.kind.startswith("recipient")
        side = "recipient" if for_recipient else "payer"
        # v1.5.0: one clear message per payment and side. A later outcome supersedes an earlier unsent one, and
        # only the CURRENT state is ever shown (no stale "pending" after "confirmed"). The reason of every
        # message is logged so the server log explains why the user got it.
        if self.webhooks is not None:
            try:
                await self.webhooks.enqueue_for_intent(it)
            except Exception:  # noqa: BLE001 - webhook enqueue must never block user receipts
                log.exception("webhook enqueue failed for %s", it.tracking_code)
        if it.status not in FINAL_MESSAGE_STATUSES:
            log.info("notification skipped", extra={"ctx": {"intent": it.tracking_code, "user": n.user_id, "kind": n.kind,
                                                             "status": it.status, "why": "not an outcome"}})
            return
        if await self.store.told_payment_status(it.id, n.user_id) == it.status:
            log.info("notification skipped", extra={"ctx": {"intent": it.tracking_code, "user": n.user_id, "kind": n.kind,
                                                             "status": it.status, "why": "already told this outcome"}})
            return
        if it.usd_rate is None and self.prices is not None and it.status in USD_STATUSES and it.received_nano:
            # v1.7.0: the USD rate of the moment the payment was confirmed (seconds later), stored once on the payment,
            # so this receipt, «Details» and every export show the value at payment time, never today's.
            rate = await self.prices.usd_rate(it.asset)
            if rate is not None:
                await self.store.set_usd_rate(it.id, str(rate))
                it = await self.store.get_intent(it.id) or it
        body = T.payment_message(it, for_recipient=for_recipient, payer=payer)
        rows = []
        if not for_recipient and it.status in ("confirmed", "overpaid") and it.link_id is not None:
            link = await self.store.get_link(it.link_id)
            if link is not None and link.vip_chat_id is not None:
                try:
                    inv = await self.api.create_chat_invite_link(link.vip_chat_id, member_limit=1,
                                                                 name=f"order:{it.tracking_code}")
                    invite_url = (inv or {}).get("invite_link") if isinstance(inv, dict) else None
                    if isinstance(invite_url, str) and invite_url.startswith("https://"):
                        title = link.vip_chat_title or "VIP"
                        if link.vip_duration_days:
                            expires_at = self.clock() + link.vip_duration_days * 86400
                            await self.store.add_vip_membership(it.id, link.id, link.vip_chat_id, n.user_id, expires_at)
                            body += "\n\n" + tr(
                                "🎟 <b>دسترسی VIP آماده است ({p1} روزه):</b> لینک دعوت یک‌بارمصرف شما برای <b>{p0}</b> ساخته شد.",
                                p0=T.e(title), p1=link.vip_duration_days)
                        else:
                            body += "\n\n" + tr("🎟 <b>دسترسی VIP آماده است:</b> لینک دعوت یک‌بارمصرف شما برای <b>{p0}</b> ساخته شد.",
                                                p0=T.e(title))
                        rows.append([btn(tr("🎟 ورود به {p0}", p0=title[:24]), url=invite_url)])
                except TelegramError as exc:
                    log.warning("VIP invite creation failed for %s: %s", it.tracking_code, exc.description)
                    await self.store.add_system_event("WARNING", "vip",
                                                      f"createChatInviteLink failed for {it.tracking_code}: {exc.description}"[:500])
        # v1.6.0: one glass button; «Details» sends a new message with the full payment and explorer links.
        if it.status != "anonymous":
            rows.append([btn(tr("ℹ️ جزئیات"), f"pay:dt:{it.tracking_code}")])
        else:
            tx_u = T.explorer_url(it, object())
            if tx_u:
                rows.append([btn(tr("🔍 مشاهده در اکسپلورر"), url=tx_u)])
        markup = kb(*rows) if rows else None
        await self.api.send_message(n.user_id, body, reply_markup=markup)
        await self.store.claim_payment_message(it.id, n.user_id, it.status)  # recorded only after a successful send
        log.info("notification sent", extra={"ctx": {"intent": it.tracking_code, "user": n.user_id, "side": side,
                                                     "kind": n.kind, "status": it.status,
                                                     "reason": (it.status_reason or "")[:200]}})
