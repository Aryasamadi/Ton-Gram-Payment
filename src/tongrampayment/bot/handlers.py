"""Update router: commands, conversations, callbacks and widget queries.

UX model (v1.0.8): one "screen" per message. Callback buttons edit the message they belong to instead of
sending a new one; long lists are paginated (6 per page); destructive actions ask for confirmation.
A user must choose a display name and accept the rules before using any feature; a payment link opened
before that is resumed automatically afterwards.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import calendar
import re
from decimal import Decimal
import time
from typing import Any, Callable
from urllib.parse import quote

from ..assets import NETWORK_ASSETS, AmountError, format_amount, get_asset, is_tron_asset, label as asset_label, parse_amount
from ..config import Settings
from ..i18n import LANGS, NAMES, norm, set_lang, tr
from ..payments.codes import LINK_RE, TRACKING_RE, new_link_code
from ..payments.engine import PaymentEngine, PaymentError
from ..payments.states import OPEN, PAID, label
from ..security.crypto import SecretBox
from ..security.quickpay import sign_quick_payload, verify_quick_payload
from ..security.ratelimit import RateLimiter
from ..services.micropay import MicroPayVerifier
from ..services.qr import qr_png
from ..services.receipt_card import render_receipt_svg
from ..services.wallet_verify import WalletVerifier
from ..services.webhooks import (WebhookUrlError, generate_webhook_secret, validate_webhook_url,
                                 webhook_secret_context)
from ..store.base import DuplicateError, Store
from ..services.prices import fmt_usd, usd_value
from ..services.report import build_report, income_caption
from ..store.models import Cursor, Intent, PaymentLink, User
from ..telegram.client import BotApi, TelegramError
from ..telegram.widgets import checkout_html, sign_html
from ..ton.address import AddressError, validate_user_address
from ..ton.units import format_ton
from ..tron.address import TronAddressError, validate_tron_address
from ..web_gateway import generate_api_key
from . import texts as T
from .keyboards import back, btn, home_rows, kb, pager, paginate

log = logging.getLogger(__name__)
HISTORY_PAGE = 3  # v1.8.0: payment history records per page
# v1.7.0: USD prices of links, in cents ($1 .. $1,000,000).
MIN_USD_CENTS, MAX_USD_CENTS = 100, 100_000_000
_USD_RE = re.compile(r"^\s*(?:\$\s*([0-9]{1,7}(?:[.][0-9]{1,2})?)|([0-9]{1,7}(?:[.][0-9]{1,2})?)\s*(?:\$|usd|USD|دلار))\s*$")
DONATE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,31}$")
_DONATE_START_RE = re.compile(r"^d_([a-z0-9][a-z0-9_-]{2,31})$", re.I)
_QUICK_PAY_RE = re.compile(r"^(qi|qd|qdi|qdd)_(\d+)_(TON|USDT_TON|TRX)_(\d+)_([0-9a-f]{16})$")
_INLINE_Q_RE = re.compile(
    r"^\s*(?:(?:\$\s*([0-9]{1,7}(?:\.[0-9]{1,2})?))|([0-9]{1,7}(?:\.[0-9]{1,6})?))"
    r"\s*(TON|USDT|TRX|USD|\$|تون|تتر|ترون|دلار)?(?:\s+(.{1,48}))?\s*$",
    re.I,
)


_DATE_SEP = "(?:\u062a\u0627|to|до|\u0625\u0644\u0649|-|–|\\s)"  # Persian "ta", "to", Russian "do", Arabic "ila" (escaped)
_DATE_RE = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*" + _DATE_SEP + r"\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")


def parse_date_range(text: str) -> tuple[float, float] | None:
    """«2026-01-01 2026-03-31» (or with «تا» / «to» between) -> [start of first day, end of last day) in UTC."""
    t = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    m = _DATE_RE.match(t)
    if not m:
        return None
    try:
        a = calendar.timegm(time.strptime("-".join(m.group(1, 2, 3)), "%Y-%m-%d"))
        b = calendar.timegm(time.strptime("-".join(m.group(4, 5, 6)), "%Y-%m-%d")) + 86400
    except ValueError:
        return None
    return (a, b) if a < b and b - a <= 3660 * 86400 else None


def parse_usd_cents(text: str) -> int | None:
    """«$10», «10$», «10 usd», «۱۰ دلار» -> cents; anything else None (an amount in the link's currency)."""
    t = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫", "01234567890123456789."))
    m = _USD_RE.match(t)
    if not m:
        return None
    return int((Decimal(m.group(1) or m.group(2)) * 100).to_integral_value())
# v1.8.0: a display name can be changed once every this many days.
NAME_CHANGE_DAYS = 3
# How long an opened payment link is remembered while the payer finishes language/rules/name (v1.5.1).
PENDING_LINK_SECONDS = 3600
# A failing update is retried (Telegram re-delivers it) at most this many times per process, then dropped.
MAX_UPDATE_ATTEMPTS = 3
CHANNEL_CACHE_SECONDS = 30.0
CHANNEL_MEMBER_CACHE_SECONDS = 60.0
MAX_MEMBER_CACHE = 5000
# Balance shown as «—» (unknown) when a wallet could not be read in time (v2.0.0).
_UNREAD_BALANCE: dict[str, dict[str, int | None]] = {"ton": {"TON": None, "USDT_TON": None},
                                                     "tron": {"TRX": None, "USDT_TRON": None}}
# Single clean English title for the language picker; buttons follow EN, RU, AR, FA order.
LANG_PROMPT = "🌐 <b>Choose your language</b>"
# Per-update callback context (v1.3.2). While a button press is handled, short notices go into the
# callback answer (toast at the top of the chat, or a popup) instead of new chat messages. A context
# variable, not an attribute: concurrent updates each see their own.
_CALLBACK: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("callback", default=None)
_NAME_RE = re.compile(r"^[^\x00-\x1f<>]{1,32}$")


class BotHandlers:
    # v2.0.0: longest wait for optional third-party data (USD rates, balances) while a user waits for a reply.
    USD_BUDGET_SECONDS = 2.0
    BALANCE_BUDGET_SECONDS = 4.0

    def __init__(self, api: BotApi, store: Store, engine: PaymentEngine, verifier: WalletVerifier,
                 settings: Settings, admin: Any = None, clock: Callable[[], float] = time.time,
                 *, box: SecretBox | None = None, webhooks: Any = None) -> None:
        self.api = api
        self.store = store
        self.engine = engine
        self.verifier = verifier
        self.s = settings
        self.admin = admin
        self.clock = clock
        self.box = box
        self.webhooks = webhooks
        self.bot_username = settings.bot_username
        self.msg_limiter = RateLimiter(capacity=20, refill_per_second=0.5)
        self.intent_limiter = RateLimiter(capacity=5, refill_per_second=1 / 120)
        self._bg: set[asyncio.Task[Any]] = set()
        self._channel_cache: tuple[float, dict[str, Any] | None] | None = None
        self._member_cache: dict[tuple[int | str, int], float] = {}
        if admin is not None:
            admin.on_settings_changed = self.invalidate_settings
        self.micropay = MicroPayVerifier(store, verifier.pool, settings, clock=clock, tron=engine.tron)
        self.check_limiter = RateLimiter(capacity=6, refill_per_second=1 / 10)
        self.search_limiter = RateLimiter(capacity=10, refill_per_second=1 / 6)
        self.report_limiter = RateLimiter(capacity=3, refill_per_second=1 / 60)
        self.balances: Any = None  # v1.7.0: BalanceService (set by the bot process); None = no balances shown
        self.ticket_limiter = RateLimiter(capacity=3, refill_per_second=1 / 600)  # at most ~6 messages per hour

    # ------------------------------------------------------------------ entry
    async def handle_update(self, update: dict[str, Any]) -> None:
        """Process one update. Exceptions propagate so the webhook can ask Telegram to redeliver."""
        uid = update.get("update_id")
        if not isinstance(uid, int):
            return
        kind = next((k for k in update if k != "update_id"), "unknown")
        raw_body = update.get(kind)
        body: dict[str, Any] = raw_body if isinstance(raw_body, dict) else {}
        frm = body.get("from")
        user_id = frm.get("id") if isinstance(frm, dict) else None
        attempt = await self.store.begin_update(uid, kind, user_id)
        if not attempt:
            return
        set_lang(None)
        try:
            if kind == "message":
                await self.on_message(body)
            elif kind == "callback_query":
                await self.on_callback(body)
            elif kind == "inline_query":
                await self.on_inline_query(body)
            elif kind == "widget_query":
                await self.on_widget_query(body)
            elif kind == "shared_widget_query":
                await self.api.answer_widget_query(body["id"], json.dumps({"error": "unsupported"}))
            elif kind == "my_chat_member":
                await self.on_my_chat_member(body)
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"[:500]
            n = attempt
            if n < MAX_UPDATE_ATTEMPTS:
                log.warning("update %s failed (attempt %d): %s", uid, n, err, exc_info=True)
                await self.store.finish_update(uid, False, err)
                raise  # Telegram re-delivers it (polling: offset not advanced; webhook: HTTP 500)
            # Give up: record it as finished with the error, so it is never processed again and cannot
            # block later updates. Payment evidence is never dropped by this: chain data is rescanned
            # independently and sent_transaction reports are persisted before any reply.
            log.error("update %s dropped after %d failed attempts: %s", uid, n, err)
            await self.store.finish_update(uid, True, f"dropped after {n} attempts: {err}"[:500])
            await self.store.add_system_event("ERROR", "updates", f"update {uid} ({kind}) dropped: {err}"[:500])
            await self._notify_gave_up(kind, body)
            return
        await self.store.finish_update(uid, True)

    async def _notify_gave_up(self, kind: str, body: dict[str, Any]) -> None:
        """Best effort: tell the user their action failed instead of leaving a spinner or silence."""
        try:
            if kind == "widget_query" and body.get("id"):
                await self.api.answer_widget_query(str(body["id"]), json.dumps({"error": "server"}))
            frm = body.get("from") or {}
            if kind in ("message", "callback_query") and isinstance(frm.get("id"), int):
                await self.api.send_message(int(frm["id"]), T.UPDATE_GAVE_UP())
        except Exception:  # noqa: BLE001 - notification must never re-raise into the update loop
            log.info("could not notify user about dropped update", exc_info=True)

    async def _user(self, frm: dict[str, Any]) -> User:
        user = await self.store.upsert_user(int(frm["id"]), frm.get("username"), frm.get("first_name"),
                                            frm.get("last_name"))
        # Language of everything sent while handling this update. Before the user chooses, Telegram's
        # language_code is only a hint for the picker screen; the choice itself is always explicit.
        set_lang(user.language or norm(frm.get("language_code")))
        return user

    async def send(self, chat_id: int, text: str, markup: dict[str, Any] | None = None) -> dict[str, Any] | None:
        try:
            return await self.api.send_message(chat_id, text, reply_markup=markup)
        except TelegramError as exc:
            if exc.blocked:
                await self.store.set_bot_blocked(chat_id, True)
                return None
            raise

    async def show(self, cid: int, mid: int | None, text: str, markup: dict[str, Any] | None = None) -> None:
        """Render a screen: edit the message the button belongs to; send a new one only when that fails."""
        if mid is not None:
            try:
                await self.api.edit_message_text(cid, mid, text, reply_markup=markup)
                return
            except TelegramError as exc:
                if exc.blocked:
                    await self.store.set_bot_blocked(cid, True)
                    return
                log.info("edit failed (%s); sending a new message", exc.description)
        await self.send(cid, text, markup)

    # ------------------------------------------------------------------ onboarding gate
    async def gate(self, user: User, cid: int, mid: int | None = None, resume: str | None = None) -> bool:
        """True when the user may use the bot. Otherwise shows the next onboarding step and returns False.

        ``resume`` (e.g. a payment link code) is remembered and continued after onboarding.
        Step 0 (v1.2.0): a new user first picks the interface language."""
        if not user.language:
            _, old = await self.store.get_user_state(user.telegram_id)
            keep = resume or old.get("resume")
            await self.store.set_user_state(user.telegram_id, "await_language", {"resume": keep} if keep else {},
                                            ttl=3600)
            await self.show(cid, mid, LANG_PROMPT, self.lang_keyboard("lg:set"))
            return False
        # v1.3.2: no name is asked up front. Language and rules are enough to use the bot; the display name
        # is asked only when it is needed (opening a payment link or creating one). Required-channel membership
        # is enforced only when creating or managing payment links, never for payers or general browsing.
        if user.terms_accepted_at:
            return True
        _, old = await self.store.get_user_state(user.telegram_id)
        keep = resume or old.get("resume")
        await self.store.set_user_state(user.telegram_id, "await_terms", {"resume": keep} if keep else {}, ttl=3600)
        await self.show(cid, mid, T.TERMS(), kb([btn(tr("✅ قوانین را می‌پذیرم"), "t:ok")], [btn(tr("✖️ نمی‌پذیرم"), "t:no")]))
        return False

    async def need_name(self, user: User, cid: int, mid: int | None, resume: str) -> bool:
        """True when the user already has a display name. Otherwise asks for it (once, at payment time)
        and resumes ``resume`` (a payment link code or "newlink") after the name is saved."""
        if user.display_name:
            return True
        await self.store.set_user_state(user.telegram_id, "await_display_name", {"resume": resume}, ttl=3600)
        await self.show(cid, mid, T.ASK_NAME(), kb([btn(tr("✖️ انصراف"), "m:home")]))
        return False

    async def required_channel(self) -> dict[str, Any] | None:
        """The admin's required-channel setting, cached for a few seconds (v1.4.0): it was read from the database on
        every single update. Changes made in the panel are visible at once (the panel clears the cache)."""
        now = time.monotonic()
        if self._channel_cache is None or now - self._channel_cache[0] > CHANNEL_CACHE_SECONDS:
            cfg = await self.store.get_setting("required_channel")
            self._channel_cache = (now, cfg if isinstance(cfg, dict) and cfg.get("enabled") and cfg.get("chat") else None)
        return self._channel_cache[1]

    def invalidate_settings(self) -> None:
        self._channel_cache = None
        self._member_cache.clear()

    async def channel_ok(self, user: User, cid: int, mid: int | None, resume: str | None = None) -> bool:
        """Required-channel gate for payment-link creators/managers. Admins and payers are exempt;
        a Telegram API error never locks users out."""
        cfg = await self.required_channel()
        if cfg is None or (self.admin and self.admin.is_admin(user.telegram_id)):
            return True
        cache_key = (cfg["chat"], user.telegram_id)
        now = time.monotonic()
        cached_at = self._member_cache.get(cache_key)
        if cached_at is not None and now - cached_at < CHANNEL_MEMBER_CACHE_SECONDS:
            return True
        try:
            member = await self.api.get_chat_member(cfg["chat"], user.telegram_id)
        except TelegramError as exc:
            log.warning("required channel check failed (%s); allowing user", exc.description)
            await self.store.add_system_event("WARNING", "channel", f"getChatMember failed: {exc.description}"[:500])
            return True
        if (member or {}).get("status") in ("creator", "administrator", "member", "restricted"):
            if (member or {}).get("status") != "restricted" or (member or {}).get("is_member"):
                if len(self._member_cache) >= MAX_MEMBER_CACHE:
                    self._member_cache.clear()
                self._member_cache[cache_key] = now
                return True
        if resume:
            await self.store.set_user_state(user.telegram_id, "await_channel", {"resume": resume}, ttl=3600)
        rows = []
        url = cfg.get("url")
        if isinstance(url, str) and url.startswith("https://"):
            rows.append([btn(tr("📢 عضویت در کانال"), url=url)])
        rows.append([btn(tr("✅ عضو شدم"), "c:chk")])
        rows.append(back("m:home", tr("🏠 منوی اصلی")))
        await self.show(cid, mid, T.join_required(str(cfg["chat"]), cfg.get("title")), kb(*rows))
        return False

    @staticmethod
    def lang_keyboard(prefix: str) -> dict[str, Any]:
        b = [btn(NAMES[c], f"{prefix}:{c}") for c in LANGS]
        return kb(b[:2], b[2:])

    async def on_language(self, user: User, cid: int, mid: int | None, data: str) -> None:
        """lg:set:<code> = first choice during onboarding; lg:chg:<code> = /lang; lg:menu = picker from home."""
        parts = data.split(":")
        if parts[1] == "menu":
            await self.show(cid, mid, LANG_PROMPT, self.lang_keyboard("lg:chg"))
            return
        code = norm(parts[2]) if len(parts) == 3 else None
        if code is None:
            return
        await self.store.set_language(user.telegram_id, code)
        set_lang(code)
        user.language = code
        if parts[1] == "chg" and user.terms_accepted_at:
            await self.notice(cid, tr("✅ زبان ربات تغییر کرد."), alert=False)
            await self.show(cid, mid, tr("✅ زبان ربات تغییر کرد."), kb(*home_rows()))
            return
        state, st = await self.store.get_user_state(user.telegram_id)
        resume = (st.get("resume") if state == "await_language" else None) or await self._pending(user)
        if state == "await_language":
            await self.store.set_user_state(user.telegram_id, None)
        if not user.terms_accepted_at:
            await self.show(cid, mid, T.WELCOME())
            mid = None
        if await self.gate(user, cid, mid, resume=resume):
            if resume and LINK_RE.match(resume):
                await self.open_link(user, cid, resume)
            else:
                await self.home(user, cid, mid)

    def name_locked_until(self, user: User) -> float | None:
        """v1.8.0: a name can change once every 14 days (the first name is always free)."""
        if user.display_name is None or user.name_changed_at is None:
            return None
        until = user.name_changed_at + NAME_CHANGE_DAYS * 86400
        return until if self.clock() < until else None

    async def set_display_name(self, user: User, cid: int, text: str, data: dict[str, Any]) -> None:
        text = text.strip()
        if not _NAME_RE.match(text):
            await self.send(cid, T.NAME_INVALID())
            return
        if user.display_name is not None and text == user.display_name:
            await self.store.set_user_state(user.telegram_id, None)
            await self.send(cid, T.NAME_SAME(), kb(back("u:me", tr("‹ پروفایل من"))))
            return
        locked = self.name_locked_until(user)
        if locked is not None:
            await self.store.set_user_state(user.telegram_id, None)
            await self.send(cid, T.NAME_LOCKED(locked), kb(back("u:me", tr("‹ پروفایل من"))))
            return
        if await self.store.name_taken(text, user.telegram_id):
            await self.send(cid, T.NAME_TAKEN())
            return
        try:
            user = await self.store.register_user(user.telegram_id, text)
        except DuplicateError:  # taken between the check and the write
            await self.send(cid, T.NAME_TAKEN())
            return
        await self.store.audit(user.telegram_id, "user.signin", "user", str(user.telegram_id), {"display_name": text})
        await self.store.set_user_state(user.telegram_id, None)
        resume = data.get("resume")
        if resume is None:
            resume = await self._pending(user)
        if isinstance(resume, str) and LINK_RE.match(resume):
            await self.open_link(user, cid, resume)
            return
        if resume == "newlink":
            await self.new_link(user, cid, None)
            return
        await self.send(cid, tr("✅ نام شما به <b>{p0}</b> تغییر کرد.", p0=T.e(text)), kb(back("m:home", tr("🏠 منوی اصلی"))))

    async def accept_terms(self, user: User, cid: int, mid: int | None) -> None:
        _, data = await self.store.get_user_state(user.telegram_id)
        await self.store.accept_terms(user.telegram_id, self.clock())
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "user.terms_accepted", "user", str(user.telegram_id))
        user = await self.store.get_user(user.telegram_id) or user
        resume = data.get("resume") or await self._pending(user)
        await self.notice(cid, tr("✅ قوانین پذیرفته شد."), alert=False)
        if resume and LINK_RE.match(resume):
            await self.show(cid, mid, tr("✅ قوانین پذیرفته شد. ادامهٔ پرداخت…"))
            await self.open_link(user, cid, resume)
            return
        if resume and (m_don := _DONATE_START_RE.match(resume)):
            await self.store.set_pending_link(user.telegram_id, None)
            await self.show(cid, mid, tr("✅ قوانین پذیرفته شد."))
            await self.open_donate_page(user, cid, m_don.group(1).lower())
            return
        if resume == "app":
            await self.store.set_pending_link(user.telegram_id, None)
            await self.show(cid, mid, tr("✅ قوانین پذیرفته شد."))
            await self.open_miniapp_launcher(user, cid)
            return
        if resume and _QUICK_PAY_RE.match(resume):
            await self.store.set_pending_link(user.telegram_id, None)
            await self.show(cid, mid, tr("✅ قوانین پذیرفته شد."))
            await self.open_quick_pay(user, cid, resume)
            return
        await self.show(cid, mid, T.ready_text(user), kb(*home_rows()))

    # ------------------------------------------------------------------ messages
    async def on_message(self, m: dict[str, Any]) -> None:
        chat = m.get("chat") or {}
        frm = m.get("from") or {}
        if chat.get("type") != "private" or frm.get("is_bot") or "id" not in frm:
            return
        user = await self._user(frm)
        cid = int(chat["id"])
        text = (m.get("text") or "").strip()
        if not self.msg_limiter.allow(user.telegram_id):
            return
        if user.status == "blocked" and not (self.admin and self.admin.is_admin(user.telegram_id)):
            await self.send(cid, tr("⛔️ حساب شما مسدود است."))
            return
        if text.startswith("/"):
            cmd, _, arg = text.partition(" ")
            cmd = cmd.split("@")[0].lower()
            state, data = await self.store.get_user_state(user.telegram_id)
            keep = {"resume": data["resume"]} if data.get("resume") and cmd != "/cancel" else None
            await self.store.set_user_state(user.telegram_id, None)
            if keep and state in ("await_language", "await_terms"):
                await self.store.set_user_state(user.telegram_id, state, keep, ttl=3600)
            await self.command(cmd, arg.strip(), user, cid)
            return
        state, data = await self.store.get_user_state(user.telegram_id)
        if state and state.startswith("ad_") and self.admin:
            await self.admin.on_text(user, cid, text, state, data, m)
            return
        if not await self.gate(user, cid):
            return
        if state == "await_display_name":
            await self.set_display_name(user, cid, text, data)
            return
        if state == "await_amount":
            await self.amount_entered(user, cid, text, int(data["link_id"]))
        elif state == "await_ticket":
            await self.ticket_text(user, cid, text)
        elif state == "await_cleanup_range":
            await self.cleanup_range_entered(user, cid, text)
        elif state == "await_report_range":
            await self.report_range_entered(user, cid, text)
        elif state == "await_pm_search":
            await self.payment_search(user, cid, text)
        elif state == "await_wallet_address":
            await self.manual_wallet(user, cid, text)
        elif state == "await_link_edit":
            await self.link_amount_edited(user, cid, text, int(data["link_id"]))
        elif state == "await_link_amount":
            await self.link_amount(user, cid, text, int(data["wallet_id"]), str(data.get("asset") or "TON"))
        elif state == "await_link_webhook":
            await self.link_webhook_save(user, cid, text, int(data["link_id"]))
        elif state == "await_link_vip":
            await self.link_vip_save(user, cid, text, int(data["link_id"]), msg=m)
        elif state == "await_link_return_url":
            await self.link_return_url_save(user, cid, text, int(data["link_id"]))
        elif state == "await_link_max_uses":
            await self.link_max_uses_save(user, cid, text, int(data["link_id"]))
        elif state == "await_api_key_label":
            await self.api_key_label_entered(user, cid, text)
        elif state == "await_donate_slug":
            await self.donate_slug_save(user, cid, text)
        elif state == "await_donate_bio":
            await self.donate_bio_save(user, cid, text)
        elif state == "await_donate_amount":
            await self.donate_amount_entered(user, cid, text, data)
        else:
            await self.home(user, cid, None)

    async def command(self, cmd: str, arg: str, user: User, cid: int) -> None:
        if cmd == "/lang":
            await self.send(cid, LANG_PROMPT, self.lang_keyboard("lg:chg"))
            return
        if cmd == "/help":
            await self.send(cid, T.HELP(), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        if cmd == "/cancel":
            await self.store.set_pending_link(user.telegram_id, None)
            # Telegram shows toasts only for button presses; a typed /cancel gets the main menu with a one-line note.
            if user.terms_accepted_at:
                await self.send(cid, tr("✖️ عملیات لغو شد.") + "\n\n" + T.home_text(user), kb(*home_rows()))
            else:
                await self.send(cid, tr("✖️ عملیات لغو شد."))
            return
        if cmd == "/man":
            await self.contact_admin(user, cid, None)
            return
        if cmd == "/admin" and self.admin:
            await self.admin.open(user, cid)
            return
        is_special_start = bool(
            arg == "app" or LINK_RE.match(arg) or _DONATE_START_RE.match(arg) or _QUICK_PAY_RE.match(arg)
        )
        if cmd == "/start":
            # v1.5.2: log what Telegram actually delivered, so "the link opened only the menu" is provable from the log.
            log.info("start received", extra={"ctx": {"user": user.telegram_id, "arg_len": len(arg),
                                                      "arg_head": arg[:6], "is_link": bool(LINK_RE.match(arg)),
                                                      "language": bool(user.language),
                                                      "terms": bool(user.terms_accepted_at)}})
            if arg and not is_special_start and not TRACKING_RE.match(arg):
                # A start parameter that is no payment link (cut, edited, or an old format): say so instead of
                # silently showing the main menu.
                if arg.upper().startswith("PAY"):
                    await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
                    return
            if LINK_RE.match(arg) and await self.store.get_link_by_code(arg) is None:
                # v1.5.2: links of a deleted/reset database do not exist any more: tell the payer clearly.
                log.info("payment link not found", extra={"ctx": {"user": user.telegram_id, "link": arg[:12] + "…"}})
                await self.store.set_pending_link(user.telegram_id, None)
                await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
                return
            if is_special_start:
                # v1.5.1: remember the opened link durably, so every onboarding step and a later plain /start
                # continue to this payment instead of the main menu.
                await self.store.set_pending_link(user.telegram_id, arg)
                log.info("payment link opened", extra={"ctx": {"user": user.telegram_id, "link": arg[:12] + "…",
                                                               "language": bool(user.language),
                                                               "terms": bool(user.terms_accepted_at)}})
            elif not arg:
                arg = await self.store.get_pending_link(user.telegram_id, PENDING_LINK_SECONDS) or ""
                is_special_start = bool(
                    arg == "app" or LINK_RE.match(arg) or _DONATE_START_RE.match(arg) or _QUICK_PAY_RE.match(arg)
                )
        if cmd == "/start" and not user.terms_accepted_at:
            if user.language:
                await self.send(cid, T.WELCOME())
            await self.gate(user, cid, resume=arg if is_special_start else None)
            return
        if not await self.gate(user, cid, resume=arg if cmd == "/start" and is_special_start else None):
            return
        if cmd == "/start":
            if arg == "app":
                await self.store.set_pending_link(user.telegram_id, None)
                await self.open_miniapp_launcher(user, cid)
            elif LINK_RE.match(arg):
                await self.open_link(user, cid, arg)
            elif m_don := _DONATE_START_RE.match(arg):
                await self.store.set_pending_link(user.telegram_id, None)
                await self.open_donate_page(user, cid, m_don.group(1).lower())
            elif _QUICK_PAY_RE.match(arg):
                await self.store.set_pending_link(user.telegram_id, None)
                await self.open_quick_pay(user, cid, arg)
            elif TRACKING_RE.match(arg):
                await self.show_status(user, cid, None, arg)
            else:
                await self.home(user, cid, None)
        elif cmd == "/wallets":
            await self.wallets(user, cid, None)
        elif cmd == "/links":
            await self.links(user, cid, None)
        elif cmd == "/newlink":
            await self.new_link(user, cid, None)
        elif cmd == "/payments":
            await self.payments(user, cid, None)
        elif cmd == "/rates":
            await self.live_rates(user, cid, None)
        else:
            await self.send(cid, tr("دستور ناشناخته است. راهنما: /help"), kb(back("m:home", tr("🏠 منوی اصلی"))))

    async def home(self, user: User, cid: int, mid: int | None) -> None:
        open_count, user_links, income = await asyncio.gather(
            self.store.count_open_intents(user.telegram_id),
            self.store.list_links(user.telegram_id),
            self.today_income(user.telegram_id),
        )
        links = sum(1 for x in user_links if x.status == "active")
        await self.show(cid, mid, T.home_text(user, income, open_count, links), kb(*home_rows()))

    async def live_rates(self, user: User, cid: int, mid: int | None, *, force: bool = False) -> None:
        items: list[dict[str, Any]] = []
        if self.engine.prices is not None:
            try:
                items = await asyncio.wait_for(self.engine.prices.market_snapshot(force=force), 3.0)
            except TimeoutError:
                items = []
        lines = [tr("📈 <b>نرخ لحظه‌ای ارزهای دیجیتال</b>"), ""]
        if not items:
            lines.append(tr("⏳ دریافت قیمت لحظه‌ای ممکن نشد؛ کمی بعد دوباره تلاش کنید."))
        else:
            def _fmt_row(it: dict[str, Any]) -> str:
                p = float(it["price"])
                p_str = f"${p:,.2f}" if p >= 1 else f"${p:,.4f}"
                chg = float(it.get("change_24h") or 0.0)
                dot = "🟢" if chg > 0 else ("🔴" if chg < 0 else "⚪")
                sign = "+" if chg > 0 else ""
                return f"{dot} <b>{T.e(it['symbol'])}</b> — <code>{p_str}</code>  ({sign}{chg:.2f}%)"

            sup = [x for x in items if x.get("supported")]
            maj = [x for x in items if not x.get("supported")]
            if sup:
                lines.append(tr("💎 <b>ارزهای پشتیبانی‌شده در درگاه</b>"))
                lines.extend(_fmt_row(x) for x in sup)
                lines.append("")
            if maj:
                lines.append(tr("🌐 <b>ارزهای اصلی بازار</b>"))
                lines.extend(_fmt_row(x) for x in maj)
        await self.show(cid, mid, "\n".join(lines), kb(
            [btn(tr("🔄 بروزرسانی"), "m:rates:r")],
            back(),
        ))

    async def today_income(self, uid: int) -> str:
        """v1.8.0: today's (UTC) confirmed income, per currency, with the USD value at payment time."""
        g = time.gmtime(self.clock())
        start = calendar.timegm((g.tm_year, g.tm_mon, g.tm_mday, 0, 0, 0))
        totals: dict[str, int] = {}
        usd = Decimal(0)
        known = True
        for it in await self.store.user_income(uid, start, start + 86400):
            got = int(it.received_nano if it.received_nano is not None else it.amount_nano)
            totals[it.asset] = totals.get(it.asset, 0) + got
            v = usd_value(got, it.asset, it.usd_rate)
            if v is None:
                known = False
            else:
                usd += v
        return T.income_text(totals, usd if known else None)

    @staticmethod
    async def _bounded(coros: list[Any], fallbacks: list[Any], budget: float) -> list[Any]:
        """Run ``coros`` concurrently; a result not ready within ``budget`` seconds (or failed) is its fallback."""
        tasks = [asyncio.ensure_future(c) for c in coros]
        if not tasks:
            return []
        await asyncio.wait(tasks, timeout=budget)
        out = []
        for t, fb in zip(tasks, fallbacks, strict=True):
            if t.done() and not t.cancelled() and t.exception() is None:
                out.append(t.result())
            else:
                t.cancel()
                out.append(fb)
        return out

    async def usd_now(self, units: int | None, asset: str) -> str:
        """v1.8.0: «(≈ $x at the current rate)» for an amount still to be paid; empty when no rate is available.

        v2.0.0: the reply never waits more than ``USD_BUDGET_SECONDS`` for the price service; the USD hint is
        optional, the screen is not."""
        if not units or self.engine.prices is None:
            return ""
        try:
            rate = await asyncio.wait_for(self.engine.prices.usd_rate(asset), self.USD_BUDGET_SECONDS)
        except TimeoutError:
            log.info("usd rate skipped: price service slower than %.1fs", self.USD_BUDGET_SECONDS)
            return ""
        return T.usd_now(units, asset, rate)

    async def profile(self, user: User, cid: int, mid: int | None) -> None:
        ws, income = await asyncio.gather(
            self.store.list_wallets(user.telegram_id),
            self.today_income(user.telegram_id),
        )
        text = T.profile_text(user, ws, income)
        if self.balances is not None:
            # v1.7.0: live balances of the verified wallets (read-only), with USD values at the current rate.
            verified = [w for w in ws if w.status == "verified"][:5]
            # v2.0.1: fetch wallet balances and USD rates concurrently in one bounded wave so slow external
            # services never stack sequentially.
            assets = sorted({a for w in verified for a in _UNREAD_BALANCE.get(w.chain, {})})
            bal_coros = [self.balances.wallet(w.chain, w.address_friendly) for w in verified]
            bal_fbs: list[Any] = [_UNREAD_BALANCE.get(w.chain, {}) for w in verified]
            rate_coros = ([self.engine.prices.usd_rate(a) for a in assets]
                          if self.engine.prices is not None else [])
            rate_fbs: list[Any] = [None] * len(rate_coros)
            res = await self._bounded(bal_coros + rate_coros, bal_fbs + rate_fbs, self.BALANCE_BUDGET_SECONDS)
            rows = list(zip(verified, res[:len(verified)], strict=True))
            rates: dict[str, object] = dict(zip(assets, res[len(verified):], strict=True)) if rate_coros else {}
            text += T.assets_text(rows, rates)
        priv_btn = (btn(tr("🔓 نمایش نام کاربری: فعال"), "u:priv") if user.show_username
                    else btn(tr("🔒 حریم خصوصی: فقط نام مستعار"), "u:priv"))
        await self.show(cid, mid, text, kb(
            [btn(tr("🔄 بهروزرسانی"), "u:me"), btn(tr("✍️ تغییر نام"), "u:name")],
            [priv_btn],
            [btn(tr("🎁 صفحهٔ دونیت من"), "u:don"), btn(tr("📊 آمار فروش"), "u:stats:30")],
            [btn(tr("🔑 کلید API فروشگاه"), "api:menu")],
            back(),
        ))

    # ------------------------------------------------------------------ wallets
    async def wallets(self, user: User, cid: int, mid: int | None, page: int = 0) -> None:
        ws = await self.store.list_wallets(user.telegram_id)
        part, page, pages = paginate(ws, page)
        rows = [[btn(f"{'⭐ ' if w.is_default else ''}{'✅' if w.status == 'verified' else '⚠️'} "
                     f"{T.short_addr(w.address_friendly)}", f"w:v:{w.id}")] for w in part]
        rows.append(pager("w:list", page, pages))
        rows.append([btn(tr("➕ افزودن کیف پول"), "w:add")])
        if any(w.status != "verified" for w in ws):
            rows.append([btn(tr("💸 تأیید با پرداخت آزمایشی"), "w:mp")])
        rows.append(back())
        await self.show(cid, mid, T.wallets_text(part, page, pages), kb(*rows))

    async def wallet_view(self, user: User, cid: int, mid: int | None, wallet_id: int) -> None:
        w = await self.store.get_wallet(wallet_id)
        if w is None or w.user_id != user.telegram_id or w.status == "removed":
            await self.notice(cid, tr("کیف پول یافت نشد."))
            await self.wallets(user, cid, mid)
            return
        rows = []
        if w.status != "verified":
            rows.append([btn(tr("💸 تأیید با پرداخت آزمایشی"), f"w:mp:{w.id}")])
            if w.chain == "ton":
                rows.append([btn(tr("🔐 تأیید با امضا (Widget)"), "w:sig")])
        if not w.is_default:
            rows.append([btn(tr("⭐ انتخاب به‌عنوان پیش‌فرض"), f"w:def:{w.id}")])
        rows.append([btn(tr("🗑 حذف کیف پول"), f"w:del:{w.id}")])
        rows.append(back("w:list"))
        await self.show(cid, mid, T.wallet_view(w), kb(*rows))
    async def profile_wallet(self, user: User) -> str | None:
        """Gram/Money wallet address shown on the user's Telegram profile (ChatFullInfo.ton_wallet_card).

        It is only a suggestion: the card does not prove control, so the wallet is still verified by a
        self-payment. Any API error simply means "not found" and the manual path is offered."""
        try:
            info = await self.api.get_chat(user.telegram_id)
        except TelegramError as exc:
            log.info("getChat for profile wallet failed: %s", exc.description)
            return None
        card = (info or {}).get("ton_wallet_card") if isinstance(info, dict) else None
        raw = card.get("address") if isinstance(card, dict) else None
        if not isinstance(raw, str):
            return None
        try:
            return validate_user_address(raw).friendly(bounceable=False)
        except AddressError:
            return None

    async def add_wallet_start(self, user: User, cid: int, mid: int | None) -> None:
        found = await self.profile_wallet(user)
        if found is None:
            await self.store.set_user_state(user.telegram_id, "await_wallet_address")
            await self.show(cid, mid, T.PROFILE_WALLET_NONE() + "\n\n" + T.ask_address(self.tron_enabled()),
                            kb(back("w:list", tr("✖️ انصراف"))))
            return
        await self.store.set_user_state(user.telegram_id, "profile_wallet", {"address": found}, ttl=900)
        await self.show(cid, mid, T.profile_wallet_found(found),
                        kb([btn(tr("✅ بله، کیف پول من است"), "w:pf")], [btn(tr("✍️ آدرس دیگری دارم"), "w:man")],
                           back("w:list", tr("✖️ انصراف"))))

    async def use_profile_wallet(self, user: User, cid: int, mid: int | None) -> None:
        state, data = await self.store.get_user_state(user.telegram_id)
        address = data.get("address") if state == "profile_wallet" else None
        if not isinstance(address, str):
            await self.add_wallet_start(user, cid, mid)
            return
        addr = validate_user_address(address)
        w = await self.store.add_wallet(user.telegram_id, addr.raw, addr.friendly(bounceable=False), label=None,
                                        status="unverified", method="manual")
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "wallet.add_profile", "wallet", str(w.id), {"address": addr.raw})
        if w.status == "verified":
            await self.show(cid, mid, tr("✅ این کیف پول قبلاً تأیید شده است."), kb([btn(tr("👛 کیف پول‌های من"), "w:list")]))
            return
        await self.start_micropay(user, cid, mid, w.id)  # one step: straight to the self-payment

    def tron_enabled(self) -> bool:
        return bool({"TRX", "USDT_TRON"} & set(self.s.enabled_assets))

    async def manual_wallet(self, user: User, cid: int, text: str) -> None:
        if text.strip().startswith("T") and self.tron_enabled():
            try:
                tron_addr = validate_tron_address(text)
            except TronAddressError as exc:
                await self.send(cid, tr("❌ آدرس نامعتبر: {p0}\nدوباره بفرستید یا /cancel.", p0=T.e(exc)))
                return
            raw, shown = tron_addr, tron_addr
        else:
            try:
                addr = validate_user_address(text)
            except AddressError as exc:
                await self.send(cid, tr("❌ آدرس نامعتبر: {p0}\nدوباره بفرستید یا /cancel.", p0=T.e(exc)))
                return
            raw, shown = addr.raw, addr.friendly(bounceable=False)
        w = await self.store.add_wallet(user.telegram_id, raw, shown, label=None, status="unverified", method="manual")
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "wallet.add_manual", "wallet", str(w.id), {"address": raw})
        if w.status == "verified":
            await self.send(cid, tr("این کیف پول قبلاً تأیید شده است."), kb([btn(tr("👛 کیف پول‌های من"), "w:list")]))
            return
        await self.send(cid, T.wallet_added(w.address_friendly),
                        kb([btn(tr("💸 تأیید با پرداخت آزمایشی"), f"w:mp:{w.id}")], [btn(tr("👛 کیف پول‌های من"), "w:list")]))

    async def pick_micropay(self, user: User, cid: int, mid: int | None) -> None:
        ws = [w for w in await self.store.list_wallets(user.telegram_id) if w.status == "unverified"]
        if not ws:
            await self.show(cid, mid, tr("همهٔ کیف پول‌های شما تأیید شده‌اند یا کیف پولی ندارید."),
                            kb([btn(tr("➕ افزودن کیف پول"), "w:add")], back("w:list")))
            return
        if len(ws) == 1:
            await self.start_micropay(user, cid, mid, ws[0].id)
            return
        rows = [[btn(T.short_addr(w.address_friendly), f"w:mp:{w.id}")] for w in ws[:8]]
        await self.show(cid, mid, T.MICROPAY_PICK(), kb(*rows, back("w:list")))

    async def start_micropay(self, user: User, cid: int, mid: int | None, wallet_id: int) -> None:
        w = await self.store.get_wallet(wallet_id)
        if w is None or w.user_id != user.telegram_id or w.status == "removed":
            await self.notice(cid, tr("کیف پول یافت نشد."))
            await self.wallets(user, cid, mid)
            return
        if w.status == "verified":
            await self.show(cid, mid, tr("✅ این کیف پول قبلاً تأیید شده است."), kb(back("w:list")))
            return
        ch, status = await self.micropay.start(user.telegram_id, w)
        if status == "busy":
            await self.show(cid, mid, T.MICROPAY_BUSY(), kb(back("w:list")))
            return
        if w.chain == "tron":
            # No documented TRON transfer deep link exists: the user copies the address and the exact amount.
            await self.show(cid, mid, T.tron_micropay_instructions(w.address_friendly, int(ch.amount_nano or 0),
                                                                   ch.expires_at),
                            kb([btn(tr("🔄 بررسی پرداخت آزمایشی"), f"w:mpc:{ch.id}")], back("w:list")))
            return
        await self.show(cid, mid,
                        T.micropay_instructions(w.address_friendly, int(ch.amount_nano or 0), ch.id, ch.expires_at),
                        kb([btn(tr("💎 پرداخت به خودم با Money تلگرام"), url=self.money_link(w.address_friendly,
                                                                              int(ch.amount_nano or 0)))],
                           [btn(tr("🔄 بررسی پرداخت آزمایشی"), f"w:mpc:{ch.id}")], back("w:list")))

    async def check_micropay(self, user: User, cid: int, mid: int | None, challenge_id: str) -> None:
        if not self.check_limiter.allow(user.telegram_id):
            await self.notice(cid, tr("⏳ کمی صبر کنید و دوباره بررسی کنید."))
            return
        res = await self.micropay.check(user.telegram_id, challenge_id)
        if res.status == "verified" and res.wallet is not None:
            await self.show(cid, mid, tr("✅ <b>{p0}</b>\n<code>{p1}</code>\n<b>تراکنش:</b> <code>{p2}</code>\n\nاکنون می‌توانید لینک "
                                         "پرداخت بسازید.",
                                         p0=T.e(res.message), p1=T.e(res.wallet.address_friendly), p2=T.e(res.tx_hash)),
                            kb([btn(tr("➕ ساخت لینک پرداخت"), "l:new")], [btn(tr("👛 کیف پول‌های من"), "w:list")]))
        elif res.status in ("pending", "unavailable"):
            await self.show(cid, mid, tr("⏳ {p0}\n\n<blockquote>پس از ارسال، چند ثانیه صبر کنید؛ تراکنش باید روی بلاکچین نهایی "
                                         "شود.</blockquote>",
                                         p0=T.e(res.message)),
                            kb([btn(tr("🔄 بررسی دوباره"), f"w:mpc:{challenge_id}")], back("w:list")))
        else:
            await self.show(cid, mid, f"❌ {T.e(res.message)}", kb([btn(tr("💸 درخواست جدید"), "w:mp")], back("w:list")))

    def money_link(self, address: str, amount_nano: int | None) -> str:
        """Telegram Money transfer link (docs.ton.org: t.me/sendgrams?to=&amount= in GRAM, not nano)."""
        url = f"https://t.me/sendgrams?to={quote(address, safe='')}"
        if amount_nano:
            url += f"&amount={quote(format_ton(amount_nano), safe='')}"
        return url

    async def start_sign(self, user: User, cid: int) -> None:
        ch = await self.verifier.new_challenge(user.telegram_id)
        try:
            msg = await self.api.send_widget(cid, sign_html(user.language),
                                             caption=tr("تأیید کنترل کیف پول تلگرام با signData"),
                                             chat_data=self.verifier.chat_data(ch))
        except TelegramError as exc:
            if not exc.widget_not_allowed:
                raise
            # signData only works inside a widget; the micro-payment path is the working alternative.
            log.warning("widget not allowed for chat %s: %s", cid, exc.description)
            await self.store.add_system_event("WARNING", "widgets", f"sendWidget refused (sign): {exc.description}"[:500])
            await self.send(cid, T.WIDGET_UNAVAILABLE_SIGN(), kb([btn(tr("💸 تأیید با پرداخت آزمایشی"), "w:mp")],
                                                               [btn(tr("👛 کیف پول‌های من"), "w:list")]))
            return
        await self.store.set_challenge_message(ch.id, cid, int(msg["message_id"]))
    # ------------------------------------------------------------------ links
    def link_url(self, code: str) -> str:
        return f"https://t.me/{self.bot_username}?start={code}" if self.bot_username else f"/start {code}"

    def web_link_url(self, code: str) -> str | None:
        return f"{self.s.webhook_public_url.rstrip('/')}/p/{code}" if self.s.webhook_public_url else None

    def web_order_url(self, tracking: str) -> str | None:
        return f"{self.s.webhook_public_url.rstrip('/')}/o/{tracking}" if self.s.webhook_public_url else None

    async def links(self, user: User, cid: int, mid: int | None, page: int = 0) -> None:
        if not await self.channel_ok(user, cid, mid, resume="links"):
            return
        ls = await self.store.list_links(user.telegram_id)
        part, page, pages = paginate(ls, page)
        rows = [[btn(f"{'🟢' if x.status == 'active' else '⏸'} {T.link_amount(x)} · …{x.code[-6:]}", f"l:v:{x.id}")]
                for x in part]
        rows.append(pager("l:list", page, pages))
        rows.append([btn(tr("➕ ساخت لینک پرداخت"), "l:new")])
        rows.append(back())
        await self.show(cid, mid, T.links_text(part, page, pages), kb(*rows))

    async def link_view(self, user: User, cid: int, mid: int | None, link_id: int) -> None:
        if not await self.channel_ok(user, cid, mid, resume=f"link:{link_id}"):
            return
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.notice(cid, tr("لینک یافت نشد."))
            await self.links(user, cid, mid)
            return
        paid = await self.store.count_link_paid(x.id)
        toggle = (btn(tr("⏸ غیرفعال‌سازی"), f"l:off:{x.id}") if x.status == "active"
                  else btn(tr("▶️ فعال‌سازی دوباره"), f"l:on:{x.id}"))
        url = self.link_url(x.code)
        web_url = self.web_link_url(x.code)
        # Prioritize the Telegram Bot link so payers enter the bot and grow the platform organically.
        share_target = (url if url.startswith("https://") else None) or web_url
        share = f"https://t.me/share/url?url={quote(share_target, safe='')}" if share_target else None
        qr_btn = btn(tr("📱 کد QR"), f"l:qr:{x.id}")
        top_row = [btn(tr("📤 اشتراک‌گذاری لینک"), url=share), qr_btn] if share else [qr_btn]
        rows = [
            top_row,
            [btn(tr("✏️ ویرایش مبلغ"), f"l:ed:{x.id}"), btn(tr("🎟 کانال VIP"), f"l:vip:{x.id}")],
            [btn(tr("⚙️ پیشرفته"), f"l:adv:{x.id}"), toggle],
            [btn(tr("🗑 حذف لینک"), f"l:del:{x.id}")],
        ]
        if web_url and web_url.startswith("https://"):
            rows.insert(1, [btn(tr("💎 صفحهٔ پرداخت"), web_app=web_url)])
        rows.append(back("l:list"))
        await self.show(cid, mid, T.link_view(x, url, paid, web_url=web_url), kb(*rows))

    async def link_advanced_menu(self, user: User, cid: int, mid: int | None, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.notice(cid, tr("لینک یافت نشد."))
            return
        paid = await self.store.count_link_paid(x.id)
        wh = f"<code>{T.e(x.webhook_url)}</code>" if x.webhook_url else tr("تنظیم نشده")
        ret = f"<code>{T.e(x.return_url)}</code>" if x.return_url else tr("تنظیم نشده")
        cap = tr("{p0} از {p1}", p0=paid, p1=x.max_uses) if x.max_uses else tr("نامحدود")
        web_url = self.web_link_url(x.code)
        text = tr(
            "⚙️ <b>تنظیمات پیشرفتهٔ لینک</b>\n\n"
            "<blockquote>مخصوص برنامه‌نویسان، طراحان سایت و صاحبان فروشگاه‌های اینترنتی — "
            "کاربران عادی نیازی به تغییر این بخش ندارند.</blockquote>\n\n"
            "<b>🌐 وب‌هوک سایت:</b> {p0}\n"
            "<b>🔗 آدرس بازگشت:</b> {p1}\n"
            "<b>🎫 ظرفیت فروش:</b> {p2}",
            p0=wh, p1=ret, p2=cap,
        )
        if web_url:
            text += tr("\n<b>🌍 صفحهٔ وب (خارج از تلگرام):</b>\n<code>{p0}</code>", p0=T.e(web_url))
        rows = [
            [btn(tr("🌐 وب‌هوک سایت"), f"l:wh:{x.id}"), btn(tr("🔗 بازگشت و ظرفیت"), f"l:opt:{x.id}")],
            [btn(tr("🔑 کلید API فروشگاه"), "api:menu")],
            back(f"l:v:{x.id}"),
        ]
        await self.show(cid, mid, text, kb(*rows))

    async def send_link_qr(self, user: User, cid: int, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.notice(cid, tr("لینک یافت نشد."))
            return
        bot_url = self.link_url(x.code)
        target = (bot_url if bot_url.startswith("https://") else None) or self.web_link_url(x.code) or bot_url
        png = qr_png(target)
        cap = tr("📱 <b>کد QR لینک پرداخت</b>\n<b>مبلغ:</b> {p0}\n<code>{p1}</code>",
                 p0=T.e(T.link_amount(x)), p1=T.e(target))
        await self.api.send_photo(cid, f"qr-{x.code[-6:]}.png", png, caption=cap)
        await self.notice(cid, tr("✅ کد QR ارسال شد."), alert=False)

    async def link_webhook_menu(self, user: User, cid: int, mid: int | None, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.notice(cid, tr("لینک یافت نشد."))
            return
        cur = f"<code>{T.e(x.webhook_url)}</code>" if x.webhook_url else tr("تنظیم نشده")
        text = tr("🌐 <b>وب‌هوک سایت (Merchant Webhook)</b>\n\n<b>آدرس فعلی:</b> {p0}\n\n"
                  "<blockquote>با تنظیم آدرس HTTPS سایت یا فروشگاه خود، به محض تأیید پرداخت روی بلاکچین، درخواست JSON "
                  "امضاشده با HMAC-SHA256 (هدر <code>X-TGP-Signature</code>) به سرور شما ارسال می‌شود.</blockquote>", p0=cur)
        rows = [[btn(tr("✏️ تنظیم آدرس وب‌هوک"), f"l:whs:{x.id}")]]
        if x.webhook_url:
            rows.append([btn(tr("🧪 ارسال تست"), f"l:wht:{x.id}"), btn(tr("🗑 حذف وب‌هوک"), f"l:whdc:{x.id}")])
        rows.append(back(f"l:adv:{x.id}"))
        await self.show(cid, mid, text, kb(*rows))

    async def link_webhook_save(self, user: User, cid: int, text: str, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.store.set_user_state(user.telegram_id, None)
            await self.send(cid, tr("لینک یافت نشد."))
            return
        try:
            url = validate_webhook_url(text)
        except WebhookUrlError as exc:
            await self.send(cid, tr("❌ آدرس وب‌هوک نامعتبر است: {p0}\nآدرس باید با <code>https://</code> شروع شود.",
                                    p0=T.e(exc)), kb(back(f"l:wh:{x.id}", tr("✖️ انصراف"))))
            return
        secret = generate_webhook_secret()
        enc = self.box.encrypt(secret, webhook_secret_context(x.code)) if self.box is not None else None
        await self.store.set_link_webhook(x.id, user.telegram_id, url, enc)
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "link.webhook_set", "link", str(x.id), {"url": url})
        await self.send(cid, tr("✅ <b>وب‌هوک ذخیره شد</b>\n\n<b>آدرس:</b> <code>{p0}</code>\n"
                                "<b>کلید امضای HMAC (فقط همین یک بار نمایش داده می‌شود):</b>\n<code>{p1}</code>\n\n"
                                "<blockquote>امضا در هدر <code>X-TGP-Signature</code> با قالب "
                                "<code>sha256=HMAC(secret, timestamp + '.' + body)</code> "
                                "ارسال می‌شود.</blockquote>", p0=T.e(url), p1=T.e(secret)),
                        kb([btn(tr("🌐 مدیریت وب‌هوک"), f"l:wh:{x.id}")], back(f"l:v:{x.id}")))

    async def link_webhook_test(self, user: User, cid: int, mid: int | None, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or not x.webhook_url:
            await self.notice(cid, tr("وب‌هوکی تنظیم نشده است."))
            return
        if self.webhooks is None:
            await self.notice(cid, tr("سرویس ارسال وب‌هوک در این محیط فعال نیست."))
            return
        ok, detail = await self.webhooks.send_test(x)
        msg = tr("✅ تست وب‌هوک موفق بود ({p0}).", p0=detail) if ok else tr("❌ تست وب‌هوک ناموفق بود: {p0}", p0=detail)
        await self.notice(cid, msg, alert=not ok)

    async def link_vip_menu(self, user: User, cid: int, mid: int | None, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.notice(cid, tr("لینک یافت نشد."))
            return
        cur = T.e(x.vip_chat_title or str(x.vip_chat_id)) if x.vip_chat_id is not None else tr("متصل نیست")
        dur_lbl = (tr("{p0} روزه (حذف خودکار پس از انقضا)", p0=x.vip_duration_days)
                   if x.vip_duration_days else tr("دائمی"))
        text = tr("🎟 <b>کانال یا گروه VIP (دعوت خودکار پس از پرداخت)</b>\n\n"
                  "<b>کانال متصل:</b> {p0}\n<b>مدت اشتراک:</b> {p1}\n\n"
                  "<blockquote>اگر کانال یا گروه خصوصی خود را به این لینک متصل کنید، ربات پس از تأیید پرداخت روی بلاکچین "
                  "به‌طور خودکار یک <b>لینک دعوت یک‌بارمصرف</b> برای پرداخت‌کننده می‌سازد و در رسیدش می‌فرستد.</blockquote>",
                  p0=cur, p1=dur_lbl)
        rows = [[btn(tr("➕ اتصال کانال/گروه VIP"), f"l:vips:{x.id}")]]
        if x.vip_chat_id is not None:
            rows.append([
                btn(("✓ " if not x.vip_duration_days else "") + tr("♾ دائمی"), f"l:vipdur:{x.id}:0"),
                btn(("✓ " if x.vip_duration_days == 30 else "") + tr("🗓 ۳۰ روز"), f"l:vipdur:{x.id}:30"),
                btn(("✓ " if x.vip_duration_days == 90 else "") + tr("🗓 ۹۰ روز"), f"l:vipdur:{x.id}:90"),
            ])
            rows.append([btn(tr("🗑 حذف اتصال VIP"), f"l:vipdc:{x.id}")])
        rows.append(back(f"l:v:{x.id}"))
        await self.show(cid, mid, text, kb(*rows))

    @staticmethod
    def _extract_vip_chat(text: str, msg: dict[str, Any] | None = None) -> tuple[int | str | None, str | None]:
        """Extract channel/group chat identifier from a forwarded message, private post link, @username, or -100 ID."""
        if isinstance(msg, dict):
            fo = msg.get("forward_origin")
            if isinstance(fo, dict) and fo.get("type") in ("channel", "chat"):
                fchat = fo.get("chat") or {}
                if isinstance(fchat, dict) and "id" in fchat:
                    return int(fchat["id"]), None
            ffc = msg.get("forward_from_chat")
            if isinstance(ffc, dict) and "id" in ffc:
                return int(ffc["id"]), None
        raw = text.strip()
        if re.fullmatch(r"-100\d{5,15}", raw):
            return int(raw), None
        # Private channel/group post link: https://t.me/c/1234567890/42 -> -1001234567890
        m_priv = re.fullmatch(r"(?:https?://)?(?:t\.me|telegram\.me)/c/(\d{5,15})(?:/\d+)?/?", raw, flags=re.IGNORECASE)
        if m_priv:
            return int(f"-100{m_priv.group(1)}"), None
        # Invite links cannot be resolved by Telegram Bot API to a numeric chat_id; guide user to forward 1 message.
        if re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:\+|joinchat/)", raw, flags=re.IGNORECASE):
            return None, "invite"
        # Public channel/group link: https://t.me/mychannel or https://t.me/mychannel/123
        m_pub = re.fullmatch(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z][A-Za-z0-9_]{4,31})(?:/\d+)?/?",
                             raw, flags=re.IGNORECASE)
        if m_pub:
            return "@" + m_pub.group(1), None
        if re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{4,31}", raw):
            return "@" + raw.lstrip("@"), None
        return None, "invalid"

    async def link_vip_save(self, user: User, cid: int, text: str, link_id: int,
                            *, msg: dict[str, Any] | None = None) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.store.set_user_state(user.telegram_id, None)
            await self.send(cid, tr("لینک یافت نشد."))
            return
        chat, err = self._extract_vip_chat(text, msg)
        if chat is None:
            if err == "invite":
                await self.send(
                    cid,
                    tr("ℹ️ تلگرام شناسهٔ کانال خصوصی را از روی لینک دعوت برنمی‌گرداند.\n\n"
                       "برای اتصال فوری کافی است <b>یک پیام از آن کانال یا گروه خصوصی را به همین چت فوروارد کنید</b> "
                       "(یا لینک یکی از پست‌هایش یا شناسهٔ عددی <code>-100…</code> را بفرستید)."),
                    kb(back(f"l:vip:{x.id}", tr("✖️ انصراف"))),
                )
            else:
                await self.send(
                    cid,
                    tr("❌ شناسهٔ کانال/گروه نامعتبر است. یک پیام از کانال/گروه فوروارد کنید، "
                       "یا <code>@mychannel</code> یا <code>-1001234567890</code> بفرستید."),
                    kb(back(f"l:vip:{x.id}", tr("✖️ انصراف"))),
                )
            return
        try:
            info = await self.api.get_chat(chat)
            me = await self.api.get_me()
            bot_member = await self.api.get_chat_member(chat, int(me["id"]))
            user_member = await self.api.get_chat_member(chat, user.telegram_id)
        except (TelegramError, KeyError, TypeError, ValueError) as exc:
            await self.send(cid, tr("❌ دسترسی به کانال/گروه ممکن نشد: {p0}\nابتدا ربات را با دسترسی ساخت لینک دعوت ادمین کنید.",
                                    p0=T.e(getattr(exc, "description", exc))),
                            kb(back(f"l:vip:{x.id}", tr("✖️ انصراف"))))
            return
        bot_status = (bot_member or {}).get("status")
        if bot_status not in ("administrator", "creator"):
            await self.send(cid, tr("❌ ربات در این کانال/گروه ادمین نیست؛ ابتدا آن را ادمین کنید."),
                            kb(back(f"l:vip:{x.id}", tr("✖️ انصراف"))))
            return
        if bot_status == "administrator" and not (bot_member or {}).get("can_invite_users", True):
            await self.send(cid, tr("❌ ربات دسترسی ساخت لینک دعوت (Invite Users) را در این کانال/گروه ندارد."),
                            kb(back(f"l:vip:{x.id}", tr("✖️ انصراف"))))
            return
        if (user_member or {}).get("status") not in ("administrator", "creator"):
            await self.send(cid, tr("⛔️ فقط مدیر یا مالک کانال/گروه می‌تواند آن را به لینک پرداخت متصل کند."),
                            kb(back(f"l:vip:{x.id}", tr("✖️ انصراف"))))
            return
        chat_id = int((info or {}).get("id") or (chat if isinstance(chat, int) else 0))
        title = str((info or {}).get("title") or chat)
        await self.store.set_link_vip(x.id, user.telegram_id, chat_id, title, duration_days=x.vip_duration_days)
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "link.vip_set", "link", str(x.id), {"chat_id": chat_id})
        await self.send(cid, tr("✅ کانال/گروه VIP متصل شد: <b>{p0}</b>", p0=T.e(title)),
                        kb([btn(tr("🎟 مدیریت VIP و مدت اشتراک"), f"l:vip:{x.id}")], back(f"l:v:{x.id}")))

    async def link_options_menu(self, user: User, cid: int, mid: int | None, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.notice(cid, tr("لینک یافت نشد."))
            return
        paid = await self.store.count_link_paid(x.id)
        ret = f"<code>{T.e(x.return_url)}</code>" if x.return_url else tr("تنظیم نشده")
        cap = tr("{p0} از {p1}", p0=paid, p1=x.max_uses) if x.max_uses else tr("نامحدود")
        text = tr("⚙️ <b>تنظیمات پیشرفتهٔ لینک</b>\n\n"
                  "<b>آدرس بازگشت پس از پرداخت:</b> {p0}\n"
                  "<b>ظرفیت فروش (تعداد مجاز):</b> {p1}\n\n"
                  "<blockquote>با تنظیم آدرس بازگشت (HTTPS)، مشتری پس از تأیید پرداخت در صفحهٔ وب یا مینی‌اپ می‌تواند "
                  "مستقیم به سایت شما برگردد. با تنظیم ظرفیت، پس از تکمیل فروش دیگر سفارش جدیدی ثبت نمی‌شود.</blockquote>",
                  p0=ret, p1=cap)
        rows = [
            [btn(tr("🔗 تنظیم آدرس بازگشت"), f"l:rets:{x.id}"), btn(tr("🎫 تنظیم سقف ظرفیت"), f"l:caps:{x.id}")],
        ]
        clr = []
        if x.return_url:
            clr.append(btn(tr("🗑 حذف آدرس بازگشت"), f"l:retd:{x.id}"))
        if x.max_uses:
            clr.append(btn(tr("♾ حذف سقف ظرفیت"), f"l:capd:{x.id}"))
        if clr:
            rows.append(clr)
        rows.append(back(f"l:adv:{x.id}"))
        await self.show(cid, mid, text, kb(*rows))

    async def link_return_url_save(self, user: User, cid: int, text: str, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.store.set_user_state(user.telegram_id, None)
            await self.send(cid, tr("لینک یافت نشد."))
            return
        try:
            url = validate_webhook_url(text)
        except WebhookUrlError as exc:
            await self.send(cid, tr("❌ آدرس نامعتبر است: {p0}\nآدرس باید با <code>https://</code> شروع شود.",
                                    p0=T.e(exc)), kb(back(f"l:opt:{x.id}", tr("✖️ انصراف"))))
            return
        await self.store.set_link_options(x.id, user.telegram_id, return_url=url, update_return_url=True)
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "link.return_url_set", "link", str(x.id), {"url": url})
        await self.send(cid, tr("✅ آدرس بازگشت ذخیره شد: <code>{p0}</code>", p0=T.e(url)),
                        kb([btn(tr("⚙️ تنظیمات پیشرفتهٔ لینک"), f"l:opt:{x.id}")]))

    async def link_max_uses_save(self, user: User, cid: int, text: str, link_id: int) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.store.set_user_state(user.telegram_id, None)
            await self.send(cid, tr("لینک یافت نشد."))
            return
        raw = text.strip()
        if not raw.isdigit() or not 1 <= int(raw) <= 1_000_000:
            await self.send(cid, tr("❌ یک عدد صحیح بین ۱ تا ۱٬۰۰۰٬۰۰۰ بفرستید یا /cancel."),
                            kb(back(f"l:opt:{x.id}", tr("✖️ انصراف"))))
            return
        cap = int(raw)
        await self.store.set_link_options(x.id, user.telegram_id, max_uses=cap, update_max_uses=True)
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "link.max_uses_set", "link", str(x.id), {"max_uses": cap})
        await self.send(cid, tr("✅ سقف ظرفیت لینک روی <b>{p0}</b> پرداخت تنظیم شد.", p0=cap),
                        kb([btn(tr("⚙️ تنظیمات پیشرفتهٔ لینک"), f"l:opt:{x.id}")]))

    async def analytics(self, user: User, cid: int, mid: int | None, days: int = 30) -> None:
        days = 7 if days == 7 else 30
        since = self.clock() - days * 86400
        st = await self.store.user_analytics(user.telegram_id, since)
        total = int(st.get("total_orders") or 0)
        paid = int(st.get("paid_orders") or 0)
        rate = (paid / total * 100.0) if total else 0.0
        lines = [
            tr("📊 <b>آمار فروش ({p0} روز گذشته)</b>", p0=days),
            "",
            tr("• کل سفارش‌ها: <b>{p0}</b>", p0=total),
            tr("• پرداخت‌های موفق: <b>{p0}</b>", p0=paid),
            tr("• نرخ تبدیل: <b>{p0}%</b>", p0=f"{rate:.1f}"),
        ]
        by_asset = st.get("by_asset") or {}
        if by_asset:
            lines.append("")
            lines.append(tr("<b>💰 مجموع دریافتی به تفکیک ارز:</b>"))
            for code, units in sorted(by_asset.items()):
                lines.append(f"• <b>{T.e(format_amount(int(units), code, symbol=True))}</b>")
        else:
            lines.append("\n" + tr("در این بازه هنوز پرداخت موفقی ثبت نشده است."))
        rows = [
            [btn(("✓ " if days == 7 else "") + tr("۷ روزه"), "u:stats:7"),
             btn(("✓ " if days == 30 else "") + tr("۳۰ روزه"), "u:stats:30")],
            back("u:me", tr("‹ پروفایل من")),
        ]
        await self.show(cid, mid, "\n".join(lines), kb(*rows))

    async def api_keys_menu(self, user: User, cid: int, mid: int | None) -> None:
        keys = await self.store.list_api_keys(user.telegram_id)
        base = f"{self.s.webhook_public_url.rstrip('/')}/api/v1" if self.s.webhook_public_url else "/api/v1"
        lines = [tr("🔑 <b>کلیدهای API فروشگاه</b>"),
                 tr("<b>نشانی پایه:</b> <code>{p0}</code>", p0=T.e(base)), ""]
        rows = []
        if keys:
            for k in keys:
                # Never decrypt and dump all live API keys into Telegram chat history (B-06).
                lbl = (k.label or "").strip()
                show_lbl = lbl if lbl and lbl != "default" else k.key_hint
                title_part = f"<b>{T.e(lbl)}</b> · " if lbl and lbl != "default" else ""
                lines.append(f"• {title_part}{T.day(k.created_at)}\n<code>{T.e(k.key_hint)}</code>")
                rows.append([btn(tr("🗑 لغو {p0}", p0=show_lbl[:24]), f"api:revc:{k.id}")])
        else:
            lines.append(tr("هنوز کلید API نساخته‌اید."))
        lines.append("\n" + tr("<blockquote>هدر احراز هویت: <code>Authorization: Bearer &lt;key&gt;</code></blockquote>"))
        pub = (self.s.webhook_public_url or "").strip().rstrip("/")
        if pub.startswith("https://"):
            rows.append([btn(tr("💎 مدیریت در Mini App"), web_app=f"{pub}/app")])
        if len(keys) < 5:
            rows.append([btn(tr("➕ ساخت کلید API جدید"), "api:new")])
        rows.append(back("u:me", tr("‹ پروفایل من")))
        await self.show(cid, mid, "\n".join(lines), kb(*rows))

    async def api_key_create_prompt(self, user: User, cid: int, mid: int | None) -> None:
        if len(await self.store.list_api_keys(user.telegram_id)) >= 5:
            await self.notice(cid, tr("حداکثر ۵ کلید API فعال می‌توانید داشته باشید."))
            return
        await self.store.set_user_state(user.telegram_id, "await_api_key_label", {}, ttl=900)
        await self.show(
            cid, mid,
            tr("🔑 <b>نام کلید API جدید (اختیاری)</b>\n\n"
               "یک نام دلخواه برای این کلید بفرستید (مثلاً <code>فروشگاه اصلی</code>) یا دکمهٔ «رد کردن» را بزنید."),
            kb([btn(tr("⏭ رد کردن"), "api:newskip")], back("api:menu", tr("✖️ انصراف"))),
        )

    async def api_key_label_entered(self, user: User, cid: int, text: str) -> None:
        raw_lbl = re.sub(r"[\x00-\x1f<>]", "", text.strip())[:40].strip()
        label = raw_lbl or "default"
        await self.api_key_create(user, cid, None, label=label)

    async def api_key_create(self, user: User, cid: int, mid: int | None, *, label: str = "default") -> None:
        await self.store.set_user_state(user.telegram_id, None)
        if len(await self.store.list_api_keys(user.telegram_id)) >= 5:
            await self.notice(cid, tr("حداکثر ۵ کلید API فعال می‌توانید داشته باشید."))
            return
        clean_lbl = re.sub(r"[\x00-\x1f<>]", "", (label or "").strip())[:40].strip() or "default"
        raw, key_hash, hint = generate_api_key()
        key_enc = self.box.encrypt(raw, f"merchant-api-key:{user.telegram_id}") if self.box is not None else None
        k = await self.store.create_api_key(user.telegram_id, clean_lbl, key_hash, hint, key_enc=key_enc)
        await self.store.audit(user.telegram_id, "api_key.create", "api_key", str(k.id), {"label": clean_lbl})
        await self.notice(cid, tr("✅ کلید API ساخته شد."), alert=False)
        once_msg = (
            tr("🔑 <b>کلید API جدید ساخته شد</b> ({p0})\n\n"
               "<code>{p1}</code>\n\n"
               "⚠️ این کلید فقط همین یک‌بار در چت نمایش داده می‌شود؛ آن را کپی کنید و در جای امن نگه دارید.",
               p0=T.e(clean_lbl), p1=T.e(raw))
        )
        try:
            await self.api.send_message(cid, once_msg, reply_markup=kb(back("api:menu", tr("🔑 کلیدهای API"))),
                                        protect_content=True)
        except TypeError:
            await self.api.send_message(cid, once_msg, reply_markup=kb(back("api:menu", tr("🔑 کلیدهای API"))))

    async def api_key_revoke(self, user: User, cid: int, mid: int | None, key_id: int) -> None:
        ok = await self.store.revoke_api_key(user.telegram_id, key_id)
        if ok:
            await self.store.audit(user.telegram_id, "api_key.revoke", "api_key", str(key_id))
        await self.notice(cid, tr("🗑 کلید API لغو شد.") if ok else tr("کلید یافت نشد."), alert=not ok)
        await self.api_keys_menu(user, cid, mid)

    async def set_link(self, user: User, cid: int, mid: int | None, link_id: int, status: str) -> None:
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.notice(cid, tr("لینک یافت نشد."))
            await self.links(user, cid, mid)
            return
        if status == "active":
            if not await self.channel_ok(user, cid, mid, resume=f"link:{link_id}"):
                return
            w = await self.store.get_wallet(x.wallet_id)
            if self.s.require_verified_recipient and (w is None or w.status != "verified"
                                                      or w.address_raw != x.recipient_address_raw):
                await self.show(cid, mid, tr("❌ کیف پول این لینک دیگر تأییدشده نیست؛ ابتدا آن را دوباره تأیید کنید."),
                                kb(back(f"l:v:{x.id}")))
                return
        if await self.store.set_link_status(x.id, user.telegram_id, status):
            action = {"active": "link.enable", "disabled": "link.disable", "deleted": "link.delete"}[status]
            await self.store.audit(user.telegram_id, action, "link", str(x.id))
            if status == "active":
                await self.notice(cid, tr("✅ لینک فعال شد."), alert=False)
            elif status == "disabled":
                await self.notice(cid, tr("⏸ لینک غیرفعال شد."), alert=False)
            elif status == "deleted":
                await self.notice(cid, tr("🗑 لینک حذف شد."), alert=False)
        if status == "deleted":
            await self.show(cid, mid, tr("🗑 لینک حذف شد. تاریخچهٔ پرداخت‌های آن حفظ شده است."),
                            kb([btn(tr("🔗 لینک‌های پرداخت"), "l:list")]))
            return
        await self.link_view(user, cid, mid, x.id)

    async def new_link(self, user: User, cid: int, mid: int | None) -> None:
        if not await self.channel_ok(user, cid, mid, resume="newlink"):
            return
        if not await self.need_name(user, cid, mid, "newlink"):
            return
        ws = await self.store.list_wallets(user.telegram_id)
        ok = [w for w in ws if w.status == "verified" or not self.s.require_verified_recipient]
        if not ok:
            await self.show(cid, mid, T.NEED_VERIFIED(), kb([btn(tr("👛 کیف پول‌های من"), "w:list")], back("l:list")))
            return
        if len(ok) == 1:
            await self.ask_link_asset(user, cid, mid, ok[0].id)
            return
        rows = [[btn(f"{'✅' if w.status == 'verified' else '⚠️'} {T.short_addr(w.address_friendly)}", f"l:w:{w.id}")]
                for w in ok[:8]]
        await self.show(cid, mid, tr("🔗 <b>ساخت لینک پرداخت</b>\n\nپول به کدام آدرس واریز شود؟"), kb(*rows, back("l:list")))

    async def ask_link_asset(self, user: User, cid: int, mid: int | None, wallet_id: int) -> None:
        """Step 2 of a new link: which currency to receive (only enabled assets of the wallet's network)."""
        w = await self.store.get_wallet(wallet_id)
        if w is None or w.user_id != user.telegram_id or w.status == "removed":
            await self.show(cid, mid, tr("کیف پول یافت نشد."), kb(back("l:list")))
            return
        codes = [c for c in NETWORK_ASSETS[w.chain] if c in self.s.enabled_assets]
        if not codes:
            await self.show(cid, mid, tr("این ارز در حال حاضر فعال نیست."), kb(back("l:list")))
            return
        if len(codes) == 1:
            await self.ask_link_amount(user, cid, mid, wallet_id, codes[0])
            return
        rows = [[btn(f"{'💎' if c in ('TON', 'TRX') else '💵'} {asset_label(c)}", f"l:a:{wallet_id}:{c}")]
                for c in codes]
        await self.show(cid, mid, T.ASK_LINK_ASSET_TRON() if w.chain == "tron" else T.ASK_LINK_ASSET(),
                        kb(*rows, back("l:list")))

    async def ask_link_amount(self, user: User, cid: int, mid: int | None, wallet_id: int, asset_code: str = "TON") -> None:
        w = await self.store.get_wallet(wallet_id)
        if w is None or w.user_id != user.telegram_id or asset_code not in self.s.enabled_assets \
                or asset_code not in NETWORK_ASSETS[w.chain]:
            await self.ask_link_asset(user, cid, mid, wallet_id)
            return
        await self.store.set_user_state(user.telegram_id, "await_link_amount", {"wallet_id": wallet_id, "asset": asset_code})
        await self.show(cid, mid, T.ask_link_amount(asset_code),
                        kb([btn(tr("🔓 مبلغ آزاد"), f"l:free:{wallet_id}:{asset_code}")], back("l:list")))

    async def link_amount(self, user: User, cid: int, text: str, wallet_id: int, asset_code: str = "TON") -> None:
        usd = parse_usd_cents(text)
        if usd is not None:
            # v1.7.0: «$10» prices the link in USD; each order is converted at the rate of that moment.
            await self.create_link(user, cid, wallet_id, None, asset_code, usd_cents=usd)
            return
        try:
            amount = parse_amount(text, get_asset(asset_code))
        except AmountError:
            await self.send(cid, tr("❌ مبلغ نامعتبر است. مثال: <code>1.5</code>"),
                            kb([btn(tr("🔓 مبلغ آزاد"), f"l:free:{wallet_id}:{asset_code}")]))
            return
        await self.create_link(user, cid, wallet_id, amount, asset_code)

    async def link_amount_edited(self, user: User, cid: int, text: str, link_id: int) -> None:
        """v1.8.0: change a link's amount (fixed amount in its currency, or a USD price). Orders already started keep
        their amount; only new orders use the new one."""
        if not await self.channel_ok(user, cid, None, resume=f"link:{link_id}"):
            return
        x = await self.store.get_link(link_id)
        if x is None or x.owner_user_id != user.telegram_id or x.status == "deleted":
            await self.store.set_user_state(user.telegram_id, None)
            await self.notice(cid, tr("لینک یافت نشد."))
            return
        usd = parse_usd_cents(text)
        amount: int | None = None
        if usd is not None:
            if not MIN_USD_CENTS <= usd <= MAX_USD_CENTS:
                await self.send(cid, tr("❌ قیمت دلاری باید بین {p0} و {p1} باشد.", p0=fmt_usd(Decimal(MIN_USD_CENTS) / 100),
                                        p1=fmt_usd(Decimal(MAX_USD_CENTS) / 100)))
                return
        else:
            try:
                amount = parse_amount(text, get_asset(x.asset))
            except AmountError:
                await self.send(cid, tr("❌ مبلغ نامعتبر است. مثال: <code>1.5</code>"))
                return
            lo, hi = self.engine.amount_limits(x.asset)
            if not lo <= amount <= hi:
                await self.send(cid, tr("❌ مبلغ باید بین {p0} و {p1} {p2} باشد.", p0=format_amount(lo, x.asset),
                                        p1=format_amount(hi, x.asset), p2=asset_label(x.asset)))
                return
        await self.store.set_link_amount(x.id, amount, usd)
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "link.amount", "link", str(x.id), {"amount": amount, "usd_cents": usd})
        x2 = await self.store.get_link(x.id) or x
        await self.send(cid, tr("✅ مبلغ لینک به {p0} تغییر کرد.", p0=T.e(T.link_amount(x2)))
                        + await self.usd_now(x2.fixed_amount_nano, x2.asset),
                        kb([btn(tr("🔗 مدیریت این لینک"), f"l:v:{x.id}")]))

    async def create_link(self, user: User, cid: int, wallet_id: int, amount: int | None, asset_code: str = "TON",
                          usd_cents: int | None = None) -> None:
        if not await self.channel_ok(user, cid, None, resume="newlink"):
            return
        if usd_cents is not None and not MIN_USD_CENTS <= usd_cents <= MAX_USD_CENTS:
            await self.send(cid, tr("❌ قیمت دلاری باید بین {p0} و {p1} باشد.", p0=fmt_usd(Decimal(MIN_USD_CENTS) / 100),
                                    p1=fmt_usd(Decimal(MAX_USD_CENTS) / 100)))
            return
        w = await self.store.get_wallet(wallet_id)
        if w is None or w.user_id != user.telegram_id or w.status == "removed":
            await self.notice(cid, tr("کیف پول یافت نشد."))
            return
        if self.s.require_verified_recipient and w.status != "verified":
            await self.notice(cid, tr("❌ فقط کیف پول تأییدشده مجاز است."))
            return
        if asset_code not in self.s.enabled_assets or asset_code not in NETWORK_ASSETS[w.chain]:
            # A TON wallet never receives TRON assets and vice versa.
            await self.notice(cid, tr("این ارز در حال حاضر فعال نیست."))
            return
        lo, hi = self.engine.amount_limits(asset_code)
        if amount is not None and not lo <= amount <= hi:
            await self.send(cid, tr("❌ مبلغ باید بین {p0} و {p1} {p2} باشد.", p0=format_amount(lo, asset_code),
                                    p1=format_amount(hi, asset_code), p2=asset_label(asset_code)))
            return
        for _ in range(5):
            try:
                link = await self.store.create_link(PaymentLink(0, new_link_code(), user.telegram_id, w.id,
                                                                w.address_raw, None, amount, asset=asset_code,
                                                                usd_price_cents=usd_cents))
                break
            except DuplicateError:
                continue
        else:
            await self.notice(cid, tr("خطا در ساخت لینک؛ دوباره تلاش کنید."))
            return
        if await self.store.get_cursor(w.address_raw) is None:
            await self.store.save_cursor(Cursor(w.address_raw, 0, None, min_utime=int(self.clock()) - 60))
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "link.create", "link", str(link.id),
                               {"wallet": w.address_raw, "amount": amount, "asset": asset_code, "usd_cents": usd_cents})
        await self.send(cid, T.link_created(self.link_url(link.code), link,
                                            await self.usd_now(link.fixed_amount_nano, link.asset),
                                            web_url=self.web_link_url(link.code)),
                        kb([btn(tr("🔗 مدیریت این لینک"), f"l:v:{link.id}"), btn(tr("📱 کد QR"), f"l:qr:{link.id}")],
                           [btn(tr("🏠 منوی اصلی"), "m:home")]))

    # ----------------------------------------------------------------- paying
    async def _pending(self, user: User) -> str | None:
        code = await self.store.get_pending_link(user.telegram_id, PENDING_LINK_SECONDS)
        return code if code and LINK_RE.match(code) else None

    async def open_link(self, user: User, cid: int, code: str) -> None:
        link = await self.store.get_link_by_code(code)
        if link is None or link.status != "active":
            await self.store.set_pending_link(user.telegram_id, None)
            log.info("payment link not usable", extra={"ctx": {"user": user.telegram_id, "link": code[:12] + "…",
                                                               "found": link is not None}})
            await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        if link.owner_user_id != user.telegram_id and not await self.need_name(user, cid, None, code):
            return
        await self.store.set_pending_link(user.telegram_id, None)  # reached the payment: nothing left to resume
        log.info("payment link shown", extra={"ctx": {"user": user.telegram_id, "link_id": link.id}})
        owner, w, usd = await asyncio.gather(
            self.store.get_user(link.owner_user_id),
            self.store.get_wallet(link.wallet_id),
            self.usd_now(link.fixed_amount_nano, link.asset),
        )
        verified = bool(w and w.status == "verified" and w.address_raw == link.recipient_address_raw)
        card = T.recipient_card(owner, link.recipient_address_raw, verified, link.fixed_amount_nano, link.asset, usd=usd)
        if link.usd_price_cents is not None:
            # v1.7.0: a USD price: the asset amount is computed at the current rate when the payer continues.
            await self.send(cid, card + "\n" + tr("<b>قیمت:</b> {p0}", p0=fmt_usd(Decimal(link.usd_price_cents) / 100)),
                            kb([btn(tr("💳 ادامهٔ پرداخت {p0}", p0=fmt_usd(Decimal(link.usd_price_cents) / 100)),
                                    f"pay:go:{link.id}")], [btn(tr("✖️ انصراف"), "m:home")]))
        elif link.fixed_amount_nano:
            await self.send(cid, card, kb([btn(tr("💳 ادامهٔ پرداخت {p0}",
                                                  p0=format_amount(link.fixed_amount_nano, link.asset, symbol=True)),
                                              f"pay:go:{link.id}")], [btn(tr("✖️ انصراف"), "m:home")]))
        else:
            await self.store.set_user_state(user.telegram_id, "await_amount", {"link_id": link.id})
            await self.send(cid, card + "\n\n" + T.ask_pay_amount(link.asset), kb([btn(tr("✖️ انصراف"), "m:home")]))

    async def amount_entered(self, user: User, cid: int, text: str, link_id: int) -> None:
        link = await self.store.get_link(link_id)
        try:
            amount = parse_amount(text, get_asset(link.asset if link else "TON"))
        except AmountError:
            await self.send(cid, tr("❌ مبلغ نامعتبر است. مثال: <code>2.5</code> — یا /cancel"))
            return
        await self.start_payment(user, cid, link_id, amount)

    async def start_payment(self, user: User, cid: int, link_id: int, amount: int) -> None:
        link = await self.store.get_link(link_id)
        if link is None or link.status != "active":
            await self.notice(cid, tr("⛔️ این لینک پرداخت فعال نیست."))
            return
        if not self.intent_limiter.allow(user.telegram_id):
            await self.notice(cid, tr("⏳ تعداد درخواست‌ها زیاد است؛ کمی بعد تلاش کنید."))
            return
        try:
            it, created = await self.engine.create_intent(user, link, amount)
        except PaymentError as exc:
            await self.notice(cid, f"❌ {T.e(exc)}")
            return
        await self.store.set_user_state(user.telegram_id, None)
        if not created:
            await self.notice(cid, tr("ℹ️ یک پرداخت باز برای این لینک دارید؛ همان ادامه می‌یابد تا دو بار پرداخت نکنید."), alert=False)
        markup = self.checkout_markup(it)
        if is_tron_asset(it.asset):
            await self.send(cid, T.tron_checkout_text(it), markup)
            return
        if it.asset != "TON":
            has_verified = any(w.status == "verified" for w in await self.store.list_wallets(user.telegram_id))
            await self.send(cid, T.checkout_text(it, has_verified, await self.usd_now(it.amount_nano, it.asset)), markup)
            return
        try:
            msg = await self.api.send_widget(cid, checkout_html(user.language),
                                             caption=T.intent_caption(it, await self.usd_now(it.amount_nano, it.asset)),
                                             chat_data=self.engine.chat_data(it), reply_markup=markup)
        except TelegramError as exc:
            if not exc.widget_not_allowed:
                raise
            # The intent is already stored; payment through the Money link / any wallet still works.
            log.warning("widget not allowed for chat %s: %s", cid, exc.description)
            await self.store.add_system_event("WARNING", "widgets", f"sendWidget refused (pay): {exc.description}")
            has_verified = any(w.status == "verified" for w in await self.store.list_wallets(user.telegram_id))
            await self.send(cid, T.checkout_text(it, has_verified, await self.usd_now(it.amount_nano, it.asset)), markup)
            return
        await self.store.set_widget_message(it.id, cid, int(msg["message_id"]))

    def _web_pay_btn(self, web_u: str) -> dict[str, Any]:
        if web_u.startswith("https://"):
            return btn(tr("💎 صفحهٔ پرداخت"), web_app=web_u)
        return btn(tr("🌐 صفحهٔ پرداخت"), url=web_u)

    def _pay_action_rows(self, it: Intent) -> list[list[dict[str, Any]]]:
        """Reusable payment continuation buttons for an open order (used in checkout AND status view)."""
        web_u = self.web_order_url(it.tracking_code)
        if is_tron_asset(it.asset):
            rows: list[list[dict[str, Any]]] = [[btn(tr("📱 کد QR"), f"pay:qr:{it.tracking_code}")]]
            if web_u and it.asset != "USDT_TRON":
                rows.append([self._web_pay_btn(web_u)])
            return rows
        addr = T.friendly(it.recipient_address_raw)
        if it.asset != "TON":
            rows = [
                [btn(tr("💵 پرداخت USDT با Tonkeeper"), url=self.engine.external_links(it)["tonkeeper"])],
                [btn(tr("📋 پرداخت دستی"), f"pay:ext:{it.tracking_code}"), btn(tr("📱 کد QR"), f"pay:qr:{it.tracking_code}")],
            ]
            if web_u:
                rows.append([self._web_pay_btn(web_u)])
            return rows
        rows = [
            [btn(tr("💎 پرداخت با Money تلگرام"), url=self.money_link(addr, it.amount_nano))],
            [btn(tr("📋 پرداخت دستی"), f"pay:ext:{it.tracking_code}"), btn(tr("📱 کد QR"), f"pay:qr:{it.tracking_code}")],
        ]
        if web_u:
            rows.append([self._web_pay_btn(web_u)])
        return rows

    def checkout_markup(self, it: Intent) -> dict[str, Any]:
        rows = self._pay_action_rows(it)
        rows.append([
            btn(tr("🔄 بررسی وضعیت پرداخت"), f"pay:st:{it.tracking_code}"),
            btn(tr("✖️ لغو پرداخت"), f"pay:can:{it.tracking_code}"),
        ])
        return kb(*rows)

    async def send_order_qr(self, user: User, cid: int, code: str) -> None:
        it = await self.store.get_intent_by_tracking(code) if TRACKING_RE.match(code) else None
        if it is None or it.payer_user_id != user.telegram_id:
            await self.notice(cid, tr("پرداخت یافت نشد."))
            return
        links = self.engine.external_links(it)
        payload = links.get("ton") or T.friendly(it.recipient_address_raw, bounceable=False)
        png = qr_png(payload)
        cap = tr("📱 <b>کد QR پرداخت</b>\n<b>مبلغ:</b> <code>{p0}</code>\n<b>کد پیگیری (Comment):</b> <code>{p1}</code>",
                 p0=T.e(format_amount(it.amount_nano, it.asset, symbol=True)), p1=T.e(it.comment))
        await self.api.send_photo(cid, f"pay-{it.tracking_code}.png", png, caption=cap)
        await self.notice(cid, tr("✅ کد QR ارسال شد."), alert=False)

    async def show_external(self, user: User, cid: int, mid: int | None, code: str) -> None:
        it = await self.store.get_intent_by_tracking(code)
        if it is None or it.payer_user_id != user.telegram_id:
            await self.notice(cid, tr("پرداخت یافت نشد."))
            return
        if is_tron_asset(it.asset):
            await self.show(cid, mid, T.tron_checkout_text(it), self.checkout_markup(it))
            return
        links = self.engine.external_links(it)
        ctrl = [btn(tr("🔄 بررسی وضعیت پرداخت"), f"pay:st:{it.tracking_code}")]
        if it.status in ("created", "awaiting_payment"):
            ctrl.append(btn(tr("✖️ لغو پرداخت"), f"pay:can:{it.tracking_code}"))
        await self.show(cid, mid, T.manual_pay_text(it, links["ton"]),
                        kb([btn("Tonkeeper", url=links["tonkeeper"])], ctrl,
                           back("m:home", tr("🏠 منوی اصلی"))))

    async def show_details(self, user: User, cid: int, code: str) -> None:
        """v1.6.0: «Details» under a payment message: a NEW message with the full payment and the transaction on the
        explorer and in Tonkeeper. Only the payer or the recipient of that payment can open it."""
        it = await self.store.get_intent_by_tracking(code) if TRACKING_RE.match(code) else None
        if it is None or user.telegram_id not in (it.payer_user_id, it.recipient_user_id):
            await self.notice(cid, tr("پرداختی با این کد برای شما یافت نشد."))
            return
        payer = await self.store.get_user(it.payer_user_id) if it.payer_user_id else None
        rows = []
        url = T.explorer_url(it, self.s)
        if url:
            rows.append([btn(tr("🔍 مشاهده در اکسپلورر"), url=url)])
        tk = T.tonkeeper_tx_url(it)
        if tk:
            rows.append([btn(tr("💎 مشاهده در Tonkeeper"), url=tk)])
        if it.status in {s.value for s in PAID}:
            rows.append([btn(tr("🖼 تصویر رسید"), f"pay:rc:{it.tracking_code}")])
        body = T.receipt(it, for_recipient=user.telegram_id == it.recipient_user_id,
                         explorer_tx_url=T.explorer_for(it, self.s), payer=payer)
        await self.send(cid, body, kb(*rows) if rows else None)
        await self.notice(cid, tr("جزئیات فرستاده شد."), alert=False)

    async def show_status(self, user: User, cid: int, mid: int | None, code: str, back_to: str | None = None,
                          *, from_history: bool = False) -> None:
        it = await self.store.get_intent_by_tracking(code) if TRACKING_RE.match(code) else None
        if it is None or user.telegram_id not in (it.payer_user_id, it.recipient_user_id):
            await self.show(cid, mid, tr("پرداختی با این کد برای شما یافت نشد."), kb(back("pm:list")))
            return
        payer = await self.store.get_user(it.payer_user_id) if it.payer_user_id else None
        rows: list[list[dict[str, Any]]] = []
        url = T.explorer_url(it, self.s)
        if url:
            rows.append([btn(tr("🔍 مشاهدهٔ تراکنش در اکسپلورر"), url=url)])
        if it.status in {s.value for s in PAID}:
            rows.append([btn(tr("🖼 تصویر رسید"), f"pay:rc:{it.tracking_code}")])
        is_open = it.status in {s.value for s in OPEN}
        is_payer = user.telegram_id == it.payer_user_id
        # When the order is still open for the payer, keep payment options & manual cancel accessible right here.
        if is_open and is_payer:
            rows.extend(self._pay_action_rows(it))
        st_cb = f"pay:st:{it.tracking_code}:h" if from_history else f"pay:st:{it.tracking_code}"
        if it.status not in {s.value for s in PAID}:
            ctrl_row = [btn(tr("🔄 بررسی دوباره"), st_cb)]
            if is_payer and it.status in ("created", "awaiting_payment"):
                ctrl_row.append(btn(tr("✖️ لغو پرداخت"), f"pay:can:{it.tracking_code}"))
            rows.append(ctrl_row)
        # Delete-from-history belongs ONLY in the Payment History flow, never during active checkout status checks.
        if from_history:
            rows.append([btn(tr("🗑 حذف از تاریخچهٔ من"), f"hc:one:{it.tracking_code}")])
            rows.append(back(back_to or "pm:list", tr("‹ تاریخچهٔ پرداخت‌ها")))
        else:
            rows.append(back(back_to or "m:home", tr("🏠 منوی اصلی")))
        await self.show(cid, mid, T.receipt(it, for_recipient=user.telegram_id == it.recipient_user_id,
                                            explorer_tx_url=T.explorer_for(it, self.s), payer=payer),
                        kb(*rows))
        await self.notice(cid, tr("🔄 وضعیت: {p0}", p0=status_text(it.status)), alert=False)

    async def cancel_payment_prompt(self, user: User, cid: int, mid: int | None, code: str) -> None:
        it = await self.store.get_intent_by_tracking(code) if TRACKING_RE.match(code) else None
        if it is None or it.payer_user_id != user.telegram_id:
            await self.notice(cid, tr("پرداخت یافت نشد."))
            return
        if it.status not in ("created", "awaiting_payment"):
            await self.notice(cid, tr("این پرداخت دیگر قابل لغو نیست."), alert=True)
            await self.show_status(user, cid, mid, code)
            return
        await self.show(
            cid, mid,
            tr("⚠️ <b>لغو پرداخت</b>\n\nآیا از لغو سفارش <code>{p0}</code> مطمئن هستید؟\n"
               "<blockquote>اگر قبلاً وجهی واریز کرده‌اید، این سفارش را لغو نکنید و منتظر تأیید بمانید.</blockquote>",
               p0=T.e(it.tracking_code)),
            kb([btn(tr("✖️ بله، لغو شود"), f"pay:canok:{it.tracking_code}")],
               back(f"pay:st:{it.tracking_code}", tr("‹ بازگشت"))))

    async def cancel_payment_confirm(self, user: User, cid: int, mid: int | None, code: str) -> None:
        try:
            it = await self.engine.cancel_intent(user.telegram_id, code)
        except PaymentError as exc:
            await self.notice(cid, str(exc), alert=True)
            return
        await self.notice(cid, tr("✖️ پرداخت لغو شد."), alert=False)
        await self.show(
            cid, mid,
            tr("✖️ <b>پرداخت لغو شد</b>\n\nسفارش <code>{p0}</code> با موفقیت لغو شد.", p0=T.e(it.tracking_code)),
            kb(back("m:home", tr("🏠 منوی اصلی"))))

    async def payments(self, user: User, cid: int, mid: int | None, page: int = 0, query: str | None = None) -> None:
        """History (6 per page). With ``query``: only the user's payments matching it (tracking code, the other
        side's name or @username, or numeric Telegram ID)."""
        if query:
            items = await self.store.search_user_payments(user.telegram_id, query, 60)
            part, page, pages = paginate(items, page, HISTORY_PAGE)
        else:  # v1.4.0: only the page that is shown is read from the database (it read 300 rows for 6)
            page = max(0, page)
            part, total = await self.store.page_user_payments(user.telegram_id, page * HISTORY_PAGE, HISTORY_PAGE)
            pages = max(1, (total + HISTORY_PAGE - 1) // HISTORY_PAGE)
            if page >= pages:
                page = pages - 1
                part, total = await self.store.page_user_payments(user.telegram_id, page * HISTORY_PAGE, HISTORY_PAGE)
            items = part
        pids = sorted({it.payer_user_id for it in part
                       if it.payer_user_id is not None and it.payer_user_id != user.telegram_id})
        fetched = await asyncio.gather(*(self.store.get_user(pid) for pid in pids)) if pids else []
        names: dict[int, str | None] = {pid: (u.display_name if u else None) for pid, u in zip(pids, fetched, strict=True)}
        lines, rows = [], []
        for it in part:
            outgoing = it.payer_user_id == user.telegram_id
            if outgoing:
                other = it.recipient_name_snapshot or "—"
            else:
                pid = it.payer_user_id
                other = (names.get(pid) if pid else None) or it.payer_name_snapshot or tr("ناشناس")
            lines.append(T.payment_line(it, outgoing=outgoing, other=other))
            if TRACKING_RE.match(it.tracking_code):
                rows.append([btn(f"{'⬆️' if outgoing else '⬇️'} {format_amount(it.amount_nano, it.asset, symbol=True)} · {other[:16]}",
                                 f"pay:st:{it.tracking_code}:h")])
        prefix = "pm:q" if query else "pm:list"
        if query:
            await self.store.set_user_state(user.telegram_id, "pm_query", {"q": query}, ttl=1800)
        rows.append(pager(prefix, page, pages))
        if query:
            rows.append([btn(tr("🔎 جستجوی دیگر"), "pm:find"), btn(tr("✖️ پاک کردن جستجو"), "pm:list")])
        elif items:
            rows.append([btn(tr("⚙️ ابزارها"), "pm:tools")])
        rows.append(back())
        await self.show(cid, mid, T.payments_text(lines, page, pages, query), kb(*rows))

    # ------------------------------------------------------------------ v1.7.0: history cleanup
    async def _cleanup_confirm(self, user: User, cid: int, mid: int | None, since: float, until: float, label_text: str) -> None:
        n = len(await self.store.payments_in_range(user.telegram_id, since, until))
        if n == 0:
            await self.store.set_user_state(user.telegram_id, None)
            await self.notice(cid, tr("در این بازه پرداختی نیست."), alert=False)
            await self.show(cid, mid, tr("در این بازه پرداختی نیست."), kb(back("hc:menu", tr("‹ پاکسازی تاریخچه"))))
            return
        await self.store.set_user_state(user.telegram_id, "cleanup_confirm", {"since": since, "until": until}, ttl=600)
        await self.show(cid, mid, T.CLEANUP_RANGE_CONFIRM(n, label_text),
                        kb([btn(tr("🗑 بله، حذف شود"), "hc:rangeok")], back("hc:menu", tr("✖️ انصراف"))))

    async def cleanup_route(self, user: User, cid: int, mid: int | None, parts: list[str]) -> None:
        """Clear payments from the user's OWN history: one payment, 1-tap preset, or custom date range, always confirmed.
        Payments themselves are kept (the other side's receipt and the blockchain evidence stay)."""
        uid = user.telegram_id
        a = parts[1]
        now = self.clock()
        if a == "one" and len(parts) > 2 and TRACKING_RE.match(parts[2]):
            it = await self.store.get_intent_by_tracking(parts[2])
            if it is None or uid not in (it.payer_user_id, it.recipient_user_id):
                await self.notice(cid, tr("پرداخت یافت نشد."))
                return
            await self.show(cid, mid, T.CLEANUP_ONE_CONFIRM(it.tracking_code),
                            kb([btn(tr("🗑 بله، حذف شود"), f"hc:oneok:{it.tracking_code}")],
                               back(f"pay:st:{it.tracking_code}:h", tr("✖️ انصراف"))))
        elif a == "oneok" and len(parts) > 2 and TRACKING_RE.match(parts[2]):
            it = await self.store.get_intent_by_tracking(parts[2])
            n = await self.store.hide_payments(uid, [it.id]) if it else 0
            await self.store.audit(uid, "history.hide", "payment", it.id if it else None, {"count": n})
            await self.notice(cid, tr("✅ از تاریخچهٔ شما حذف شد."), alert=False)
            await self.payments(user, cid, mid, 0)
        elif a == "menu":
            # Keep await_cleanup_range active so typing a custom YYYY-MM-DD range works immediately too.
            await self.store.set_user_state(uid, "await_cleanup_range", {}, ttl=900)
            await self.show(cid, mid, T.CLEANUP_MENU(), kb(
                [btn(tr("امروز"), "hc:d:1"), btn(tr("۷ روز اخیر"), "hc:d:7")],
                [btn(tr("۳۰ روز اخیر"), "hc:d:30"), btn(tr("قدیمی‌تر از ۳۰ روز"), "hc:old:30")],
                [btn(tr("همهٔ تاریخچه"), "hc:all"), btn(tr("📅 بازهٔ دلخواه"), "hc:range")],
                back("pm:list", tr("✖️ انصراف")),
            ))
        elif a == "d" and len(parts) > 2 and parts[2] in ("1", "7", "30"):
            days = int(parts[2])
            lbl = tr("امروز") if days == 1 else (tr("۷ روز اخیر") if days == 7 else tr("۳۰ روز اخیر"))
            await self._cleanup_confirm(user, cid, mid, now - days * 86400, now + 1, lbl)
        elif a == "old" and len(parts) > 2 and parts[2] == "30":
            await self._cleanup_confirm(user, cid, mid, 0.0, now - 30 * 86400, tr("قدیمی‌تر از ۳۰ روز"))
        elif a == "all":
            await self._cleanup_confirm(user, cid, mid, 0.0, now + 1, tr("همهٔ تاریخچه"))
        elif a == "range":
            await self.store.set_user_state(uid, "await_cleanup_range", {}, ttl=900)
            await self.show(cid, mid, T.CLEANUP_RANGE_PROMPT(), kb(back("hc:menu", tr("✖️ انصراف"))))
        elif a == "rangeok":
            _, st = await self.store.get_user_state(uid)
            if not isinstance(st.get("since"), int | float) or not isinstance(st.get("until"), int | float):
                await self.payments(user, cid, mid, 0)
                return
            ids = await self.store.payments_in_range(uid, float(st["since"]), float(st["until"]))
            n = await self.store.hide_payments(uid, ids)
            await self.store.set_user_state(uid, None)
            await self.store.audit(uid, "history.hide_range", "user", str(uid), {"count": n})
            await self.notice(cid, tr("✅ {p0} پرداخت از تاریخچهٔ شما حذف شد.", p0=n), alert=False)
            await self.payments(user, cid, mid, 0)

    async def cleanup_range_entered(self, user: User, cid: int, text: str) -> None:
        rng = parse_date_range(text)
        if rng is None:
            await self.send(cid, T.REPORT_RANGE_INVALID())
            return
        n = len(await self.store.payments_in_range(user.telegram_id, rng[0], rng[1]))
        if n == 0:
            await self.store.set_user_state(user.telegram_id, None)
            await self.send(cid, tr("در این بازه پرداختی نیست."), kb(back("pm:list", tr("‹ تاریخچهٔ پرداخت‌ها"))))
            return
        await self.store.set_user_state(user.telegram_id, "cleanup_confirm", {"since": rng[0], "until": rng[1]}, ttl=600)
        await self.send(cid, T.CLEANUP_RANGE_CONFIRM(n, text.strip()),
                        kb([btn(tr("🗑 بله، حذف شود"), "hc:rangeok")], back("pm:list", tr("✖️ انصراف"))))

    # ------------------------------------------------------------------ v1.7.0: Excel report
    async def report_menu(self, user: User, cid: int, mid: int | None) -> None:
        await self.show(cid, mid, T.REPORT_MENU(), kb(
            [btn(tr("۷ روز اخیر"), "rp:d:7"), btn(tr("۳۰ روز اخیر"), "rp:d:30")],
            [btn(tr("۹۰ روز اخیر"), "rp:d:90"), btn(tr("امسال"), "rp:y")],
            [btn(tr("همه"), "rp:all"), btn(tr("📅 بازهٔ دلخواه"), "rp:range")],
            back("pm:list", tr("‹ تاریخچهٔ پرداختها"))))

    async def send_report(self, user: User, cid: int, since: float, until: float) -> None:
        if not self.report_limiter.allow(user.telegram_id):
            await self.notice(cid, tr("⏳ تعداد درخواستها زیاد است؛ کمی بعد تلاش کنید."))
            return
        data, n, income = await build_report(self.store, user.telegram_id, since, until)
        if n == 0:
            await self.notice(cid, tr("در این بازه پرداختی نیست."))
            return
        name = f"payments-{time.strftime('%Y%m%d', time.gmtime(since))}-{time.strftime('%Y%m%d', time.gmtime(until))}.xlsx"
        await self.api.send_document(cid, name, data, caption=income_caption(n, income))
        await self.store.audit(user.telegram_id, "report.export", "user", str(user.telegram_id), {"rows": n})
        log.info("report sent", extra={"ctx": {"user": user.telegram_id, "rows": n}})

    async def report_route(self, user: User, cid: int, mid: int | None, parts: list[str]) -> None:
        now = self.clock()
        if parts[1] == "menu":
            await self.report_menu(user, cid, mid)
        elif parts[1] == "d" and len(parts) > 2 and parts[2] in ("7", "30", "90"):
            await self.send_report(user, cid, now - int(parts[2]) * 86400, now + 1)
        elif parts[1] == "y":
            y = time.gmtime(now).tm_year
            await self.send_report(user, cid, calendar.timegm((y, 1, 1, 0, 0, 0)), now + 1)
        elif parts[1] == "all":
            await self.send_report(user, cid, 0, now + 1)
        elif parts[1] == "range":
            await self.store.set_user_state(user.telegram_id, "await_report_range", {}, ttl=900)
            await self.show(cid, mid, T.REPORT_RANGE_PROMPT(), kb(back("rp:menu", tr("✖️ انصراف"))))

    async def report_range_entered(self, user: User, cid: int, text: str) -> None:
        rng = parse_date_range(text)
        if rng is None:
            await self.send(cid, T.REPORT_RANGE_INVALID())
            return
        await self.store.set_user_state(user.telegram_id, None)
        await self.send_report(user, cid, rng[0], rng[1])

    # ------------------------------------------------------------------ /man (contact the admins), v1.3.2
    async def contact_admin(self, user: User, cid: int, mid: int | None) -> None:
        """One open message per user; the admins answer it in the bot and the answer arrives here."""
        if not await self.gate(user, cid, mid):
            return
        open_t = [t for t in await self.store.list_user_tickets(user.telegram_id) if t.status == "open"]
        if open_t:
            await self.show(cid, mid, T.ticket_pending(open_t[0]), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        await self.store.set_user_state(user.telegram_id, "await_ticket", {}, ttl=1800)
        await self.show(cid, mid, T.TICKET_PROMPT(), kb([btn(tr("✖️ انصراف"), "m:home")]))

    async def ticket_text(self, user: User, cid: int, text: str) -> None:
        body = text.strip()
        if not 5 <= len(body) <= 1000:
            await self.send(cid, T.TICKET_LENGTH(), kb([btn(tr("✖️ انصراف"), "m:home")]))
            return
        if not self.ticket_limiter.allow(user.telegram_id):
            await self.send(cid, tr("⏳ کمی صبر کنید و دوباره بفرستید."), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        await self.store.set_user_state(user.telegram_id, None)
        t = await self.store.open_ticket(user.telegram_id, body)
        if t is None:  # already has an open one (double tap or race)
            open_t = [x for x in await self.store.list_user_tickets(user.telegram_id) if x.status == "open"]
            await self.send(cid, T.ticket_pending(open_t[0]) if open_t else T.TICKET_LENGTH(),
                            kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        await self.store.audit(user.telegram_id, "ticket.open", "ticket", str(t.id))
        await self.send(cid, T.ticket_sent(t), kb(back("m:home", tr("🏠 منوی اصلی"))))
        if self.admin:
            await self.admin.notify_new_ticket(t, user)

    async def ask_payment_search(self, user: User, cid: int, mid: int | None) -> None:
        await self.store.set_user_state(user.telegram_id, "await_pm_search", {}, ttl=900)
        await self.show(cid, mid, T.PAYMENT_SEARCH_PROMPT(), kb(back("pm:list", tr("✖️ انصراف"))))

    async def payment_search(self, user: User, cid: int, text: str) -> None:
        q = text.strip()
        if not 1 <= len(q) <= 64 or "\n" in q:
            await self.send(cid, T.PAYMENT_SEARCH_PROMPT(), kb(back("pm:list", tr("✖️ انصراف"))))
            return
        if not self.search_limiter.allow(user.telegram_id):
            await self.send(cid, tr("⏳ کمی صبر کنید و دوباره جستجو کنید."), kb(back("pm:list")))
            return
        await self.store.set_user_state(user.telegram_id, None)
        await self.payments(user, cid, None, 0, q)

    # ---------------------------------------------------------------- callbacks
    async def on_callback(self, q: dict[str, Any]) -> None:
        frm = q.get("from") or {}
        data = str(q.get("data") or "")
        msg = q.get("message") or {}
        raw_cid = (msg.get("chat") or {}).get("id") or frm.get("id")
        cid = int(raw_cid or 0)
        mid = int(msg["message_id"]) if isinstance(msg.get("message_id"), int) and not msg.get("widget") else None
        user = await self._user(frm)
        ctx: dict[str, Any] = {"text": None, "alert": False, "answered": False}
        token = _CALLBACK.set(ctx)

        async def _watchdog() -> None:
            # Never leave the button spinner hanging behind a slow database/provider call.
            # Give slow actions (webhook test, QR upload) up to 4.5s before releasing the spinner.
            await asyncio.sleep(4.5)
            if not ctx["answered"]:
                ctx["answered"] = True
                await self.api.answer_callback(q["id"], None, False)

        watcher = asyncio.create_task(_watchdog())
        try:
            await self._callback_body(user, data, msg, cid, mid)
        finally:
            watcher.cancel()
            _CALLBACK.reset(token)
            if not ctx["answered"]:
                ctx["answered"] = True
                await self.api.answer_callback(q["id"], ctx["text"], ctx["alert"])

    async def notice(self, cid: int, text: str, alert: bool = True) -> None:
        """Short notice, warning or error. From a button: a popup (alert) or a toast at the top of the chat,
        so no extra message piles up. If the watchdog already answered a slow callback, deliver alerts as a
        chat message so important feedback is never silently lost."""
        ctx = _CALLBACK.get()
        if ctx is not None:
            if not ctx["answered"]:
                ctx["text"], ctx["alert"] = text[:200], alert
                return
            if not alert:
                return
        await self.send(cid, text)

    async def _callback_body(self, user: User, data: str, msg: dict[str, Any], cid: int, mid: int | None) -> None:
        if (msg.get("chat") or {}).get("type") not in (None, "private"):
            return
        if user.status == "blocked" and not (self.admin and self.admin.is_admin(user.telegram_id)):
            await self.notice(cid, tr("⛔️ حساب شما مسدود است."), alert=True)
            return
        if data.startswith("ad:") and self.admin:
            ctx = _CALLBACK.get()

            def sink(text: str, alert: bool) -> None:
                if ctx is not None:
                    ctx["text"], ctx["alert"] = text, alert
            await self.admin.on_callback(user, cid, data, {**msg, "_notice_sink": sink})
            return
        if data == "m:noop":
            return
        if data.startswith("lg:"):
            await self.on_language(user, cid, mid, data)
            return
        if data == "t:ok":
            await self.accept_terms(user, cid, mid)
            return
        if data == "t:no":
            await self.store.audit(user.telegram_id, "user.terms_rejected", "user", str(user.telegram_id))
            await self.notice(cid, tr("برای استفاده از ربات باید قوانین را بپذیرید."), alert=True)
            await self.show(cid, mid, T.TERMS_REJECTED(), kb([btn(tr("📜 مرور دوبارهٔ قوانین"), "t:show")]))
            return
        if data == "t:show":
            await self.gate(user, cid, mid)
            return
        if data == "c:chk":
            _, st = await self.store.get_user_state(user.telegram_id)
            if not await self.gate(user, cid, mid):
                return
            resume = st.get("resume") or await self._pending(user)
            if not await self.channel_ok(user, cid, mid, resume=resume):
                await self.notice(cid, tr("⚠️ هنوز در کانال عضو نشده‌اید؛ لطفاً ابتدا عضو شوید و دوباره بزنید."), alert=True)
                return
            await self.notice(cid, tr("✅ عضویت شما تأیید شد."), alert=False)
            await self.store.set_user_state(user.telegram_id, None)
            if resume == "newlink":
                await self.new_link(user, cid, mid)
            elif resume == "links":
                await self.links(user, cid, mid)
            elif isinstance(resume, str) and resume.startswith("link:") and resume[5:].isdigit():
                await self.link_view(user, cid, mid, int(resume[5:]))
            elif resume and LINK_RE.match(resume):
                await self.open_link(user, cid, resume)
            else:
                await self.home(user, cid, mid)
            return
        if not await self.gate(user, cid, mid):
            return
        parts = data.split(":")
        # v1.4.0: numeric ids in callback data are bounded before they reach the database. A forged
        # "w:v:99999999999999999999" passed int() but overflowed BIGINT, failed the update and was retried.
        if len(data) > 64 or any(p.isdigit() and len(p) > 18 for p in parts):
            log.info("oversized callback data from %s", user.telegram_id)
            return
        try:
            await self.route(user, cid, mid, data, parts)
        except (ValueError, IndexError):
            log.info("bad callback data from %s", user.telegram_id)

    async def route(self, user: User, cid: int, mid: int | None, data: str, parts: list[str]) -> None:
        uid = user.telegram_id
        page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        if data == "m:home":
            await self.store.set_pending_link(uid, None)  # the payer chose the menu: do not resume the link later
            await self.home(user, cid, mid)
        elif data == "m:rates":
            await self.live_rates(user, cid, mid)
        elif data == "m:rates:r":
            await self.live_rates(user, cid, mid, force=True)
        elif data == "u:me":
            await self.profile(user, cid, mid)
        elif data == "u:don":
            await self.donate_menu(user, cid, mid)
        elif data == "u:dons":
            await self.store.set_user_state(uid, "await_donate_slug", {}, ttl=900)
            await self.show(
                cid, mid,
                tr("🎁 <b>شناسهٔ صفحهٔ دونیت خود را بفرستید</b>\n"
                   "بین ۳ تا ۳۲ کاراکتر انگلیسی کوچک، عدد، خط تیره یا زیرخط (مثلاً <code>sara_art</code>) — یا /cancel."),
                kb(back("u:don", tr("✖️ انصراف"))))
        elif data == "u:donb":
            await self.store.set_user_state(uid, "await_donate_bio", {}, ttl=900)
            await self.show(
                cid, mid,
                tr("📝 <b>توضیح کوتاه صفحهٔ دونیت را بفرستید</b> (حداکثر ۲۰۰ کاراکتر) یا /cancel."),
                kb(back("u:don", tr("✖️ انصراف"))))
        elif data == "u:dond":
            await self.store.set_donate_profile(uid, None, None)
            user.donate_slug = None
            await self.notice(cid, tr("🗑 صفحهٔ دونیت غیرفعال شد."), alert=False)
            await self.donate_menu(user, cid, mid)
        elif data == "u:priv":
            new_val = not user.show_username
            await self.store.set_show_username(uid, new_val)
            user.show_username = new_val
            await self.store.audit(uid, "user.privacy", "user", str(uid), {"show_username": new_val})
            msg = (tr("🔓 نمایش نام کاربری فعال شد: در رسیدها علاوه بر نام مستعار، یوزرنیم تلگرام شما هم نمایش داده می‌شود.") if new_val
                   else tr("🔒 حالت محرمانه فعال شد: در رسیدها فقط نام مستعار شما دیده می‌شود و یوزرنیم تلگرامتان مخفی است."))
            await self.notice(cid, msg, alert=False)
            await self.profile(user, cid, mid)
        elif parts[:2] == ["u", "stats"]:
            await self.analytics(user, cid, mid, int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 30)
        elif data == "u:name" and self.name_locked_until(user) is not None:
            until = self.name_locked_until(user) or 0
            await self.notice(cid, tr("⏳ تغییر نام هر ۳ روز یک بار ممکن است. تاریخ آزادسازی: {p0}", p0=T.day(until)), alert=True)
            await self.show(cid, mid, T.NAME_LOCKED(until), kb(back("u:me", tr("‹ پروفایل من"))))
        elif data == "u:name":
            await self.store.set_user_state(uid, "await_display_name", {}, ttl=900)
            await self.show(cid, mid, tr("✍️ نام فعلی: <b>{p0}</b>\nنام جدید را بفرستید یا /cancel.", p0=T.e(user.display_name)))
        elif parts[:2] == ["w", "list"]:
            await self.wallets(user, cid, mid, page)
        elif data == "w:add":
            await self.add_wallet_start(user, cid, mid)
        elif data == "w:man":
            await self.store.set_user_state(uid, "await_wallet_address")
            await self.show(cid, mid, T.ask_address(self.tron_enabled()), kb(back("w:list", tr("✖️ انصراف"))))
        elif data == "w:pf":
            await self.use_profile_wallet(user, cid, mid)
        elif parts[:2] == ["w", "v"]:
            await self.wallet_view(user, cid, mid, int(parts[2]))
        elif data == "w:sig":
            await self.start_sign(user, cid)
        elif data == "w:mp":
            await self.pick_micropay(user, cid, mid)
        elif parts[:2] == ["w", "mp"]:
            await self.start_micropay(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["w", "mpc"]:
            await self.check_micropay(user, cid, mid, parts[2])
        elif parts[:2] == ["w", "def"]:
            await self.store.set_default_wallet(uid, int(parts[2]))
            await self.notice(cid, tr("⭐ به عنوان کیف پول پیش‌فرض تنظیم شد."), alert=False)
            await self.wallet_view(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["w", "del"]:
            await self.show(cid, mid, T.WALLET_DELETE_CONFIRM(),
                            kb([btn(tr("🗑 بله، حذف شود"), f"w:delok:{parts[2]}")], back(f"w:v:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["w", "delok"]:
            ok = await self.store.remove_wallet(uid, int(parts[2]))
            if ok:
                await self.store.audit(uid, "wallet.remove", "wallet", parts[2])
            await self.notice(cid, tr("🗑 کیف پول حذف شد.") if ok else tr("کیف پول یافت نشد."), alert=not ok)
            await self.show(cid, mid, tr("🗑 کیف پول حذف شد.") if ok else tr("کیف پول یافت نشد."),
                            kb([btn(tr("👛 کیف پول‌های من"), "w:list")]))
        elif parts[:2] == ["l", "list"]:
            await self.links(user, cid, mid, page)
        elif data == "l:new":
            await self.new_link(user, cid, mid)
        elif parts[:2] == ["l", "v"]:
            await self.link_view(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "adv"]:
            await self.link_advanced_menu(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "w"]:
            await self.ask_link_asset(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "a"]:
            await self.ask_link_amount(user, cid, mid, int(parts[2]), parts[3])
        elif parts[:2] == ["l", "free"]:
            await self.create_link(user, cid, int(parts[2]), None, parts[3] if len(parts) > 3 else "TON")
        elif parts[:2] == ["l", "off"]:
            await self.set_link(user, cid, mid, int(parts[2]), "disabled")
        elif parts[:2] == ["l", "on"]:
            await self.set_link(user, cid, mid, int(parts[2]), "active")
        elif parts[:2] == ["l", "del"]:
            await self.show(cid, mid, T.LINK_DELETE_CONFIRM(),
                            kb([btn(tr("🗑 بله، حذف شود"), f"l:delok:{parts[2]}")], back(f"l:v:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "ed"]:
            x = await self.store.get_link(int(parts[2]))
            if x is None or x.owner_user_id != uid or x.status == "deleted":
                await self.notice(cid, tr("لینک یافت نشد."))
            else:
                await self.store.set_user_state(uid, "await_link_edit", {"link_id": x.id}, ttl=900)
                await self.show(cid, mid, T.EDIT_LINK_AMOUNT(x), kb(back(f"l:v:{x.id}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "delok"]:
            await self.set_link(user, cid, mid, int(parts[2]), "deleted")
        elif parts[:2] == ["l", "qr"]:
            await self.send_link_qr(user, cid, int(parts[2]))
        elif parts[:2] == ["l", "wh"]:
            await self.link_webhook_menu(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "whs"]:
            await self.store.set_user_state(uid, "await_link_webhook", {"link_id": int(parts[2])}, ttl=900)
            await self.show(cid, mid,
                            tr("🌐 آدرس وب‌هوک HTTPS سرور خود را بفرستید "
                               "(مثلاً <code>https://shop.example.com/webhook</code>) یا /cancel."),
                            kb(back(f"l:wh:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "wht"]:
            await self.link_webhook_test(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "whdc"]:
            await self.show(cid, mid, tr("⚠️ آیا از حذف وب‌هوک این لینک مطمئن هستید؟"),
                            kb([btn(tr("🗑 بله، حذف شود"), f"l:whd:{parts[2]}")], back(f"l:wh:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "whd"]:
            ok = await self.store.set_link_webhook(int(parts[2]), uid, None, None)
            if ok:
                await self.store.audit(uid, "link.webhook_remove", "link", parts[2])
            await self.notice(cid, tr("🗑 وب‌هوک حذف شد.") if ok else tr("لینک یافت نشد."), alert=not ok)
            await self.link_webhook_menu(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "vip"]:
            await self.link_vip_menu(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "vips"]:
            await self.store.set_user_state(uid, "await_link_vip", {"link_id": int(parts[2])}, ttl=900)
            await self.show(cid, mid, tr("🎟 <b>یک پیام از کانال یا گروه خصوصی خود را به این چت فوروارد کنید</b>\n"
                                         "یا <code>@channel</code>، لینک پست کانال خصوصی یا <code>-100…</code> را بفرستید.\n\n"
                                         "<blockquote>ربات باید با دسترسی ساخت لینک دعوت در آن کانال/گروه ادمین باشد.</blockquote>"),
                            kb(back(f"l:vip:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "vipdur"] and len(parts) == 4:
            lid, dur_val = int(parts[2]), int(parts[3])
            x = await self.store.get_link(lid)
            if x is None or x.owner_user_id != uid or x.vip_chat_id is None:
                await self.notice(cid, tr("لینک یافت نشد."))
            else:
                dur = dur_val if dur_val > 0 else None
                await self.store.set_link_vip(lid, uid, x.vip_chat_id, x.vip_chat_title, duration_days=dur)
                await self.notice(cid, tr("✅ مدت اشتراک VIP به‌روزرسانی شد."), alert=False)
                await self.link_vip_menu(user, cid, mid, lid)
        elif parts[:2] == ["l", "vipdc"]:
            await self.show(cid, mid, tr("⚠️ آیا از حذف اتصال کانال VIP این لینک مطمئن هستید؟"),
                            kb([btn(tr("🗑 بله، حذف شود"), f"l:vipd:{parts[2]}")], back(f"l:vip:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "vipd"]:
            ok = await self.store.set_link_vip(int(parts[2]), uid, None, None)
            if ok:
                await self.store.audit(uid, "link.vip_remove", "link", parts[2])
            await self.notice(cid, tr("🗑 اتصال کانال VIP حذف شد.") if ok else tr("لینک یافت نشد."), alert=not ok)
            await self.link_vip_menu(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "opt"]:
            await self.link_options_menu(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "rets"]:
            await self.store.set_user_state(uid, "await_link_return_url", {"link_id": int(parts[2])}, ttl=900)
            await self.show(cid, mid, tr("🔗 آدرس HTTPS بازگشت پس از پرداخت را بفرستید "
                                         "(مثلاً <code>https://shop.example.com/thanks</code>) یا /cancel."),
                            kb(back(f"l:opt:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "retd"]:
            ok = await self.store.set_link_options(int(parts[2]), uid, return_url=None, update_return_url=True)
            await self.notice(cid, tr("🗑 آدرس بازگشت حذف شد.") if ok else tr("لینک یافت نشد."), alert=not ok)
            await self.link_options_menu(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["l", "caps"]:
            await self.store.set_user_state(uid, "await_link_max_uses", {"link_id": int(parts[2])}, ttl=900)
            await self.show(cid, mid, tr("🎫 حداکثر تعداد پرداخت موفق مجاز برای این لینک را بفرستید (مثلاً <code>50</code>) یا /cancel."),
                            kb(back(f"l:opt:{parts[2]}", tr("✖️ انصراف"))))
        elif parts[:2] == ["l", "capd"]:
            ok = await self.store.set_link_options(int(parts[2]), uid, max_uses=None, update_max_uses=True)
            await self.notice(cid, tr("♾ سقف ظرفیت حذف شد.") if ok else tr("لینک یافت نشد."), alert=not ok)
            await self.link_options_menu(user, cid, mid, int(parts[2]))
        elif data == "api:menu":
            await self.store.set_user_state(uid, None)
            await self.api_keys_menu(user, cid, mid)
        elif data == "api:new":
            await self.api_key_create_prompt(user, cid, mid)
        elif data == "api:newskip":
            await self.api_key_create(user, cid, mid, label="default")
        elif parts[:2] == ["api", "revc"]:
            await self.show(cid, mid, tr("⚠️ آیا از لغو دائمی این کلید API مطمئن هستید؟ سایت‌هایی که از این کلید استفاده می‌کنند قطع می‌شوند."),
                            kb([btn(tr("🗑 بله، لغو شود"), f"api:rev:{parts[2]}")], back("api:menu", tr("✖️ انصراف"))))
        elif parts[:2] == ["api", "rev"]:
            await self.api_key_revoke(user, cid, mid, int(parts[2]))
        elif parts[:2] == ["pay", "go"]:
            link = await self.store.get_link(int(parts[2]))
            if link and link.usd_price_cents is not None:
                await self.start_payment(user, cid, link.id, 0)  # converted from USD at the current rate
            elif link and link.fixed_amount_nano:
                await self.start_payment(user, cid, link.id, link.fixed_amount_nano)
        elif parts[:2] == ["pay", "ext"]:
            await self.show_external(user, cid, mid, parts[2])
        elif parts[:2] == ["pay", "qr"]:
            await self.send_order_qr(user, cid, parts[2])
        elif parts[:2] == ["pay", "st"]:
            await self.show_status(user, cid, mid, parts[2], from_history=(len(parts) > 3 and parts[3] == "h"))
        elif parts[:2] == ["pay", "can"]:
            await self.cancel_payment_prompt(user, cid, mid, parts[2])
        elif parts[:2] == ["pay", "canok"]:
            await self.cancel_payment_confirm(user, cid, mid, parts[2])
        elif parts[:2] == ["pay", "dt"]:
            await self.show_details(user, cid, parts[2])
        elif parts[:2] == ["pay", "rc"]:
            await self.send_receipt_card(user, cid, parts[2])
        elif parts[:2] == ["don", "usd"] and len(parts) == 5:
            # don:usd:<wallet_id>:<asset>:<cents>
            await self.start_direct_payment(user, cid, int(parts[2]), parts[3], 0,
                                            usd_price_cents=int(parts[4]), actor="donate")
        elif parts[:2] == ["don", "cus"] and len(parts) == 4:
            # don:cus:<wallet_id>:<asset>
            await self.store.set_user_state(uid, "await_donate_amount",
                                            {"wallet_id": int(parts[2]), "asset": parts[3]}, ttl=900)
            await self.show(cid, mid, T.ask_pay_amount(parts[3]), kb(back("m:home", tr("✖️ انصراف"))))
        elif parts[0] == "qpay" and len(parts) == 5:
            # qpay:<qi|qd|qdi|qdd>:<wallet_id>:<asset>:<val>
            qkind, wid_s, qasset, qval = parts[1], parts[2], parts[3], int(parts[4])
            actor = "donate" if qkind in ("qdi", "qdd") else "inline"
            if qkind in ("qd", "qdd"):
                await self.start_direct_payment(user, cid, int(wid_s), qasset, 0,
                                                usd_price_cents=qval, actor=actor)
            else:
                await self.start_direct_payment(user, cid, int(wid_s), qasset, qval, actor=actor)
        elif parts[:2] == ["pm", "list"]:
            await self.payments(user, cid, mid, page)
        elif parts[0] == "hc" and len(parts) > 1:
            await self.cleanup_route(user, cid, mid, parts)
        elif parts[0] == "rp" and len(parts) > 1:
            await self.report_route(user, cid, mid, parts)
        elif data == "pm:tools":
            await self.show(cid, mid, T.HISTORY_TOOLS(), kb(
                [btn(tr("🔎 جستجوی پرداخت"), "pm:find"), btn(tr("📊 گزارش Excel"), "rp:menu")],
                [btn(tr("🧹 پاکسازی تاریخچه"), "hc:menu")], back("pm:list", tr("‹ تاریخچهٔ پرداختها"))))
        elif data == "pm:find":
            await self.ask_payment_search(user, cid, mid)
        elif parts[:2] == ["pm", "q"]:
            _, st = await self.store.get_user_state(uid)
            q = st.get("q") if isinstance(st.get("q"), str) else None
            if q:
                await self.payments(user, cid, mid, page, q)
            else:
                await self.payments(user, cid, mid, 0)

    # ------------------------------------------------------------ widget queries
    async def on_widget_query(self, q: dict[str, Any]) -> None:
        qid = str(q["id"])
        frm = q.get("from") or {}
        uid = int(frm["id"])
        data = str(q.get("data") or "")
        raw_typ = q.get("type")
        typ: dict[str, Any] = raw_typ if isinstance(raw_typ, dict) else {}
        t = typ.get("type")
        chat = q.get("chat") or {}
        answer: str | None = json.dumps({"error": "server"})
        followup: Callable[[], Any] | None = None
        try:
            await self._user(frm)
            if chat.get("type") != "private":
                answer = json.dumps({"error": "private_only"})
            elif t not in ("data", "sent_transaction", "sign_data"):
                answer = json.dumps({"error": "unsupported"})
            elif t == "data" and data.startswith("p:"):
                answer = json.dumps(await self.engine.prepare_widget_transaction(uid, data[2:]),
                                    separators=(",", ":"))
                followup = lambda: self._refresh_widget(data[2:])  # noqa: E731
            elif t == "data" and data.startswith("q:"):
                answer = json.dumps(await self.engine.status_answer(uid, data[2:]))
            elif t == "sent_transaction" and data.startswith("s:"):
                raw_w = typ.get("wallet")
                wallet: dict[str, Any] = raw_w if isinstance(raw_w, dict) else {}
                answer = await self.engine.report_sent_transaction(uid, data[2:], str(typ.get("msg_hash") or ""),
                                                                   str(wallet.get("address") or ""), qid)
                followup = lambda: self._refresh_widget(data[2:])  # noqa: E731
            elif t == "sign_data" and data.startswith("v:"):
                answer = "checking"
                raw_w2 = typ.get("wallet")
                wallet2: dict[str, Any] = raw_w2 if isinstance(raw_w2, dict) else {}
                payload = dict(from_id=uid, data=data, sign_data_json=str(typ.get("sign_data") or ""),
                               wallet_address=str(wallet2.get("address") or ""),
                               state_init=wallet2.get("state_init"), public_key_hex=wallet2.get("public_key"))
                followup = lambda: self._verify_sign(payload)  # noqa: E731
        finally:
            try:
                await self.api.answer_widget_query(qid, answer)
            except TelegramError as exc:
                log.warning("answerWidgetQuery failed: %s", exc.description)
        if followup:
            task = asyncio.create_task(self._safe(followup))
            self._bg.add(task)
            task.add_done_callback(self._bg.discard)

    async def _safe(self, fn: Callable[[], Any]) -> None:
        try:
            await fn()
        except Exception:  # noqa: BLE001
            log.exception("background follow-up failed")

    async def _refresh_widget(self, tracking: str) -> None:
        it = await self.store.get_intent_by_tracking(tracking)
        if it and it.widget_chat_id and it.widget_message_id:
            await self.api.edit_widget_data(it.widget_chat_id, it.widget_message_id, self.engine.chat_data(it))

    async def _verify_sign(self, p: dict[str, Any]) -> None:
        ch = await self.store.get_challenge(p["data"][2:])
        if ch and ch.chat_id and ch.message_id and ch.user_id == p["from_id"]:
            await self.api.edit_widget_data(ch.chat_id, ch.message_id, self.verifier.chat_data(ch, "checking"))
        res = await self.verifier.verify(**p)
        if ch and ch.chat_id and ch.message_id and ch.user_id == p["from_id"]:
            await self.api.edit_widget_data(ch.chat_id, ch.message_id,
                                            self.verifier.chat_data(ch, "verified" if res.ok else "failed",
                                                                    None if res.ok else res.message))
        await self.send(p["from_id"], ("✅ " if res.ok else "❌ ") + T.e(res.message))

    async def on_my_chat_member(self, u: dict[str, Any]) -> None:
        chat = u.get("chat") or {}
        if chat.get("type") != "private":
            return
        status = (u.get("new_chat_member") or {}).get("status")
        await self.store.set_bot_blocked(int(chat["id"]), status == "kicked")

    # ------------------------------------------------- Phase 2: Donate, Receipt, Inline
    def web_donate_url(self, slug: str) -> str | None:
        base = (self.s.webhook_public_url or "").strip().rstrip("/")
        return f"{base}/d/{slug}" if base.startswith(("https://", "http://")) else None

    def bot_donate_url(self, slug: str) -> str | None:
        return f"https://t.me/{self.bot_username}?start=d_{slug}" if self.bot_username else None

    async def send_receipt_card(self, user: User, cid: int, code: str) -> None:
        it = await self.store.get_intent_by_tracking(code) if TRACKING_RE.match(code) else None
        if it is None or user.telegram_id not in (it.payer_user_id, it.recipient_user_id):
            await self.notice(cid, tr("پرداختی با این کد برای شما یافت نشد."))
            return
        svg = render_receipt_svg(
            it,
            verify_url=self.web_order_url(it.tracking_code),
            explorer_url=T.explorer_url(it, self.s),
        )
        cap = tr("🖼 رسید پرداخت {p0}", p0=it.tracking_code)
        await self.api.send_document(cid, f"receipt-{it.tracking_code}.svg", svg.encode("utf-8"), caption=cap)
        await self.notice(cid, tr("✅ تصویر رسید ارسال شد."), alert=False)

    async def donate_menu(self, user: User, cid: int, mid: int | None) -> None:
        fresh = await self.store.get_user(user.telegram_id) or user
        ws = [w for w in await self.store.list_wallets(fresh.telegram_id) if w.status == "verified"]
        if not ws:
            await self.show(
                cid, mid,
                tr("🎁 <b>صفحهٔ حمایت و دونیت</b>\n\nبرای فعال‌سازی صفحهٔ دونیت، ابتدا یک کیف پول تأییدشده اضافه کنید."),
                kb([btn(tr("👛 کیف پول‌های من"), "w:list")], back("u:me", tr("‹ پروفایل من"))),
            )
            return
        if fresh.donate_slug:
            bot_u = self.bot_donate_url(fresh.donate_slug)
            web_u = self.web_donate_url(fresh.donate_slug)
            lines = [
                tr("🎁 <b>صفحهٔ دونیت شما فعال است</b>"),
                "",
                tr("<b>شناسه:</b> <code>{p0}</code>", p0=T.e(fresh.donate_slug)),
            ]
            if fresh.donate_bio:
                lines.append(tr("<b>معرفی:</b> {p0}", p0=T.e(fresh.donate_bio)))
            if bot_u:
                lines.append(tr("<b>لینک ربات:</b> <code>{p0}</code>", p0=T.e(bot_u)))
            if web_u:
                lines.append(tr("<b>صفحهٔ وب:</b> <code>{p0}</code>", p0=T.e(web_u)))
            rows: list[list[dict[str, Any]]] = []
            if bot_u:
                rows.append([btn(tr("📤 اشتراک‌گذاری لینک دونیت"),
                                 url=f"https://t.me/share/url?url={quote(bot_u, safe='')}")])
            rows.append([btn(tr("✏️ تغییر شناسه"), "u:dons"), btn(tr("📝 ویرایش معرفی"), "u:donb")])
            rows.append([btn(tr("🗑 غیرفعال‌سازی"), "u:dond")])
            rows.append(back("u:me", tr("‹ پروفایل من")))
            await self.show(cid, mid, "\n".join(lines), kb(*rows))
        else:
            await self.show(
                cid, mid,
                tr("🎁 <b>صفحهٔ حمایت و دونیت</b>\n\n"
                   "با ساخت یک شناسهٔ اختصاصی، لینک دونیت ربات و صفحهٔ وب شیشه‌ای دریافت کنید تا کاربران بدون نیاز "
                   "به ساخت لینک جداگانه از شما حمایت کنند."),
                kb([btn(tr("✨ فعال‌سازی صفحهٔ دونیت"), "u:dons")], back("u:me", tr("‹ پروفایل من"))),
            )

    async def donate_slug_save(self, user: User, cid: int, text: str) -> None:
        slug = text.strip().lower().lstrip("@")
        if not DONATE_SLUG_RE.match(slug):
            await self.send(
                cid,
                tr("❌ شناسه باید ۳ تا ۳۲ کاراکتر انگلیسی کوچک، عدد، خط تیره یا زیرخط باشد (مثلاً <code>sara_art</code>)."),
                kb(back("u:don", tr("✖️ انصراف"))),
            )
            return
        try:
            await self.store.set_donate_profile(user.telegram_id, slug, None)
        except DuplicateError:
            await self.send(
                cid,
                tr("❌ این شناسه قبلاً ثبت شده است؛ شناسهٔ دیگری انتخاب کنید."),
                kb(back("u:don", tr("✖️ انصراف"))),
            )
            return
        await self.store.set_user_state(user.telegram_id, None)
        await self.store.audit(user.telegram_id, "donate.slug_set", "user", str(user.telegram_id), {"slug": slug})
        await self.donate_menu(user, cid, None)

    async def donate_bio_save(self, user: User, cid: int, text: str) -> None:
        bio = text.strip()[:200]
        await self.store.set_donate_profile(user.telegram_id, user.donate_slug, bio)
        await self.store.set_user_state(user.telegram_id, None)
        await self.donate_menu(user, cid, None)

    async def open_donate_page(self, user: User, cid: int, slug: str) -> None:
        creator = await self.store.get_user_by_donate_slug(slug)
        if creator is None or creator.status == "blocked":
            await self.send(cid, tr("❌ صفحهٔ دونیت مورد نظر یافت نشد."), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        ws = [w for w in await self.store.list_wallets(creator.telegram_id) if w.status == "verified"]
        ton_w = next((w for w in ws if w.chain == "ton" and w.is_default), None) or next(
            (w for w in ws if w.chain == "ton"), None)
        w = ton_w or (ws[0] if ws else None)
        if w is None:
            await self.send(cid, tr("❌ گیرنده هنوز کیف پول تأییدشده ندارد."), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        asset = "TON" if w.chain == "ton" else "TRX"
        lines = [
            tr("🎁 <b>حمایت از {p0}</b>", p0=T.e(creator.public_label)),
        ]
        if creator.donate_bio:
            lines.append(f"<blockquote>{T.e(creator.donate_bio)}</blockquote>")
        lines.append(tr("مبلغ حمایت خود را انتخاب کنید (۰٪ کارمزد ربات، واریز مستقیم به کیف پول گیرنده):"))
        rows = [
            [btn("💎 $2", f"don:usd:{w.id}:{asset}:200"), btn("💎 $5", f"don:usd:{w.id}:{asset}:500"),
             btn("💎 $10", f"don:usd:{w.id}:{asset}:1000"), btn("💎 $25", f"don:usd:{w.id}:{asset}:2500")],
            [btn(tr("✏️ مبلغ دلخواه ({p0})", p0=asset), f"don:cus:{w.id}:{asset}")],
        ]
        if w.chain == "ton" and "USDT_TON" in self.s.enabled_assets:
            rows.append([btn(tr("💵 حمایت با USDT (TON)"), f"don:cus:{w.id}:USDT_TON")])
        rows.append(back("m:home", tr("🏠 منوی اصلی")))
        await self.send(cid, "\n".join(lines), kb(*rows))

    async def donate_amount_entered(self, user: User, cid: int, text: str, data: dict[str, Any]) -> None:
        asset_code = str(data.get("asset") or "TON")
        wid = int(data.get("wallet_id") or 0)
        try:
            amt = parse_amount(text, get_asset(asset_code))
        except AmountError:
            await self.send(cid, tr("❌ مبلغ نامعتبر است. مثال: <code>2.5</code> — یا /cancel"))
            return
        await self.start_direct_payment(user, cid, wid, asset_code, amt, actor="donate")

    async def open_quick_pay(self, user: User, cid: int, payload: str) -> None:
        parsed = verify_quick_payload(payload, self.s.master_key, self.s.old_master_keys.values())
        if parsed is None:
            await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        qkind, wid, asset_code, val = parsed
        if asset_code not in self.s.enabled_assets:
            await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        w = await self.store.get_wallet(wid)
        if w is None or w.status != "verified" or asset_code not in NETWORK_ASSETS[w.chain]:
            await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        owner = await self.store.get_user(w.user_id)
        if owner is None or owner.status == "blocked":
            await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
            return
        is_usd = qkind in ("qd", "qdd")
        if is_usd:
            if not 50 <= val <= MAX_USD_CENTS:
                await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
                return
        else:
            lo, hi = self.engine.amount_limits(asset_code)
            if not lo <= val <= hi:
                await self.send(cid, T.LINK_INVALID(), kb(back("m:home", tr("🏠 منوی اصلی"))))
                return
        is_donate = qkind in ("qdi", "qdd")
        amt_txt = f"${val / 100:.2f} ({asset_label(asset_code)})" if is_usd else format_amount(
            val, asset_code, symbol=True)
        if is_donate:
            card = tr("🎁 <b>حمایت از {p0}</b>\n\n<b>مبلغ:</b> <code>{p1}</code>",
                      p0=T.e(owner.public_label), p1=T.e(amt_txt))
            cta_txt = tr("🎁 ادامهٔ حمایت {p0}", p0=amt_txt)
        else:
            card = tr("🧾 <b>درخواست پرداخت</b>\n\n<b>گیرنده:</b> {p0}\n<b>مبلغ:</b> <code>{p1}</code>",
                      p0=T.e(owner.public_label), p1=T.e(amt_txt))
            cta_txt = tr("💳 ادامهٔ پرداخت {p0}", p0=amt_txt)
        rows: list[list[dict[str, Any]]] = [
            [btn(cta_txt, f"qpay:{qkind}:{w.id}:{asset_code}:{val}")],
        ]
        base = (self.s.webhook_public_url or "").strip().rstrip("/")
        if base.startswith("https://"):
            rows.append([btn(tr("💎 صفحهٔ پرداخت"), web_app=f"{base}/q/{payload}?from=app")])
        rows.append([btn(tr("✖️ انصراف"), "m:home")])
        await self.send(cid, card, kb(*rows))

    async def start_direct_payment(
        self,
        user: User,
        cid: int,
        wallet_id: int,
        asset_code: str,
        amount_nano: int,
        *,
        usd_price_cents: int | None = None,
        actor: str = "donate",
    ) -> None:
        if not self.intent_limiter.allow(user.telegram_id):
            await self.notice(cid, tr("⏳ تعداد درخواست‌ها زیاد است؛ کمی بعد تلاش کنید."))
            return
        w = await self.store.get_wallet(wallet_id)
        if w is None or w.status != "verified":
            await self.notice(cid, tr("❌ کیف پول گیرنده یافت نشد."))
            return
        owner = await self.store.get_user(w.user_id)
        if owner is None or owner.status == "blocked":
            await self.notice(cid, tr("❌ گیرنده یافت نشد."))
            return
        try:
            it = await self.engine.create_direct_intent(
                owner, w, asset_code, amount_nano,
                payer_user=user, usd_price_cents=usd_price_cents, actor=actor,
            )
        except PaymentError as exc:
            await self.notice(cid, f"❌ {T.e(exc)}")
            return
        await self.store.set_user_state(user.telegram_id, None)
        markup = self.checkout_markup(it)
        if is_tron_asset(it.asset):
            await self.send(cid, T.tron_checkout_text(it), markup)
            return
        if it.asset != "TON":
            has_verified = any(x.status == "verified" for x in await self.store.list_wallets(user.telegram_id))
            await self.send(cid, T.checkout_text(it, has_verified, await self.usd_now(it.amount_nano, it.asset)), markup)
            return
        try:
            msg = await self.api.send_widget(
                cid, checkout_html(user.language),
                caption=T.intent_caption(it, await self.usd_now(it.amount_nano, it.asset)),
                chat_data=self.engine.chat_data(it), reply_markup=markup,
            )
        except TelegramError as exc:
            if not exc.widget_not_allowed:
                raise
            has_verified = any(x.status == "verified" for x in await self.store.list_wallets(user.telegram_id))
            await self.send(cid, T.checkout_text(it, has_verified, await self.usd_now(it.amount_nano, it.asset)), markup)
            return
        await self.store.set_widget_message(it.id, cid, int(msg["message_id"]))

    async def open_miniapp_launcher(self, user: User, cid: int) -> None:
        """Open a clean native Mini App launch card for /start app deep links."""
        base = (self.s.webhook_public_url or "").strip().rstrip("/")
        if not base.startswith("https://"):
            await self.home(user, cid, None)
            return
        app_url = f"{base}/app"
        await self.send(
            cid,
            tr(
                "💎 <b>Ton Gram Payment</b>\n"
                "<blockquote>برای مدیریت کیف پول‌ها، ساخت لینک پرداخت، مشاهدهٔ آمار و تبدیل ارز وارد مینی‌اپ شوید.</blockquote>"
            ),
            kb(
                [btn(tr("🚀 باز کردن مینی‌اپ TonGram"), web_app=app_url)],
                [btn(tr("🏠 منوی اصلی"), "m:home")],
            ),
        )

    async def _safe_usd_hint(self, amount_units: int | None, asset: str) -> str | None:
        if not amount_units or asset == "USDT_TON" or self.engine.prices is None:
            return None
        try:
            rate = await asyncio.wait_for(self.engine.prices.usd_rate(asset), 0.5)
            if rate is None or rate <= 0:
                return None
            usd_val = (Decimal(amount_units) / Decimal(get_asset(asset).unit)) * rate
            return f"${usd_val:,.2f}" if usd_val >= Decimal("0.01") else f"${usd_val:,.4f}"
        except Exception:  # noqa: BLE001
            return None

    def _public_base(self) -> str:
        base = (self.s.webhook_public_url or "").strip().rstrip("/")
        return base if base.startswith("https://") else ""

    def _inline_thumb(self) -> dict[str, Any]:
        base = self._public_base()
        if not base:
            return {}
        return {
            "thumbnail_url": f"{base}/inline-icon.png",
            "thumbnail_width": 256,
            "thumbnail_height": 256,
        }

    def _inline_invoice_card(
        self,
        *,
        amt_label: str,
        recipient: str,
        asset_code: str,
        pay_url: str,
        title: str | None = None,
        usd_hint: str | None = None,
        btn_label: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        chain_name = get_asset(asset_code).network.upper()
        usd_part = f" <i>(≈ {T.e(usd_hint)})</i>" if usd_hint else ""
        quote_lines: list[str] = []
        clean_title = (title or "").strip()
        if clean_title and clean_title != amt_label.strip():
            quote_lines.append(tr("📝 <b>بابت:</b> {p0}", p0=T.e(clean_title)))
        quote_lines.append(tr("💰 <b>مبلغ:</b> <code>{p0}</code>", p0=T.e(amt_label)) + usd_part)
        quote_lines.append(tr("👤 <b>گیرنده:</b> <b>{p0}</b> · ✅", p0=T.e(recipient)))
        quote_lines.append(tr("🌐 <b>شبکه:</b> {p0} · <b>کارمزد ربات:</b> ۰٪", p0=T.e(chain_name)))
        quote_body = "\n".join(quote_lines)
        msg_html = (
            "💎 <b>Ton Gram Payment</b>\n"
            f"<blockquote>{quote_body}</blockquote>\n"
            f"<i>{tr('🔒 پرداخت مستقیم و غیرحضانتی روی بلاکچین')}</i>"
        )
        pay_txt = btn_label or tr("💳 پرداخت {p0}", p0=amt_label)
        return msg_html, kb([btn(pay_txt, url=pay_url)])

    def _inline_donate_card(
        self,
        *,
        recipient: str,
        don_url: str,
        bio: str | None = None,
        amt_label: str | None = None,
        asset_code: str | None = None,
        usd_hint: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        quote_lines: list[str] = [tr("🎁 <b>حمایت از {p0}</b>", p0=T.e(recipient))]
        if amt_label:
            usd_part = f" <i>(≈ {T.e(usd_hint)})</i>" if usd_hint else ""
            quote_lines.append(tr("💰 <b>مبلغ:</b> <code>{p0}</code>", p0=T.e(amt_label)) + usd_part)
        if bio and bio.strip():
            quote_lines.append(f"💬 <i>{T.e(bio.strip())}</i>")
        net_txt = get_asset(asset_code).network.upper() if asset_code else "TON · USDT"
        quote_lines.append(tr("🌐 <b>شبکه:</b> {p0} · <b>کارمزد ربات:</b> ۰٪", p0=net_txt))
        quote_body = "\n".join(quote_lines)
        msg_html = (
            "💎 <b>Ton Gram Payment</b>\n"
            f"<blockquote>{quote_body}</blockquote>\n"
            f"<i>{tr('🔒 پرداخت مستقیم و غیرحضانتی روی بلاکچین')}</i>"
        )
        btn_txt = tr("🎁 حمایت {p0}", p0=amt_label) if amt_label else tr("🎁 حمایت / دونیت")
        return msg_html, kb([btn(btn_txt, url=don_url)])

    async def on_inline_query(self, q: dict[str, Any]) -> None:
        """Telegram Inline Mode: @BotUsername 10 TON | $25 | 5 USDT | (empty = donate & active links)."""
        qid = str(q.get("id") or "")
        frm = q.get("from") or {}
        if not qid or not isinstance(frm.get("id"), int):
            return
        user = await self._user(frm)
        if user.status == "blocked":
            await self.api.answer_inline_query(qid, [], cache_time=5)
            return
        ws = [w for w in await self.store.list_wallets(user.telegram_id) if w.status == "verified"]
        if not ws or not user.terms_accepted_at or not self.bot_username:
            await self.api.answer_inline_query(
                qid, [], cache_time=5,
                button={"text": tr("💎 ابتدا کیف پول خود را در ربات ثبت کنید"), "start_parameter": "inline"},
            )
            return
        raw_query = (q.get("query") or "").strip()
        query = raw_query.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        results: list[dict[str, Any]] = []
        thumb = self._inline_thumb()

        # 1. Amount query ("5", "5 TON", "$5", "5 USDT", "5 TON Coffee") -> ONLY instant invoice + exact-amount donate
        m = _INLINE_Q_RE.match(query)
        if m:
            usd_part = m.group(1)
            num_part = m.group(2)
            sym_raw = (m.group(3) or "").strip()
            sym_up = sym_raw.upper()
            note_part = (m.group(4) or "").strip()
            is_usd = bool(usd_part) or sym_up in ("USD", "$") or sym_raw == "دلار"
            raw_num = usd_part or num_part or ""
            ton_w = next((w for w in ws if w.chain == "ton" and w.is_default), None) or next(
                (w for w in ws if w.chain == "ton"), None)
            tron_w = next((w for w in ws if w.chain == "tron" and w.is_default), None) or next(
                (w for w in ws if w.chain == "tron"), None)
            try:
                if is_usd and ton_w is not None:
                    cents = int((Decimal(raw_num) * 100).to_integral_value())
                    if MIN_USD_CENTS <= cents <= MAX_USD_CENTS:
                        for asset_code in ("TON", "USDT_TON"):
                            if asset_code not in self.s.enabled_assets:
                                continue
                            amt_label = f"${cents / 100:.2f} ({asset_label(asset_code)})"
                            start_param = sign_quick_payload("qd", ton_w.id, asset_code, cents, self.s.master_key)
                            pay_url = f"https://t.me/{self.bot_username}?start={start_param}"
                            msg_html, markup = self._inline_invoice_card(
                                amt_label=amt_label,
                                recipient=user.public_label,
                                asset_code=asset_code,
                                pay_url=pay_url,
                                title=note_part or None,
                            )
                            results.append({
                                "type": "article",
                                "id": f"in_usd_{asset_code}_{cents}",
                                "title": f"💳 {amt_label}" + (f" · {note_part}" if note_part else ""),
                                "description": tr("ارسال فاکتور فوری برای {p0}", p0=user.public_label),
                                "input_message_content": {"message_text": msg_html, "parse_mode": "HTML"},
                                "reply_markup": markup,
                                **thumb,
                            })
                        # Exact-amount Donate option in USD (TON)
                        don_asset = "TON" if "TON" in self.s.enabled_assets else "USDT_TON"
                        if don_asset in self.s.enabled_assets:
                            don_amt = f"${cents / 100:.2f} ({asset_label(don_asset)})"
                            don_param = sign_quick_payload("qdd", ton_w.id, don_asset, cents, self.s.master_key)
                            don_url = f"https://t.me/{self.bot_username}?start={don_param}"
                            d_html, d_mk = self._inline_donate_card(
                                recipient=user.public_label,
                                bio=note_part or user.donate_bio,
                                amt_label=don_amt,
                                asset_code=don_asset,
                                don_url=don_url,
                            )
                            results.append({
                                "type": "article",
                                "id": f"in_don_usd_{don_asset}_{cents}",
                                "title": tr("🎁 دونیت {p0}", p0=don_amt),
                                "description": tr("دریافت حمایت مستقیم برای {p0}", p0=user.public_label),
                                "input_message_content": {"message_text": d_html, "parse_mode": "HTML"},
                                "reply_markup": d_mk,
                                **thumb,
                            })
                else:
                    # Explicit currency vs bare number (e.g. "5" -> offer enabled TON / USDT_TON / TRX)
                    if sym_up == "USDT" or sym_raw == "تتر":
                        candidates = [("USDT_TON", ton_w)]
                    elif sym_up == "TRX" or sym_raw == "ترون":
                        candidates = [("TRX", tron_w)]
                    elif sym_up == "TON" or sym_raw == "تون":
                        candidates = [("TON", ton_w)]
                    else:
                        candidates = [("TON", ton_w), ("USDT_TON", ton_w), ("TRX", tron_w)]

                    first_don: tuple[str, Any, int, str, str | None] | None = None
                    for target_asset, w in candidates:
                        if w is None or target_asset not in self.s.enabled_assets:
                            continue
                        units = parse_amount(raw_num, get_asset(target_asset))
                        lo, hi = self.engine.amount_limits(target_asset)
                        if not lo <= units <= hi:
                            continue
                        amt_label = format_amount(units, target_asset, symbol=True)
                        start_param = sign_quick_payload("qi", w.id, target_asset, units, self.s.master_key)
                        pay_url = f"https://t.me/{self.bot_username}?start={start_param}"
                        usd_hint = await self._safe_usd_hint(units, target_asset)
                        msg_html, markup = self._inline_invoice_card(
                            amt_label=amt_label,
                            recipient=user.public_label,
                            asset_code=target_asset,
                            pay_url=pay_url,
                            title=note_part or None,
                            usd_hint=usd_hint,
                        )
                        results.append({
                            "type": "article",
                            "id": f"in_c_{target_asset}_{units}",
                            "title": f"💳 {amt_label}" + (f" · {note_part}" if note_part else ""),
                            "description": tr("ارسال فاکتور فوری برای {p0}", p0=user.public_label),
                            "input_message_content": {"message_text": msg_html, "parse_mode": "HTML"},
                            "reply_markup": markup,
                            **thumb,
                        })
                        if first_don is None:
                            first_don = (target_asset, w, units, amt_label, usd_hint)

                    # Exact-amount Donate option for the primary matched asset
                    if first_don is not None:
                        d_asset, d_w, d_units, d_amt_lbl, d_usd = first_don
                        don_param = sign_quick_payload("qdi", d_w.id, d_asset, d_units, self.s.master_key)
                        don_url = f"https://t.me/{self.bot_username}?start={don_param}"
                        d_html, d_mk = self._inline_donate_card(
                            recipient=user.public_label,
                            bio=note_part or user.donate_bio,
                            amt_label=d_amt_lbl,
                            asset_code=d_asset,
                            usd_hint=d_usd,
                            don_url=don_url,
                        )
                        results.append({
                            "type": "article",
                            "id": f"in_don_c_{d_asset}_{d_units}",
                            "title": tr("🎁 دونیت {p0}", p0=d_amt_lbl),
                            "description": tr("دریافت حمایت مستقیم برای {p0}", p0=user.public_label),
                            "input_message_content": {"message_text": d_html, "parse_mode": "HTML"},
                            "reply_markup": d_mk,
                            **thumb,
                        })
            except Exception:  # noqa: BLE001
                pass
            await self.api.answer_inline_query(qid, results, cache_time=10, is_personal=True)
            return

        # 2. Empty or text search query -> Donate page (if configured) + matching active saved payment links
        q_low = raw_query.lower()
        if user.donate_slug and (
            not q_low
            or q_low in user.donate_slug.lower()
            or q_low in ("donate", "دونیت", "حمایت")
        ):
            don_url = f"https://t.me/{self.bot_username}?start=d_{user.donate_slug}"
            msg_html, markup = self._inline_donate_card(
                recipient=user.public_label,
                bio=user.donate_bio,
                don_url=don_url,
            )
            results.append({
                "type": "article",
                "id": f"don_{user.donate_slug}",
                "title": tr("🎁 صفحهٔ دونیت من ({p0})", p0=user.donate_slug),
                "description": user.donate_bio or tr("دریافت حمایت مستقیم با TON / USDT"),
                "input_message_content": {"message_text": msg_html, "parse_mode": "HTML"},
                "reply_markup": markup,
                **thumb,
            })

        links = [x for x in await self.store.list_links(user.telegram_id) if x.status == "active"]
        for lk in links:
            if len(results) >= 8:
                break
            is_open_amt = lk.usd_price_cents is None and lk.fixed_amount_nano is None
            amt_txt = (
                f"${lk.usd_price_cents / 100:.2f} ({asset_label(lk.asset)})"
                if lk.usd_price_cents is not None
                else (format_amount(lk.fixed_amount_nano, lk.asset, symbol=True)
                      if lk.fixed_amount_nano is not None else tr("مبلغ دلخواه ({p0})", p0=asset_label(lk.asset)))
            )
            title = (lk.title or "").strip()
            display_title = title or amt_txt
            if q_low and q_low not in display_title.lower() and q_low not in lk.code.lower() and q_low not in lk.asset.lower():
                continue
            pay_url = f"https://t.me/{self.bot_username}?start={lk.code}"
            usd_hint = await self._safe_usd_hint(lk.fixed_amount_nano, lk.asset) if lk.usd_price_cents is None else None
            msg_html, markup = self._inline_invoice_card(
                amt_label=amt_txt,
                recipient=user.public_label,
                asset_code=lk.asset,
                pay_url=pay_url,
                title=title or None,
                usd_hint=usd_hint,
                btn_label=tr("💳 پرداخت") if is_open_amt else None,
            )
            results.append({
                "type": "article",
                "id": f"lk_{lk.id}",
                "title": f"🔗 {display_title}",
                "description": amt_txt,
                "input_message_content": {"message_text": msg_html, "parse_mode": "HTML"},
                "reply_markup": markup,
                **thumb,
            })

        await self.api.answer_inline_query(qid, results, cache_time=10, is_personal=True)


def status_text(status: str) -> str:
    return label(status)
