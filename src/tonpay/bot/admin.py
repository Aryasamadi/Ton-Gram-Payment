"""Admin panel inside Telegram (inline keyboards). Access: Telegram IDs listed in ADMIN_IDS only.
Every sensitive action writes an audit log entry."""
from __future__ import annotations

import contextvars
import csv
import io
import logging
import re
import time
from typing import Any, Awaitable, Callable

from ..version import VERSION as __version__
from ..assets import format_amount
from ..config import Settings
from ..payments.engine import PaymentEngine
from ..payments.states import PaymentStatus as S, label
from ..security.crypto import SecretBox
from ..store.base import DuplicateError, Store
from ..i18n import set_lang
from ..store.models import Intent, Ticket, User
from ..telegram.client import BotApi, TelegramError
from ..ton.providers import registry
from ..tron import trongrid
from . import texts as T
from .keyboards import btn, kb

log = logging.getLogger(__name__)
PAGE = 6  # v1.3.2: lists are paginated six per page, like the user side
# v1.3.2: while a button press is handled, admin screens edit the message the button belongs to (one screen
# per message) and short notices go to the callback answer. Per update (context variable), so parallel
# updates of different admins never mix.
_SCREEN: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("admin_screen", default=None)
HOME = kb([btn("👥 کاربران", "ad:u"), btn("💳 پرداخت‌ها", "ad:p")],
          [btn("🔌 سرویس‌ها و کلیدهای API", "ad:pr"), btn("⚙️ وضعیت سیستم", "ad:sys")],
          [btn("✉️ پیام‌های کاربران", "ad:tk:0"), btn("📢 کانال اجباری", "ad:ch")],
          [btn("📜 سابقهٔ عملیات", "ad:au")])


# v1.4.0: the payments menu groups the 13 statuses into 7 short filters (plus search), shown on two pages of
# four buttons in a 2x2 grid. Group keys stay short so callback data stays well under 64 bytes.
PAY_GROUPS: dict[str, tuple[str, tuple[str, ...]]] = {
    "open": ("⏳ باز", ("created", "awaiting_payment", "submitted", "pending_verification")),
    "rev": ("🔎 بررسی دستی", ("manual_review",)),
    "ok": ("✅ موفق", ("confirmed", "overpaid")),
    "all": ("📋 همه", ()),
    "bad": ("⚠️ مشکل‌دار", ("underpaid", "duplicate", "bounced")),
    "anon": ("👤 ناشناس", ("anonymous",)),
    "end": ("⌛ منقضی/ناموفق", ("expired", "failed")),
}
PAY_MENU_PAGES = (("open", "rev", "ok", "all"), ("bad", "anon", "end", "find"))
LIST_PAGE = 4  # payment records per page (2x2 grid)

USER_STATUS = {"active": "✅ فعال", "suspicious": "⚠️ مشکوک", "blocked": "⛔ مسدود"}
ROLE = {"primary": "اصلی", "fallback": "جایگزین"}


class AdminPanel:
    def __init__(self, api: BotApi, store: Store, engine: PaymentEngine, settings: Settings, box: SecretBox,
                 *, started_at: float | None = None, backup_runner: Callable[[], Awaitable[str]] | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.api = api
        self.store = store
        self.engine = engine
        self.s = settings
        self.box = box
        self.started_at = started_at or time.time()
        self.backup_runner = backup_runner
        self.clock = clock

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.s.admin_ids

    async def send(self, cid: int, text: str, markup: dict[str, Any] | None = None) -> None:
        """Show an admin screen. From a button: edit that button's message (falls back to a new message);
        from typed text: a new message. Every screen gets a way back to the panel."""
        if len(text) > 4000:
            text = text[:3990] + "\n…"
        markup = self._with_home(markup)
        ctx = _SCREEN.get()
        mid = ctx.get("mid") if ctx else None
        if mid is not None:
            try:
                await self.api.edit_message_text(cid, mid, text, reply_markup=markup)
                return
            except TelegramError as exc:
                log.info("admin edit failed (%s); sending a new message", exc.description)
        await self.api.send_message(cid, text, reply_markup=markup)

    @staticmethod
    def _with_home(markup: dict[str, Any] | None) -> dict[str, Any]:
        rows = list((markup or {}).get("inline_keyboard") or [])
        if not any(b.get("callback_data") in ("ad:home",) for r in rows for b in r):
            rows.append([btn("🏠 پنل مدیریت", "ad:home")])
        return {"inline_keyboard": rows}

    def notice(self, text: str, alert: bool = True) -> bool:
        """Short notice as a popup for the button just pressed. False when not in a button press."""
        ctx = _SCREEN.get()
        if ctx is None or ctx.get("notice_sink") is None:
            return False
        ctx["notice_sink"](text[:200], alert)
        return True

    async def say(self, cid: int, text: str, then: Callable[[], Awaitable[None]] | None = None) -> None:
        """Short result of an action: popup + refreshed screen when possible, otherwise a message."""
        if then is not None and self.notice(text, alert=False):
            await then()
            return
        await self.send(cid, text, None if then is None else kb([btn("↩️ بازگشت", "ad:home")]))
        if then is not None:
            await then()

    async def deny(self, user: User, cid: int, what: str) -> None:
        await self.store.audit(user.telegram_id, "admin.denied", "admin", None, {"what": what[:64]})
        await self.api.send_message(cid, "دسترسی مجاز نیست.")

    async def open(self, user: User, cid: int) -> None:
        if not self.is_admin(user.telegram_id):
            await self.deny(user, cid, "/admin")
            return
        await self.send(cid, f"🛠 <b>پنل مدیریت</b> · نسخه {__version__}", HOME)

    # ---------------------------------------------------------------- callbacks
    async def on_callback(self, user: User, cid: int, data: str, msg: dict[str, Any]) -> None:
        if not self.is_admin(user.telegram_id):
            await self.deny(user, cid, data)
            return
        mid = msg.get("message_id") if isinstance(msg.get("message_id"), int) and not msg.get("widget") else None
        token = _SCREEN.set({"mid": mid, "notice_sink": msg.get("_notice_sink")})
        try:
            await self._route(user, cid, data)
        finally:
            _SCREEN.reset(token)

    async def _route(self, user: User, cid: int, data: str) -> None:
        p = data.split(":")
        a = p[1] if len(p) > 1 else "home"
        arg = p[2] if len(p) > 2 else ""
        arg2 = p[3] if len(p) > 3 else ""
        uid = user.telegram_id
        if a == "home":
            await self.open(user, cid)
        # required channel
        elif a == "ch":
            await self.channel_menu(cid)
        elif a == "chset":
            await self.store.set_user_state(uid, "ad_channel")
            await self.send(cid, "شناسهٔ کانال را بفرستید: <code>@channel_username</code> یا شناسهٔ عددی "
                                 "<code>-100…</code>.\n<blockquote>ربات باید در آن کانال <b>ادمین</b> باشد تا بتواند "
                                 "عضویت کاربران را بررسی کند.</blockquote>")
        elif a in ("chon", "choff"):
            cfg = await self.store.get_setting("required_channel")
            cfg = cfg if isinstance(cfg, dict) else {}
            if a == "chon" and not cfg.get("chat"):
                await self.send(cid, "ابتدا کانال را تعیین کنید.", kb([btn("✏️ تعیین کانال", "ad:chset")]))
                return
            cfg["enabled"] = a == "chon"
            await self.store.set_setting("required_channel", cfg, uid)
            await self.store.audit(uid, f"channel.{'enable' if a == 'chon' else 'disable'}", "setting",
                                   "required_channel", {"chat": cfg.get("chat")})
            await self.channel_menu(cid)
        # users
        elif a == "u":
            await self.send(cid, "👥 <b>مدیریت کاربران</b>\n\nجستجو یا یکی از فهرست‌ها را انتخاب کنید.", kb(
                [btn("🔎 جستجوی کاربر", "ad:us")],
                [btn("⚠️ مشکوک‌ها", "ad:ul:suspicious:0"), btn("⛔ مسدودها", "ad:ul:blocked:0")]))
        elif a == "us":
            await self.store.set_user_state(uid, "ad_search_user")
            await self.send(cid, "🔎 <b>جستجوی کاربر</b>\n\nشناسهٔ عددی تلگرام یا <code>@username</code> را بفرستید.",
                            kb([btn("✖️ انصراف", "ad:u")]))
        elif a == "ul":
            off = int(arg2) if arg2.isdigit() else 0
            users = await self.store.admin_list_users(arg, off, PAGE + 1)
            nav = []
            if off > 0:
                nav.append(btn("‹ قبلی", f"ad:ul:{arg}:{max(0, off - PAGE)}"))
            if len(users) > PAGE:
                nav.append(btn("بعدی ›", f"ad:ul:{arg}:{off + PAGE}"))
            title = {"suspicious": "⚠️ کاربران مشکوک", "blocked": "⛔ کاربران مسدود"}.get(arg, "کاربران")
            await self.user_list(cid, users[:PAGE], title, nav)
        elif a == "uv":
            await self.user_view(cid, int(arg))
        elif a == "ub":
            target = int(arg)
            if target in self.s.admin_ids:
                await self.say(cid, "مسدودسازی مدیر مجاز نیست.", lambda: self.user_view(cid, target))
                return
            await self.send(cid, f"⛔ <b>مسدودسازی کاربر <code>{target}</code>؟</b>\n\n<blockquote>کاربر مسدود دیگر نمی‌تواند "
                                 "از ربات استفاده کند؛ سوابق او حفظ می‌شود و هر زمان می‌توانید دوباره فعالش کنید.</blockquote>",
                            kb([btn("⛔ بله، مسدود شود", f"ad:ubok:{target}")], [btn("✖️ انصراف", f"ad:uv:{target}")]))
        elif a in ("ubok", "ua", "uf"):
            status = {"ubok": "blocked", "ua": "active", "uf": "suspicious"}[a]
            target = int(arg)
            if target in self.s.admin_ids and status == "blocked":
                await self.say(cid, "مسدودسازی مدیر مجاز نیست.", lambda: self.user_view(cid, target))
                return
            await self.store.set_user_status(target, status)
            await self.store.audit(uid, f"user.set_status.{status}", "user", arg)
            await self.say(cid, f"وضعیت کاربر: {USER_STATUS.get(status, status)}", lambda: self.user_view(cid, target))
        elif a == "up":
            items = await self.store.admin_find_payments("user", arg, 20)
            await self.pay_list(cid, items, f"پرداخت‌های کاربر {arg}", back_to=f"ad:uv:{arg}")
        # payments
        elif a == "p":
            await self.pay_menu(cid, int(arg) if arg in ("0", "1") else 0)
        elif a == "pfind":
            await self.send(cid, "🔎 <b>جستجوی پرداخت</b>\n\nبر اساس چه چیزی؟",
                            kb([btn("کد رهگیری", "ad:ps:tracking"), btn("هش تراکنش", "ad:ps:tx")],
                               [btn("هش پیام", "ad:ps:msg"), btn("شناسهٔ کاربر", "ad:ps:user")], [btn("‹ پرداخت‌ها", "ad:p:1")]))
        elif a == "ps":
            await self.store.set_user_state(uid, "ad_search_pay", {"field": arg})
            what = {"tracking": "کد رهگیری", "tx": "هش تراکنش", "msg": "هش پیام (msg_hash)", "user": "شناسهٔ عددی کاربر"}
            await self.send(cid, f"🔎 <b>جستجوی پرداخت</b>\n\n{what.get(arg, 'مقدار')} را بفرستید.", kb([btn("✖️ انصراف", "ad:pfind")]))
        elif a == "pf":
            await self.pay_group_list(cid, arg if arg in PAY_GROUPS else "all", int(arg2) if arg2.isdigit() else 0)
        elif a == "pv":
            await self.pay_view(cid, arg)
        elif a == "prc":
            res = await self.engine.recheck_intent(arg, uid)
            await self.say(cid, f"🔁 بررسی مجدد: {res}", lambda: self.pay_view(cid, arg))
        elif a == "pmr":
            it = await self.store.transition(arg, S.MANUAL_REVIEW.value, "marked for manual review by admin",
                                             f"admin:{uid}")
            await self.store.audit(uid, "payment.mark_review", "payment", arg)
            await self.say(cid, "به بررسی دستی منتقل شد." if it else "تغییر وضعیت ممکن نیست.", lambda: self.pay_view(cid, arg))
        elif a == "pap":
            await self.send(cid, "⚠️ تأیید دستی فقط برای پرداختی است که تراکنش روی بلاکچین آن تطبیق و ثبت شده است. "
                                 "ادامه؟", kb([btn("✅ بله، تأیید", f"ad:papok:{arg}")], [btn("✖️ انصراف", f"ad:pv:{arg}")]))
        elif a == "papok":
            await self.approve(uid, cid, arg)
        elif a == "prj":
            await self.send(cid, "❌ <b>رد این پرداخت؟</b>\n\n<blockquote>وضعیت از «بررسی دستی» به «ناموفق» می‌رود و "
                                 "رسیدی صادر نمی‌شود.</blockquote>",
                            kb([btn("❌ بله، رد شود", f"ad:prjok:{arg}")], [btn("✖️ انصراف", f"ad:pv:{arg}")]))
        elif a == "prjok":
            it = await self.store.transition(arg, S.FAILED.value, f"rejected by admin {uid}", f"admin:{uid}",
                                             expected={S.MANUAL_REVIEW.value})
            await self.store.audit(uid, "payment.reject", "payment", arg)
            await self.say(cid, "رد شد." if it else "فقط پرداخت‌های «بررسی دستی» قابل رد هستند.", lambda: self.pay_view(cid, arg))
        # providers
        elif a == "pr":
            await self.providers(cid)
        elif a == "prv":
            await self.provider_view(cid, int(arg))
        elif a == "pra":
            await self.send(cid, "➕ <b>افزودن سرویس بلاکچین</b>\n\nنوع سرویس را انتخاب کنید.",
                            kb([btn("سرویس Toncenter v3 (پیشنهادی)", "ad:prak:toncenter_v3")],
                               [btn("سرویس TonAPI v2 (فقط کمکی)", "ad:prak:tonapi_v2")], [btn("✖️ انصراف", "ad:pr")]))
        elif a == "prak":
            await self.store.set_user_state(uid, "ad_prov_name", {"kind": arg})
            await self.send(cid, "✍️ یک نام یکتا برای این سرویس بفرستید (حروف لاتین، عدد، <code>-</code> و <code>_</code>).",
                            kb([btn("✖️ انصراف", "ad:pr")]))
        elif a == "prk":
            await self.store.set_user_state(uid, "ad_prov_key", {"id": int(arg)})
            await self.send(cid, "🔑 کلید (Token) جدید را بفرستید؛ پیام شما بلافاصله حذف می‌شود.\nبرای حذف کلید: <code>-</code>",
                            kb([btn("✖️ انصراف", f"ad:prv:{arg}")]))
        elif a == "prt":
            await self.provider_test(uid, cid, int(arg))
        elif a in ("prp", "prf"):
            await self.store.update_provider(int(arg), role="primary" if a == "prp" else "fallback")
            await self.store.audit(uid, f"provider.role.{'primary' if a == 'prp' else 'fallback'}", "provider", arg)
            await self.bump_providers()
            await self.provider_view(cid, int(arg))
        elif a == "pre":
            row = await self.store.get_provider(int(arg))
            if row:
                await self.store.update_provider(row.id, enabled=not row.enabled)
                await self.store.audit(uid, "provider.toggle", "provider", arg, {"enabled": not row.enabled})
                await self.bump_providers()
                await self.provider_view(cid, row.id)
        elif a == "prd":
            await self.send(cid, "🗑 <b>حذف این سرویس؟</b>\n\n<blockquote>کلید رمزنگاری‌شدهٔ آن هم پاک می‌شود. اگر سرویس "
                                 "دیگری فعال نباشد، تأیید پرداخت‌ها متوقف می‌شود.</blockquote>",
                            kb([btn("🗑 بله، حذف شود", f"ad:prdok:{arg}")], [btn("✖️ انصراف", f"ad:prv:{arg}")]))
        elif a == "prdok":
            await self.store.delete_provider(int(arg))
            await self.store.audit(uid, "provider.delete", "provider", arg)
            await self.bump_providers()
            await self.say(cid, "🗑 سرویس حذف شد.", lambda: self.providers(cid))
        # TronGrid API key (TRX and USDT on TRON), v1.3.2
        elif a == "tgk":
            _, hint = await trongrid.stored_trongrid_key(self.store, self.box)
            rows = [[btn("✏️ ثبت یا تغییر کلید", "ad:tgks")]]
            if hint:
                rows.append([btn("🗑 حذف کلید ذخیره‌شده", "ad:tgkd")])
            rows.append([btn("‹ سرویس‌ها", "ad:pr")])
            await self.send(cid, "🔑 <b>کلید سرویس TronGrid</b>\n\n"
                                 "<b>کلید فعلی:</b> "
                                 f"{T.e(hint) if hint else ('از تنظیمات سرور' if self.s.trongrid_api_key else 'ندارد')}\n\n"
                                 "<blockquote>کلید را از trongrid.io ← API Keys بسازید. بدون کلید، ترون‌گرید درخواست‌ها را محدود "
                                 "می‌کند و پرداخت‌های ترون دیرتر تأیید می‌شوند (اشتباه ثبت نمی‌شوند).</blockquote>", kb(*rows))
        elif a == "tgks":
            await self.store.set_user_state(uid, "ad_tron_key", {}, ttl=300)
            await self.send(cid, "🔑 کلید TronGrid را بفرستید؛ پیام شما بلافاصله حذف می‌شود.", kb([btn("✖️ انصراف", "ad:tgk")]))
        elif a == "tgkd":
            await self.send(cid, "🗑 <b>حذف کلید TronGrid ذخیره‌شده؟</b>\n\n<blockquote>بعد از حذف، اگر کلیدی در تنظیمات سرور باشد همان "
                                 "استفاده می‌شود؛ وگرنه بدون کلید و با سرعت کمتر.</blockquote>",
                            kb([btn("🗑 بله، حذف شود", "ad:tgkdok")], [btn("✖️ انصراف", "ad:tgk")]))
        elif a == "tgkdok":
            await trongrid.save_trongrid_key(self.store, self.box, None, uid)
            await self.store.audit(uid, "trongrid.key_removed", "setting", "trongrid")
            await self.bump_providers()
            await self.say(cid, "🗑 کلید TronGrid حذف شد.", lambda: self.providers(cid))
        # support tickets (/man), v1.3.2
        elif a == "tk":
            await self.ticket_list(cid, int(arg) if arg.isdigit() else 0)
        elif a == "tkv":
            await self.ticket_view(cid, int(arg))
        elif a == "tkr":
            t = await self.store.get_ticket(int(arg))
            if t is None or t.status != "open":
                await self.say(cid, "این پیام دیگر باز نیست.", lambda: self.ticket_list(cid, 0))
                return
            await self.store.set_user_state(uid, "ad_ticket_answer", {"id": t.id}, ttl=1800)
            await self.send(cid, f"✍️ پاسخ پیام <code>#{t.id}</code> را بفرستید (حداکثر ۲۰۰۰ نویسه).",
                            kb([btn("✖️ انصراف", f"ad:tkv:{t.id}")]))
        elif a == "tkok":
            _, st = await self.store.get_user_state(uid)
            if st.get("ticket") != int(arg) or not isinstance(st.get("answer"), str):
                await self.say(cid, "پیش‌نویس پاسخ پیدا نشد؛ دوباره بنویسید.", lambda: self.ticket_view(cid, int(arg)))
                return
            await self.store.set_user_state(uid, None)
            await self.send_ticket_answer(uid, cid, int(arg), st["answer"])
        elif a == "tkc":
            await self.send(cid, f"🗂 <b>بستن پیام <code>#{arg}</code> بدون پاسخ؟</b>\n\n<blockquote>به کاربر چیزی فرستاده نمی‌شود و "
                                 "او می‌تواند پیام تازه بفرستد.</blockquote>",
                            kb([btn("🗂 بله، بسته شود", f"ad:tkcok:{arg}")], [btn("✖️ انصراف", f"ad:tkv:{arg}")]))
        elif a == "tkcok":
            ok = await self.store.close_ticket(int(arg))
            if ok:
                await self.store.audit(uid, "ticket.close", "ticket", arg)
            await self.say(cid, "🗂 پیام بسته شد." if ok else "این پیام دیگر باز نیست.", lambda: self.ticket_list(cid, 0))
        # system
        elif a == "sys":
            await self.system(cid)
        elif a == "sl":
            ev = await self.store.list_system_events(20)
            lines = ["📜 <b>آخرین رویدادهای خطا/هشدار</b>"] + [
                f"{T.ts(x['at'])} [{x['level']}] {T.e(x['source'])}: {T.e(str(x['message'])[:200])}" for x in ev]
            await self.send(cid, "\n".join(lines) if ev else "رویدادی ثبت نشده است.", kb([btn("‹ وضعیت سیستم", "ad:sys")]))
        elif a == "sq":
            jobs = await self.store.admin_list_jobs(15)
            lines = ["🔁 <b>صف Retry / کارهای در انتظار</b>"] + [
                f"#{j.id} {j.kind}({T.e(j.ref)}) · {j.status} · تلاش {j.attempts} · بعدی {T.ts(j.next_run_at)}"
                + (f"\n   {T.e((j.last_error or '')[:120])}" if j.last_error else "") for j in jobs]
            await self.send(cid, "\n".join(lines) if jobs else "صف خالی است.", kb([btn("‹ وضعیت سیستم", "ad:sys")]))
        elif a == "sn":
            ns = await self.store.admin_failed_notifications(15)
            lines = ["📨 <b>اعلان‌های ناموفق</b>"] + [
                f"{n.kind} → <code>{n.user_id}</code> · {n.status} · {T.e((n.last_error or '')[:100])}" for n in ns]
            await self.send(cid, "\n".join(lines) if ns else "اعلان ناموفقی نیست.", kb([btn("‹ وضعیت سیستم", "ad:sys")]))
        elif a == "se":
            await self.export(uid, cid)
        elif a == "sb":
            await self.backup(uid, cid)
        elif a == "spr":
            await self.bump_providers()
            await self.say(cid, "🔄 بازخوانی سرویس‌ها ثبت شد؛ پردازشگر ظرف چند ثانیه اعمال می‌کند.", lambda: self.system(cid))
        elif a == "au":
            rows = await self.store.list_audit(20)
            lines = ["📜 <b>سابقهٔ عملیات (۲۰ مورد آخر)</b>"] + [
                f"{T.ts(r['at'])} · <code>{r['actor']}</code> · {T.e(r['action'])} · {T.e(r['target_type'])}:"
                f"{T.e(r['target_id'])}" for r in rows]
            await self.send(cid, "\n".join(lines))

    # ---------------------------------------------------------------- text input
    async def on_text(self, user: User, cid: int, text: str, state: str, data: dict[str, Any],
                      m: dict[str, Any]) -> None:
        if not self.is_admin(user.telegram_id):
            await self.store.set_user_state(user.telegram_id, None)
            return
        uid = user.telegram_id
        await self.store.set_user_state(uid, None)
        if state == "ad_channel":
            await self.set_channel(uid, cid, text.strip())
            return
        if state in ("ad_ticket_answer", "ad_ticket_confirm"):
            # typed text while confirming = a corrected draft
            answer = text.strip()
            tid = int(data.get("id") or data.get("ticket") or 0)
            if not 1 <= len(answer) <= 2000:
                await self.send(cid, "❌ پاسخ باید ۱ تا ۲۰۰۰ نویسه باشد.", kb([btn("‹ پیام", f"ad:tkv:{tid}")]))
                return
            await self.store.set_user_state(uid, "ad_ticket_confirm", {"ticket": tid, "answer": answer}, ttl=900)
            await self.send(cid, f"📤 <b>ارسال این پاسخ به کاربر؟</b>\n\n<blockquote>{T.e(answer)}</blockquote>",
                            kb([btn("📤 بله، ارسال شود", f"ad:tkok:{tid}")], [btn("✏️ ویرایش", f"ad:tkr:{tid}")],
                               [btn("✖️ انصراف", f"ad:tkv:{tid}")]))
            return
        if state == "ad_tron_key":
            await self.api.delete_message(cid, int(m["message_id"]))  # the key never stays in the chat
            key = text.strip()
            if not re.fullmatch(r"[A-Za-z0-9-]{16,80}", key):
                await self.send(cid, "❌ قالب کلید درست نیست؛ چیزی ذخیره نشد.", kb([btn("‹ کلید TronGrid", "ad:tgk")]))
                return
            await trongrid.save_trongrid_key(self.store, self.box, key, uid)
            await self.store.audit(uid, "trongrid.key_set", "setting", "trongrid")  # never the key itself
            await self.bump_providers()
            await self.send(cid, "✅ کلید TronGrid رمزنگاری و ذخیره شد و پیام حاوی آن حذف شد.", kb([btn("‹ سرویس‌ها", "ad:pr")]))
            return
        if state == "ad_search_user":
            await self.user_list(cid, await self.store.admin_search_users(text), "نتیجهٔ جستجو")
        elif state == "ad_search_pay":
            await self.pay_list(cid, await self.store.admin_find_payments(data.get("field", ""), text), "نتیجهٔ جستجو")
        elif state == "ad_prov_name":
            await self.store.set_user_state(uid, "ad_prov_url", {"kind": data["kind"], "name": text.strip()})
            await self.send(cid, f"آدرس پایه (https) را بفرستید یا <code>-</code> برای پیش‌فرض "
                                 f"({registry.DEFAULT_URLS.get(data['kind'], '')}):")
        elif state == "ad_prov_url":
            await self.store.set_user_state(uid, "ad_prov_newkey", {**data, "url": None if text.strip() == "-" else text.strip()})
            await self.send(cid, "کلید دسترسی (API Token) را بفرستید (پیام بلافاصله حذف می‌شود) یا <code>-</code> برای بدون Token:")
        elif state == "ad_prov_newkey":
            await self.api.delete_message(cid, int(m["message_id"]))
            key = None if text.strip() == "-" else text.strip()
            try:
                row = await registry.add_provider(self.store, self.box, name=data["name"], kind=data["kind"],
                                                  base_url=data.get("url"), api_key=key)
            except (ValueError, DuplicateError) as exc:
                await self.send(cid, f"❌ {T.e(exc)}")
                return
            await self.store.audit(uid, "provider.add", "provider", str(row.id), {"name": row.name, "kind": row.kind})
            await self.bump_providers()
            await self.provider_view(cid, row.id)
        elif state == "ad_prov_key":
            await self.api.delete_message(cid, int(m["message_id"]))
            row = await self.store.get_provider(int(data["id"]))
            if row is None:
                await self.send(cid, "سرویس یافت نشد.")
                return
            key = None if text.strip() == "-" else text.strip()
            await registry.set_provider_key(self.store, self.box, row, key)
            await self.store.audit(uid, "provider.set_token", "provider", str(row.id), {"removed": key is None})
            await self.bump_providers()
            await self.send(cid, "✅ کلید (Token) رمزنگاری و ذخیره شد و پیام حاوی آن حذف شد.")

    # ---------------------------------------------------------------- support tickets (/man)
    async def notify_new_ticket(self, t: Ticket, user: User) -> None:
        """Tell every admin, once, that a new message arrived. Admins who blocked the bot are skipped."""
        text = (f"✉️ <b>پیام تازهٔ کاربر</b> · <code>#{t.id}</code>\n<b>از:</b> {T.e(user.display_name or user.tg_name)} · "
                f"<code>{user.telegram_id}</code>\n\n<blockquote>{T.e(t.body[:600])}</blockquote>")
        for aid in sorted(self.s.admin_ids):
            try:
                await self.api.send_message(aid, text, reply_markup=kb([btn("✍️ پاسخ", f"ad:tkr:{t.id}"),
                                                                        btn("🔎 جزئیات", f"ad:tkv:{t.id}")]))
            except TelegramError as exc:
                log.info("admin %s not notified about ticket: %s", aid, exc.description)

    async def ticket_list(self, cid: int, off: int) -> None:
        items = await self.store.list_tickets("open", off, PAGE + 1)
        rows = [[btn(f"#{t.id} · {T.ts(t.created_at)[5:16]} · {t.body[:24]}", f"ad:tkv:{t.id}")] for t in items[:PAGE]]
        nav = []
        if off > 0:
            nav.append(btn("‹ قبلی", f"ad:tk:{max(0, off - PAGE)}"))
        if len(items) > PAGE:
            nav.append(btn("بعدی ›", f"ad:tk:{off + PAGE}"))
        if nav:
            rows.append(nav)
        text = "✉️ <b>پیام‌های باز کاربران</b>" + ("" if items else "\n\nپیام بازی نیست.")
        await self.send(cid, text, kb(*rows))

    async def ticket_view(self, cid: int, tid: int) -> None:
        t = await self.store.get_ticket(tid)
        if t is None:
            await self.send(cid, "پیام یافت نشد.", kb([btn("‹ پیام‌ها", "ad:tk:0")]))
            return
        u = await self.store.get_user(t.user_id)
        status = {"open": "⏳ در انتظار پاسخ", "answered": "✅ پاسخ داده شد", "closed": "🗂 بسته"}.get(t.status, t.status)
        lines = [f"✉️ <b>پیام <code>#{t.id}</code></b> · {status}",
                 f"<b>از:</b> {T.e((u.display_name or u.tg_name) if u else '—')} · <code>{t.user_id}</code>",
                 f"<b>زمان:</b> {T.ts(t.created_at)}", "", f"<blockquote>{T.e(t.body)}</blockquote>"]
        if t.answer:
            lines += ["", f"<b>پاسخ ({T.ts(t.answered_at)}):</b>", f"<blockquote>{T.e(t.answer)}</blockquote>"]
        rows = []
        if t.status == "open":
            rows.append([btn("✍️ پاسخ", f"ad:tkr:{t.id}"), btn("🗂 بستن", f"ad:tkc:{t.id}")])
        rows.append([btn("👤 کاربر", f"ad:uv:{t.user_id}"), btn("‹ پیام‌ها", "ad:tk:0")])
        await self.send(cid, "\n".join(lines), kb(*rows))

    async def send_ticket_answer(self, uid: int, cid: int, tid: int, answer: str) -> None:
        t = await self.store.answer_ticket(tid, uid, answer)
        if t is None:  # already answered by another admin, or closed
            await self.say(cid, "این پیام قبلاً پاسخ داده یا بسته شده است.", lambda: self.ticket_view(cid, tid))
            return
        await self.store.audit(uid, "ticket.answer", "ticket", str(tid))
        target = await self.store.get_user(t.user_id)
        set_lang(target.language if target else None)  # the user reads it in their own language
        try:
            await self.api.send_message(t.user_id, T.ticket_answer(t))
            result = "📤 پاسخ برای کاربر فرستاده شد."
        except TelegramError as exc:
            if exc.blocked:
                await self.store.set_bot_blocked(t.user_id, True)
            result = "⚠️ پاسخ ثبت شد، اما کاربر ربات را بسته است و پیام به او نرسید."
        finally:
            set_lang(None)
        await self.say(cid, result, lambda: self.ticket_view(cid, tid))

    # ---------------------------------------------------------------- views
    async def channel_menu(self, cid: int) -> None:
        cfg = await self.store.get_setting("required_channel")
        cfg = cfg if isinstance(cfg, dict) else {}
        on = bool(cfg.get("enabled") and cfg.get("chat"))
        text = ("📢 <b>کانال اجباری</b>\n\n"
                f"<b>وضعیت:</b> {'🟢 فعال' if on else '⏸ غیرفعال'}\n"
                f"<b>کانال:</b> {T.e(cfg.get('title') or cfg.get('chat') or '—')}\n\n"
                "<blockquote>وقتی فعال است، کاربر تا عضو کانال نشود نمی‌تواند از ربات استفاده کند. مدیران "
                "مستثنا هستند. اگر بررسی عضویت با خطای تلگرام روبه‌رو شود، کاربر مسدود نمی‌شود.</blockquote>")
        await self.send(cid, text, kb([btn("✏️ تعیین کانال", "ad:chset")],
                                      [btn("⏸ غیرفعال‌سازی", "ad:choff") if on else btn("▶️ فعال‌سازی", "ad:chon")],
                                      ))

    async def set_channel(self, uid: int, cid: int, raw: str) -> None:
        chat: int | str
        if re.fullmatch(r"-100\d{5,15}", raw):
            chat = int(raw)
        elif re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{4,31}", raw):
            chat = "@" + raw.lstrip("@")
        else:
            await self.send(cid, "شناسهٔ کانال نامعتبر است.", kb([btn("✏️ دوباره", "ad:chset")]))
            return
        try:
            info = await self.api.get_chat(chat)
            me = await self.api.get_me()
            member = await self.api.get_chat_member(chat, int(me["id"]))
        except (TelegramError, KeyError, TypeError, ValueError) as exc:
            await self.send(cid, f"❌ دسترسی به کانال ممکن نشد: {T.e(getattr(exc, 'description', exc))}\n"
                                 "ربات را در کانال ادمین کنید و دوباره امتحان کنید.", kb([btn("✏️ دوباره", "ad:chset")]))
            return
        if (member or {}).get("status") not in ("administrator", "creator"):
            await self.send(cid, "❌ ربات در این کانال ادمین نیست؛ ابتدا آن را ادمین کنید.",
                            kb([btn("✏️ دوباره", "ad:chset")]))
            return
        username = (info or {}).get("username")
        cfg = {"chat": chat, "title": (info or {}).get("title"), "enabled": True,
               "url": f"https://t.me/{username}" if username else (info or {}).get("invite_link")}
        await self.store.set_setting("required_channel", cfg, uid)
        await self.store.audit(uid, "channel.set", "setting", "required_channel", {"chat": chat})
        await self.channel_menu(cid)

    async def user_list(self, cid: int, users: list[User], title: str, nav: list[dict[str, Any]] | None = None) -> None:
        if not users:
            await self.send(cid, f"<b>{T.e(title)}</b>\n\nکاربری یافت نشد.", kb([btn("‹ کاربران", "ad:u")]))
            return
        rows = [[btn(f"{u.display_name or u.first_name or u.telegram_id} · {u.telegram_id} · {USER_STATUS.get(u.status, u.status)}",
                     f"ad:uv:{u.telegram_id}")] for u in users]
        if nav:
            rows.append(nav)
        rows.append([btn("‹ کاربران", "ad:u")])
        await self.send(cid, f"<b>{T.e(title)}</b>", kb(*rows))

    async def user_view(self, cid: int, tg_id: int) -> None:
        u = await self.store.get_user(tg_id)
        if u is None:
            await self.send(cid, "کاربر یافت نشد.", kb([btn("‹ کاربران", "ad:u")]))
            return
        ws = await self.store.list_wallets(tg_id, include_removed=True)
        obs = await self.store.list_wallet_observations(tg_id)
        pays = await self.store.list_user_payments(tg_id, 5)
        lines = [f"👤 <b>{T.e(u.tg_name)}</b>", f"<b>شناسهٔ تلگرام:</b> <code>{u.telegram_id}</code>",
                 f"<b>نام در ربات:</b> {T.e(u.display_name or '—')}", f"<b>ثبت‌نام:</b> {T.ts(u.registered_at)}",
                 f"<b>وضعیت:</b> {USER_STATUS.get(u.status, u.status)} · <b>ربات را بلاک کرده:</b> {'بله' if u.bot_blocked else 'خیر'}",
                 f"قوانین: {T.ts(u.terms_accepted_at) if u.terms_accepted_at else 'پذیرفته‌نشده'}", "", "<b>کیف پول‌ها:</b>"]
        lines += [T.wallet_line(w) for w in ws] or ["—"]
        if obs:
            lines.append("<b>کیف پول‌های مشاهده‌شده در Widget:</b>")
            lines += sorted({f"• <code>{T.e(T.friendly(o['address_raw'], False))}</code>" for o in obs})
        lines.append("<b>آخرین پرداخت‌ها:</b>")
        lines += [f"• {T.intent_short(x)}" for x in pays] or ["—"]
        actions = []
        if u.status != "active":
            actions.append(btn("✅ فعال‌سازی", f"ad:ua:{tg_id}"))
        if u.status != "suspicious":
            actions.append(btn("⚠️ علامت مشکوک", f"ad:uf:{tg_id}"))
        if u.status != "blocked" and tg_id not in self.s.admin_ids:
            actions.append(btn("⛔ مسدودسازی", f"ad:ub:{tg_id}"))
        await self.send(cid, "\n".join(lines), kb(actions, [btn("💳 پرداخت‌های این کاربر", f"ad:up:{tg_id}")],
                                                [btn("‹ کاربران", "ad:u")]))

    async def pay_menu(self, cid: int, page: int) -> None:
        """Two pages, four buttons each, 2x2. Page 1: the everyday filters; page 2: problems and search."""
        counts = (await self.store.admin_counts()).get("by_status", {})
        cells = []
        for key in PAY_MENU_PAGES[page]:
            if key == "find":
                cells.append(btn("🔎 جستجو", "ad:pfind"))
                continue
            title, sts = PAY_GROUPS[key]
            n = sum(counts.values()) if not sts else sum(counts.get(s, 0) for s in sts)
            cells.append(btn(f"{title} ({n})", f"ad:pf:{key}:0"))
        nav = [btn("دیگر فیلترها ›", "ad:p:1")] if page == 0 else [btn("‹ فیلترهای اصلی", "ad:p:0")]
        await self.send(cid, f"💳 <b>پرداخت‌ها</b> · صفحهٔ {page + 1} از 2\n\nیک فیلتر را انتخاب کنید.",
                        kb(cells[:2], cells[2:], nav))

    async def pay_group_list(self, cid: int, key: str, off: int) -> None:
        title, sts = PAY_GROUPS[key]
        items, total = await self.store.admin_list_payments_in(list(sts) or None, off, LIST_PAGE)
        pages = max(1, (total + LIST_PAGE - 1) // LIST_PAGE)
        cells = [btn(f"{x.tracking_code[-6:]} · {format_amount(x.amount_nano, x.asset, symbol=True)}", f"ad:pv:{x.id}")
                 for x in items]
        rows = [cells[i:i + 2] for i in range(0, len(cells), 2)]
        nav = []
        if off > 0:
            nav.append(btn("‹ قبلی", f"ad:pf:{key}:{max(0, off - LIST_PAGE)}"))
        if off + LIST_PAGE < total:
            nav.append(btn("بعدی ›", f"ad:pf:{key}:{off + LIST_PAGE}"))
        if nav:
            rows.append(nav)
        rows.append([btn("‹ پرداخت‌ها", "ad:p:0" if key in PAY_MENU_PAGES[0] else "ad:p:1")])
        lines = [f"💳 <b>{T.e(title)}</b> · {total} مورد" + (f" · صفحهٔ {off // LIST_PAGE + 1} از {pages}" if pages > 1 else "")]
        lines += [f"<code>{T.e(x.tracking_code)}</code> · {format_amount(x.amount_nano, x.asset, symbol=True)} · "
                  f"{T.e(label(x.status))}" for x in items] or ["", "موردی نیست."]
        await self.send(cid, "\n".join(lines), kb(*rows))

    async def pay_list(self, cid: int, items: list[Intent], title: str, nav: list[dict[str, Any]] | None = None,
                       back_to: str = "ad:p") -> None:
        back_row = [btn("‹ پرداخت‌ها" if back_to == "ad:p" else "‹ بازگشت", back_to)]
        if not items:
            await self.send(cid, f"<b>{T.e(title)}</b>\n\nموردی نیست.", kb(back_row))
            return
        rows = [[btn(f"{x.tracking_code[:20]} · {format_amount(x.amount_nano, x.asset, symbol=True)} · {label(x.status)}", f"ad:pv:{x.id}")]
                for x in items[:PAGE * 4]]
        if nav:
            rows.append(nav)
        rows.append(back_row)
        await self.send(cid, f"<b>{T.e(title)}</b>", kb(*rows))

    async def pay_view(self, cid: int, intent_id: str) -> None:
        it = await self.store.get_intent(intent_id)
        if it is None:
            await self.send(cid, "پرداخت یافت نشد.", kb([btn("‹ پرداخت‌ها", "ad:p")]))
            return
        reps = await self.store.list_sent_reports(it.id)
        evs = await self.store.list_events(it.id)
        recon = await self.store.admin_recon_logs(it.id)
        lines = [f"💳 <b>{T.e(it.tracking_code)}</b> · <b>{T.e(label(it.status))}</b>",
                 f"شناسه سفارش: <code>{it.id}</code>" + (f"\nوالد: <code>{it.parent_id}</code>" if it.parent_id else ""),
                 f"پرداخت‌کننده: <code>{it.payer_user_id or '—'}</code> {T.e(it.payer_name_snapshot or '')}",
                 f"هویت: {T.IDENTITY.get(it.payer_identity, it.payer_identity)}",
                 f"دریافت‌کننده: <code>{it.recipient_user_id or '—'}</code>",
                 f"آدرس گیرنده: <code>{T.e(T.friendly(it.recipient_address_raw))}</code>",
                 f"فرستندهٔ واقعی: <code>{T.e(T.friendly(it.sender_address_raw, False))}</code>",
                 f"مبلغ: {format_amount(it.amount_nano, it.asset, symbol=True)} · دریافتی: "
                 f"{format_amount(it.received_nano, it.asset) if it.received_nano is not None else '—'}",
                 f"شبکه: {it.network} · Comment: <code>{T.e(it.comment)}</code>",
                 f"هش تراکنش (tx_hash): <code>{T.e(it.matched_tx_hash or '—')}</code>",
                 f"سرویس (Provider): {T.e(it.provider or '—')} · زمان بلاکچین: {T.ts(it.chain_time)}",
                 f"ایجاد: {T.ts(it.created_at)} · ارسال: {T.ts(it.submitted_at)} · انقضا: {T.ts(it.expires_at)}",
                 f"علت/توضیح: {T.e(it.status_reason or '—')}", "", "<b>گزارش‌های ارسال تراکنش (sent_transaction):</b>"]
        lines += [f"• msg_hash <code>{r.msg_hash}</code>\n  wallet <code>{T.e(T.friendly(r.wallet_address_raw, False))}</code>"
                  f" · {r.status} · {T.ts(r.received_at)} {T.e(r.detail or '')}" for r in reps] or ["—"]
        lines.append("<b>زمان‌بندی رویدادها:</b>")
        lines += [f"• {T.ts(ev.at)} {ev.from_status or '∅'} → {ev.to_status} ({T.e(ev.actor)}) {T.e((ev.reason or '')[:90])}"
                  for ev in evs[-12:]]
        if recon:
            lines.append("<b>تطبیق/خطاها:</b>")
            lines += [f"• {T.e(r.get('action'))}: {T.e(r.get('result'))}" for r in recon]
        rows = [[btn("🔁 بررسی دوبارهٔ زنجیره", f"ad:prc:{it.id}"), btn("🔎 انتقال به بررسی دستی", f"ad:pmr:{it.id}")]]
        if it.status == S.MANUAL_REVIEW.value and it.matched_tx_hash:
            rows.append([btn("✅ تأیید", f"ad:pap:{it.id}"), btn("❌ رد", f"ad:prj:{it.id}")])
        elif it.status == S.MANUAL_REVIEW.value:
            rows.append([btn("❌ رد", f"ad:prj:{it.id}")])
        rows.append([btn("‹ پرداخت‌ها", "ad:p")])
        await self.send(cid, "\n".join(lines), kb(*rows))

    async def approve(self, admin_id: int, cid: int, intent_id: str) -> None:
        it = await self.store.get_intent(intent_id)
        if it is None or it.status != S.MANUAL_REVIEW.value or not it.matched_tx_hash or it.received_nano is None:
            await self.send(cid, "❌ فقط پرداخت «بررسی دستی» با تراکنش تطبیق‌یافته و مبلغ دریافتی قابل تأیید است.",
                            kb([btn("‹ جزئیات پرداخت", f"ad:pv:{intent_id}")]))
            return
        tx = await self.store.get_tx(it.matched_tx_hash)
        if tx is None or tx.intent_id != it.id:
            await self.send(cid, "❌ تراکنش ثبت‌شده با این پرداخت یافت نشد.", kb([btn("‹ جزئیات پرداخت", f"ad:pv:{intent_id}")]))
            return
        got = it.received_nano
        target = S.CONFIRMED if got == it.amount_nano else (S.OVERPAID if got > it.amount_nano else S.UNDERPAID)
        notify = ([("payer_receipt", it.payer_user_id, ""), ("recipient_receipt", it.recipient_user_id, ""),
                   ("widget_update", it.payer_user_id, "")] if target in (S.CONFIRMED, S.OVERPAID) else
                  [("payer_notice", it.payer_user_id, ""), ("recipient_notice", it.recipient_user_id, "")])
        res = await self.store.transition(it.id, target.value, f"approved by admin {admin_id} (on-chain tx verified)",
                                          f"admin:{admin_id}", expected={S.MANUAL_REVIEW.value},
                                          notify=[n for n in notify if n[1] is not None])
        await self.store.audit(admin_id, "payment.approve", "payment", it.id, {"status": target.value,
                                                                             "tx": it.matched_tx_hash})
        await self.say(cid, f"✅ وضعیت جدید: {label(target.value)}" if res else "تغییر وضعیت ممکن نشد.",
                       lambda: self.pay_view(cid, it.id))

    async def providers(self, cid: int) -> None:
        """API keys per supported network. TON and USDT on TON use Toncenter/TonAPI services; TRX and USDT on
        TRON use TronGrid. Keys are stored AES-GCM encrypted; only a masked hint is ever shown."""
        rows_db = await self.store.list_providers()
        lines = ["🔌 <b>سرویس‌های بلاکچین و کلیدهای API</b>", "",
                 "💎 <b>شبکهٔ TON</b> — ارز TON و تتر (USDT) روی TON"]
        rows = []
        for r in rows_db:
            health = "🟢" if r.consecutive_failures == 0 and r.last_success_at else ("🔴" if r.consecutive_failures >= 3 else "🟡")
            lines.append(f"{health} <b>{T.e(r.name)}</b> ({r.kind}) · {ROLE.get(r.role, r.role)} · "
                         f"{'فعال' if r.enabled else 'غیرفعال'} · کلید {T.e(r.api_key_hint or '—')}")
            rows.append([btn(f"{health} {r.name}", f"ad:prv:{r.id}")])
        if not rows_db:
            lines.append("هیچ سرویسی تعریف نشده است.")
        rows.append([btn("➕ افزودن سرویس TON", "ad:pra")])
        tron_on = bool({"TRX", "USDT_TRON"} & set(self.s.enabled_assets))
        lines += ["", "🔴 <b>شبکهٔ ترون (TRON)</b> — ارز TRX و تتر (USDT) روی TRC-20"]
        if tron_on:
            _, hint = await trongrid.stored_trongrid_key(self.store, self.box)
            src = (f"ذخیره‌شده در پنل ({T.e(hint)})" if hint else
                   "از تنظیمات سرور (TRONGRID_API_KEY)" if self.s.trongrid_api_key else "⚠️ بدون کلید (سرعت تأیید کم است)")
            lines.append(f"سرویس TronGrid · کلید: {src}")
            rows.append([btn("🔑 کلید TronGrid", "ad:tgk")])
        else:
            lines.append("ارزهای ترون در تنظیمات سرور غیرفعال است.")
        lines += ["", "<blockquote>کلیدها رمزنگاری‌شده ذخیره می‌شوند و پیام حاوی کلید فوراً حذف می‌شود. پردازشگر و ربات "
                      "ظرف حدود ۱۵ ثانیه کلید تازه را بارگذاری می‌کنند.</blockquote>"]
        await self.send(cid, "\n".join(lines), kb(*rows))

    async def provider_view(self, cid: int, pid: int) -> None:
        r = await self.store.get_provider(pid)
        if r is None:
            await self.send(cid, "سرویس یافت نشد.", kb([btn("‹ سرویس‌ها", "ad:pr")]))
            return
        lines = [f"🔌 <b>{T.e(r.name)}</b> ({r.kind})", f"نشانی سرویس (URL): <code>{T.e(r.base_url)}</code>",
                 f"کلید (Token): {T.e(r.api_key_hint or 'ندارد')} (نمایش کامل ممکن نیست)",
                 f"نقش: {ROLE.get(r.role, r.role)} · اولویت: {r.priority} · وضعیت: {'فعال' if r.enabled else 'غیرفعال'} · RPS: {r.rps}",
                 f"آخرین موفقیت: {T.ts(r.last_success_at)}", f"آخرین خطا: {T.ts(r.last_error_at)} {T.e(r.last_error or '')}",
                 f"درخواست‌ها: {r.total_requests} · خطاها: {r.total_errors} · Rate-limit: {r.rate_limited} · "
                 f"خطای پیاپی: {r.consecutive_failures}",
                 "تأیید نهایی پرداخت فقط با Providerی انجام می‌شود که شمارهٔ بلوک Masterchain را گزارش کند (Toncenter)."
                 if r.kind == "tonapi_v2" else ""]
        await self.send(cid, "\n".join(x for x in lines if x), kb(
            [btn("🔑 تغییر یا حذف کلید", f"ad:prk:{pid}"), btn("🧪 آزمایش اتصال", f"ad:prt:{pid}")],
            [btn("⭐ سرویس اصلی", f"ad:prp:{pid}") if r.role != "primary" else btn("↪️ سرویس جایگزین", f"ad:prf:{pid}"),
             btn("⏸ غیرفعال‌سازی", f"ad:pre:{pid}") if r.enabled else btn("▶️ فعال‌سازی", f"ad:pre:{pid}")],
            [btn("🗑 حذف سرویس", f"ad:prd:{pid}")], [btn("‹ سرویس‌ها", "ad:pr")]))

    async def provider_test(self, uid: int, cid: int, pid: int) -> None:
        r = await self.store.get_provider(pid)
        if r is None:
            return
        try:
            adapter = registry.build_adapter(r, self.box)
            try:
                res = await adapter.ping()
            finally:
                await adapter.aclose()
            await self.store.provider_health(pid, True, None, False)
            await self.send(cid, f"🧪 {T.e(r.name)}: ✅ {T.e(res)}")
        except Exception as exc:  # noqa: BLE001
            await self.store.provider_health(pid, False, str(exc)[:200], "429" in str(exc))
            await self.send(cid, f"🧪 {T.e(r.name)}: ❌ {T.e(str(exc)[:200])}")
        await self.store.audit(uid, "provider.test", "provider", str(pid))

    async def bump_providers(self) -> None:
        await self.store.set_setting("providers_version", time.time())

    async def system(self, cid: int) -> None:
        try:
            db_ms = await self.store.ping()
            db = f"🟢 ({db_ms:.0f} ms)"
        except Exception as exc:  # noqa: BLE001
            db = f"🔴 {T.e(exc)}"
        hb = await self.store.get_setting("worker_heartbeat")
        hb_age = self.clock() - float(hb) if hb else None
        worker = "🔴 بدون Heartbeat" if hb_age is None else ("🟢" if hb_age < 60 else f"🔴 {hb_age:.0f}ثانیه پیش")
        lag = await self.store.get_setting("indexer_lag_seconds")
        lag_line = "تأخیر ایندکسر: —"
        if isinstance(lag, dict) and isinstance(lag.get("lag"), int):
            icon = "🟢" if lag["lag"] <= 60 else "🔴"
            lag_line = f"تأخیر ایندکسر ({T.e(lag.get('provider', '?'))}): {icon} عقب‌ماندگی {lag['lag']}s"
        c = await self.store.admin_counts()
        by = c.get("by_status", {})
        provs = await self.store.list_providers()
        lines = [f"⚙️ <b>وضعیت سیستم</b> · نسخه {__version__}",
                 f"ربات: 🟢 مدت فعالیت {int(self.clock() - self.started_at)} ثانیه",
                 f"پردازشگر (Worker): {worker}", f"پایگاه داده: {db}", lag_line,
                 "سرویس‌ها: " + (", ".join(f"{p.name}:{'🟢' if p.consecutive_failures == 0 else '🔴'}"
                                             for p in provs if p.enabled) or "—"),
                 f"در انتظار (باز): {sum(by.get(s, 0) for s in ('created', 'awaiting_payment', 'submitted', 'pending_verification'))}",
                 f"بررسی دستی: {by.get('manual_review', 0)} · ناشناس: {by.get('anonymous', 0)} · تکراری: {by.get('duplicate', 0)}",
                 f"گزارش‌های در حال تأیید: {c.get('pending_reports', 0)}",
                 f"صف کار: {c.get('jobs_queued', 0)} (تلاش دوباره: {c.get('jobs_retrying', 0)}، متوقف: {c.get('jobs_dead', 0)})",
                 f"اعلان در انتظار: {c.get('notif_pending', 0)} · ناموفق: {c.get('notif_failed', 0)}",
                 f"خطاهای ۲۴ ساعت اخیر: {c.get('errors_24h', 0)} · کاربران: {c.get('users', 0)}"]
        await self.send(cid, "\n".join(lines), kb(
            [btn("📜 خطاها و هشدارها", "ad:sl"), btn("🔁 صف تلاش دوباره", "ad:sq")],
            [btn("📨 اعلان‌های ناموفق", "ad:sn"), btn("🔄 بازخوانی سرویس‌ها", "ad:spr")],
            [btn("📤 خروجی CSV", "ad:se"), btn("💾 نسخهٔ پشتیبان", "ad:sb")]))

    async def export(self, uid: int, cid: int) -> None:
        rows = await self.store.export_payments(self.clock() - 90 * 86400)
        cols = ["id", "tracking_code", "parent_id", "status", "payer_user_id", "recipient_user_id", "payer_identity",
                "sender_address_raw", "recipient_address_raw", "amount_nano", "received_nano", "asset", "network",
                "comment", "matched_tx_hash", "provider", "chain_time", "created_at", "confirmed_at", "status_reason"]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        for r in rows:
            w.writerow([_csv_safe(r.get(c)) for c in cols])
        await self.api.send_document(cid, f"payments-{time.strftime('%Y%m%d-%H%M%S')}.csv", buf.getvalue().encode("utf-8"),
                                     caption=f"{len(rows)} پرداخت (۹۰ روز اخیر)")
        await self.store.audit(uid, "export.payments", "system", None, {"rows": len(rows)})

    async def backup(self, uid: int, cid: int) -> None:
        if self.backup_runner is None:
            await self.send(cid, "پشتیبان‌گیری (Backup) از داخل ربات در این استقرار فعال نیست؛ از scripts/backup.sh استفاده کنید.")
            return
        await self.store.audit(uid, "backup.start", "system", None)
        try:
            result = await self.backup_runner()
            await self.store.audit(uid, "backup.done", "system", None, {"result": result[:200]})
            await self.send(cid, f"💾 نسخهٔ پشتیبان رمزنگاری‌شده ساخته شد:\n<code>{T.e(result)}</code>")
        except Exception as exc:  # noqa: BLE001
            await self.store.audit(uid, "backup.failed", "system", None, {"error": str(exc)[:200]})
            await self.send(cid, f"❌ پشتیبان‌گیری ناموفق بود: {T.e(str(exc)[:300])}")


def _csv_safe(v: Any) -> Any:
    """Prevent CSV/formula injection when opened in spreadsheet software."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return "" if v is None else v
