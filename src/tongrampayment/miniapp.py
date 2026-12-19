"""Telegram Mini App home/dashboard (GET /app) and authenticated Mini App API (/api/app/*).

Security model:
- Every user-specific endpoint verifies Telegram WebApp ``initData`` via HMAC-SHA256 using ``BOT_TOKEN``
  with strict ``auth_date`` expiry enforcement and constant-time digest comparison.
- All reads and mutations are strictly scoped to the verified Telegram user ID.
- API keys are stored AES-256-GCM encrypted (``key_enc``) and decrypted ONLY for their authenticated owner
  via ``GET /api/app/api-keys/{id}/reveal``; hashes and ciphertexts are never exposed.
"""
# ruff: noqa: E501
from __future__ import annotations

import asyncio
import calendar
import hashlib
import hmac
import json
import logging
import time
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl

from aiohttp import web

from .assets import AmountError, NETWORK_ASSETS, format_amount, get_asset, parse_amount
from .bot import texts as T
from .config import Settings
from .i18n import LANGS, RTL, norm, tr_in
from .payments.codes import LINK_RE, TRACKING_RE, new_link_code
from .payments.engine import PaymentEngine, PaymentError
from .payments.states import OPEN, label as status_label
from .security.crypto import CryptoError, SecretBox
from .security.ratelimit import RateLimiter
from .services.prices import usd_value
from .services.qr import qr_svg
from .services.webhooks import WebhookUrlError, validate_webhook_url
from .store.base import DuplicateError, Store
from .store.models import Cursor, PaymentLink, User

log = logging.getLogger(__name__)
INIT_DATA_MAX_AGE = 86_400  # 24 hours
INIT_DATA_MAX_FUTURE_SKEW = 300  # 5 minutes

# Crisp white-and-blue TON crystal SVG emblem (shared across /app, /p/{code}, /o/{tracking})
LOGO_SVG = (
    '<svg class="tgp-logo" viewBox="0 0 64 64" width="32" height="32" fill="none" '
    'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<defs>'
    '<linearGradient id="tgplg" x1="0" y1="0" x2="64" y2="64" gradientUnits="userSpaceOnUse">'
    '<stop offset="0%" stop-color="#38BDF8"/>'
    '<stop offset="50%" stop-color="#0098EA"/>'
    '<stop offset="100%" stop-color="#0055D4"/>'
    '</linearGradient>'
    '<linearGradient id="tgpc1" x1="16" y1="18" x2="32" y2="50" gradientUnits="userSpaceOnUse">'
    '<stop offset="0%" stop-color="#FFFFFF"/>'
    '<stop offset="100%" stop-color="#E0F2FE"/>'
    '</linearGradient>'
    '<linearGradient id="tgpc2" x1="32" y1="18" x2="48" y2="50" gradientUnits="userSpaceOnUse">'
    '<stop offset="0%" stop-color="#F0F9FF"/>'
    '<stop offset="100%" stop-color="#BAE6FD"/>'
    '</linearGradient>'
    '</defs>'
    '<rect x="2" y="2" width="60" height="60" rx="16" fill="url(#tgplg)"/>'
    '<rect x="3" y="3" width="58" height="58" rx="15" stroke="#FFFFFF" stroke-opacity="0.55" stroke-width="1.5"/>'
    '<path d="M18 20H32V48C31.1 48 30.2 47.5 29.7 46.7L15.7 23.8C14.7 22.1 15.9 20 18 20Z" fill="url(#tgpc1)"/>'
    '<path d="M46 20H32V48C32.9 48 33.8 47.5 34.3 46.7L48.3 23.8C49.3 22.1 48.1 20 46 20Z" fill="url(#tgpc2)"/>'
    '<circle cx="47" cy="46" r="9.5" fill="#FFFFFF"/>'
    '<path d="M43 46.2L45.7 48.8L51 43.3" stroke="#0088E8" stroke-width="2.4" stroke-linecap="round" '
    'stroke-linejoin="round"/>'
    '</svg>'
)

_SEC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline' https://telegram.org; "
        "img-src data:; connect-src 'self'; form-action 'self'"
    ),
}


class InitDataError(ValueError):
    """Raised when Telegram WebApp initData fails cryptographic or expiry verification."""


def verify_init_data(init_data: str, bot_token: str, *, max_age: int = INIT_DATA_MAX_AGE,
                     now: float | None = None) -> dict[str, Any]:
    """Verify Telegram WebApp ``initData`` strictly using HMAC-SHA256 with ``bot_token``."""
    raw = (init_data or "").strip()
    if not raw or not bot_token:
        raise InitDataError("missing initData")
    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=False)
    if not pairs:
        raise InitDataError("empty initData")
    data_map: dict[str, str] = {}
    for k, v in pairs:
        if k in data_map:
            raise InitDataError("duplicate field in initData")
        data_map[k] = v
    got_hash = data_map.get("hash", "").strip().lower()
    if len(got_hash) != 64 or any(c not in "0123456789abcdef" for c in got_hash):
        raise InitDataError("malformed hash")
    auth_raw = data_map.get("auth_date", "")
    try:
        auth_date = int(auth_raw)
    except ValueError:
        raise InitDataError("invalid auth_date") from None
    ts_now = time.time() if now is None else now
    if ts_now - auth_date > max_age:
        raise InitDataError("initData expired")
    if auth_date - ts_now > INIT_DATA_MAX_FUTURE_SKEW:
        raise InitDataError("initData auth_date in the future")
    check_str = "\n".join(f"{k}={v}" for k, v in sorted(data_map.items()) if k != "hash")
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected = hmac.new(secret, check_str.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, got_hash):
        raise InitDataError("invalid signature")
    user_raw = data_map.get("user")
    if not user_raw:
        raise InitDataError("missing user")
    try:
        user_obj = json.loads(user_raw)
    except ValueError:
        raise InitDataError("invalid user json") from None
    if not isinstance(user_obj, dict) or not isinstance(user_obj.get("id"), int) or user_obj["id"] <= 0:
        raise InitDataError("invalid user id")
    return user_obj


def _client_ip(request: web.Request) -> str:
    xff = [p.strip() for p in request.headers.get("X-Forwarded-For", "").split(",") if p.strip()]
    return xff[-1] if xff else (request.remote or "unknown")


def _pick_lang(request: web.Request, fallback: str = "fa") -> str:
    q = norm(request.query.get("lang"))
    if q:
        return q
    al = request.headers.get("Accept-Language", "")
    for part in al.split(","):
        code = norm(part.split(";")[0].strip())
        if code:
            return code
    return norm(fallback) or "fa"


def _public_base(settings: Settings) -> str | None:
    return settings.webhook_public_url.rstrip("/") if settings.webhook_public_url else None


def _miniapp_html(lang: str, bot_username: str | None) -> str:
    """Build the liquid-glass Telegram Mini App SPA HTML (calm fluid waves, revenue chart, live markets, Back nav)."""
    direction = "rtl" if lang in RTL else "ltr"
    bot_url = f"https://t.me/{bot_username}" if bot_username else "https://t.me"
    i18n_js = {
        "en": {
            "brand": "Ton Gram", "sub": "Non-custodial Crypto Gateway",
            "t_home": "Home", "t_links": "Links", "t_orders": "Orders", "t_more": "Wallets",
            "welcome": "Welcome", "verified": "Verified", "unverified": "Unverified",
            "rev_30": "30-Day Overview", "rev_7": "7-Day Overview",
            "d7": "7D", "d30": "30D",
            "orders": "Orders", "paid": "Confirmed", "conv": "Conversion",
            "chart_title": "Revenue Trend", "chart_empty": "No confirmed revenue in this period yet",
            "mkt_title": "Live Market", "mkt_all": "Markets", "mkt_gw": "Gateway Assets",
            "mkt_maj": "Major Cryptocurrencies", "mkt_conv": "Quick Converter",
            "mkt_err": "Live prices unavailable right now",
            "create_link": "Create Payment Link", "new_link": "New Link",
            "recent": "Recent Orders", "view_all": "All",
            "no_orders": "No orders yet.", "no_links": "No payment links yet.",
            "no_wallets": "No wallets added yet. Add and verify a wallet in the bot.",
            "asset": "Asset", "wallet": "Destination Wallet", "mode": "Pricing Mode",
            "m_fixed": "Fixed", "m_usd": "USD Price", "m_open": "Open",
            "amount": "Amount", "usd_amt": "Price in USD", "title": "Title (optional)",
            "return_url": "HTTPS Return URL (optional)", "max_uses": "Max Uses (optional)",
            "save_create": "Create Link", "cancel": "Cancel", "close": "Close",
            "copy": "Copy", "copied": "Copied ✓", "qr": "QR", "open_pay": "Pay Page",
            "pause": "Pause", "activate": "Enable", "del": "Delete",
            "active": "Active", "disabled": "Paused",
            "f_all": "All", "f_paid": "Confirmed", "f_open": "Open",
            "cancel_ord": "Cancel", "cancelled": "Order cancelled", "explorer": "Explorer",
            "wallets_sec": "Connected Wallets", "default": "Default",
            "api_sec": "Merchant API Keys", "new_key": "New Key",
            "key_name": "Key Name (optional)", "key_ph": "Main Store", "create_key": "Create Key",
            "key_created": "API key created. Tap the eye icon anytime to view or hide it.",
            "embed_sec": "One-Line Website Checkout", "copy_code": "Copy Snippet",
            "need_tg": "Open this app from the Menu button inside Telegram to access your account.",
            "open_bot": "Open in Telegram", "confirm_del_link": "Delete this payment link?",
            "confirm_cancel_ord": "Cancel this open order?", "confirm_rev_key": "Revoke this API key?",
            "yes": "Confirm", "seats": "Seats", "back": "Back", "paid_lbl": "paid",
        },
        "ru": {
            "brand": "Ton Gram", "sub": "Некастодиальный криптошлюз",
            "t_home": "Главная", "t_links": "Ссылки", "t_orders": "Заказы", "t_more": "Кошельки",
            "welcome": "Добро пожаловать", "verified": "Подтверждён", "unverified": "Не подтверждён",
            "rev_30": "За 30 дней", "rev_7": "За 7 дней",
            "d7": "7Д", "d30": "30Д",
            "orders": "Заказы", "paid": "Оплачено", "conv": "Конверсия",
            "chart_title": "График дохода", "chart_empty": "За этот период пока нет подтверждённого дохода",
            "mkt_title": "Курсы онлайн", "mkt_all": "Рынок", "mkt_gw": "Валюты шлюза",
            "mkt_maj": "Основные криптовалюты", "mkt_conv": "Конвертер",
            "mkt_err": "Курсы временно недоступны",
            "create_link": "Создать ссылку", "new_link": "Создать",
            "recent": "Последние заказы", "view_all": "Все",
            "no_orders": "Заказов пока нет.", "no_links": "Платёжных ссылок пока нет.",
            "no_wallets": "Кошельков пока нет. Добавьте и подтвердите кошелёк в боте.",
            "asset": "Валюта", "wallet": "Кошелёк", "mode": "Тип суммы",
            "m_fixed": "Фикс", "m_usd": "В USD", "m_open": "Свободная",
            "amount": "Сумма", "usd_amt": "Цена в USD", "title": "Название (необяз.)",
            "return_url": "HTTPS URL возврата (необяз.)", "max_uses": "Лимит оплат (необяз.)",
            "save_create": "Создать ссылку", "cancel": "Отмена", "close": "Закрыть",
            "copy": "Копия", "copied": "Скопировано ✓", "qr": "QR", "open_pay": "Оплата",
            "pause": "Пауза", "activate": "Вкл", "del": "Удалить",
            "active": "Активна", "disabled": "Пауза",
            "f_all": "Все", "f_paid": "Оплачено", "f_open": "Открытые",
            "cancel_ord": "Отмена", "cancelled": "Заказ отменён", "explorer": "Обозреватель",
            "wallets_sec": "Подключённые кошельки", "default": "Основной",
            "api_sec": "API-ключи магазина", "new_key": "Новый ключ",
            "key_name": "Название ключа (необяз.)", "key_ph": "Основной магазин", "create_key": "Создать ключ",
            "key_created": "Ключ создан. Нажмите на иконку глаза, чтобы показать или скрыть его.",
            "embed_sec": "Кнопка оплаты для сайта", "copy_code": "Копировать код",
            "need_tg": "Откройте это окно через кнопку меню внутри Telegram.",
            "open_bot": "Открыть в Telegram", "confirm_del_link": "Удалить эту ссылку?",
            "confirm_cancel_ord": "Отменить этот заказ?", "confirm_rev_key": "Отозвать API-ключ?",
            "yes": "Подтвердить", "seats": "Лимит", "back": "Назад", "paid_lbl": "опл.",
        },
        "ar": {
            "brand": "Ton Gram", "sub": "بوابة دفع لامركزية",
            "t_home": "الرئيسية", "t_links": "الروابط", "t_orders": "الطلبات", "t_more": "المحافظ",
            "welcome": "مرحباً", "verified": "موثّق", "unverified": "غير موثّق",
            "rev_30": "أداء ٣٠ يوماً", "rev_7": "أداء ٧ أيام",
            "d7": "٧ أيام", "d30": "٣٠ يوماً",
            "orders": "الطلبات", "paid": "مؤكّد", "conv": "التحويل",
            "chart_title": "مخطط الإيرادات", "chart_empty": "لا توجد إيرادات مؤكدة في هذه الفترة بعد",
            "mkt_title": "الأسعار المباشرة", "mkt_all": "السوق", "mkt_gw": "عملات البوابة",
            "mkt_maj": "العملات الرقمية الرئيسية", "mkt_conv": "محوّل سريع",
            "mkt_err": "تعذّر جلب الأسعار المباشرة حالياً",
            "create_link": "إنشاء رابط دفع", "new_link": "رابط جديد",
            "recent": "أحدث الطلبات", "view_all": "الكل",
            "no_orders": "لا توجد طلبات بعد.", "no_links": "لم تنشئ روابط دفع بعد.",
            "no_wallets": "لا توجد محافظ. أضف محفظتك ووثّقها من البوت.",
            "asset": "العملة", "wallet": "المحفظة المستلمة", "mode": "نوع المبلغ",
            "m_fixed": "مبلغ ثابت", "m_usd": "سعر بالدولار", "m_open": "مبلغ حر",
            "amount": "المبلغ", "usd_amt": "السعر بالدولار (USD)", "title": "العنوان (اختياري)",
            "return_url": "رابط العودة HTTPS (اختياري)", "max_uses": "الحد الأقصى للطلبات (اختياري)",
            "save_create": "إنشاء الرابط", "cancel": "إلغاء", "close": "إغلاق",
            "copy": "نسخ", "copied": "تم النسخ ✓", "qr": "QR", "open_pay": "صفحة الدفع",
            "pause": "إيقاف", "activate": "تفعيل", "del": "حذف",
            "active": "نشط", "disabled": "متوقف",
            "f_all": "الكل", "f_paid": "مؤكّد", "f_open": "مفتوح",
            "cancel_ord": "إلغاء", "cancelled": "تم إلغاء الطلب", "explorer": "المستكشف",
            "wallets_sec": "المحافظ المتصلة", "default": "افتراضي",
            "api_sec": "مفاتيح API للمتجر", "new_key": "مفتاح جديد",
            "key_name": "اسم المفتاح (اختياري)", "key_ph": "المتجر الرئيسي", "create_key": "إنشاء المفتاح",
            "key_created": "تم إنشاء المفتاح. اضغط على أيقونة العين لعرضه أو إخفائه.",
            "embed_sec": "كود الدفع لموقعك", "copy_code": "نسخ الكود",
            "need_tg": "افتح هذه الصفحة من زر القائمة داخل تيليجرام للوصول إلى حسابك.",
            "open_bot": "فتح في تيليجرام", "confirm_del_link": "حذف رابط الدفع هذا؟",
            "confirm_cancel_ord": "إلغاء هذا الطلب المفتوح؟", "confirm_rev_key": "إلغاء مفتاح API؟",
            "yes": "تأكيد", "seats": "السعة", "back": "رجوع", "paid_lbl": "مؤكد",
        },
        "fa": {
            "brand": "Ton Gram", "sub": "درگاه غیرمتمرکز پرداخت",
            "t_home": "خانه", "t_links": "لینک‌ها", "t_orders": "سفارش‌ها", "t_more": "کیف پول",
            "welcome": "خوش آمدید", "verified": "تأییدشده", "unverified": "تأییدنشده",
            "rev_30": "عملکرد ۳۰ روزه", "rev_7": "عملکرد ۷ روزه",
            "d7": "۷ روز", "d30": "۳۰ روز",
            "orders": "سفارش‌ها", "paid": "موفق", "conv": "نرخ تبدیل",
            "chart_title": "نمودار درآمد", "chart_empty": "در این بازه هنوز درآمد تأییدشده‌ای ثبت نشده است",
            "mkt_title": "قیمت لحظه‌ای بازار", "mkt_all": "بازار زنده", "mkt_gw": "ارزهای درگاه",
            "mkt_maj": "ارزهای اصلی بازار", "mkt_conv": "مبدل سریع",
            "mkt_err": "دریافت قیمت لحظه‌ای فعلاً ممکن نشد",
            "create_link": "ساخت لینک پرداخت", "new_link": "لینک جدید",
            "recent": "آخرین سفارش‌ها", "view_all": "همه",
            "no_orders": "هنوز سفارشی ثبت نشده است.", "no_links": "هنوز لینک پرداختی نساخته‌اید.",
            "no_wallets": "هنوز کیف پولی ثبت نکرده‌اید. از ربات کیف پول خود را اضافه و تأیید کنید.",
            "asset": "ارز دریافتی", "wallet": "کیف پول مقصد", "mode": "نوع مبلغ",
            "m_fixed": "مبلغ ثابت", "m_usd": "قیمت دلاری", "m_open": "مبلغ آزاد",
            "amount": "مبلغ", "usd_amt": "مبلغ به دلار (USD)", "title": "عنوان (اختیاری)",
            "return_url": "آدرس بازگشت HTTPS (اختیاری)", "max_uses": "سقف ظرفیت فروش (اختیاری)",
            "save_create": "ایجاد لینک پرداخت", "cancel": "انصراف", "close": "بستن",
            "copy": "کپی", "copied": "کپی شد ✓", "qr": "کد QR", "open_pay": "صفحه پرداخت",
            "pause": "توقف", "activate": "فعال", "del": "حذف",
            "active": "فعال", "disabled": "متوقف",
            "f_all": "همه", "f_paid": "موفق", "f_open": "باز",
            "cancel_ord": "لغو", "cancelled": "سفارش لغو شد", "explorer": "اکسپلورر",
            "wallets_sec": "کیف پول‌های متصل", "default": "پیش‌فرض",
            "api_sec": "کلیدهای API فروشگاه", "new_key": "کلید جدید",
            "key_name": "نام کلید (اختیاری)", "key_ph": "فروشگاه اصلی", "create_key": "ساخت کلید",
            "key_created": "کلید API ساخته شد و هر زمان با آیکون چشم قابل مشاهده است.",
            "embed_sec": "کد پرداخت یک‌خطی برای سایت", "copy_code": "کپی کد",
            "need_tg": "برای مشاهده حساب شخصی، این صفحه را از دکمه منوی داخل ربات تلگرام باز کنید.",
            "open_bot": "باز کردن در تلگرام", "confirm_del_link": "این لینک حذف شود؟",
            "confirm_cancel_ord": "این سفارش باز لغو شود؟", "confirm_rev_key": "این کلید API لغو شود؟",
            "yes": "بله، انجام شود", "seats": "ظرفیت", "back": "بازگشت", "paid_lbl": "موفق",
        },
    }

    return f'''<!DOCTYPE html>
<html lang="{lang}" dir="{direction}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<title>Ton Gram Payment</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
:root{{
  --bg-mesh:
    radial-gradient(120% 80% at 10% -10%, rgba(0,152,234,.40) 0%, rgba(56,189,248,.16) 40%, transparent 68%),
    radial-gradient(100% 90% at 95% 18%, rgba(37,99,235,.26) 0%, rgba(125,211,252,.22) 42%, transparent 72%),
    radial-gradient(110% 80% at 50% 105%, rgba(0,168,255,.30) 0%, rgba(224,242,254,.55) 45%, transparent 78%),
    linear-gradient(160deg,#ffffff 0%,#eaf5ff 48%,#d2eaff 100%);
  --orb1:rgba(0,152,234,.40);--orb2:rgba(56,189,248,.44);--orb3:rgba(255,255,255,.92);--orb4:rgba(37,99,235,.28);
  --wave1:rgba(0,152,234,.11);--wave2:rgba(255,255,255,.45);
  --glass:rgba(255,255,255,.56);--glass-strong:rgba(255,255,255,.78);--glass-in:rgba(255,255,255,.72);
  --glass-bd:rgba(255,255,255,.94);--glass-edge:rgba(0,140,235,.22);
  --spec-top:rgba(255,255,255,.96);--spec-bot:rgba(0,120,225,.12);
  --tx:#081c38;--mu:#446182;--ac:#0084e6;--ac2:#00b0ff;--actx:#ffffff;
  --ok:#059669;--wn:#d97706;--er:#e11d48;
  --sh:0 16px 42px rgba(0,104,214,.14),0 2px 10px rgba(8,28,56,.05),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
  --sh-sm:0 8px 22px rgba(0,104,214,.11),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
}}
html[data-theme="dark"]{{
  --bg-mesh:
    radial-gradient(110% 80% at 10% -10%, rgba(0,168,255,.40) 0%, rgba(0,120,230,.18) 42%, transparent 70%),
    radial-gradient(95% 85% at 95% 22%, rgba(56,189,248,.30) 0%, rgba(30,64,175,.24) 45%, transparent 74%),
    radial-gradient(120% 80% at 40% 108%, rgba(14,165,233,.32) 0%, transparent 72%),
    linear-gradient(160deg,#041022 0%,#081c3a 48%,#0c2a56 100%);
  --orb1:rgba(0,168,255,.32);--orb2:rgba(56,189,248,.26);--orb3:rgba(148,210,255,.15);--orb4:rgba(37,99,235,.30);
  --wave1:rgba(56,189,248,.10);--wave2:rgba(148,210,255,.07);
  --glass:rgba(12,32,64,.52);--glass-strong:rgba(16,42,82,.74);--glass-in:rgba(10,28,56,.64);
  --glass-bd:rgba(165,220,255,.28);--glass-edge:rgba(56,189,248,.30);
  --spec-top:rgba(210,240,255,.26);--spec-bot:rgba(0,0,0,.34);
  --tx:#f2f8ff;--mu:#9dc0e6;--ac:#29b6ff;--ac2:#0098ea;--actx:#ffffff;
  --ok:#10b981;--wn:#fbbf24;--er:#fb7185;
  --sh:0 18px 46px rgba(0,0,0,.42),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
  --sh-sm:0 10px 26px rgba(0,0,0,.32),inset 0 1.5px 0 var(--spec-top);
}}
*{{box-sizing:border-box;-webkit-tap-highlight-color:transparent}}
html,body{{margin:0;padding:0;min-height:100vh;font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--tx);overflow-x:hidden}}
body{{
  background:var(--bg-mesh);
  background-attachment:fixed;
  padding:0 14px calc(98px + env(safe-area-inset-bottom));
}}
/* Calm, organic multi-directional fluid aurora waves (no grid/squares) */
.bg-scene{{position:fixed;inset:0;pointer-events:none;overflow:hidden;z-index:0}}
.orb{{position:absolute;border-radius:50%;filter:blur(62px);will-change:transform}}
.orb.o1{{width:340px;height:340px;top:-110px;left:-90px;background:var(--orb1);animation:waveA 23s ease-in-out infinite}}
.orb.o2{{width:300px;height:300px;top:24%;right:-100px;background:var(--orb2);animation:waveB 29s ease-in-out infinite}}
.orb.o3{{width:280px;height:280px;top:50%;left:-70px;background:var(--orb3);animation:waveC 31s ease-in-out infinite}}
.orb.o4{{width:310px;height:310px;bottom:-100px;right:6%;background:var(--orb4);animation:waveD 37s ease-in-out infinite}}
.bg-waves{{position:absolute;inset:0;width:100%;height:100%;opacity:.95}}
.bg-waves .w1{{fill:var(--wave1);transform-origin:center;animation:ribbon1 22s ease-in-out infinite alternate}}
.bg-waves .w2{{fill:var(--wave2);transform-origin:center;animation:ribbon2 27s ease-in-out infinite alternate}}
@keyframes waveA{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  28%{{transform:translate3d(42px,26px,0) scale(1.08)}}
  61%{{transform:translate3d(-18px,54px,0) scale(.95)}}
  83%{{transform:translate3d(24px,-16px,0) scale(1.04)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
@keyframes waveB{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  33%{{transform:translate3d(-46px,32px,0) scale(1.09)}}
  67%{{transform:translate3d(-16px,-38px,0) scale(.94)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
@keyframes waveC{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  35%{{transform:translate3d(38px,-34px,0) scale(1.1)}}
  72%{{transform:translate3d(52px,24px,0) scale(.96)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
@keyframes waveD{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  40%{{transform:translate3d(-38px,-28px,0) scale(1.07)}}
  75%{{transform:translate3d(26px,-42px,0) scale(.95)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
@keyframes ribbon1{{
  0%{{transform:translate3d(-3%,0,0) scaleY(1)}}
  50%{{transform:translate3d(3%,-14px,0) scaleY(1.06)}}
  100%{{transform:translate3d(-2%,12px,0) scaleY(.96)}}
}}
@keyframes ribbon2{{
  0%{{transform:translate3d(3%,8px,0) scaleY(1)}}
  50%{{transform:translate3d(-3%,-12px,0) scaleY(1.05)}}
  100%{{transform:translate3d(2%,10px,0) scaleY(.97)}}
}}
.shell{{position:relative;z-index:1;max-width:480px;margin:0 auto;padding-top:12px}}
.glass{{
  background:var(--glass);
  backdrop-filter:blur(28px) saturate(195%);
  -webkit-backdrop-filter:blur(28px) saturate(195%);
  border:1px solid var(--glass-bd);
  box-shadow:var(--sh);
}}
.topbar{{
  display:flex;align-items:center;justify-content:space-between;gap:10px;
  padding:10px 13px;border-radius:22px;margin-bottom:14px;position:sticky;top:10px;z-index:35;
}}
.brand-wrap{{display:flex;align-items:center;gap:8px;min-width:0}}
.back-btn{{
  display:none;align-items:center;justify-content:center;width:36px;height:36px;border-radius:13px;
  border:1px solid var(--glass-bd);background:var(--glass-strong);color:var(--tx);cursor:pointer;
  box-shadow:var(--sh-sm);transition:transform .2s cubic-bezier(.34,1.56,.64,1),background .18s;flex-shrink:0;
}}
.back-btn.show{{display:inline-flex}}
.back-btn:active{{transform:scale(.88)}}
html[dir="rtl"] .back-btn svg{{transform:rotate(180deg)}}
.brand{{display:flex;align-items:center;gap:9px;min-width:0}}
.brand-t{{display:flex;flex-direction:column;line-height:1.15;min-width:0}}
.brand-t b{{font-size:.98rem;letter-spacing:-.01em}}
.brand-t span{{font-size:.71rem;color:var(--mu);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.tgp-logo{{width:34px;height:34px;flex-shrink:0;filter:drop-shadow(0 5px 12px rgba(0,136,232,.34))}}
.top-actions{{display:flex;align-items:center;gap:7px;position:relative;flex-shrink:0}}
.icon-btn,.lang-btn{{
  display:inline-flex;align-items:center;gap:5px;border:1px solid var(--glass-bd);
  background:var(--glass-strong);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);
  color:var(--tx);border-radius:13px;padding:7px 10px;font-size:.77rem;font-weight:700;cursor:pointer;
  box-shadow:var(--sh-sm);transition:transform .2s cubic-bezier(.34,1.56,.64,1),box-shadow .18s;
}}
.icon-btn:active,.lang-btn:active{{transform:scale(.91)}}
.lang-menu{{
  position:absolute;top:calc(100% + 9px);inset-inline-end:0;min-width:152px;
  border-radius:18px;padding:6px;display:none;flex-direction:column;gap:3px;z-index:65;
  background:var(--glass-strong);backdrop-filter:blur(30px) saturate(210%);
  -webkit-backdrop-filter:blur(30px) saturate(210%);
  border:1px solid var(--glass-bd);box-shadow:var(--sh);
  transform-origin:top right;
  animation:pop .18s cubic-bezier(.22,1,.36,1);
}}
html[dir="rtl"] .lang-menu{{transform-origin:top left}}
.lang-menu.open{{display:flex}}
.lang-opt{{
  display:flex;align-items:center;justify-content:space-between;border:0;background:transparent;
  color:var(--tx);padding:9px 11px;border-radius:12px;font-size:.84rem;font-weight:700;cursor:pointer;
  text-align:start;transition:background .15s,transform .14s;
}}
.lang-opt:active{{transform:scale(.96)}}
.lang-opt:hover,.lang-opt.on{{background:rgba(0,152,234,.16);color:var(--ac)}}
@keyframes pop{{0%{{opacity:0;transform:translateY(-6px) scale(.95)}}100%{{opacity:1;transform:translateY(0) scale(1)}}}}
/* Instant crisp tab switching — no dim/dark flash */
.view{{display:none}}
.view.on{{display:block;animation:tabGlide .16s cubic-bezier(.22,1,.36,1)}}
@keyframes tabGlide{{0%{{opacity:.94;transform:translateY(4px)}}100%{{opacity:1;transform:translateY(0)}}}}
.card{{border-radius:24px;padding:18px;margin-bottom:13px}}
.hero{{
  background:linear-gradient(135deg,rgba(0,168,255,.88) 0%,rgba(0,118,230,.92) 55%,rgba(0,82,204,.94) 100%);
  backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px);
  color:#fff;border:1px solid rgba(255,255,255,.46);
  box-shadow:0 18px 42px rgba(0,118,230,.32),inset 0 1.5px 0 rgba(255,255,255,.55);
  position:relative;overflow:hidden;
}}
.hero::before{{
  content:"";position:absolute;inset:-40% -20% auto auto;width:230px;height:230px;border-radius:50%;
  background:radial-gradient(circle,rgba(255,255,255,.32),transparent 70%);pointer-events:none;
}}
.hero::after{{
  content:"";position:absolute;inset:auto auto -65px -45px;width:190px;height:190px;border-radius:50%;
  background:radial-gradient(circle,rgba(125,211,252,.28),transparent 72%);pointer-events:none;
}}
.hero-top{{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:12px;position:relative;z-index:1}}
.pill-sw{{
  display:inline-flex;background:rgba(255,255,255,.20);backdrop-filter:blur(12px);
  border:1px solid rgba(255,255,255,.30);border-radius:999px;padding:3px;gap:2px;
}}
.pill-sw button{{
  border:0;background:transparent;color:rgba(255,255,255,.88);padding:5px 11px;
  border-radius:999px;font-size:.74rem;font-weight:800;cursor:pointer;
  transition:all .2s cubic-bezier(.34,1.56,.64,1);
}}
.pill-sw button.on{{background:#fff;color:#0072d6;box-shadow:0 4px 12px rgba(0,0,0,.14)}}
.hero-amt{{font-size:1.68rem;font-weight:800;letter-spacing:-.02em;margin:4px 0 12px;direction:ltr;text-align:start;position:relative;z-index:1}}
.stats-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;position:relative;z-index:1}}
.stat-box{{
  background:rgba(255,255,255,.18);backdrop-filter:blur(14px);border:1px solid rgba(255,255,255,.30);
  border-radius:16px;padding:10px 10px;box-shadow:inset 0 1px 0 rgba(255,255,255,.35);
}}
.stat-box small{{display:block;font-size:.7rem;opacity:.88;margin-bottom:2px}}
.stat-box b{{font-size:1.08rem;font-weight:800}}
/* Revenue Chart Card */
.chart-card{{padding:15px 16px 13px}}
.chart-hd{{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px}}
.chart-hd b{{font-size:.9rem;font-weight:800}}
.chart-readout{{
  font-size:.74rem;font-weight:800;color:var(--ac);background:rgba(0,152,234,.13);
  border:1px solid rgba(0,152,234,.18);padding:4px 10px;border-radius:999px;direction:ltr;
}}
.chart-svg{{width:100%;height:122px;display:block;overflow:visible}}
.chart-pt{{cursor:pointer;transition:r .15s}}
.chart-foot{{display:flex;justify-content:space-between;font-size:.69rem;color:var(--mu);margin-top:4px;direction:ltr}}
/* Live Crypto Market Strip */
.mkt-strip{{display:flex;gap:8px;overflow-x:auto;padding:2px 1px 4px;scrollbar-width:none}}
.mkt-strip::-webkit-scrollbar{{display:none}}
.mkt-tile{{
  flex:0 0 auto;min-width:116px;padding:10px 12px;border-radius:18px;cursor:pointer;
  background:var(--glass-strong);border:1px solid var(--glass-bd);box-shadow:var(--sh-sm);
  transition:transform .18s cubic-bezier(.34,1.56,.64,1);
}}
.mkt-tile:active{{transform:scale(.95)}}
.mkt-top{{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:5px}}
.mkt-sym{{font-size:.82rem;font-weight:900;letter-spacing:.01em}}
.mkt-chg{{font-size:.69rem;font-weight:800;padding:2px 6px;border-radius:999px;direction:ltr}}
.mkt-chg.up{{background:rgba(5,150,105,.15);color:var(--ok)}}
.mkt-chg.dn{{background:rgba(225,29,72,.13);color:var(--er)}}
.mkt-chg.fl{{background:rgba(100,116,139,.14);color:var(--mu)}}
.mkt-px{{font-size:.92rem;font-weight:800;direction:ltr;text-align:start}}
.mkt-row{{
  display:flex;align-items:center;justify-content:space-between;gap:10px;padding:11px 12px;
  border-radius:16px;background:var(--glass-in);border:1px solid var(--glass-bd);margin-bottom:8px;
}}
.mkt-row .l{{display:flex;align-items:center;gap:9px;min-width:0}}
.mkt-badge{{
  width:34px;height:34px;border-radius:11px;display:flex;align-items:center;justify-content:center;
  font-size:.72rem;font-weight:900;background:linear-gradient(135deg,rgba(0,176,255,.22),rgba(0,120,230,.12));
  color:var(--ac);border:1px solid var(--glass-edge);flex-shrink:0;
}}
.mkt-row .r{{text-align:end;direction:ltr}}
.mkt-hl{{font-size:.68rem;color:var(--mu);margin-top:2px}}
.sec-hd{{display:flex;align-items:center;justify-content:space-between;margin:14px 4px 9px}}
.sec-hd h2{{margin:0;font-size:.94rem;font-weight:800}}
.sec-hd button{{
  border:1px solid var(--glass-bd);background:var(--glass-strong);color:var(--ac);
  border-radius:11px;padding:6px 11px;font-size:.78rem;font-weight:800;cursor:pointer;
  box-shadow:var(--sh-sm);transition:transform .18s cubic-bezier(.34,1.56,.64,1);
}}
.sec-hd button:active{{transform:scale(.92)}}
.item{{
  border-radius:20px;padding:13px 14px;margin-bottom:10px;
  display:flex;flex-direction:column;gap:10px;
  transition:transform .18s cubic-bezier(.34,1.56,.64,1),box-shadow .18s;
}}
.item-top{{display:flex;align-items:center;justify-content:space-between;gap:10px}}
.item-l{{display:flex;align-items:center;gap:10px;min-width:0;flex:1}}
.av{{
  width:40px;height:40px;border-radius:14px;display:flex;align-items:center;justify-content:center;flex-shrink:0;
  background:linear-gradient(135deg,rgba(0,168,255,.20),rgba(0,120,230,.12));
  border:1px solid var(--glass-edge);color:var(--ac);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.55);
}}
.av.ok{{background:linear-gradient(135deg,rgba(16,185,129,.22),rgba(5,150,105,.10));border-color:rgba(16,185,129,.28);color:var(--ok)}}
.av.wn{{background:linear-gradient(135deg,rgba(245,158,11,.22),rgba(217,119,6,.10));border-color:rgba(245,158,11,.28);color:var(--wn)}}
.av.er{{background:linear-gradient(135deg,rgba(225,29,72,.20),rgba(225,29,72,.08));border-color:rgba(225,29,72,.26);color:var(--er)}}
.meta{{min-width:0;flex:1}}
.meta b{{display:block;font-size:.92rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.meta small{{display:block;font-size:.75rem;color:var(--mu);margin-top:2px}}
.badge{{
  display:inline-flex;align-items:center;gap:5px;padding:4px 10px;border-radius:999px;
  font-size:.72rem;font-weight:800;background:rgba(0,152,234,.14);color:var(--ac);
  border:1px solid rgba(0,152,234,.18);white-space:nowrap;
}}
.badge.ok{{background:rgba(16,185,129,.15);border-color:rgba(16,185,129,.22);color:var(--ok)}}
.badge.wn{{background:rgba(245,158,11,.15);border-color:rgba(245,158,11,.22);color:var(--wn)}}
.badge.er{{background:rgba(225,29,72,.13);border-color:rgba(225,29,72,.22);color:var(--er)}}
.acts{{display:flex;flex-wrap:wrap;gap:6px}}
.chip{{
  display:inline-flex;align-items:center;gap:5px;padding:7px 11px;border-radius:12px;
  border:1px solid var(--glass-bd);background:var(--glass-strong);
  backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  color:var(--tx);font-size:.76rem;font-weight:700;cursor:pointer;text-decoration:none;
  box-shadow:var(--sh-sm);transition:transform .18s cubic-bezier(.34,1.56,.64,1),background .16s;
}}
.chip:active{{transform:scale(.92)}}
.chip.pri{{
  background:linear-gradient(135deg,var(--ac2),var(--ac));border-color:rgba(255,255,255,.36);color:#fff;
  box-shadow:0 6px 16px rgba(0,136,232,.26),inset 0 1px 0 rgba(255,255,255,.42);
}}
.chip.er{{color:var(--er);border-color:rgba(225,29,72,.24)}}
.filters{{
  display:flex;gap:6px;margin-bottom:12px;padding:5px;border-radius:18px;
  background:var(--glass);backdrop-filter:blur(22px);-webkit-backdrop-filter:blur(22px);
  border:1px solid var(--glass-bd);box-shadow:var(--sh-sm);
}}
.fbtn{{
  flex:1;padding:8px 10px;border-radius:13px;border:0;background:transparent;
  color:var(--mu);font-size:.8rem;font-weight:800;cursor:pointer;
  transition:all .2s cubic-bezier(.34,1.56,.64,1);
}}
.fbtn.on{{
  background:linear-gradient(135deg,var(--ac2),var(--ac));color:#fff;
  box-shadow:0 6px 16px rgba(0,136,232,.28),inset 0 1px 0 rgba(255,255,255,.4);
}}
.btn-main{{
  position:relative;overflow:hidden;
  display:inline-flex;align-items:center;justify-content:center;gap:8px;width:100%;
  border:1px solid rgba(255,255,255,.42);border-radius:17px;padding:13px 16px;
  font-size:.94rem;font-weight:800;cursor:pointer;color:#fff;text-decoration:none;
  background:linear-gradient(135deg,rgba(0,176,255,.94),rgba(0,124,232,.96));
  box-shadow:0 12px 28px rgba(0,124,232,.30),inset 0 1.5px 0 rgba(255,255,255,.52);
  transition:transform .2s cubic-bezier(.34,1.56,.64,1),box-shadow .2s;
}}
.btn-main::after{{
  content:"";position:absolute;top:0;left:-120%;width:60%;height:100%;
  background:linear-gradient(90deg,transparent,rgba(255,255,255,.32),transparent);
  transform:skewX(-22deg);animation:sheen 4.2s ease-in-out infinite;pointer-events:none;
}}
@keyframes sheen{{0%,72%{{left:-120%}}100%{{left:140%}}}}
.btn-main:active{{transform:scale(.96)}}
.btn-sec{{
  display:inline-flex;align-items:center;justify-content:center;gap:7px;width:100%;
  border:1px solid var(--glass-bd);border-radius:15px;padding:11px 14px;font-size:.86rem;
  font-weight:700;cursor:pointer;background:var(--glass-strong);
  backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);
  color:var(--tx);text-decoration:none;box-shadow:var(--sh-sm);
  transition:transform .18s cubic-bezier(.34,1.56,.64,1);
}}
.btn-sec:active{{transform:scale(.96)}}
.empty{{text-align:center;padding:26px 16px;color:var(--mu);font-size:.86rem;line-height:1.6}}
.codebox{{
  font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.78rem;direction:ltr;text-align:left;
  word-break:break-all;background:var(--glass-in);border:1px solid var(--glass-edge);
  border-radius:13px;padding:10px 12px;margin:8px 0;color:var(--tx);
  box-shadow:inset 0 1px 4px rgba(0,80,160,.06);
}}
.key-val{{
  font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.8rem;direction:ltr;text-align:left;
  word-break:break-all;background:var(--glass-in);border:1px solid var(--glass-edge);
  border-radius:12px;padding:9px 11px;color:var(--tx);transition:all .2s;
}}
.eye-btn{{
  display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:11px;
  border:1px solid var(--glass-bd);background:var(--glass-strong);color:var(--ac);cursor:pointer;
  box-shadow:var(--sh-sm);transition:transform .18s cubic-bezier(.34,1.56,.64,1);flex-shrink:0;
}}
.eye-btn:active{{transform:scale(.88)}}
/* Liquid-Glass Floating Dock with Spring Sliding Capsule */
.dock-wrap{{
  position:fixed;bottom:max(12px,env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);
  width:min(452px,calc(100% - 24px));z-index:45;
}}
.dock{{
  position:relative;display:grid;grid-template-columns:repeat(4,1fr);padding:6px;border-radius:26px;
  background:var(--glass-strong);backdrop-filter:blur(32px) saturate(215%);
  -webkit-backdrop-filter:blur(32px) saturate(215%);
  border:1px solid var(--glass-bd);
  box-shadow:0 18px 44px rgba(0,82,184,.22),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
}}
.dock-pill{{
  position:absolute;top:6px;bottom:6px;width:calc(25% - 3px);border-radius:20px;
  background:linear-gradient(135deg,rgba(0,176,255,.26),rgba(0,124,232,.16));
  border:1px solid rgba(0,152,234,.36);
  box-shadow:0 6px 16px rgba(0,136,232,.16),inset 0 1.5px 0 rgba(255,255,255,.72);
  transition:transform .36s cubic-bezier(.34,1.56,.64,1);pointer-events:none;z-index:0;
}}
.dock button{{
  position:relative;z-index:1;border:0;background:transparent;color:var(--mu);
  display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;
  padding:8px 4px;border-radius:20px;font-size:.7rem;font-weight:800;cursor:pointer;
  transition:color .18s,transform .15s;
}}
.dock button:active{{transform:scale(.92)}}
.dock button.on{{color:var(--ac)}}
.dock button svg{{width:20px;height:20px;transition:transform .28s cubic-bezier(.34,1.56,.64,1)}}
.dock button.on svg{{transform:translateY(-2px) scale(1.1)}}
/* Frosted Glass Modal / Sheet */
.modal-bg{{
  position:fixed;inset:0;background:rgba(4,16,34,.42);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);
  display:none;align-items:flex-end;justify-content:center;z-index:85;padding:12px;
}}
.modal-bg.open{{display:flex;animation:bgFade .18s ease}}
@keyframes bgFade{{0%{{opacity:0}}100%{{opacity:1}}}}
.sheet{{
  width:100%;max-width:460px;max-height:88vh;overflow-y:auto;border-radius:28px;padding:22px 20px;
  background:var(--glass-strong);backdrop-filter:blur(34px) saturate(210%);
  -webkit-backdrop-filter:blur(34px) saturate(210%);border:1px solid var(--glass-bd);box-shadow:var(--sh);
  animation:sheetUp .26s cubic-bezier(.22,1,.36,1);
}}
@keyframes sheetUp{{0%{{opacity:0;transform:translateY(28px) scale(.97)}}100%{{opacity:1;transform:translateY(0) scale(1)}}}}
.sheet h3{{margin:0 0 14px;font-size:1.05rem;font-weight:800}}
.fld{{margin-bottom:12px}}
.fld label{{display:block;font-size:.76rem;font-weight:800;color:var(--mu);margin-bottom:5px}}
.fld input,.fld select{{
  width:100%;padding:12px 14px;border-radius:14px;border:1px solid var(--glass-bd);
  background:var(--glass-in);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  color:var(--tx);font-size:.94rem;outline:none;
  box-shadow:inset 0 1.5px 4px rgba(0,80,160,.06),0 2px 8px rgba(0,104,214,.05);
  transition:border-color .18s,box-shadow .18s;
}}
.fld input:focus,.fld select:focus{{
  border-color:var(--ac);box-shadow:0 0 0 3.5px rgba(0,152,234,.20);
}}
.seg{{
  display:flex;gap:5px;padding:4px;border-radius:15px;background:var(--glass-in);
  border:1px solid var(--glass-bd);
}}
.seg button{{
  flex:1;padding:9px 8px;border-radius:11px;border:0;background:transparent;
  color:var(--mu);font-size:.78rem;font-weight:800;cursor:pointer;
  transition:all .2s cubic-bezier(.34,1.56,.64,1);
}}
.seg button.on{{
  background:linear-gradient(135deg,var(--ac2),var(--ac));color:#fff;
  box-shadow:0 5px 14px rgba(0,136,232,.26);
}}
.qr-wrap{{display:flex;justify-content:center;margin:14px 0}}
.qr-wrap svg{{background:#fff;border-radius:18px;padding:12px;max-width:222px;height:auto;box-shadow:0 10px 28px rgba(0,82,184,.18)}}
.toast{{
  position:fixed;top:18px;left:50%;transform:translateX(-50%) translateY(-80px);
  background:rgba(8,28,56,.88);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);
  border:1px solid rgba(255,255,255,.22);color:#fff;padding:10px 18px;border-radius:999px;
  font-size:.82rem;font-weight:700;z-index:120;opacity:0;
  transition:all .26s cubic-bezier(.34,1.56,.64,1);pointer-events:none;
  box-shadow:0 12px 28px rgba(0,0,0,.24);
}}
.toast.show{{transform:translateX(-50%) translateY(0);opacity:1}}
.guest-card{{text-align:center;padding:32px 20px;border-radius:26px;margin-top:24px}}
.guest-card .tgp-logo{{width:66px;height:66px;margin:0 auto 14px}}
.guest-card h1{{margin:0 0 8px;font-size:1.32rem}}
.guest-card p{{margin:0 0 20px;color:var(--mu);font-size:.9rem;line-height:1.6}}
</style>
</head>
<body>
<div class="bg-scene">
  <span class="orb o1"></span><span class="orb o2"></span><span class="orb o3"></span><span class="orb o4"></span>
  <svg class="bg-waves" viewBox="0 0 1440 900" preserveAspectRatio="none" aria-hidden="true">
    <path class="w1" d="M-120,240 C240,120 480,360 860,220 C1180,100 1340,260 1560,180 L1560,960 L-120,960 Z"/>
    <path class="w2" d="M-120,560 C280,440 580,680 960,520 C1220,410 1380,580 1560,480 L1560,960 L-120,960 Z"/>
  </svg>
</div>
<div class="shell">
  <header class="topbar glass">
    <div class="brand-wrap">
      <button class="back-btn" id="back-btn" type="button" aria-label="Back">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>
      </button>
      <div class="brand">
        {LOGO_SVG}
        <div class="brand-t"><b id="b-title">Ton Gram</b><span id="b-sub"></span></div>
      </div>
    </div>
    <div class="top-actions">
      <button class="icon-btn" id="theme-btn" type="button" aria-label="Theme"></button>
      <button class="lang-btn" id="lang-btn" type="button">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>
        </svg>
        <span id="lang-code">EN</span>
        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
          <path d="M6 9l6 6 6-6"/>
        </svg>
      </button>
      <div class="lang-menu" id="lang-menu">
        <button class="lang-opt" data-lang="en"><span>English</span><span>EN</span></button>
        <button class="lang-opt" data-lang="ru"><span>Русский</span><span>RU</span></button>
        <button class="lang-opt" data-lang="ar"><span>العربية</span><span>AR</span></button>
        <button class="lang-opt" data-lang="fa"><span>فارسی</span><span>FA</span></button>
      </div>
    </div>
  </header>

  <main id="app-root">
    <div class="card glass empty" id="loading-box">…</div>
  </main>
</div>

<div class="dock-wrap" id="dock-wrap" style="display:none">
  <nav class="dock" id="dock">
    <span class="dock-pill" id="dock-pill"></span>
    <button data-tab="0" class="on" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/>
        <rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/>
      </svg><span data-i="t_home"></span>
    </button>
    <button data-tab="1" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
        <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
      </svg><span data-i="t_links"></span>
    </button>
    <button data-tab="2" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
        <path d="M14 2v6h6M8 13h8M8 17h5"/>
      </svg><span data-i="t_orders"></span>
    </button>
    <button data-tab="3" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/>
        <path d="M18 12a2 2 0 0 0 0 4h4v-4z"/>
      </svg><span data-i="t_more"></span>
    </button>
  </nav>
</div>

<div class="modal-bg" id="modal-bg"><div class="sheet" id="modal-sheet"></div></div>
<div class="toast" id="toast"></div>

<script>
(function(){{
  var I18N={json.dumps(i18n_js, ensure_ascii=False)};
  var BOT_URL={json.dumps(bot_url)};
  var tg=window.Telegram&&window.Telegram.WebApp;
  if(tg){{tg.ready();tg.expand();}}
  var S={{
    lang:{json.dumps(lang)},
    tab:0,
    days:30,
    orderFilter:"all",
    data:null,
    markets:[],
    revealed:{{}},
    modalOpen:false,
    initData:(tg&&tg.initData)||""
  }};
  var isDark=(tg&&tg.colorScheme==="dark")||(window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches);
  function applyTheme(){{
    document.documentElement.setAttribute("data-theme",isDark?"dark":"light");
    var b=document.getElementById("theme-btn");
    b.innerHTML=isDark
      ?'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>'
      :'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
  }}
  applyTheme();
  document.getElementById("theme-btn").onclick=function(){{isDark=!isDark;haptic("tap");applyTheme();}};

  function t(k){{var d=I18N[S.lang]||I18N.en;return d[k]||I18N.en[k]||k;}}
  function esc(s){{return String(s==null?"":s).replace(/[&<>"']/g,function(c){{return{{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c];}});}}
  function haptic(k){{if(!tg||!tg.HapticFeedback)return;if(k==="ok")tg.HapticFeedback.notificationOccurred("success");else if(k==="sel")tg.HapticFeedback.selectionChanged();else tg.HapticFeedback.impactOccurred("light");}}
  function toast(m){{var el=document.getElementById("toast");el.textContent=m;el.classList.add("show");clearTimeout(el._tm);el._tm=setTimeout(function(){{el.classList.remove("show");}},2000);}}
  function copyText(v){{if(navigator.clipboard)navigator.clipboard.writeText(v);haptic("tap");toast(t("copied"));}}
  function fmtUsd(v){{var n=Number(v||0);return "$"+(n>=1000?n.toLocaleString(undefined,{{maximumFractionDigits:2}}):(n>=1?n.toFixed(2):n.toFixed(4)));}}

  function syncBackButton(){{
    var need=S.modalOpen||S.tab!==0;
    var btn=document.getElementById("back-btn");
    if(btn)btn.classList.toggle("show",S.tab!==0&&!S.modalOpen);
    if(tg&&tg.BackButton){{if(need)tg.BackButton.show();else tg.BackButton.hide();}}
  }}
  function handleBack(){{
    haptic("tap");
    if(S.modalOpen){{closeModal();return;}}
    if(S.tab!==0){{setTab(0);}}
  }}
  document.getElementById("back-btn").onclick=handleBack;
  if(tg&&tg.BackButton){{tg.BackButton.onClick(handleBack);}}

  function openModal(h){{
    S.modalOpen=true;
    document.getElementById("modal-sheet").innerHTML=h;
    document.getElementById("modal-bg").classList.add("open");
    syncBackButton();
  }}
  function closeModal(){{
    S.modalOpen=false;
    document.getElementById("modal-bg").classList.remove("open");
    syncBackButton();
  }}
  document.getElementById("modal-bg").onclick=function(e){{if(e.target===this)closeModal();}};

  function syncLangUI(){{
    var rtl=S.lang==="fa"||S.lang==="ar";
    document.documentElement.lang=S.lang;
    document.documentElement.dir=rtl?"rtl":"ltr";
    document.getElementById("lang-code").textContent=S.lang.toUpperCase();
    document.getElementById("b-title").textContent=t("brand");
    document.getElementById("b-sub").textContent=t("sub");
    document.querySelectorAll("[data-i]").forEach(function(el){{el.textContent=t(el.getAttribute("data-i"));}});
    document.querySelectorAll(".lang-opt").forEach(function(el){{el.classList.toggle("on",el.getAttribute("data-lang")===S.lang);}});
    positionPill();
  }}
  var lbtn=document.getElementById("lang-btn"),lmenu=document.getElementById("lang-menu");
  lbtn.onclick=function(e){{e.stopPropagation();lmenu.classList.toggle("open");haptic("tap");}};
  document.addEventListener("click",function(){{lmenu.classList.remove("open");}});
  lmenu.querySelectorAll(".lang-opt").forEach(function(el){{
    el.onclick=function(){{
      var c=el.getAttribute("data-lang");
      S.lang=c;lmenu.classList.remove("open");haptic("sel");syncLangUI();
      if(S.initData){{api("POST","/api/app/language",{{language:c}}).then(function(){{loadBootstrap();}}).catch(function(){{render();}});}}
      else{{render();}}
    }};
  }});

  function positionPill(){{
    var pill=document.getElementById("dock-pill");if(!pill)return;
    var rtl=document.documentElement.dir==="rtl";
    pill.style.left=rtl?"auto":"6px";
    pill.style.right=rtl?"6px":"auto";
    pill.style.transform="translateX("+(rtl?-S.tab*100:S.tab*100)+"%)";
  }}
  function setTab(i){{
    if(S.tab===i)return;
    S.tab=i;haptic("sel");
    document.querySelectorAll("#dock button").forEach(function(b){{b.classList.toggle("on",Number(b.getAttribute("data-tab"))===i);}});
    document.querySelectorAll(".view").forEach(function(v,idx){{v.classList.toggle("on",idx===i);}});
    positionPill();
    syncBackButton();
  }}
  document.querySelectorAll("#dock button").forEach(function(b){{b.onclick=function(){{setTab(Number(b.getAttribute("data-tab")));}};}});

  async function api(method,path,body){{
    var opts={{method:method,headers:{{"X-Telegram-Init-Data":S.initData,"Accept-Language":S.lang}}}};
    if(body!==undefined){{opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(body);}}
    var r=await fetch(path+(path.indexOf("?")>=0?"&":"?")+"lang="+encodeURIComponent(S.lang),opts);
    var j=await r.json().catch(function(){{return{{error:"network"}};}});
    if(!r.ok)throw new Error(j.detail||j.error||("HTTP "+r.status));
    return j;
  }}

  function stClass(s){{if(s==="confirmed"||s==="overpaid")return"ok";if(s==="expired"||s==="failed"||s==="bounced")return"er";if(s==="underpaid"||s==="manual_review")return"wn";return"";}}
  function svgIcon(name){{
    var m={{
      plus:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
      copy:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
      qr:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zm4 4h3v3h-3z"/></svg>',
      ext:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>',
      arrIn:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12l7 7 7-7"/></svg>',
      arrOut:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>',
      key:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="7.5" cy="15.5" r="5.5"/><path d="M21 2l-9.6 9.6M15.5 7.5l3 3"/></svg>',
      eye:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>',
      eyeOff:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>',
      wallet:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/></svg>',
      link:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>',
      refresh:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M23 4v6h-6"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>'
    }};
    return m[name]||"";
  }}

  function buildChartCard(pts){{
    pts=pts||[];
    var total=pts.reduce(function(a,p){{return a+(Number(p.usd)||0);}},0);
    var maxV=pts.reduce(function(m,p){{return Math.max(m,Number(p.usd)||0);}},0);
    var W=320,H=108,PX=10,PY=12,n=pts.length||7;
    var step=n>1?(W-PX*2)/(n-1):0;
    var coords=[];
    for(var i=0;i<n;i++){{
      var p=pts[i]||{{day:"",usd:0,count:0}};
      var x=PX+i*step;
      var y=maxV>0?(H-PY-(Number(p.usd||0)/maxV)*(H-PY*2)):(H-PY-4);
      coords.push({{x:x,y:y,p:p}});
    }}
    var line="",area="";
    if(coords.length){{
      line="M "+coords[0].x.toFixed(1)+" "+coords[0].y.toFixed(1);
      for(var j=1;j<coords.length;j++){{
        var prev=coords[j-1],cur=coords[j],mx=((prev.x+cur.x)/2).toFixed(1);
        line+=" C "+mx+" "+prev.y.toFixed(1)+", "+mx+" "+cur.y.toFixed(1)+", "+cur.x.toFixed(1)+" "+cur.y.toFixed(1);
      }}
      area=line+" L "+coords[coords.length-1].x.toFixed(1)+" "+(H-4)+" L "+coords[0].x.toFixed(1)+" "+(H-4)+" Z";
    }}
    var dots=coords.map(function(c,idx){{
      var showDot=coords.length<=10||Number(c.p.usd)>0||idx===coords.length-1;
      return '<circle class="chart-pt" data-ci="'+idx+'" cx="'+c.x.toFixed(1)+'" cy="'+c.y.toFixed(1)+'" r="'+(showDot?3.8:2.2)+'" fill="'+(Number(c.p.usd)>0?"#0084e6":"rgba(0,132,230,.35)")+'" stroke="#fff" stroke-width="1.6"/>';
    }}).join("");
    var firstDay=pts.length?pts[0].day:"",midDay=pts.length?pts[Math.floor(pts.length/2)].day:"",lastDay=pts.length?pts[pts.length-1].day:"";
    return '<div class="card glass chart-card">'
      +'<div class="chart-hd"><b>'+esc(t("chart_title"))+'</b><span class="chart-readout" id="chart-readout">'+esc(fmtUsd(total))+'</span></div>'
      +'<svg class="chart-svg" viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none">'
      +'<defs><linearGradient id="cg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#00a8ff" stop-opacity=".36"/><stop offset="100%" stop-color="#0084e6" stop-opacity="0"/></linearGradient></defs>'
      +'<line x1="'+PX+'" y1="'+(H/2)+'" x2="'+(W-PX)+'" y2="'+(H/2)+'" stroke="rgba(0,132,230,.12)" stroke-dasharray="3 4"/>'
      +'<line x1="'+PX+'" y1="'+(H-PY)+'" x2="'+(W-PX)+'" y2="'+(H-PY)+'" stroke="rgba(0,132,230,.14)"/>'
      +'<path d="'+area+'" fill="url(#cg)"/>'
      +'<path d="'+line+'" fill="none" stroke="var(--ac)" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
      +dots+'</svg>'
      +(maxV>0
        ?'<div class="chart-foot"><span>'+esc(firstDay)+'</span><span>'+esc(midDay)+'</span><span>'+esc(lastDay)+'</span></div>'
        :'<div style="text-align:center;font-size:.73rem;color:var(--mu);margin-top:4px">'+esc(t("chart_empty"))+'</div>')
      +'</div>';
  }}

  function buildMarketStrip(){{
    var items=S.markets||[];
    var tiles=items.length?items.map(function(m){{
      var ch=Number(m.change_24h||0),cls=ch>0?"up":(ch<0?"dn":"fl"),sg=ch>0?"+":"";
      return '<div class="mkt-tile" data-open-mkt="1"><div class="mkt-top"><span class="mkt-sym">'+esc(m.symbol)+'</span><span class="mkt-chg '+cls+'">'+sg+ch.toFixed(2)+'%</span></div><div class="mkt-px">'+esc(fmtUsd(m.price))+'</div></div>';
    }}).join(""):'<div style="font-size:.78rem;color:var(--mu);padding:8px 4px">'+esc(t("mkt_err"))+'</div>';
    return '<div class="sec-hd"><h2>'+esc(t("mkt_title"))+'</h2><div style="display:flex;gap:6px"><button type="button" id="mkt-ref" aria-label="Refresh">'+svgIcon("refresh")+'</button><button type="button" id="mkt-all">'+esc(t("mkt_all"))+'</button></div></div>'
      +'<div class="mkt-strip" id="mkt-strip">'+tiles+'</div>';
  }}

  function openMarketsSheet(){{
    var items=S.markets||[];
    function rowHtml(m){{
      var ch=Number(m.change_24h||0),cls=ch>0?"up":(ch<0?"dn":"fl"),sg=ch>0?"+":"";
      var hl=(m.low_24h&&m.high_24h)?('<div class="mkt-hl">L '+esc(fmtUsd(m.low_24h))+' · H '+esc(fmtUsd(m.high_24h))+'</div>'):"";
      return '<div class="mkt-row"><div class="l"><div class="mkt-badge">'+esc(m.symbol)+'</div><div class="meta"><b>'+esc(m.name)+'</b><small>'+esc(m.symbol)+' / USD</small></div></div><div class="r"><b style="font-size:.92rem">'+esc(fmtUsd(m.price))+'</b><div><span class="mkt-chg '+cls+'">'+sg+ch.toFixed(2)+'%</span></div>'+hl+'</div></div>';
    }}
    var gw=items.filter(function(x){{return x.supported;}}).map(rowHtml).join("");
    var mj=items.filter(function(x){{return !x.supported;}}).map(rowHtml).join("");
    var opts=items.map(function(m){{return '<option value="'+esc(m.symbol)+'" data-p="'+Number(m.price||0)+'">'+esc(m.symbol)+' ('+esc(fmtUsd(m.price))+')</option>';}}).join("");
    openModal('<h3>'+esc(t("mkt_title"))+'</h3>'
      +(items.length
        ?'<div class="fld" style="background:var(--glass-in);padding:12px;border-radius:16px;border:1px solid var(--glass-bd)"><label>'+esc(t("mkt_conv"))+'</label><div style="display:flex;gap:8px;align-items:center"><input id="cv-usd" inputmode="decimal" value="100" placeholder="USD" style="width:45%"><select id="cv-sym" style="flex:1">'+opts+'</select></div><div id="cv-out" style="margin-top:8px;font-weight:800;font-size:.9rem;color:var(--ac);direction:ltr"></div></div>'
         +(gw?'<div style="font-size:.76rem;font-weight:800;color:var(--mu);margin:10px 2px 6px">'+esc(t("mkt_gw"))+'</div>'+gw:'')
         +(mj?'<div style="font-size:.76rem;font-weight:800;color:var(--mu);margin:12px 2px 6px">'+esc(t("mkt_maj"))+'</div>'+mj:'')
        :'<div class="empty">'+esc(t("mkt_err"))+'</div>')
      +'<button class="btn-sec" id="mkt-cl" type="button" style="margin-top:10px">'+esc(t("close"))+'</button>');
    document.getElementById("mkt-cl").onclick=closeModal;
    var uIn=document.getElementById("cv-usd"),sIn=document.getElementById("cv-sym"),out=document.getElementById("cv-out");
    function calc(){{
      if(!uIn||!sIn||!out)return;
      var usd=parseFloat(uIn.value)||0,opt=sIn.options[sIn.selectedIndex],px=parseFloat(opt&&opt.getAttribute("data-p"))||0;
      out.textContent=px>0?(usd.toLocaleString()+" USD ≈ "+(usd/px).toFixed(px>100?6:4)+" "+sIn.value):"—";
    }}
    if(uIn&&sIn){{uIn.oninput=calc;sIn.onchange=calc;calc();}}
  }}

  function orderCard(o){{
    var sc=stClass(o.status),dir=o.direction==="in";
    var acts=[];
    if(o.checkout_url)acts.push('<a class="chip pri" href="'+esc(o.checkout_url)+'?lang='+esc(S.lang)+'&from=app">'+svgIcon("ext")+esc(t("open_pay"))+'</a>');
    if(o.explorer_url)acts.push('<a class="chip" href="'+esc(o.explorer_url)+'" target="_blank" rel="noopener">'+svgIcon("ext")+esc(t("explorer"))+'</a>');
    if(o.can_cancel)acts.push('<button class="chip er" data-cancel-ord="'+esc(o.tracking_code)+'" type="button">'+esc(t("cancel_ord"))+'</button>');
    return '<div class="item glass"><div class="item-top"><div class="item-l"><div class="av '+(dir?"ok":"")+'">'+(dir?svgIcon("arrIn"):svgIcon("arrOut"))+'</div><div class="meta"><b>'+esc(o.formatted_amount)+'</b><small>'+esc(o.counterparty||"—")+' · '+esc(o.tracking_code)+'</small></div></div><span class="badge '+sc+'">'+esc(o.status_label)+'</span></div>'+(acts.length?'<div class="acts">'+acts.join("")+'</div>':'')+'</div>';
  }}

  function renderGuest(){{
    document.getElementById("dock-wrap").style.display="none";
    document.getElementById("app-root").innerHTML='<div class="card glass guest-card">{LOGO_SVG}<h1>Ton Gram Payment</h1><p>'+esc(t("need_tg"))+'</p><a class="btn-main" href="'+esc(BOT_URL)+'">'+esc(t("open_bot"))+'</a></div>'+buildMarketStrip();
    bindMarketActions();
    syncBackButton();
  }}

  function render(){{
    if(!S.data){{renderGuest();return;}}
    document.getElementById("dock-wrap").style.display="block";
    var d=S.data,st=S.days===7?d.stats_7d:d.stats_30d,pts=S.days===7?(d.chart_7d||[]):(d.chart_30d||[]);
    var rev=st.by_asset.length?st.by_asset.map(function(x){{return x.formatted;}}).join(" · "):"0 TON";
    var recentHtml=d.orders.slice(0,4).map(orderCard).join("")||'<div class="card glass empty">'+esc(t("no_orders"))+'</div>';

    var v0='<section class="view '+(S.tab===0?"on":"")+'">'
      +'<div class="card hero"><div class="hero-top"><div><small style="opacity:.9">'+esc(t("welcome"))+', '+esc(d.user.display_name||"User")+'</small><div style="font-size:.82rem;font-weight:800;margin-top:2px">'+esc(S.days===7?t("rev_7"):t("rev_30"))+'</div></div>'
      +'<div class="pill-sw"><button type="button" data-days="7" class="'+(S.days===7?"on":"")+'">'+esc(t("d7"))+'</button><button type="button" data-days="30" class="'+(S.days===30?"on":"")+'">'+esc(t("d30"))+'</button></div></div>'
      +'<div class="hero-amt">'+esc(rev)+'</div>'
      +'<div class="stats-grid"><div class="stat-box"><small>'+esc(t("orders"))+'</small><b>'+st.total_orders+'</b></div><div class="stat-box"><small>'+esc(t("paid"))+'</small><b>'+st.paid_orders+'</b></div><div class="stat-box"><small>'+esc(t("conv"))+'</small><b>'+st.conversion_rate+'%</b></div></div></div>'
      +buildChartCard(pts)
      +'<button class="btn-main" id="q-new" type="button" style="margin-bottom:6px">'+svgIcon("plus")+'<span>'+esc(t("create_link"))+'</span></button>'
      +buildMarketStrip()
      +'<div class="sec-hd"><h2>'+esc(t("recent"))+'</h2><button type="button" id="go-all-ord">'+esc(t("view_all"))+'</button></div>'
      +recentHtml+'</section>';

    var linksHtml=d.links.map(function(l){{
      var on=l.status==="active",shareUrl=l.web_url||l.telegram_url||"";
      var cap=l.max_uses?(" · "+t("seats")+" "+l.paid_count+"/"+l.max_uses):"";
      return '<div class="item glass"><div class="item-top"><div class="item-l"><div class="av '+(on?"":"wn")+'">'+svgIcon("link")+'</div><div class="meta"><b>'+esc(l.title||l.amount_display)+'</b><small>'+esc(l.amount_display)+' · '+esc(l.code)+esc(cap)+'</small></div></div><span class="badge '+(on?"ok":"wn")+'">'+esc(on?t("active"):t("disabled"))+'</span></div>'
        +'<div class="acts">'
        +(shareUrl?'<button class="chip pri" data-copy="'+esc(shareUrl)+'" type="button">'+svgIcon("copy")+esc(t("copy"))+'</button>':'')
        +'<button class="chip" data-qr="'+esc(l.code)+'" type="button">'+svgIcon("qr")+esc(t("qr"))+'</button>'
        +(l.web_url?'<a class="chip" href="'+esc(l.web_url)+'?lang='+esc(S.lang)+'&from=app">'+svgIcon("ext")+esc(t("open_pay"))+'</a>':'')
        +'<button class="chip" data-toggle-link="'+l.id+'" type="button">'+esc(on?t("pause"):t("activate"))+'</button>'
        +'<button class="chip er" data-del-link="'+l.id+'" type="button">'+esc(t("del"))+'</button>'
        +'</div></div>';
    }}).join("")||'<div class="card glass empty">'+esc(t("no_links"))+'</div>';

    var v1='<section class="view '+(S.tab===1?"on":"")+'">'
      +'<div class="sec-hd"><h2>'+esc(t("t_links"))+' ('+d.links.length+')</h2><button type="button" id="btn-new-link">+ '+esc(t("new_link"))+'</button></div>'
      +linksHtml+'</section>';

    var filtered=d.orders.filter(function(o){{
      if(S.orderFilter==="paid")return o.status==="confirmed"||o.status==="overpaid";
      if(S.orderFilter==="open")return o.can_cancel||o.status==="submitted"||o.status==="pending_verification";
      return true;
    }});
    var v2='<section class="view '+(S.tab===2?"on":"")+'">'
      +'<div class="filters">'
      +'<button class="fbtn '+(S.orderFilter==="all"?"on":"")+'" data-of="all" type="button">'+esc(t("f_all"))+'</button>'
      +'<button class="fbtn '+(S.orderFilter==="paid"?"on":"")+'" data-of="paid" type="button">'+esc(t("f_paid"))+'</button>'
      +'<button class="fbtn '+(S.orderFilter==="open"?"on":"")+'" data-of="open" type="button">'+esc(t("f_open"))+'</button>'
      +'</div>'
      +(filtered.map(orderCard).join("")||'<div class="card glass empty">'+esc(t("no_orders"))+'</div>')
      +'</section>';

    var wHtml=d.wallets.map(function(w){{
      var ver=w.status==="verified";
      return '<div class="item glass"><div class="item-top"><div class="item-l"><div class="av '+(ver?"ok":"wn")+'">'+svgIcon("wallet")+'</div><div class="meta"><b>'+esc(w.chain.toUpperCase())+(w.is_default?' · '+esc(t("default")):'')+'</b><small style="direction:ltr;text-align:left">'+esc(w.address.slice(0,10)+'…'+w.address.slice(-8))+'</small></div></div><span class="badge '+(ver?"ok":"wn")+'">'+esc(ver?t("verified"):t("unverified"))+'</span></div><div class="acts"><button class="chip" data-copy="'+esc(w.address)+'" type="button">'+svgIcon("copy")+esc(t("copy"))+'</button></div></div>';
    }}).join("")||'<div class="card glass empty">'+esc(t("no_wallets"))+'</div>';

    var kHtml=d.api_keys.map(function(k){{
      var rev=S.revealed[k.id]||null;
      var eyeBtn=k.can_reveal?'<button class="eye-btn" data-eye-key="'+k.id+'" type="button" aria-label="Reveal">'+(rev?svgIcon("eyeOff"):svgIcon("eye"))+'</button>':'';
      var cpBtn=rev?'<button class="chip pri" data-copy="'+esc(rev)+'" type="button">'+svgIcon("copy")+esc(t("copy"))+'</button>':'';
      return '<div class="item glass"><div class="item-top"><div class="item-l"><div class="av">'+svgIcon("key")+'</div><div class="meta"><b>'+esc(k.label||"default")+'</b><small style="direction:ltr;text-align:left">'+esc(k.key_hint)+'</small></div></div><div style="display:flex;gap:6px;align-items:center">'+eyeBtn+'<button class="chip er" data-rev-key="'+k.id+'" type="button">'+esc(t("del"))+'</button></div></div>'
        +(rev?'<div class="key-val">'+esc(rev)+'</div><div class="acts">'+cpBtn+'</div>':'')
        +'</div>';
    }}).join("");
    var base=d.config.public_base||location.origin;
    var firstCode=d.links.length?d.links[0].code:"YOUR_LINK_CODE";
    var snippet='<script src="'+base+'/checkout.js" defer></'+'script>\\n<button data-tgp-link="'+firstCode+'">Pay with TON</button>';

    var v3='<section class="view '+(S.tab===3?"on":"")+'">'
      +'<div class="sec-hd"><h2>'+esc(t("wallets_sec"))+'</h2></div>'+wHtml
      +'<div class="sec-hd"><h2>'+esc(t("api_sec"))+'</h2>'+(d.api_keys.length<5?'<button type="button" id="btn-new-key">+ '+esc(t("new_key"))+'</button>':'')+'</div>'+kHtml
      +'<div class="card glass"><b style="font-size:.88rem">'+esc(t("embed_sec"))+'</b><div class="codebox">'+esc(snippet)+'</div><button class="btn-sec" data-copy="'+esc(snippet)+'" type="button">'+svgIcon("copy")+esc(t("copy_code"))+'</button></div>'
      +'</section>';

    document.getElementById("app-root").innerHTML=v0+v1+v2+v3;
    bindActions(pts);
    syncBackButton();
  }}

  function bindMarketActions(){{
    var ma=document.getElementById("mkt-all"),mr=document.getElementById("mkt-ref");
    if(ma)ma.onclick=function(){{haptic("tap");openMarketsSheet();}};
    if(mr)mr.onclick=function(){{haptic("tap");loadMarkets(true);}};
    document.querySelectorAll("[data-open-mkt]").forEach(function(el){{el.onclick=function(){{haptic("tap");openMarketsSheet();}};}});
  }}

  function bindActions(pts){{
    var r=document.getElementById("app-root");
    r.querySelectorAll("[data-days]").forEach(function(b){{b.onclick=function(){{S.days=Number(b.getAttribute("data-days"));haptic("sel");render();}};}});
    r.querySelectorAll("[data-of]").forEach(function(b){{b.onclick=function(){{S.orderFilter=b.getAttribute("data-of");haptic("sel");render();}};}});
    r.querySelectorAll("[data-copy]").forEach(function(b){{b.onclick=function(){{copyText(b.getAttribute("data-copy"));}};}});
    r.querySelectorAll(".chart-pt").forEach(function(c){{
      var show=function(){{
        var idx=Number(c.getAttribute("data-ci")),p=(pts||[])[idx];
        var rd=document.getElementById("chart-readout");
        if(p&&rd){{haptic("sel");rd.textContent=p.day+" · "+fmtUsd(p.usd)+(p.count?(" · "+p.count+" "+t("paid_lbl")):"");}}
      }};
      c.onclick=show;c.onmouseenter=show;
    }});
    bindMarketActions();
    var qn=document.getElementById("q-new"),bn=document.getElementById("btn-new-link");
    if(qn)qn.onclick=openCreateLink;if(bn)bn.onclick=openCreateLink;
    var ga=document.getElementById("go-all-ord");if(ga)ga.onclick=function(){{setTab(2);}};

    r.querySelectorAll("[data-qr]").forEach(function(b){{
      b.onclick=function(){{
        var code=b.getAttribute("data-qr");haptic("tap");
        api("GET","/api/app/links/"+encodeURIComponent(code)+"/qr").then(function(res){{
          openModal('<h3>'+esc(t("qr"))+' · '+esc(code)+'</h3><div class="qr-wrap">'+res.svg+'</div><div class="codebox">'+esc(res.url)+'</div><div style="display:flex;gap:8px"><button class="btn-main" id="m-cp" type="button">'+esc(t("copy"))+'</button><button class="btn-sec" id="m-cl" type="button">'+esc(t("close"))+'</button></div>');
          document.getElementById("m-cp").onclick=function(){{copyText(res.url);}};
          document.getElementById("m-cl").onclick=closeModal;
        }}).catch(function(e){{toast(e.message);}});
      }};
    }});
    r.querySelectorAll("[data-toggle-link]").forEach(function(b){{
      b.onclick=function(){{
        api("POST","/api/app/links/"+b.getAttribute("data-toggle-link")+"/toggle").then(function(){{haptic("ok");loadBootstrap();}}).catch(function(e){{toast(e.message);}});
      }};
    }});
    r.querySelectorAll("[data-del-link]").forEach(function(b){{
      b.onclick=function(){{
        var id=b.getAttribute("data-del-link");
        confirmSheet(t("confirm_del_link"),function(){{
          api("DELETE","/api/app/links/"+id).then(function(){{haptic("ok");closeModal();loadBootstrap();}}).catch(function(e){{toast(e.message);}});
        }});
      }};
    }});
    r.querySelectorAll("[data-cancel-ord]").forEach(function(b){{
      b.onclick=function(){{
        var trk=b.getAttribute("data-cancel-ord");
        confirmSheet(t("confirm_cancel_ord"),function(){{
          api("POST","/api/app/orders/"+encodeURIComponent(trk)+"/cancel").then(function(){{haptic("ok");toast(t("cancelled"));closeModal();loadBootstrap();}}).catch(function(e){{toast(e.message);}});
        }});
      }};
    }});
    r.querySelectorAll("[data-eye-key]").forEach(function(b){{
      b.onclick=function(){{
        var id=Number(b.getAttribute("data-eye-key"));
        haptic("tap");
        if(S.revealed[id]){{delete S.revealed[id];render();return;}}
        api("GET","/api/app/api-keys/"+id+"/reveal").then(function(res){{
          S.revealed[id]=res.api_key;
          render();
        }}).catch(function(e){{toast(e.message);}});
      }};
    }});
    var nk=document.getElementById("btn-new-key");
    if(nk)nk.onclick=openCreateKey;
    r.querySelectorAll("[data-rev-key]").forEach(function(b){{
      b.onclick=function(){{
        var id=Number(b.getAttribute("data-rev-key"));
        confirmSheet(t("confirm_rev_key"),function(){{
          api("DELETE","/api/app/api-keys/"+id).then(function(){{
            delete S.revealed[id];haptic("ok");closeModal();loadBootstrap();
          }}).catch(function(e){{toast(e.message);}});
        }});
      }};
    }});
  }}

  function openCreateKey(){{
    openModal('<h3>'+esc(t("create_key"))+'</h3>'
      +'<div class="fld"><label>'+esc(t("key_name"))+'</label><input id="ck-lbl" maxlength="40" placeholder="'+esc(t("key_ph"))+'"></div>'
      +'<div style="display:flex;gap:9px;margin-top:14px"><button class="btn-main" id="ck-go" type="button">'+esc(t("create_key"))+'</button><button class="btn-sec" id="ck-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("ck-no").onclick=closeModal;
    document.getElementById("ck-go").onclick=function(){{
      var lbl=(document.getElementById("ck-lbl").value||"").trim()||"default";
      api("POST","/api/app/api-keys",{{label:lbl}}).then(function(res){{
        haptic("ok");S.revealed[res.id]=res.api_key;closeModal();toast(t("key_created"));loadBootstrap();
      }}).catch(function(e){{toast(e.message);}});
    }};
  }}

  function confirmSheet(msg,onOk){{
    openModal('<h3>'+esc(msg)+'</h3><div style="display:flex;gap:9px;margin-top:16px"><button class="btn-main" style="background:linear-gradient(135deg,#f43f5e,#e11d48)" id="c-yes" type="button">'+esc(t("yes"))+'</button><button class="btn-sec" id="c-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("c-yes").onclick=onOk;
    document.getElementById("c-no").onclick=closeModal;
  }}

  function openCreateLink(){{
    var d=S.data;
    var okW=d.wallets.filter(function(w){{return !d.config.require_verified_recipient||w.status==="verified";}});
    if(!okW.length){{toast(t("no_wallets"));setTab(3);return;}}
    var assets=d.config.enabled_assets||["TON"];
    var curAsset=assets[0],curMode="fixed";
    var wOpts=okW.map(function(w){{return '<option value="'+w.id+'">'+esc(w.chain.toUpperCase()+' · '+w.address.slice(0,8)+'…'+w.address.slice(-6))+'</option>';}}).join("");
    openModal('<h3>'+esc(t("create_link"))+'</h3>'
      +'<div class="fld"><label>'+esc(t("wallet"))+'</label><select id="cl-w">'+wOpts+'</select></div>'
      +'<div class="fld"><label>'+esc(t("asset"))+'</label><div class="seg" id="cl-as">'+assets.map(function(a,i){{return '<button type="button" data-a="'+esc(a)+'" class="'+(i===0?"on":"")+'">'+esc(a.replace("_"," "))+'</button>';}}).join("")+'</div></div>'
      +'<div class="fld"><label>'+esc(t("mode"))+'</label><div class="seg" id="cl-md"><button type="button" data-m="fixed" class="on">'+esc(t("m_fixed"))+'</button><button type="button" data-m="usd">'+esc(t("m_usd"))+'</button><button type="button" data-m="open">'+esc(t("m_open"))+'</button></div></div>'
      +'<div class="fld" id="cl-amt-box"><label id="cl-amt-lbl">'+esc(t("amount"))+'</label><input id="cl-amt" inputmode="decimal" placeholder="2.5"></div>'
      +'<div class="fld"><label>'+esc(t("title"))+'</label><input id="cl-title" maxlength="64"></div>'
      +'<div class="fld"><label>'+esc(t("max_uses"))+'</label><input id="cl-cap" inputmode="numeric" placeholder="50"></div>'
      +'<div class="fld"><label>'+esc(t("return_url"))+'</label><input id="cl-ret" type="url" placeholder="https://shop.example.com/thanks"></div>'
      +'<div style="display:flex;gap:9px;margin-top:14px"><button class="btn-main" id="cl-go" type="button">'+esc(t("save_create"))+'</button><button class="btn-sec" id="cl-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("cl-no").onclick=closeModal;
    document.querySelectorAll("#cl-as button").forEach(function(b){{b.onclick=function(){{curAsset=b.getAttribute("data-a");haptic("sel");document.querySelectorAll("#cl-as button").forEach(function(x){{x.classList.toggle("on",x===b);}});}};}});
    document.querySelectorAll("#cl-md button").forEach(function(b){{
      b.onclick=function(){{
        curMode=b.getAttribute("data-m");haptic("sel");
        document.querySelectorAll("#cl-md button").forEach(function(x){{x.classList.toggle("on",x===b);}});
        var box=document.getElementById("cl-amt-box"),lbl=document.getElementById("cl-amt-lbl");
        box.style.display=curMode==="open"?"none":"block";
        lbl.textContent=curMode==="usd"?t("usd_amt"):t("amount");
      }};
    }});
    document.getElementById("cl-go").onclick=function(){{
      var payload={{wallet_id:Number(document.getElementById("cl-w").value),asset:curAsset,title:document.getElementById("cl-title").value.trim()||null}};
      var rawAmt=document.getElementById("cl-amt").value.trim();
      if(curMode==="fixed")payload.amount=rawAmt;
      else if(curMode==="usd")payload.usd_cents=Math.round(parseFloat(rawAmt)*100);
      var cap=document.getElementById("cl-cap").value.trim();if(cap)payload.max_uses=Number(cap);
      var ret=document.getElementById("cl-ret").value.trim();if(ret)payload.return_url=ret;
      api("POST","/api/app/links",payload).then(function(){{haptic("ok");closeModal();setTab(1);loadBootstrap();}}).catch(function(e){{toast(e.message);}});
    }};
  }}

  function loadMarkets(force){{
    fetch("/api/app/markets"+(force?"?force=1":""))
      .then(function(r){{return r.json();}})
      .then(function(j){{
        if(j&&Array.isArray(j.items)){{
          S.markets=j.items;
          var strip=document.getElementById("mkt-strip");
          if(strip){{
            strip.innerHTML=S.markets.map(function(m){{
              var ch=Number(m.change_24h||0),cls=ch>0?"up":(ch<0?"dn":"fl"),sg=ch>0?"+":"";
              return '<div class="mkt-tile" data-open-mkt="1"><div class="mkt-top"><span class="mkt-sym">'+esc(m.symbol)+'</span><span class="mkt-chg '+cls+'">'+sg+ch.toFixed(2)+'%</span></div><div class="mkt-px">'+esc(fmtUsd(m.price))+'</div></div>';
            }}).join("");
            bindMarketActions();
          }}
        }}
      }}).catch(function(){{}});
  }}

  function loadBootstrap(){{
    if(!S.initData){{renderGuest();return;}}
    api("GET","/api/app/bootstrap").then(function(d){{
      S.data=d;
      if(d.user&&d.user.language&&I18N[d.user.language]){{S.lang=d.user.language;syncLangUI();}}
      render();
    }}).catch(function(e){{
      toast(e.message);
      renderGuest();
    }});
  }}

  syncLangUI();
  loadBootstrap();
  loadMarkets(false);
  setInterval(function(){{if(!document.hidden)loadMarkets(false);}},30000);
}})();
</script>
</body>
</html>'''


def attach_miniapp(app: web.Application, *, store: Store, engine: PaymentEngine, settings: Settings,
                   generate_api_key_fn: Any, box: SecretBox | None = None) -> None:
    """Register Mini App home (GET /app) and strictly initData-authenticated /api/app/* endpoints."""
    ip_limiter = RateLimiter(capacity=40, refill_per_second=1.5)
    user_limiter = RateLimiter(capacity=60, refill_per_second=2.0)

    async def _auth_webapp(request: web.Request) -> tuple[User, dict[str, Any]]:
        raw = request.headers.get("X-Telegram-Init-Data", "")
        try:
            tg_user = verify_init_data(raw, settings.bot_token)
        except InitDataError as exc:
            raise web.HTTPUnauthorized(
                text=json.dumps({"error": "unauthorized", "detail": str(exc)}),
                content_type="application/json",
            ) from None
        uid = int(tg_user["id"])
        if not user_limiter.allow(uid):
            raise web.HTTPTooManyRequests(
                text=json.dumps({"error": "rate_limited"}),
                content_type="application/json",
            )
        user = await store.get_user(uid)
        if user is None:
            user = await store.upsert_user(
                uid, tg_user.get("username"), tg_user.get("first_name"), tg_user.get("last_name"))
        if user.status == "blocked":
            raise web.HTTPForbidden(
                text=json.dumps({"error": "blocked"}),
                content_type="application/json",
            )
        return user, tg_user

    async def app_page(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        lang = _pick_lang(request, fallback="en")
        return web.Response(
            text=_miniapp_html(lang, settings.bot_username),
            content_type="text/html",
            charset="utf-8",
            headers=_SEC_HEADERS,
        )

    async def api_bootstrap(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        lang = norm(request.query.get("lang")) or user.language or "en"
        now = time.time()
        ws = await store.list_wallets(user.telegram_id)
        ls = await store.list_links(user.telegram_id)
        orders_raw, _ = await store.page_user_payments(user.telegram_id, 0, 30)
        keys = await store.list_api_keys(user.telegram_id)
        st7 = await store.user_analytics(user.telegram_id, now - 7 * 86400)
        st30 = await store.user_analytics(user.telegram_id, now - 30 * 86400)
        base = _public_base(settings)

        # Build daily USD revenue series for 7D and 30D interactive charts
        g_now = time.gmtime(now)
        today_start = calendar.timegm((g_now.tm_year, g_now.tm_mon, g_now.tm_mday, 0, 0, 0))
        start_30 = today_start - 29 * 86400
        inc_rows = await store.user_income(user.telegram_id, start_30, now + 1)
        buckets: dict[int, list[Any]] = {
            today_start - i * 86400: [Decimal(0), 0] for i in range(29, -1, -1)
        }
        for it in inc_rows:
            ts = it.confirmed_at or it.created_at
            gt = time.gmtime(ts)
            day_k = calendar.timegm((gt.tm_year, gt.tm_mon, gt.tm_mday, 0, 0, 0))
            if day_k not in buckets:
                continue
            got = int(it.received_nano if it.received_nano is not None else it.amount_nano)
            rate = it.usd_rate or ("1" if it.asset in ("USDT_TON", "USDT_TRON") else None)
            val = usd_value(got, it.asset, rate) if rate is not None else None
            if val is not None:
                buckets[day_k][0] += val
            buckets[day_k][1] += 1
        chart_30d = [
            {
                "day": time.strftime("%m-%d", time.gmtime(dk)),
                "usd": float(buckets[dk][0]),
                "count": int(buckets[dk][1]),
            }
            for dk in sorted(buckets)
        ]
        chart_7d = chart_30d[-7:]

        def _fmt_stats(st: dict[str, Any]) -> dict[str, Any]:
            tot = int(st.get("total_orders") or 0)
            paid = int(st.get("paid_orders") or 0)
            by_a = [
                {"asset": code, "units": int(u), "formatted": format_amount(int(u), code, symbol=True)}
                for code, u in sorted((st.get("by_asset") or {}).items())
            ]
            return {
                "total_orders": tot,
                "paid_orders": paid,
                "conversion_rate": round(paid / tot * 100, 1) if tot else 0.0,
                "by_asset": by_a,
            }

        links_out = []
        for lk in ls:
            paid_cnt = await store.count_link_paid(lk.id)
            links_out.append({
                "id": lk.id,
                "code": lk.code,
                "title": lk.title,
                "asset": lk.asset,
                "status": lk.status,
                "amount_display": T.link_amount(lk),
                "fixed_amount_units": lk.fixed_amount_nano,
                "usd_price_cents": lk.usd_price_cents,
                "max_uses": lk.max_uses,
                "paid_count": paid_cnt,
                "return_url": lk.return_url,
                "has_webhook": bool(lk.webhook_url),
                "vip_title": lk.vip_chat_title,
                "vip_duration_days": lk.vip_duration_days,
                "web_url": f"{base}/p/{lk.code}" if base else f"/p/{lk.code}",
                "telegram_url": f"https://t.me/{settings.bot_username}?start={lk.code}" if settings.bot_username else None,
            })

        open_set = {s.value for s in OPEN}
        orders_out = []
        for it in orders_raw:
            outgoing = it.payer_user_id == user.telegram_id
            other = (it.recipient_name_snapshot if outgoing else it.payer_name_snapshot) or "—"
            orders_out.append({
                "tracking_code": it.tracking_code,
                "status": it.status,
                "status_label": tr_in(lang, status_label(it.status)),
                "asset": it.asset,
                "formatted_amount": format_amount(it.amount_nano, it.asset, symbol=True),
                "direction": "out" if outgoing else "in",
                "counterparty": other,
                "created_at": int(it.created_at),
                "expires_at": int(it.expires_at),
                "can_cancel": bool(outgoing and it.status in ("created", "awaiting_payment")),
                "is_open": it.status in open_set,
                "checkout_url": f"/o/{it.tracking_code}" if TRACKING_RE.match(it.tracking_code) else None,
                "explorer_url": T.explorer_url(it, settings),
            })

        return web.json_response({
            "user": {
                "telegram_id": user.telegram_id,
                "display_name": user.display_name or user.tg_name,
                "username": user.username,
                "language": user.language or lang,
                "verified_wallets": sum(1 for w in ws if w.status == "verified"),
            },
            "stats_7d": _fmt_stats(st7),
            "stats_30d": _fmt_stats(st30),
            "chart_7d": chart_7d,
            "chart_30d": chart_30d,
            "wallets": [{
                "id": w.id, "chain": w.chain, "address": w.address_friendly,
                "status": w.status, "is_default": w.is_default, "label": w.label,
            } for w in ws],
            "links": links_out,
            "orders": orders_out,
            "api_keys": [{
                "id": k.id, "label": k.label, "key_hint": k.key_hint,
                "can_reveal": bool(k.key_enc and box is not None),
                "created_at": int(k.created_at), "last_used_at": int(k.last_used_at) if k.last_used_at else None,
            } for k in keys],
            "config": {
                "enabled_assets": list(settings.enabled_assets),
                "bot_username": settings.bot_username,
                "public_base": base,
                "require_verified_recipient": settings.require_verified_recipient,
            },
        })

    async def api_create_link(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        asset_code = str(body.get("asset") or "TON").upper()
        if asset_code not in settings.enabled_assets:
            return web.json_response({"error": "asset_disabled"}, status=400)
        ws = await store.list_wallets(user.telegram_id)
        wid = body.get("wallet_id")
        if wid is not None:
            try:
                wid_int = int(wid)
            except (ValueError, TypeError):
                return web.json_response({"error": "invalid_wallet_id"}, status=400)
            w = next((x for x in ws if x.id == wid_int), None)
        else:
            w = next((x for x in ws if x.status == "verified" and asset_code in NETWORK_ASSETS[x.chain] and x.is_default), None)
            if w is None:
                w = next((x for x in ws if x.status == "verified" and asset_code in NETWORK_ASSETS[x.chain]), None)
        if w is None or (settings.require_verified_recipient and w.status != "verified"):
            return web.json_response({"error": "verified_wallet_required"}, status=400)
        if asset_code not in NETWORK_ASSETS[w.chain]:
            return web.json_response({"error": "wallet_chain_mismatch"}, status=400)
        amount: int | None = None
        usd_cents: int | None = None
        if body.get("usd_cents") is not None:
            try:
                usd_cents = int(body["usd_cents"])
            except (ValueError, TypeError):
                return web.json_response({"error": "invalid_usd_cents"}, status=400)
            if not 100 <= usd_cents <= 100_000_000:
                return web.json_response({"error": "usd_cents_out_of_range"}, status=400)
        elif body.get("amount") is not None and str(body["amount"]).strip() != "":
            try:
                amount = parse_amount(str(body["amount"]), get_asset(asset_code))
            except AmountError:
                return web.json_response({"error": "invalid_amount"}, status=400)
            lo, hi = engine.amount_limits(asset_code)
            if not lo <= amount <= hi:
                return web.json_response({"error": "amount_out_of_range"}, status=400)
        ret_url: str | None = None
        if body.get("return_url"):
            try:
                ret_url = validate_webhook_url(str(body["return_url"]))
            except WebhookUrlError as exc:
                return web.json_response({"error": "invalid_return_url", "detail": str(exc)}, status=400)
        max_uses: int | None = None
        if body.get("max_uses") is not None:
            try:
                max_uses = int(body["max_uses"])
            except (ValueError, TypeError):
                return web.json_response({"error": "invalid_max_uses"}, status=400)
            if not 1 <= max_uses <= 1_000_000:
                return web.json_response({"error": "max_uses_out_of_range"}, status=400)
        code = new_link_code()
        link: PaymentLink | None = None
        for _ in range(5):
            try:
                link = await store.create_link(PaymentLink(
                    0, code, user.telegram_id, w.id, w.address_raw,
                    str(body.get("title") or "")[:64] or None, amount, asset=asset_code,
                    usd_price_cents=usd_cents, return_url=ret_url, max_uses=max_uses))
                break
            except DuplicateError:
                code = new_link_code()
        if link is None:
            return web.json_response({"error": "could_not_create_link"}, status=500)
        if await store.get_cursor(w.address_raw) is None:
            await store.save_cursor(Cursor(w.address_raw, 0, None, min_utime=int(time.time()) - 60))
        await store.audit(user.telegram_id, "miniapp.link.create", "link", str(link.id), {"asset": asset_code})
        base = _public_base(settings)
        return web.json_response({
            "id": link.id,
            "code": link.code,
            "asset": link.asset,
            "web_url": f"{base}/p/{link.code}" if base else f"/p/{link.code}",
            "telegram_url": f"https://t.me/{settings.bot_username}?start={link.code}" if settings.bot_username else None,
        }, status=201)

    async def api_toggle_link(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            lid = int(request.match_info["id"])
        except ValueError:
            return web.json_response({"error": "invalid_id"}, status=400)
        lk = await store.get_link(lid)
        if lk is None or lk.owner_user_id != user.telegram_id or lk.status == "deleted":
            return web.json_response({"error": "not_found"}, status=404)
        new_status = "disabled" if lk.status == "active" else "active"
        if new_status == "active" and settings.require_verified_recipient:
            w = await store.get_wallet(lk.wallet_id)
            if w is None or w.status != "verified" or w.address_raw != lk.recipient_address_raw:
                return web.json_response({"error": "verified_wallet_required"}, status=400)
        await store.set_link_status(lk.id, user.telegram_id, new_status)
        await store.audit(user.telegram_id, f"miniapp.link.{new_status}", "link", str(lk.id))
        return web.json_response({"id": lk.id, "status": new_status})

    async def api_delete_link(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            lid = int(request.match_info["id"])
        except ValueError:
            return web.json_response({"error": "invalid_id"}, status=400)
        lk = await store.get_link(lid)
        if lk is None or lk.owner_user_id != user.telegram_id or lk.status == "deleted":
            return web.json_response({"error": "not_found"}, status=404)
        await store.set_link_status(lk.id, user.telegram_id, "deleted")
        await store.audit(user.telegram_id, "miniapp.link.delete", "link", str(lk.id))
        return web.json_response({"deleted": True})

    async def api_link_qr(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        code = request.match_info.get("code", "")
        if not LINK_RE.match(code):
            return web.json_response({"error": "not_found"}, status=404)
        lk = await store.get_link_by_code(code)
        if lk is None or lk.owner_user_id != user.telegram_id or lk.status == "deleted":
            return web.json_response({"error": "not_found"}, status=404)
        base = _public_base(settings)
        url = (f"{base}/p/{lk.code}" if base
               else (f"https://t.me/{settings.bot_username}?start={lk.code}" if settings.bot_username else f"/p/{lk.code}"))
        return web.json_response({"url": url, "svg": qr_svg(url, scale=5, border=3)})

    async def api_cancel_order(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        tracking = request.match_info.get("tracking", "")
        if not TRACKING_RE.match(tracking):
            return web.json_response({"error": "not_found"}, status=404)
        try:
            it = await engine.cancel_intent(user.telegram_id, tracking)
        except PaymentError as exc:
            return web.json_response({"error": "cannot_cancel", "detail": str(exc)}, status=400)
        return web.json_response({"tracking_code": it.tracking_code, "status": it.status})

    async def api_create_key(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        if len(await store.list_api_keys(user.telegram_id)) >= 5:
            return web.json_response({"error": "max_keys_reached"}, status=400)
        try:
            body = await request.json()
        except ValueError:
            body = {}
        label = str((body or {}).get("label") or "default")[:40]
        raw_key, key_hash, hint = generate_api_key_fn()
        key_enc = box.encrypt(raw_key, f"merchant-api-key:{user.telegram_id}") if box is not None else None
        k = await store.create_api_key(user.telegram_id, label, key_hash, hint, key_enc=key_enc)
        await store.audit(user.telegram_id, "miniapp.api_key.create", "api_key", str(k.id))
        return web.json_response({"id": k.id, "key_hint": hint, "api_key": raw_key}, status=201)

    async def api_reveal_key(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            kid = int(request.match_info["id"])
        except ValueError:
            return web.json_response({"error": "invalid_id"}, status=400)
        k = await store.get_api_key(user.telegram_id, kid)
        if k is None:
            return web.json_response({"error": "not_found"}, status=404)
        if not k.key_enc or box is None:
            return web.json_response({"error": "reveal_unavailable"}, status=400)
        try:
            raw_key = box.decrypt(k.key_enc, f"merchant-api-key:{user.telegram_id}")
        except CryptoError:
            return web.json_response({"error": "reveal_unavailable"}, status=500)
        return web.json_response({"id": k.id, "api_key": raw_key})

    async def api_revoke_key(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            kid = int(request.match_info["id"])
        except ValueError:
            return web.json_response({"error": "invalid_id"}, status=400)
        ok = await store.revoke_api_key(user.telegram_id, kid)
        if not ok:
            return web.json_response({"error": "not_found"}, status=404)
        await store.audit(user.telegram_id, "miniapp.api_key.revoke", "api_key", str(kid))
        return web.json_response({"revoked": True})

    async def api_set_language(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        code = norm(str((body or {}).get("language") or ""))
        if code not in LANGS:
            return web.json_response({"error": "invalid_language"}, status=400)
        await store.set_language(user.telegram_id, code)
        return web.json_response({"language": code})

    async def api_markets(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.json_response({"error": "rate_limited"}, status=429)
        force = request.query.get("force") == "1"
        items: list[dict[str, Any]] = []
        if engine.prices is not None:
            try:
                items = await asyncio.wait_for(engine.prices.market_snapshot(force=force), 2.5)
            except TimeoutError:
                items = []
        return web.json_response({"items": items, "ts": int(time.time())})

    app.router.add_get("/app", app_page)
    app.router.add_get("/app/", app_page)
    app.router.add_get("/api/app/bootstrap", api_bootstrap)
    app.router.add_get("/api/app/markets", api_markets)
    app.router.add_post("/api/app/links", api_create_link)
    app.router.add_post("/api/app/links/{id}/toggle", api_toggle_link)
    app.router.add_delete("/api/app/links/{id}", api_delete_link)
    app.router.add_get("/api/app/links/{code}/qr", api_link_qr)
    app.router.add_post("/api/app/orders/{tracking}/cancel", api_cancel_order)
    app.router.add_post("/api/app/api-keys", api_create_key)
    app.router.add_get("/api/app/api-keys/{id}/reveal", api_reveal_key)
    app.router.add_delete("/api/app/api-keys/{id}", api_revoke_key)
    app.router.add_post("/api/app/language", api_set_language)
