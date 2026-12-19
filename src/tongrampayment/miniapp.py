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
import re
import time
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl

from aiohttp import web

from .assets import AmountError, NETWORK_ASSETS, USDT_TON_MASTER, format_amount, get_asset, parse_amount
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
from .services.swap import (
    JETTON_SEND_TON_NANO,
    STONFI_V1_JETTON_TO_TON_GAS,
    STONFI_V1_TON_TO_JETTON_FWD,
    TON_SEND_FEE_BUFFER_NANO,
    SwapService,
    build_jetton_transfer_tx,
    build_ton_send_links,
    build_ton_transfer_tx,
)
from .services.webhooks import WebhookUrlError, validate_webhook_url
from .store.base import DuplicateError, Store
from .store.models import Cursor, PaymentLink, User
from .ton.address import AddressError, parse_address

log = logging.getLogger(__name__)
INIT_DATA_MAX_AGE = 86_400  # 24 hours
INIT_DATA_MAX_FUTURE_SKEW = 300  # 5 minutes
_DONATE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,31}$")
_PROMO_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,23}$")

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
        "script-src 'unsafe-inline' https://telegram.org https://unpkg.com; "
        "img-src 'self' https: data: blob:; font-src 'self' https: data:; "
        "connect-src 'self' https:; form-action 'self'"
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
            "bal_total": "Wallet Balance", "bal_loading": "Updating balances…", "bal_none": "Verify a wallet in the bot to see live balances",
            "adv_title": "Advanced (Developers & Websites)",
            "adv_note": "For developers and website/shop integrations — regular users don't need this section.",
            "adv_opts": "Advanced website options", "share_bot": "Copy Bot Link",
            "priv_lbl": "Privacy in Receipts", "priv_alias": "Alias Only (Private)", "priv_user": "Alias + @username",
            "pos_btn": "POS Terminal", "pos_title": "POS Payment Keypad", "pos_go": "Show Payment QR",
            "pos_wait": "Waiting for on-chain payment…", "pos_paid": "Payment Confirmed!",
            "send_btn": "Send", "swap_btn": "Swap", "send_title": "Send Crypto (Non-Custodial)",
            "to_addr": "Recipient TON Address", "comment_opt": "Comment (optional)",
            "open_tk": "Open in Tonkeeper", "open_mtw": "Open in MyTonWallet",
            "swap_title": "Instant Swap (TON ↔ USDT)", "swap_est": "Estimated Receive",
            "swap_sf": "Swap on STON.fi", "swap_dd": "Swap on DeDust",
            "swap_note": "100% non-custodial · Signed directly in your own TON wallet · 0% bot fee.",
            "donate_sec": "Public Donate Page", "donate_none": "Create a personal donate page for tips & support",
            "donate_edit": "Setup / Edit", "donate_slug": "Page Handle (slug)", "donate_bio": "Short Bio (optional)",
            "donate_save": "Save Page", "donate_off": "Disable", "donate_web": "Web Page",
            "promos_sec": "Promo / Discount Codes", "new_promo": "New Code", "promo_code": "Code (e.g. SAVE20)",
            "promo_pct": "Discount % (1-95)", "promo_max": "Max Uses (optional)", "promo_days": "Valid Days (optional)",
            "promo_create": "Create Promo", "no_promos": "No active promo codes.", "confirm_del_promo": "Disable this promo code?",
            "receipt": "Receipt", "dl_png": "Download PNG",
            "clear_hist": "Clear", "clear_title": "Clear History",
            "clr_1d": "Today", "clr_7d": "Last 7 Days", "clr_30d": "Last 30 Days",
            "clr_old30": "Older than 30d", "clr_all": "Clear All",
            "cleared_ok": "Cleared from history", "hide_ord": "Hide",
            "confirm_hide_ord": "Hide this order from your history?",
            "tc_connect": "Connect TON Wallet", "tc_disconnect": "Disconnect",
            "tc_send_now": "Send Now (In-App)", "tc_swap_now": "Swap Now (In-App)",
            "tc_signing": "Confirm in your wallet…", "tc_sent": "Transaction sent on-chain ✓",
            "tc_rejected": "Transaction cancelled", "tc_or_ext": "Or open in external app",
            "non_custodial_note": "Your funds always stay in your own personal wallet; swaps execute directly on-chain via STON.fi.",
            "avail_bal": "Available", "max_allowed": "Max allowed", "sending_net": "Net sent",
            "min_recv": "Minimum received (1% slippage)", "pool_fee_lbl": "STON.fi pool fee",
            "bot_fee_lbl": "Bot fee", "gas_res_lbl": "Network gas reserve",
            "gas_refund_hint": "Unused gas is automatically refunded to your wallet.",
            "err_over_max": "Amount exceeds your available balance",
            "err_low_gas": "Not enough free TON for network gas",
            "loading_bal": "Checking balance…", "conn_for_bal": "Connect wallet to see exact balance & MAX",
            "view_tonviewer": "Verify on Tonviewer",
            "info_wallet_t": "Where are my funds stored?",
            "info_wallet_b": [
                "100% of your TON and USDT stays in your own personal wallet (Telegram Wallet, Tonkeeper, or MyTonWallet) on the TON blockchain — never on our server.",
                "Even if this bot goes offline, simply open your wallet app (or restore your 24-word recovery phrase) to access, send, or swap your funds anytime.",
                "You can independently verify your exact balance and history on tonviewer.com using your wallet address."
            ],
            "info_send_t": "How Direct Send Works",
            "info_send_b": [
                "Transfers are signed directly inside your personal wallet via TON Connect 2.0.",
                "Sending TON reserves ~0.015 TON for blockchain fees. Sending USDT attaches 0.05 TON as gas; unused TON is automatically refunded.",
                "Bot fee is 0%. Your private key never leaves your wallet."
            ],
            "info_swap_t": "How Instant Swap (STON.fi) Works",
            "info_swap_b": [
                "Swapped TON or USDT is deposited directly into your own connected wallet on the TON blockchain — never held by this bot.",
                "The STON.fi API only calculates live rates and builds the standard smart-contract message. Execution happens directly between your wallet and STON.fi contracts.",
                "Network gas reserve: ~0.185 TON (TON → USDT) or ~0.20 TON (USDT → TON). Unused gas is refunded automatically. Bot fee: 0%."
            ],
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
            "bal_total": "Баланс кошельков", "bal_loading": "Обновление баланса…", "bal_none": "Подтвердите кошелёк в боте, чтобы видеть баланс",
            "adv_title": "Дополнительно (разработчикам и сайтам)",
            "adv_note": "Для разработчиков и интеграции с сайтами — обычным пользователям этот раздел не нужен.",
            "adv_opts": "Дополнительные настройки сайта", "share_bot": "Ссылка бота",
            "priv_lbl": "Приватность в чеках", "priv_alias": "Только псевдоним (скрыто)", "priv_user": "Псевдоним + @username",
            "pos_btn": "POS-касса", "pos_title": "Терминал оплаты (POS)", "pos_go": "Показать QR оплаты",
            "pos_wait": "Ожидание оплаты в блокчейне…", "pos_paid": "Оплата подтверждена!",
            "send_btn": "Отправить", "swap_btn": "Обмен", "send_title": "Перевод (некастодиальный)",
            "to_addr": "TON-адрес получателя", "comment_opt": "Комментарий (необяз.)",
            "open_tk": "Открыть в Tonkeeper", "open_mtw": "Открыть в MyTonWallet",
            "swap_title": "Обмен (TON ↔ USDT)", "swap_est": "Вы получите (примерно)",
            "swap_sf": "Обменять на STON.fi", "swap_dd": "Обменять на DeDust",
            "swap_note": "100% некастодиально · Подпись в вашем кошельке · 0% комиссия бота.",
            "donate_sec": "Страница донатов", "donate_none": "Создайте личную страницу для чаевых и поддержки",
            "donate_edit": "Настроить", "donate_slug": "Короткий адрес (slug)", "donate_bio": "Описание (необяз.)",
            "donate_save": "Сохранить", "donate_off": "Отключить", "donate_web": "Веб-страница",
            "promos_sec": "Промокоды на скидку", "new_promo": "Новый код", "promo_code": "Код (напр. SAVE20)",
            "promo_pct": "Скидка % (1-95)", "promo_max": "Лимит (необяз.)", "promo_days": "Дней (необяз.)",
            "promo_create": "Создать промокод", "no_promos": "Активных промокодов нет.", "confirm_del_promo": "Отключить этот промокод?",
            "receipt": "Чек", "dl_png": "Скачать PNG",
            "clear_hist": "Очистить", "clear_title": "Очистка истории",
            "clr_1d": "Сегодня", "clr_7d": "За 7 дней", "clr_30d": "За 30 дней",
            "clr_old30": "Старше 30 дн.", "clr_all": "Очистить всё",
            "cleared_ok": "История очищена", "hide_ord": "Скрыть",
            "confirm_hide_ord": "Скрыть этот заказ из вашей истории?",
            "tc_connect": "Подключить TON-кошелёк", "tc_disconnect": "Отключить",
            "tc_send_now": "Отправить прямо здесь", "tc_swap_now": "Обменять прямо здесь",
            "tc_signing": "Подтвердите в кошельке…", "tc_sent": "Транзакция отправлена ✓",
            "tc_rejected": "Транзакция отменена", "tc_or_ext": "Или открыть во внешнем приложении",
            "non_custodial_note": "Средства всегда остаются на вашем личном кошельке; обмен идёт напрямую в блокчейне TON через STON.fi.",
            "avail_bal": "Доступно", "max_allowed": "Макс. доступно", "sending_net": "К отправке",
            "min_recv": "Минимум к получению (1%)", "pool_fee_lbl": "Комиссия пула STON.fi",
            "bot_fee_lbl": "Комиссия бота", "gas_res_lbl": "Резерв газа сети",
            "gas_refund_hint": "Неиспользованный газ автоматически вернётся на кошелёк.",
            "err_over_max": "Сумма превышает доступный баланс",
            "err_low_gas": "Недостаточно свободных TON для газа сети",
            "loading_bal": "Проверка баланса…", "conn_for_bal": "Подключите кошелёк для точного баланса и MAX",
            "view_tonviewer": "Проверить в Tonviewer",
            "info_wallet_t": "Где хранятся мои средства?",
            "info_wallet_b": [
                "100% ваших TON и USDT находятся в вашем личном кошельке (Telegram Wallet, Tonkeeper или MyTonWallet) в блокчейне TON — не на нашем сервере.",
                "Даже если бот перестанет работать, просто откройте приложение кошелька (или восстановите его по 24 словам), чтобы распоряжаться средствами.",
                "Проверить баланс независимо от бота всегда можно на tonviewer.com по вашему адресу."
            ],
            "info_send_t": "Как работает прямой перевод",
            "info_send_b": [
                "Перевод подписывается напрямую в вашем кошельке через TON Connect 2.0.",
                "Для перевода TON нужно ~0.015 TON на комиссию; для USDT прикрепляется 0.05 TON газа (излишек вернётся).",
                "Комиссия бота 0%. Приватные ключи никогда не покидают ваш кошелёк."
            ],
            "info_swap_t": "Как работает обмен через STON.fi",
            "info_swap_b": [
                "Обменянные TON или USDT сразу зачисляются на ваш личный подключённый кошелёк в блокчейне TON.",
                "API STON.fi только рассчитывает курс и формирует стандартную транзакцию. Обмен выполняется напрямую смарт-контрактом STON.fi.",
                "Резерв газа: ~0.185 TON (TON → USDT) или ~0.20 TON (USDT → TON). Излишек газа возвращается автоматически. Комиссия бота: 0%."
            ],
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
            "bal_total": "رصيد المحافظ", "bal_loading": "جارٍ تحديث الأرصدة…", "bal_none": "وثّق محفظة في البوت لعرض الرصيد المباشر",
            "adv_title": "متقدم (للمطورين والمواقع)",
            "adv_note": "مخصص للمطورين وأصحاب المواقع والمتاجر — المستخدم العادي لا يحتاج هذا القسم.",
            "adv_opts": "إعدادات متقدمة للموقع", "share_bot": "نسخ رابط البوت",
            "priv_lbl": "الخصوصية في الإيصالات", "priv_alias": "الاسم المستعار فقط (مخفي)", "priv_user": "الاسم المستعار + المعرّف",
            "pos_btn": "نقطة بيع POS", "pos_title": "صندوق الدفع المباشر (POS)", "pos_go": "إنشاء رمز QR",
            "pos_wait": "بانتظار الدفع على البلوكشين…", "pos_paid": "تم تأكيد الدفع!",
            "send_btn": "إرسال", "swap_btn": "تبديل", "send_title": "إرسال عملات (غير احتجازي)",
            "to_addr": "عنوان TON المستلم", "comment_opt": "ملاحظة (اختياري)",
            "open_tk": "فتح في Tonkeeper", "open_mtw": "فتح في MyTonWallet",
            "swap_title": "تبديل فوري (TON ↔ USDT)", "swap_est": "المبلغ المتوقع",
            "swap_sf": "تبديل عبر STON.fi", "swap_dd": "تبديل عبر DeDust",
            "swap_note": "غير احتجازي ١٠٠٪ · التوقيع يتم في محفظتك مباشرة · عمولة البوت ٠٪.",
            "donate_sec": "صفحة الدعم والتبرع", "donate_none": "أنشئ صفحتك الخاصة لتلقي الدعم المباشر",
            "donate_edit": "إعداد / تعديل", "donate_slug": "المعرّف المختصر", "donate_bio": "نبذة قصيرة (اختياري)",
            "donate_save": "حفظ الصفحة", "donate_off": "تعطيل", "donate_web": "صفحة الويب",
            "promos_sec": "أكواد الخصم", "new_promo": "كود جديد", "promo_code": "الكود (مثل SAVE20)",
            "promo_pct": "نسبة الخصم % (1-95)", "promo_max": "الحد الأقصى (اختياري)", "promo_days": "أيام الصلاحية (اختياري)",
            "promo_create": "إنشاء كود الخصم", "no_promos": "لا توجد أكواد خصم نشطة.", "confirm_del_promo": "تعطيل كود الخصم هذا؟",
            "receipt": "إيصال", "dl_png": "تحميل PNG",
            "clear_hist": "تنظيف", "clear_title": "تنظيف السجل",
            "clr_1d": "اليوم", "clr_7d": "آخر ٧ أيام", "clr_30d": "آخر ٣٠ يوماً",
            "clr_old30": "أقدم من ٣٠ يوماً", "clr_all": "مسح الكل",
            "cleared_ok": "تم التنظيف من السجل", "hide_ord": "إخفاء",
            "confirm_hide_ord": "إخفاء هذا الطلب من سجلك؟",
            "tc_connect": "ربط محفظة TON", "tc_disconnect": "قطع الاتصال",
            "tc_send_now": "إرسال مباشر هنا", "tc_swap_now": "تبديل مباشر هنا",
            "tc_signing": "أكّد المعاملة في محفظتك…", "tc_sent": "تم إرسال المعاملة بنجاح ✓",
            "tc_rejected": "تم إلغاء المعاملة", "tc_or_ext": "أو فتح في تطبيق خارجي",
            "non_custodial_note": "تبقى أموالك دائماً في محفظتك الشخصية؛ التبديل يتم مباشرة على بلوكشين TON عبر عقود STON.fi.",
            "avail_bal": "الرصيد المتاح", "max_allowed": "الحد الأقصى المسموح", "sending_net": "المبلغ المرسل",
            "min_recv": "الحد الأدنى للاستلام (١٪)", "pool_fee_lbl": "رسوم مجمع STON.fi",
            "bot_fee_lbl": "عمولة البوت", "gas_res_lbl": "احتياطي رسوم الشبكة",
            "gas_refund_hint": "الرصيد الزائد من الرسوم يُعاد تلقائياً إلى محفظتك.",
            "err_over_max": "المبلغ يتجاوز رصيدك المتاح",
            "err_low_gas": "رصيد TON الحر غير كافٍ لرسوم الشبكة",
            "loading_bal": "جارٍ فحص الرصيد…", "conn_for_bal": "اربط محفظتك لعرض الرصيد الدقيق و MAX",
            "view_tonviewer": "التحقق عبر Tonviewer",
            "info_wallet_t": "أين تُحفظ أموالك؟",
            "info_wallet_b": [
                "تبقى ١٠٠٪ من عملات TON و USDT داخل محفظتك الشخصية (Telegram Wallet أو Tonkeeper أو MyTonWallet) على بلوكشين TON — ولا تُحفظ أبداً على خوادمنا.",
                "في أي وقت وبمعزل عن هذا البوت، افتح تطبيق محفظتك (أو استرجعها بكلمات الاسترداد الـ ٢٤) للوصول الكامل لأموالك.",
                "يمكنك دائماً التحقق من رصيدك مباشرة على tonviewer.com باستخدام عنوان محفظتك."
            ],
            "info_send_t": "كيف يعمل الإرسال المباشر",
            "info_send_b": [
                "تُوقَّع التحويلات مباشرة من محفظتك الشخصية عبر TON Connect 2.0.",
                "إرسال TON يحتاج ~0.015 TON لرسوم الشبكة، وإرسال USDT يرفق 0.05 TON (والفائض يُعاد تلقائياً).",
                "عمولة البوت 0% ومفاتيحك الخاصة لا تغادر محفظتك أبداً."
            ],
            "info_swap_t": "كيف يعمل التبديل الفوري (STON.fi)",
            "info_swap_b": [
                "تُودَع عملات TON أو USDT المُبدَّلة مباشرة في محفظتك الشخصية على بلوكشين TON.",
                "واجهة STON.fi API تحسب السعر المباشر وتُنشئ رسالة العقد الذكي فقط، بينما يتم التنفيذ بالكامل على البلوكشين.",
                "احتياطي رسوم الشبكة: ~0.185 TON (TON → USDT) أو ~0.20 TON (USDT → TON) ويُعاد الفائض تلقائياً. عمولة البوت: 0%."
            ],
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
            "bal_total": "موجودی کیف پول‌ها", "bal_loading": "در حال دریافت موجودی…", "bal_none": "برای دیدن موجودی زنده، یک کیف پول در ربات تأیید کنید",
            "adv_title": "پیشرفته (ویژهٔ برنامه‌نویسان و سایت‌ها)",
            "adv_note": "مخصوص برنامه‌نویسان، طراحان سایت و صاحبان فروشگاه — کاربران عادی نیازی به این بخش ندارند.",
            "adv_opts": "تنظیمات پیشرفته (ویژهٔ سایت)", "share_bot": "کپی لینک ربات",
            "priv_lbl": "حریم خصوصی در رسیدها", "priv_alias": "فقط نام مستعار (مخفی)", "priv_user": "نام مستعار + نام کاربری",
            "pos_btn": "صندوق فروش", "pos_title": "صندوق فروش حضوری (POS)", "pos_go": "ایجاد QR پرداخت",
            "pos_wait": "در انتظار دریافت وجه روی بلاکچین…", "pos_paid": "پرداخت با موفقیت تأیید شد!",
            "send_btn": "ارسال", "swap_btn": "تبدیل ارز", "send_title": "ارسال مستقیم ارز (غیرمتمرکز)",
            "to_addr": "آدرس کیف پول مقصد (TON)", "comment_opt": "یادداشت / Comment (اختیاری)",
            "open_tk": "ارسال با Tonkeeper", "open_mtw": "ارسال با MyTonWallet",
            "swap_title": "تبدیل فوری (TON ↔ USDT)", "swap_est": "مبلغ تقریبی دریافتی",
            "swap_sf": "تبدیل در STON.fi", "swap_dd": "تبدیل در DeDust",
            "swap_note": "۱۰۰٪ غیرامانی · امضای تراکنش فقط در کیف پول شخصی شما · ۰٪ کارمزد ربات.",
            "donate_sec": "صفحهٔ حمایت و دونیت", "donate_none": "صفحهٔ شخصی خود را برای دریافت حمایت بسازید",
            "donate_edit": "تنظیم / ویرایش", "donate_slug": "شناسهٔ صفحه (انگلیسی)", "donate_bio": "معرفی کوتاه (اختیاری)",
            "donate_save": "ذخیره صفحه", "donate_off": "غیرفعال‌سازی", "donate_web": "صفحه وب",
            "promos_sec": "کدهای تخفیف (Promo)", "new_promo": "کد جدید", "promo_code": "کد تخفیف (مثلاً OFF20)",
            "promo_pct": "درصد تخفیف (۱ تا ۹۵)", "promo_max": "سقف استفاده (اختیاری)", "promo_days": "اعتبار به روز (اختیاری)",
            "promo_create": "ساخت کد تخفیف", "no_promos": "هنوز کد تخفیفی ثبت نشده است.", "confirm_del_promo": "این کد تخفیف غیرفعال شود؟",
            "receipt": "رسید", "dl_png": "دانلود PNG",
            "clear_hist": "پاکسازی", "clear_title": "پاکسازی تاریخچه",
            "clr_1d": "امروز", "clr_7d": "۷ روز اخیر", "clr_30d": "۳۰ روز اخیر",
            "clr_old30": "قدیمی‌تر از ۳۰ روز", "clr_all": "پاکسازی همه",
            "cleared_ok": "از تاریخچه پاک شد", "hide_ord": "حذف",
            "confirm_hide_ord": "این سفارش از تاریخچهٔ شما حذف شود؟",
            "tc_connect": "اتصال کیف پول TON", "tc_disconnect": "قطع اتصال",
            "tc_send_now": "ارسال مستقیم همین‌جا", "tc_swap_now": "تبدیل مستقیم همین‌جا",
            "tc_signing": "تراکنش را در کیف پول تأیید کنید…", "tc_sent": "تراکنش روی شبکه ارسال شد ✓",
            "tc_rejected": "تراکنش لغو شد", "tc_or_ext": "یا باز کردن در اپلیکیشن کیف پول",
            "non_custodial_note": "دارایی شما همیشه در کیف پول شخصی خودتان می‌ماند؛ تبدیل ارز مستقیم روی بلاکچین TON (قرارداد هوشمند STON.fi) انجام می‌شود.",
            "avail_bal": "موجودی فعلی", "max_allowed": "حداکثر مجاز", "sending_net": "مبلغ خالص ارسالی",
            "min_recv": "حداقل تضمین‌شده (۱٪ نوسان)", "pool_fee_lbl": "کارمزد استخر STON.fi",
            "bot_fee_lbl": "کارمزد ربات", "gas_res_lbl": "رزرو گس شبکه TON",
            "gas_refund_hint": "بخش اضافهٔ گس پس از اجرا خودکار به کیف پول شما برمی‌گردد.",
            "err_over_max": "مبلغ واردشده از سقف مجاز موجودی شما بیشتر است",
            "err_low_gas": "موجودی TON آزاد شما برای گس شبکه کافی نیست",
            "loading_bal": "در حال دریافت موجودی دقیق…", "conn_for_bal": "برای دیدن موجودی دقیق و MAX کیف پول را متصل کنید",
            "view_tonviewer": "مشاهده در Tonviewer",
            "info_wallet_t": "دارایی من دقیقاً کجا نگهداری می‌شود؟",
            "info_wallet_b": [
                "۱۰۰٪ دارایی TON و USDT شما همیشه روی بلاکچین TON و داخل کیف پول شخصی خودتان (Telegram Wallet، Tonkeeper یا MyTonWallet) قرار دارد — نه در ربات یا سرور ما.",
                "در هر زمان و کاملاً مستقل از ربات، با باز کردن اپلیکیشن کیف پول خودتان (یا بازیابی با ۲۴ کلمهٔ بازیابی) دسترسی کامل به تمام TON و USDT خود دارید.",
                "با وارد کردن آدرس کیف پولتان در سایت tonviewer.com همیشه می‌توانید موجودی و تراکنش‌ها را مستقیم روی بلاکچین ببینید."
            ],
            "info_send_t": "راهنمای ارسال مستقیم",
            "info_send_b": [
                "ارسال ارز از طریق TON Connect 2.0 و فقط با امضای خود شما در کیف پول شخصی انجام می‌شود.",
                "برای ارسال TON حدود 0.015 TON و برای ارسال USDT مبلغ 0.05 TON به‌عنوان رزرو گس لازم است؛ بخش اضافی گس خودکار برمی‌گردد.",
                "کارمزد ربات ۰٪ است و کلید خصوصی شما هرگز از کیف پولتان خارج نمی‌شود."
            ],
            "info_swap_t": "راهنمای تبدیل ارز (STON.fi)",
            "info_swap_b": [
                "ارز تبدیل‌شده (USDT یا TON) مستقیماً به همان کیف پول شخصی متصل‌شدهٔ خودتان روی بلاکچین TON واریز می‌شود.",
                "API صرافی STON.fi فقط نرخ لحظه‌ای را محاسبه و پیام قرارداد هوشمند را آماده می‌کند؛ تبدیل واقعی ۱۰۰٪ مستقیم روی بلاکچین انجام می‌شود.",
                "رزرو گس شبکه: حدود 0.185 TON (تبدیل TON به USDT) یا 0.20 TON (تبدیل USDT به TON) که بخش اضافی آن خودکار به کیف پولتان برمی‌گردد. کارمزد ربات: ۰٪."
            ],
        },
    }

    return f'''<!DOCTYPE html>
<html lang="{lang}" dir="{direction}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<title>Ton Gram Payment</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<script src="https://unpkg.com/@tonconnect/ui@2.0.9/dist/tonconnect-ui.min.js" defer></script>
<style>
:root{{
  --bg-mesh:linear-gradient(160deg,#ffffff 0%,#edf6ff 52%,#dceeff 100%);
  --aur1:radial-gradient(circle,rgba(0,152,234,.32) 0%,rgba(56,189,248,.12) 42%,transparent 72%);
  --aur2:radial-gradient(circle,rgba(56,189,248,.30) 0%,rgba(186,230,253,.16) 45%,transparent 74%);
  --aur3:radial-gradient(circle,rgba(255,255,255,.95) 0%,rgba(224,242,254,.45) 48%,transparent 75%);
  --aur4:radial-gradient(circle,rgba(37,99,235,.20) 0%,rgba(0,168,255,.10) 44%,transparent 72%);
  --glass:rgba(255,255,255,.78);--glass-strong:rgba(255,255,255,.90);--glass-in:rgba(244,250,255,.86);
  --glass-bd:rgba(255,255,255,.96);--glass-edge:rgba(0,140,235,.22);
  --spec-top:rgba(255,255,255,.98);--spec-bot:rgba(0,120,225,.10);
  --tx:#081c38;--mu:#446182;--ac:#0084e6;--ac2:#00b0ff;--actx:#ffffff;
  --ok:#059669;--wn:#d97706;--er:#e11d48;
  --sh:0 14px 36px rgba(0,104,214,.11),0 2px 8px rgba(8,28,56,.04),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
  --sh-sm:0 6px 18px rgba(0,104,214,.09),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
}}
html[data-theme="dark"]{{
  --bg-mesh:linear-gradient(160deg,#041022 0%,#081c3a 52%,#0c2a56 100%);
  --aur1:radial-gradient(circle,rgba(0,168,255,.32) 0%,rgba(0,120,230,.12) 44%,transparent 72%);
  --aur2:radial-gradient(circle,rgba(56,189,248,.24) 0%,rgba(30,64,175,.12) 45%,transparent 74%);
  --aur3:radial-gradient(circle,rgba(148,210,255,.14) 0%,rgba(56,189,248,.06) 46%,transparent 74%);
  --aur4:radial-gradient(circle,rgba(37,99,235,.26) 0%,rgba(14,165,233,.10) 44%,transparent 72%);
  --glass:rgba(14,35,68,.76);--glass-strong:rgba(18,44,86,.88);--glass-in:rgba(10,28,56,.82);
  --glass-bd:rgba(165,220,255,.26);--glass-edge:rgba(56,189,248,.28);
  --spec-top:rgba(210,240,255,.22);--spec-bot:rgba(0,0,0,.32);
  --tx:#f2f8ff;--mu:#9dc0e6;--ac:#29b6ff;--ac2:#0098ea;--actx:#ffffff;
  --ok:#10b981;--wn:#fbbf24;--er:#fb7185;
  --sh:0 16px 40px rgba(0,0,0,.38),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
  --sh-sm:0 8px 22px rgba(0,0,0,.28),inset 0 1.5px 0 var(--spec-top);
}}
*{{box-sizing:border-box;-webkit-tap-highlight-color:transparent}}
html,body{{margin:0;padding:0;min-height:100vh;font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--tx);overflow-x:hidden}}
body{{
  background:var(--bg-mesh);
  background-attachment:fixed;
  padding:0 14px calc(98px + env(safe-area-inset-bottom));
}}
/* Edgeless Gemini-style luminous ambient aurora (zero hard edges, ultra-slow organic drift) */
.bg-scene{{position:fixed;inset:0;pointer-events:none;overflow:hidden;z-index:0}}
.aur{{position:absolute;border-radius:50%;filter:blur(105px);will-change:transform}}
.aur.a1{{width:520px;height:520px;top:-190px;left:-170px;background:var(--aur1);animation:aurA 38s ease-in-out infinite}}
.aur.a2{{width:480px;height:480px;top:14%;right:-180px;background:var(--aur2);animation:aurB 44s ease-in-out infinite}}
.aur.a3{{width:460px;height:460px;top:46%;left:-160px;background:var(--aur3);animation:aurC 48s ease-in-out infinite}}
.aur.a4{{width:520px;height:520px;bottom:-200px;right:-110px;background:var(--aur4);animation:aurD 52s ease-in-out infinite}}
@keyframes aurA{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  33%{{transform:translate3d(58px,36px,0) scale(1.10)}}
  66%{{transform:translate3d(-24px,64px,0) scale(.94)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
@keyframes aurB{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  35%{{transform:translate3d(-62px,42px,0) scale(1.08)}}
  70%{{transform:translate3d(-18px,-46px,0) scale(.93)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
@keyframes aurC{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  40%{{transform:translate3d(52px,-38px,0) scale(1.12)}}
  75%{{transform:translate3d(66px,30px,0) scale(.95)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
@keyframes aurD{{
  0%{{transform:translate3d(0,0,0) scale(1)}}
  38%{{transform:translate3d(-50px,-34px,0) scale(1.08)}}
  72%{{transform:translate3d(34px,-54px,0) scale(.94)}}
  100%{{transform:translate3d(0,0,0) scale(1)}}
}}
.shell{{position:relative;z-index:1;max-width:480px;margin:0 auto;padding-top:12px}}
.glass{{
  background:var(--glass);
  backdrop-filter:blur(20px) saturate(180%);
  -webkit-backdrop-filter:blur(20px) saturate(180%);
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
  background:var(--glass-strong);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  color:var(--tx);border-radius:13px;padding:7px 10px;font-size:.77rem;font-weight:700;cursor:pointer;
  box-shadow:var(--sh-sm);transition:transform .2s cubic-bezier(.34,1.56,.64,1),box-shadow .18s;
}}
.icon-btn:active,.lang-btn:active{{transform:scale(.91)}}
.lang-menu{{
  position:absolute;top:calc(100% + 9px);inset-inline-end:0;min-width:152px;
  border-radius:18px;padding:6px;display:none;flex-direction:column;gap:3px;z-index:65;
  background:var(--glass-strong);backdrop-filter:blur(24px) saturate(190%);
  -webkit-backdrop-filter:blur(24px) saturate(190%);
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
/* Zero-flash instant tab views: no opacity/transform animation that could drop backdrop-filter on WebViews */
.view{{display:none}}
.view.on{{display:block}}
/* Shimmer skeleton while initial bootstrap loads */
.sk{{border-radius:22px;padding:18px;margin-bottom:13px;overflow:hidden;position:relative}}
.sk-line{{height:14px;border-radius:999px;background:rgba(0,132,230,.12);margin-bottom:10px;position:relative;overflow:hidden}}
.sk-line::after{{content:"";position:absolute;inset:0;background:linear-gradient(90deg,transparent,rgba(255,255,255,.55),transparent);transform:translateX(-100%);animation:skm 1.3s infinite}}
@keyframes skm{{100%{{transform:translateX(100%)}}}}
.card{{border-radius:24px;padding:18px;margin-bottom:13px}}
.hero{{
  background:linear-gradient(135deg,rgba(0,168,255,.92) 0%,rgba(0,118,230,.95) 55%,rgba(0,82,204,.97) 100%);
  color:#fff;border:1px solid rgba(255,255,255,.46);
  box-shadow:0 18px 42px rgba(0,118,230,.30),inset 0 1.5px 0 rgba(255,255,255,.55);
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
.hero-top{{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;position:relative;z-index:1}}
.hero-bal-pill{{
  display:inline-flex;align-items:center;gap:6px;padding:5px 11px;border-radius:999px;margin-bottom:8px;
  background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.32);font-size:.76rem;font-weight:800;
  cursor:pointer;position:relative;z-index:1;
}}
.pill-sw{{
  display:inline-flex;background:rgba(255,255,255,.20);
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
  background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.30);
  border-radius:16px;padding:10px 10px;box-shadow:inset 0 1px 0 rgba(255,255,255,.35);
}}
.stat-box small{{display:block;font-size:.7rem;opacity:.88;margin-bottom:2px}}
.stat-box b{{font-size:1.08rem;font-weight:800}}
/* Balance Card & Badges */
.bal-card{{padding:16px 18px;margin-bottom:13px}}
.bal-hd{{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px}}
.bal-hd small{{font-size:.78rem;font-weight:800;color:var(--mu)}}
.bal-total{{font-size:1.62rem;font-weight:900;letter-spacing:-.02em;color:var(--tx);direction:ltr;text-align:start}}
.bal-chips{{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}}
.bal-chip{{
  display:inline-flex;align-items:center;gap:5px;padding:5px 10px;border-radius:11px;
  background:var(--glass-in);border:1px solid var(--glass-edge);font-size:.76rem;font-weight:800;direction:ltr;
}}
/* Advanced Collapsible Section */
.adv-toggle{{
  width:100%;display:flex;align-items:center;justify-content:space-between;gap:10px;
  padding:14px 16px;border-radius:20px;border:1px solid var(--glass-bd);background:var(--glass);
  color:var(--tx);cursor:pointer;text-align:start;box-shadow:var(--sh-sm);margin-top:12px;
  transition:transform .16s;
}}
.adv-toggle:active{{transform:scale(.98)}}
.adv-toggle .at-l{{display:flex;align-items:center;gap:10px;min-width:0}}
.adv-toggle b{{display:block;font-size:.88rem;font-weight:800}}
.adv-toggle small{{display:block;font-size:.72rem;color:var(--mu);margin-top:2px;line-height:1.45}}
.adv-chev{{transition:transform .2s;flex-shrink:0;color:var(--mu)}}
.adv-toggle.open .adv-chev{{transform:rotate(180deg)}}
.adv-body{{display:none;margin-top:10px}}
.adv-body.open{{display:block}}
.adv-note{{
  font-size:.76rem;color:var(--mu);line-height:1.55;padding:10px 12px;border-radius:14px;
  background:var(--glass-in);border:1px solid var(--glass-edge);margin-bottom:10px;
}}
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
  background:var(--glass);border:1px solid var(--glass-bd);box-shadow:var(--sh-sm);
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
  background:var(--glass-strong);backdrop-filter:blur(26px) saturate(200%);
  -webkit-backdrop-filter:blur(26px) saturate(200%);
  border:1px solid var(--glass-bd);
  box-shadow:0 16px 40px rgba(0,82,184,.20),inset 0 1.5px 0 var(--spec-top),inset 0 -1px 0 var(--spec-bot);
}}
.dock-pill{{
  position:absolute;top:6px;bottom:6px;width:calc(25% - 3px);border-radius:20px;
  background:linear-gradient(135deg,rgba(0,176,255,.26),rgba(0,124,232,.16));
  border:1px solid rgba(0,152,234,.36);
  box-shadow:0 6px 16px rgba(0,136,232,.16),inset 0 1.5px 0 rgba(255,255,255,.72);
  transition:transform .32s cubic-bezier(.34,1.56,.64,1);pointer-events:none;z-index:0;
}}
.dock button{{
  position:relative;z-index:1;border:0;background:transparent;color:var(--mu);
  display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;
  padding:8px 4px;border-radius:20px;font-size:.7rem;font-weight:800;cursor:pointer;
  transition:color .18s,transform .15s;
}}
.dock button:active{{transform:scale(.92)}}
.dock button.on{{color:var(--ac)}}
.dock button svg{{width:20px;height:20px;transition:transform .26s cubic-bezier(.34,1.56,.64,1)}}
.dock button.on svg{{transform:translateY(-2px) scale(1.08)}}
/* Frosted Glass Modal / Sheet */
.modal-bg{{
  position:fixed;inset:0;background:rgba(4,16,34,.42);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
  display:none;align-items:flex-end;justify-content:center;z-index:85;padding:12px;
}}
.modal-bg.open{{display:flex;animation:bgFade .16s ease}}
@keyframes bgFade{{0%{{opacity:0}}100%{{opacity:1}}}}
.sheet{{
  width:100%;max-width:460px;max-height:88vh;overflow-y:auto;border-radius:28px;padding:22px 20px;
  background:var(--glass-strong);backdrop-filter:blur(28px) saturate(200%);
  -webkit-backdrop-filter:blur(28px) saturate(200%);border:1px solid var(--glass-bd);box-shadow:var(--sh);
  animation:sheetUp .24s cubic-bezier(.22,1,.36,1);
}}
@keyframes sheetUp{{0%{{opacity:0;transform:translateY(24px) scale(.98)}}100%{{opacity:1;transform:translateY(0) scale(1)}}}}
.sheet h3{{margin:0 0 14px;font-size:1.05rem;font-weight:800}}
.fld{{margin-bottom:12px}}
.fld label{{display:block;font-size:.76rem;font-weight:800;color:var(--mu);margin-bottom:5px}}
.fld input,.fld select{{
  width:100%;padding:12px 14px;border-radius:14px;border:1px solid var(--glass-bd);
  background:var(--glass-in);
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
  background:rgba(8,28,56,.88);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  border:1px solid rgba(255,255,255,.22);color:#fff;padding:10px 18px;border-radius:999px;
  font-size:.82rem;font-weight:700;z-index:120;opacity:0;
  transition:all .24s cubic-bezier(.34,1.56,.64,1);pointer-events:none;
  box-shadow:0 12px 28px rgba(0,0,0,.24);
}}
.toast.show{{transform:translateX(-50%) translateY(0);opacity:1}}
.guest-card{{text-align:center;padding:32px 20px;border-radius:26px;margin-top:24px}}
.guest-card .tgp-logo{{width:66px;height:66px;margin:0 auto 14px}}
.guest-card h1{{margin:0 0 8px;font-size:1.32rem}}
.guest-card p{{margin:0 0 20px;color:var(--mu);font-size:.9rem;line-height:1.6}}
/* Phase 2: Quick Action Grid, POS Keypad, Swap Quote Box, Receipt Preview */
.act-row{{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-bottom:8px}}
.pos-disp{{
  text-align:center;font-size:2.05rem;font-weight:900;letter-spacing:-.02em;padding:14px 12px;
  border-radius:18px;background:var(--glass-in);border:1px solid var(--glass-edge);margin-bottom:12px;
  direction:ltr;min-height:66px;display:flex;align-items:center;justify-content:center;gap:8px;
}}
.pos-disp small{{font-size:.95rem;font-weight:800;color:var(--ac)}}
.keypad{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:12px;direction:ltr}}
.kbtn{{
  padding:14px 0;border-radius:16px;border:1px solid var(--glass-bd);background:var(--glass-strong);
  color:var(--tx);font-size:1.18rem;font-weight:800;cursor:pointer;box-shadow:var(--sh-sm);
  transition:transform .14s cubic-bezier(.34,1.56,.64,1);
}}
.kbtn:active{{transform:scale(.92)}}
.swap-box{{
  padding:13px 14px;border-radius:16px;background:var(--glass-in);border:1px solid var(--glass-edge);
  margin:10px 0 12px;display:flex;justify-content:space-between;align-items:center;gap:10px;
}}
.swap-box b{{font-size:1.15rem;color:var(--ac);direction:ltr}}
.rcpt-img{{width:100%;border-radius:18px;border:1px solid var(--glass-edge);box-shadow:var(--sh-sm);display:block;margin:10px 0 14px;background:#fff}}
.modal-hd{{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:14px}}
.modal-hd h3{{margin:0}}
.info-btn{{
  display:inline-flex;align-items:center;justify-content:center;width:25px;height:25px;border-radius:999px;
  border:1px solid var(--glass-edge);background:var(--glass-in);color:var(--ac);font-size:.78rem;
  font-weight:900;font-family:ui-serif,Georgia,serif;cursor:pointer;flex-shrink:0;box-shadow:var(--sh-sm);
  transition:transform .16s cubic-bezier(.34,1.56,.64,1);
}}
.info-btn:active{{transform:scale(.88)}}
.bal-bar{{
  display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:.76rem;color:var(--mu);
  padding:8px 11px;border-radius:13px;background:var(--glass-in);border:1px solid var(--glass-edge);margin-bottom:10px;
}}
.bal-bar b{{color:var(--tx);direction:ltr}}
.pct-row{{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:7px}}
.pct-btn{{
  padding:6px 4px;border-radius:10px;border:1px solid var(--glass-edge);background:var(--glass-strong);
  color:var(--ac);font-size:.73rem;font-weight:800;cursor:pointer;transition:transform .14s;
}}
.pct-btn:active{{transform:scale(.92)}}
.bd-box{{
  padding:11px 13px;border-radius:15px;background:var(--glass-in);border:1px solid var(--glass-edge);
  margin:10px 0;display:flex;flex-direction:column;gap:6px;font-size:.77rem;
}}
.bd-row{{display:flex;justify-content:space-between;align-items:center;gap:8px;color:var(--mu)}}
.bd-row b{{color:var(--tx);direction:ltr;font-weight:800}}
.bd-row.hi b{{color:var(--ac);font-size:.86rem}}
.bd-row.ok b{{color:var(--ok)}}
.warn-box{{
  padding:9px 12px;border-radius:13px;background:rgba(225,29,72,.10);border:1px solid rgba(225,29,72,.30);
  color:var(--er);font-size:.76rem;font-weight:700;line-height:1.5;margin:8px 0;display:none;
}}
.info-list{{margin:0 0 14px;padding-inline-start:18px;display:flex;flex-direction:column;gap:9px;font-size:.84rem;line-height:1.65;color:var(--tx)}}
</style>
</head>
<body>
<div class="bg-scene" aria-hidden="true">
  <span class="aur a1"></span><span class="aur a2"></span><span class="aur a3"></span><span class="aur a4"></span>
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
    <div class="glass sk" id="loading-box">
      <div class="sk-line" style="width:45%;height:16px"></div>
      <div class="sk-line" style="width:72%;height:28px;margin-bottom:16px"></div>
      <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px">
        <div class="sk-line" style="height:46px;border-radius:14px;margin:0"></div>
        <div class="sk-line" style="height:46px;border-radius:14px;margin:0"></div>
        <div class="sk-line" style="height:46px;border-radius:14px;margin:0"></div>
      </div>
    </div>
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
    balances:null,
    balLoading:false,
    advOpen:false,
    markets:[],
    revealed:{{}},
    modalOpen:false,
    tcAddr:null,
    initData:(tg&&tg.initData)||""
  }};
  var tcUI=null;
  function initTonConnect(){{
    if(tcUI||!window.TON_CONNECT_UI||!window.TON_CONNECT_UI.TonConnectUI)return;
    try{{
      var cfg={{manifestUrl:location.origin+"/tonconnect-manifest.json"}};
      if(BOT_URL&&BOT_URL.indexOf("https://t.me/")===0&&BOT_URL.length>14){{
        cfg.actionsConfiguration={{twaReturnUrl:BOT_URL}};
      }}
      tcUI=new window.TON_CONNECT_UI.TonConnectUI(cfg);
      tcUI.onStatusChange(function(w){{
        S.tcAddr=(w&&w.account&&w.account.address)||null;
        if(S.data&&!S.modalOpen)render();
      }});
      if(tcUI.wallet&&tcUI.wallet.account){{S.tcAddr=tcUI.wallet.account.address;}}
    }}catch(_e){{tcUI=null;}}
  }}
  window.addEventListener("load",initTonConnect);
  function shortAddr(a){{if(!a)return"";return a.length>16?(a.slice(0,6)+"…"+a.slice(-4)):a;}}
  function toggleTonConnect(){{
    initTonConnect();
    if(!tcUI){{toast("TON Connect loading…");return;}}
    haptic("tap");
    if(S.tcAddr){{tcUI.disconnect().catch(function(){{}});}}
    else{{tcUI.openModal().catch(function(){{}});}}
  }}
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
  function toast(m){{var el=document.getElementById("toast");el.textContent=m;el.classList.add("show");clearTimeout(el._tm);el._tm=setTimeout(function(){{el.classList.remove("show");}},2400);}}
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
    if(S.posTimer){{clearInterval(S.posTimer);S.posTimer=null;}}
    S.modalOpen=true;
    document.getElementById("modal-sheet").innerHTML=h;
    document.getElementById("modal-bg").classList.add("open");
    syncBackButton();
  }}
  function closeModal(){{
    if(S.posTimer){{clearInterval(S.posTimer);S.posTimer=null;}}
    S.modalOpen=false;
    document.getElementById("modal-bg").classList.remove("open");
    syncBackButton();
  }}
  function openExternal(url){{
    if(!url)return;
    if(tg&&typeof tg.openLink==="function"){{tg.openLink(url);}}
    else{{window.open(url,"_blank","noopener");}}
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
    var opts={{method:method,cache:"no-store",headers:{{"X-Telegram-Init-Data":S.initData,"Accept-Language":S.lang}}}};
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
      refresh:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M23 4v6h-6"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>',
      gear:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
      chev:'<svg class="adv-chev" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 9l6 6 6-6"/></svg>',
      shield:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
      pos:'<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="4" y="2" width="16" height="20" rx="2"/><line x1="8" y1="6" x2="16" y2="6"/><line x1="8" y1="11" x2="8.01" y2="11"/><line x1="12" y1="11" x2="12.01" y2="11"/><line x1="16" y1="11" x2="16.01" y2="11"/><line x1="8" y1="15" x2="8.01" y2="15"/><line x1="12" y1="15" x2="12.01" y2="15"/><line x1="16" y1="15" x2="16.01" y2="15"/></svg>',
      swap:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>',
      send:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>',
      gift:'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="20 12 20 22 4 22 4 12"/><rect x="2" y="7" width="20" height="5"/><line x1="12" y1="22" x2="12" y2="7"/><path d="M12 7H7.5a2.5 2.5 0 0 1 0-5C11 2 12 7 12 7z"/><path d="M12 7h4.5a2.5 2.5 0 0 0 0-5C13 2 12 7 12 7z"/></svg>',
      tag:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>',
      rcpt:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1-2-1z"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>',
      trash:'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>'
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

  function orderCard(o,allowHide){{
    var sc=stClass(o.status),dir=o.direction==="in";
    var acts=[];
    if(o.checkout_url&&o.is_open)acts.push('<a class="chip pri" href="'+esc(o.checkout_url)+'?lang='+esc(S.lang)+'&from=app">'+svgIcon("ext")+esc(t("open_pay"))+'</a>');
    if(o.status==="confirmed"||o.status==="overpaid")acts.push('<button class="chip pri" data-rcpt="'+esc(o.tracking_code)+'" type="button">'+svgIcon("rcpt")+esc(t("receipt"))+'</button>');
    if(o.explorer_url)acts.push('<a class="chip" href="'+esc(o.explorer_url)+'" target="_blank" rel="noopener">'+svgIcon("ext")+esc(t("explorer"))+'</a>');
    if(o.can_cancel)acts.push('<button class="chip er" data-cancel-ord="'+esc(o.tracking_code)+'" type="button">'+esc(t("cancel_ord"))+'</button>');
    if(allowHide&&!o.is_open)acts.push('<button class="chip" data-hide-ord="'+esc(o.tracking_code)+'" type="button">'+svgIcon("trash")+esc(t("hide_ord"))+'</button>');
    return '<div class="item glass"><div class="item-top"><div class="item-l"><div class="av '+(dir?"ok":"")+'">'+(dir?svgIcon("arrIn"):svgIcon("arrOut"))+'</div><div class="meta"><b>'+esc(o.formatted_amount)+'</b><small>'+esc(o.counterparty||"—")+' · '+esc(o.tracking_code)+'</small></div></div><span class="badge '+sc+'">'+esc(o.status_label)+'</span></div>'+(acts.length?'<div class="acts">'+acts.join("")+'</div>':'')+'</div>';
  }}

  function buildBalanceCard(d){{
    var hasVer=d.wallets.some(function(w){{return w.status==="verified";}});
    var infoBtn='<button type="button" class="info-btn" id="bal-info" aria-label="Info">i</button>';
    var tcBtn='<button type="button" class="chip '+(S.tcAddr?"ok":"pri")+'" id="btn-tc" style="font-size:.73rem;padding:5px 10px">'
      +(S.tcAddr?('🟢 '+esc(shortAddr(S.tcAddr))):('💎 '+esc(t("tc_connect"))))+'</button>';
    var actBtns='<div class="act-row" style="margin-top:12px;margin-bottom:0">'
      +'<button class="btn-sec" id="btn-send" type="button" style="padding:10px 12px">'+svgIcon("send")+'<span>'+esc(t("send_btn"))+'</span></button>'
      +'<button class="btn-main" id="btn-swap" type="button" style="padding:10px 12px">'+svgIcon("swap")+'<span>'+esc(t("swap_btn"))+'</span></button>'
      +'</div>'
      +'<div style="font-size:.71rem;color:var(--mu);line-height:1.5;margin-top:10px">'+esc(t("non_custodial_note"))+'</div>';
    if(!hasVer){{
      return '<div class="card glass bal-card"><div class="bal-hd"><div style="display:flex;align-items:center;gap:6px"><small>'+esc(t("bal_total"))+'</small>'+infoBtn+'</div>'+tcBtn+'</div><div style="font-size:.82rem;color:var(--mu)">'+esc(t("bal_none"))+'</div>'+actBtns+'</div>';
    }}
    var b=S.balances;
    var totTxt=b?(b.total_usd!=null?fmtUsd(b.total_usd):"—"):(S.balLoading?t("bal_loading"):"—");
    var chips="";
    if(b&&b.totals&&b.totals.length){{
      chips='<div class="bal-chips">'+b.totals.map(function(x){{return '<span class="bal-chip">'+esc(x.formatted)+(x.usd!=null?' · '+esc(fmtUsd(x.usd)):'')+'</span>';}}).join("")+'</div>';
    }}
    return '<div class="card glass bal-card"><div class="bal-hd"><div style="display:flex;align-items:center;gap:6px"><small>'+esc(t("bal_total"))+'</small>'+infoBtn+'</div><div style="display:flex;gap:6px;align-items:center">'+tcBtn+'<button type="button" class="icon-btn" id="bal-ref" style="padding:5px 8px" aria-label="Refresh">'+svgIcon("refresh")+'</button></div></div><div class="bal-total" id="bal-total-val">'+esc(totTxt)+'</div>'+chips+actBtns+'</div>';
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
    var recentHtml=d.orders.slice(0,4).map(function(o){{return orderCard(o,false);}}).join("")||'<div class="card glass empty">'+esc(t("no_orders"))+'</div>';
    var balPill=(S.balances&&S.balances.total_usd!=null)
      ?'<div class="hero-bal-pill" id="go-bal">'+svgIcon("wallet")+'<span>'+esc(t("bal_total"))+': '+esc(fmtUsd(S.balances.total_usd))+'</span></div>'
      :"";

    var v0='<section class="view '+(S.tab===0?"on":"")+'">'
      +'<div class="card hero"><div class="hero-top"><div><small style="opacity:.9">'+esc(t("welcome"))+', '+esc(d.user.display_name||"User")+'</small><div style="font-size:.82rem;font-weight:800;margin-top:2px">'+esc(S.days===7?t("rev_7"):t("rev_30"))+'</div></div>'
      +'<div class="pill-sw"><button type="button" data-days="7" class="'+(S.days===7?"on":"")+'">'+esc(t("d7"))+'</button><button type="button" data-days="30" class="'+(S.days===30?"on":"")+'">'+esc(t("d30"))+'</button></div></div>'
      +balPill
      +'<div class="hero-amt">'+esc(rev)+'</div>'
      +'<div class="stats-grid"><div class="stat-box"><small>'+esc(t("orders"))+'</small><b>'+st.total_orders+'</b></div><div class="stat-box"><small>'+esc(t("paid"))+'</small><b>'+st.paid_orders+'</b></div><div class="stat-box"><small>'+esc(t("conv"))+'</small><b>'+st.conversion_rate+'%</b></div></div></div>'
      +buildChartCard(pts)
      +'<div class="act-row">'
      +'<button class="btn-main" id="q-new" type="button" style="padding:12px 10px;font-size:.86rem">'+svgIcon("plus")+'<span>'+esc(t("create_link"))+'</span></button>'
      +'<button class="btn-sec" id="q-pos" type="button" style="padding:12px 10px;font-size:.86rem">'+svgIcon("pos")+'<span>'+esc(t("pos_btn"))+'</span></button>'
      +'</div>'
      +buildMarketStrip()
      +'<div class="sec-hd"><h2>'+esc(t("recent"))+'</h2><button type="button" id="go-all-ord">'+esc(t("view_all"))+'</button></div>'
      +recentHtml+'</section>';

    var linksHtml=d.links.map(function(l){{
      // Prioritize Telegram Bot link for organic growth so payers enter the bot first.
      var on=l.status==="active",shareUrl=l.telegram_url||l.web_url||"";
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

    var donSlug=d.user.donate_slug||"",donBot=d.user.donate_bot_url||"",donWeb=d.user.donate_web_url||"";
    var donCard='<div class="item glass" style="margin-bottom:12px"><div class="item-top"><div class="item-l"><div class="av '+(donSlug?"ok":"")+'">'+svgIcon("gift")+'</div><div class="meta"><b>'+esc(t("donate_sec"))+'</b><small>'+(donSlug?esc("/d/"+donSlug):esc(t("donate_none")))+'</small></div></div><button class="chip" id="btn-donate" type="button">'+esc(t("donate_edit"))+'</button></div>'
      +(donSlug?'<div class="acts">'
        +(donBot?'<button class="chip pri" data-copy="'+esc(donBot)+'" type="button">'+svgIcon("copy")+esc(t("share_bot"))+'</button>':'')
        +(donWeb?'<a class="chip" href="'+esc(donWeb)+'?lang='+esc(S.lang)+'&from=app">'+svgIcon("ext")+esc(t("donate_web"))+'</a>':'')
        +'</div>':'')
      +'</div>';

    var v1='<section class="view '+(S.tab===1?"on":"")+'">'
      +donCard
      +'<div class="sec-hd"><h2>'+esc(t("t_links"))+' ('+d.links.length+')</h2><button type="button" id="btn-new-link">+ '+esc(t("new_link"))+'</button></div>'
      +linksHtml+'</section>';

    var filtered=d.orders.filter(function(o){{
      if(S.orderFilter==="paid")return o.status==="confirmed"||o.status==="overpaid";
      if(S.orderFilter==="open")return o.can_cancel||o.status==="submitted"||o.status==="pending_verification";
      return true;
    }});
    var clrBtn=d.orders.length?'<button class="fbtn" id="btn-clear-hist" type="button" style="margin-inline-start:auto;display:inline-flex;align-items:center;gap:4px">'+svgIcon("trash")+'<span>'+esc(t("clear_hist"))+'</span></button>':"";
    var v2='<section class="view '+(S.tab===2?"on":"")+'">'
      +'<div class="filters">'
      +'<button class="fbtn '+(S.orderFilter==="all"?"on":"")+'" data-of="all" type="button">'+esc(t("f_all"))+'</button>'
      +'<button class="fbtn '+(S.orderFilter==="paid"?"on":"")+'" data-of="paid" type="button">'+esc(t("f_paid"))+'</button>'
      +'<button class="fbtn '+(S.orderFilter==="open"?"on":"")+'" data-of="open" type="button">'+esc(t("f_open"))+'</button>'
      +clrBtn
      +'</div>'
      +(filtered.map(function(o){{return orderCard(o,true);}}).join("")||'<div class="card glass empty">'+esc(t("no_orders"))+'</div>')
      +'</section>';

    var balMap={{}};
    if(S.balances&&Array.isArray(S.balances.wallets)){{
      S.balances.wallets.forEach(function(wb){{balMap[wb.id]=wb;}});
    }}
    var wHtml=d.wallets.map(function(w){{
      var ver=w.status==="verified",wb=balMap[w.id];
      var wSub=(wb&&wb.total_usd!=null)?(' · '+fmtUsd(wb.total_usd)):'';
      var wbChips=(wb&&wb.assets&&wb.assets.length)
        ?'<div class="bal-chips">'+wb.assets.map(function(a){{return '<span class="bal-chip">'+esc(a.formatted)+(a.usd!=null?' · '+esc(fmtUsd(a.usd)):'')+'</span>';}}).join("")+'</div>'
        :"";
      return '<div class="item glass"><div class="item-top"><div class="item-l"><div class="av '+(ver?"ok":"wn")+'">'+svgIcon("wallet")+'</div><div class="meta"><b>'+esc(w.chain.toUpperCase())+(w.is_default?' · '+esc(t("default")):'')+esc(wSub)+'</b><small style="direction:ltr;text-align:left">'+esc(w.address.slice(0,10)+'…'+w.address.slice(-8))+'</small></div></div><span class="badge '+(ver?"ok":"wn")+'">'+esc(ver?t("verified"):t("unverified"))+'</span></div>'+wbChips+'<div class="acts"><button class="chip" data-copy="'+esc(w.address)+'" type="button">'+svgIcon("copy")+esc(t("copy"))+'</button></div></div>';
    }}).join("")||'<div class="card glass empty">'+esc(t("no_wallets"))+'</div>';

    var privCard='<div class="item glass"><div class="item-top"><div class="item-l"><div class="av '+(d.user.show_username?"wn":"ok")+'">'+svgIcon("shield")+'</div><div class="meta"><b>'+esc(t("priv_lbl"))+'</b><small>'+esc(d.user.show_username?t("priv_user"):t("priv_alias"))+'</small></div></div><button class="chip" id="btn-priv" type="button">'+(d.user.show_username?"🔓":"🔒")+'</button></div></div>';

    var promosHtml=(d.promos||[]).map(function(p){{
      var cap=p.max_uses?(p.used_count+"/"+p.max_uses):(p.used_count+"/∞");
      return '<div class="item glass"><div class="item-top"><div class="item-l"><div class="av ok">'+svgIcon("tag")+'</div><div class="meta"><b style="direction:ltr;text-align:start">'+esc(p.code)+' · -'+p.discount_percent+'%</b><small>'+esc(cap)+'</small></div></div><button class="chip er" data-del-promo="'+p.id+'" type="button">'+esc(t("del"))+'</button></div></div>';
    }}).join("")||'<div class="card glass empty" style="padding:14px">'+esc(t("no_promos"))+'</div>';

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
      +buildBalanceCard(d)
      +'<div class="sec-hd"><h2>'+esc(t("wallets_sec"))+'</h2></div>'+wHtml
      +privCard
      +'<button type="button" class="adv-toggle '+(S.advOpen?"open":"")+'" id="adv-toggle">'
      +'<div class="at-l"><div class="av">'+svgIcon("gear")+'</div><div><b>'+esc(t("adv_title"))+'</b><small>'+esc(t("adv_note"))+'</small></div></div>'
      +svgIcon("chev")+'</button>'
      +'<div class="adv-body '+(S.advOpen?"open":"")+'" id="adv-body">'
      +'<div class="sec-hd"><h2>'+esc(t("promos_sec"))+'</h2><button type="button" id="btn-new-promo">+ '+esc(t("new_promo"))+'</button></div>'+promosHtml
      +'<div class="sec-hd"><h2>'+esc(t("api_sec"))+'</h2>'+(d.api_keys.length<5?'<button type="button" id="btn-new-key">+ '+esc(t("new_key"))+'</button>':'')+'</div>'+kHtml
      +'<div class="card glass"><b style="font-size:.88rem">'+esc(t("embed_sec"))+'</b><div class="codebox">'+esc(snippet)+'</div><button class="btn-sec" data-copy="'+esc(snippet)+'" type="button">'+svgIcon("copy")+esc(t("copy_code"))+'</button></div>'
      +'</div>'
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
    r.querySelectorAll("[data-rcpt]").forEach(function(b){{b.onclick=function(){{haptic("tap");openReceiptModal(b.getAttribute("data-rcpt"));}};}});
    r.querySelectorAll(".chart-pt").forEach(function(c){{
      var show=function(){{
        var idx=Number(c.getAttribute("data-ci")),p=(pts||[])[idx];
        var rd=document.getElementById("chart-readout");
        if(p&&rd){{haptic("sel");rd.textContent=p.day+" · "+fmtUsd(p.usd)+(p.count?(" · "+p.count+" "+t("paid_lbl")):"");}}
      }};
      c.onclick=show;c.onmouseenter=show;
    }});
    bindMarketActions();
    var qn=document.getElementById("q-new"),bn=document.getElementById("btn-new-link"),qp=document.getElementById("q-pos");
    if(qn)qn.onclick=openCreateLink;if(bn)bn.onclick=openCreateLink;if(qp)qp.onclick=openPosModal;
    var bs=document.getElementById("btn-send"),bsw=document.getElementById("btn-swap"),bdon=document.getElementById("btn-donate");
    if(bs)bs.onclick=openSendModal;if(bsw)bsw.onclick=openSwapModal;if(bdon)bdon.onclick=openDonateModal;
    var btc=document.getElementById("btn-tc");if(btc)btc.onclick=toggleTonConnect;
    var bi=document.getElementById("bal-info");if(bi)bi.onclick=function(){{haptic("tap");openInfoSheet("wallet");}};
    var bch=document.getElementById("btn-clear-hist");if(bch)bch.onclick=openClearHistoryModal;
    var ga=document.getElementById("go-all-ord");if(ga)ga.onclick=function(){{setTab(2);}};
    var gb=document.getElementById("go-bal");if(gb)gb.onclick=function(){{setTab(3);}};
    var br=document.getElementById("bal-ref");if(br)br.onclick=function(){{haptic("tap");loadBalances(true);}};
    var at=document.getElementById("adv-toggle");
    if(at)at.onclick=function(){{S.advOpen=!S.advOpen;haptic("tap");at.classList.toggle("open",S.advOpen);var ab=document.getElementById("adv-body");if(ab)ab.classList.toggle("open",S.advOpen);}};
    var np=document.getElementById("btn-new-promo");
    if(np)np.onclick=openCreatePromo;
    r.querySelectorAll("[data-del-promo]").forEach(function(b){{
      b.onclick=function(){{
        var id=Number(b.getAttribute("data-del-promo"));
        confirmSheet(t("confirm_del_promo"),function(){{
          api("DELETE","/api/app/promos/"+id).then(function(){{haptic("ok");closeModal();loadBootstrap();}}).catch(function(e){{toast(e.message);}});
        }});
      }};
    }});
    var bp=document.getElementById("btn-priv");
    if(bp)bp.onclick=function(){{
      var nextVal=!(S.data&&S.data.user&&S.data.user.show_username);
      haptic("sel");
      api("POST","/api/app/privacy",{{show_username:nextVal}}).then(function(res){{
        if(S.data&&S.data.user)S.data.user.show_username=!!res.show_username;
        toast(res.show_username?t("priv_user"):t("priv_alias"));
        render();
      }}).catch(function(e){{toast(e.message);}});
    }};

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
    r.querySelectorAll("[data-hide-ord]").forEach(function(b){{
      b.onclick=function(){{
        var trk=b.getAttribute("data-hide-ord");
        confirmSheet(t("confirm_hide_ord"),function(){{
          api("POST","/api/app/history/hide",{{tracking_code:trk}}).then(function(){{haptic("ok");toast(t("cleared_ok"));closeModal();loadBootstrap();}}).catch(function(e){{toast(e.message);}});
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

  function openClearHistoryModal(){{
    var opts=[["1d","clr_1d"],["7d","clr_7d"],["30d","clr_30d"],["old30","clr_old30"],["all","clr_all"]];
    openModal('<h3>'+esc(t("clear_title"))+'</h3>'
      +'<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:12px">'
      +opts.map(function(o){{return '<button type="button" class="btn-sec" data-clr="'+o[0]+'" style="padding:11px 8px;font-size:.82rem'+(o[0]==="all"?';grid-column:span 2;color:var(--er)':'')+'">'+esc(t(o[1]))+'</button>';}}).join("")
      +'</div><button class="btn-sec" id="clr-no" type="button">'+esc(t("cancel"))+'</button>');
    document.getElementById("clr-no").onclick=closeModal;
    document.querySelectorAll("[data-clr]").forEach(function(b){{
      b.onclick=function(){{
        var rng=b.getAttribute("data-clr");
        api("POST","/api/app/history/hide",{{range:rng}}).then(function(res){{
          haptic("ok");closeModal();toast(t("cleared_ok")+" ("+(res.hidden||0)+")");loadBootstrap();
        }}).catch(function(e){{toast(e.message);}});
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
      +'<button type="button" class="btn-sec" id="cl-adv-btn" style="margin-bottom:10px;justify-content:space-between"><span>⚙️ '+esc(t("adv_opts"))+'</span><span>▾</span></button>'
      +'<div id="cl-adv-box" style="display:none">'
      +'<div class="adv-note">'+esc(t("adv_note"))+'</div>'
      +'<div class="fld"><label>'+esc(t("max_uses"))+'</label><input id="cl-cap" inputmode="numeric" placeholder="50"></div>'
      +'<div class="fld"><label>'+esc(t("return_url"))+'</label><input id="cl-ret" type="url" placeholder="https://shop.example.com/thanks"></div>'
      +'</div>'
      +'<div style="display:flex;gap:9px;margin-top:14px"><button class="btn-main" id="cl-go" type="button">'+esc(t("save_create"))+'</button><button class="btn-sec" id="cl-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("cl-no").onclick=closeModal;
    document.getElementById("cl-adv-btn").onclick=function(){{
      var b=document.getElementById("cl-adv-box");
      if(b)b.style.display=b.style.display==="none"?"block":"none";
      haptic("tap");
    }};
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

  function openPosModal(){{
    var d=S.data;
    var okW=d.wallets.filter(function(w){{return w.status==="verified";}});
    if(!okW.length){{toast(t("no_wallets"));setTab(3);return;}}
    var mode="USD",val="0";
    var modes=["USD","TON","USDT_TON","TRX"].filter(function(m){{return m==="USD"||(d.config.enabled_assets||[]).indexOf(m)>=0;}});
    openModal('<h3>'+esc(t("pos_title"))+'</h3>'
      +'<div class="seg" id="pos-m" style="margin-bottom:10px">'+modes.map(function(m,i){{return '<button type="button" data-pm="'+m+'" class="'+(i===0?"on":"")+'">'+(m==="USD"?"$ USD":m.replace("_"," "))+'</button>';}}).join("")+'</div>'
      +'<div class="pos-disp"><span id="pos-v">0</span><small id="pos-u">USD</small></div>'
      +'<div class="keypad" id="pos-kp">'+["1","2","3","4","5","6","7","8","9",".","0","⌫"].map(function(k){{return '<button type="button" class="kbtn" data-k="'+k+'">'+k+'</button>';}}).join("")+'</div>'
      +'<div style="display:flex;gap:9px"><button class="btn-main" id="pos-go" type="button">'+esc(t("pos_go"))+'</button><button class="btn-sec" id="pos-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("pos-no").onclick=closeModal;
    function syncDisp(){{
      var ve=document.getElementById("pos-v"),ue=document.getElementById("pos-u");
      if(ve)ve.textContent=val||"0";
      if(ue)ue.textContent=mode==="USD"?"USD":mode.replace("_"," ");
    }}
    document.querySelectorAll("#pos-m button").forEach(function(b){{
      b.onclick=function(){{
        mode=b.getAttribute("data-pm");haptic("sel");
        document.querySelectorAll("#pos-m button").forEach(function(x){{x.classList.toggle("on",x===b);}});
        syncDisp();
      }};
    }});
    document.querySelectorAll("#pos-kp button").forEach(function(b){{
      b.onclick=function(){{
        var k=b.getAttribute("data-k");haptic("tap");
        if(k==="⌫"){{val=val.length>1?val.slice(0,-1):"0";}}
        else if(k==="."){{if(val.indexOf(".")<0)val+=".";}}
        else{{val=(val==="0"?k:(val.length<10?val+k:val));}}
        syncDisp();
      }};
    }});
    document.getElementById("pos-go").onclick=function(){{
      var num=parseFloat(val);
      if(!num||num<=0){{toast("Invalid amount");return;}}
      var payload=mode==="USD"?{{asset:"TON",usd_cents:Math.round(num*100)}}:{{asset:mode,amount:val}};
      api("POST","/api/app/pos",payload).then(function(res){{
        haptic("ok");
        openModal('<h3>'+esc(t("pos_title"))+'</h3>'
          +'<div style="text-align:center;font-size:1.35rem;font-weight:900;direction:ltr">'+esc(res.formatted_amount)+'</div>'
          +'<div class="qr-wrap">'+res.qr_svg+'</div>'
          +'<div class="codebox" style="text-align:center">Comment: '+esc(res.tracking_code)+'</div>'
          +'<div id="pos-st" style="text-align:center;font-size:.86rem;font-weight:800;color:var(--ac);margin:8px 0 12px">'+esc(t("pos_wait"))+'</div>'
          +'<div style="display:flex;gap:8px"><button class="btn-sec" id="pos-cp" type="button">'+esc(t("copy"))+'</button><button class="btn-sec" id="pos-cl" type="button">'+esc(t("close"))+'</button></div>');
        document.getElementById("pos-cp").onclick=function(){{copyText(res.pay_url||res.address);}};
        document.getElementById("pos-cl").onclick=function(){{closeModal();loadBootstrap();}};
        S.posTimer=setInterval(function(){{
          fetch("/api/v1/public/orders/"+encodeURIComponent(res.tracking_code))
            .then(function(r){{return r.json();}})
            .then(function(o){{
              if(o&&(o.status==="confirmed"||o.status==="overpaid")){{
                clearInterval(S.posTimer);S.posTimer=null;haptic("ok");
                var stEl=document.getElementById("pos-st");
                if(stEl){{stEl.style.color="var(--ok)";stEl.textContent="✅ "+t("pos_paid");}}
                loadBootstrap();
              }}
            }}).catch(function(){{}});
        }},3000);
      }}).catch(function(e){{toast(e.message);}});
    }};
  }}

  function activeTonAddr(){{
    if(S.tcAddr)return S.tcAddr;
    var ws=(S.data&&S.data.wallets)||[];
    var defW=ws.find(function(w){{return w.chain==="ton"&&w.status==="verified"&&w.is_default;}})||ws.find(function(w){{return w.chain==="ton"&&w.status==="verified";}});
    return defW?defW.address:null;
  }}

  function openInfoSheet(kind,onBack){{
    var title=t("info_"+kind+"_t"),bullets=t("info_"+kind+"_b");
    if(!Array.isArray(bullets))bullets=[String(bullets||"")];
    var addr=activeTonAddr();
    var tvBtn=addr?'<button class="btn-sec" id="inf-tv" type="button" style="margin-bottom:8px">'+svgIcon("ext")+'<span>'+esc(t("view_tonviewer"))+' ('+esc(shortAddr(addr))+')</span></button>':"";
    openModal('<div class="modal-hd"><h3>'+esc(title)+'</h3></div>'
      +'<ul class="info-list">'+bullets.map(function(b){{return '<li>'+esc(b)+'</li>';}}).join("")+'</ul>'
      +tvBtn
      +'<button class="btn-main" id="inf-ok" type="button">'+esc(onBack?t("back"):t("close"))+'</button>');
    var tv=document.getElementById("inf-tv");
    if(tv)tv.onclick=function(){{openExternal("https://tonviewer.com/"+encodeURIComponent(addr));}};
    document.getElementById("inf-ok").onclick=function(){{if(onBack)onBack();else closeModal();}};
  }}

  function trimDec(n,places){{
    if(!isFinite(n)||n<=0)return "0";
    var f=Math.pow(10,places);
    return (Math.floor(n*f)/f).toFixed(places).replace(/\\.?0+$/,"")||"0";
  }}

  function openSendModal(){{
    initTonConnect();
    var curA="TON",wb=null,addr=activeTonAddr();
    var primaryBtn=S.tcAddr
      ?'<button class="btn-main" id="sn-tc" type="button">'+svgIcon("send")+'<span>'+esc(t("tc_send_now"))+' ('+esc(shortAddr(S.tcAddr))+')</span></button>'
      :'<button class="btn-main" id="sn-conn" type="button">💎 '+esc(t("tc_connect"))+'</button>';
    openModal('<div class="modal-hd"><h3>'+esc(t("send_title"))+'</h3><button type="button" class="info-btn" id="sn-info" aria-label="Info">i</button></div>'
      +'<div class="fld"><label>'+esc(t("asset"))+'</label><div class="seg" id="sn-as"><button type="button" data-a="TON" class="on">TON</button><button type="button" data-a="USDT_TON">USDT (TON)</button></div></div>'
      +'<div class="bal-bar" id="sn-bal"><span>'+esc(addr?t("loading_bal"):t("conn_for_bal"))+'</span><b>—</b></div>'
      +'<div class="fld"><label>'+esc(t("to_addr"))+'</label><input id="sn-to" placeholder="UQ… / EQ…" style="direction:ltr"></div>'
      +'<div class="fld"><label>'+esc(t("amount"))+'</label><input id="sn-amt" inputmode="decimal" placeholder="0.00" style="direction:ltr">'
      +'<div class="pct-row" id="sn-pct"><button type="button" class="pct-btn" data-pc="0.25">25%</button><button type="button" class="pct-btn" data-pc="0.5">50%</button><button type="button" class="pct-btn" data-pc="0.75">75%</button><button type="button" class="pct-btn" data-pc="1">MAX</button></div></div>'
      +'<div class="fld"><label>'+esc(t("comment_opt"))+'</label><input id="sn-cm" maxlength="100"></div>'
      +'<div class="bd-box" id="sn-bd"></div>'
      +'<div class="warn-box" id="sn-warn"></div>'
      +'<div style="display:flex;flex-direction:column;gap:8px;margin-top:10px">'
      +primaryBtn
      +'<div style="text-align:center;font-size:.7rem;color:var(--mu);margin:2px 0">'+esc(t("tc_or_ext"))+'</div>'
      +'<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">'
      +'<button class="btn-sec" id="sn-tk" type="button" style="font-size:.78rem;padding:10px 6px">'+esc(t("open_tk"))+'</button>'
      +'<button class="btn-sec" id="sn-mtw" type="button" style="font-size:.78rem;padding:10px 6px">'+esc(t("open_mtw"))+'</button>'
      +'</div>'
      +'<button class="btn-sec" id="sn-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("sn-no").onclick=closeModal;
    document.getElementById("sn-info").onclick=function(){{haptic("tap");openInfoSheet("send",openSendModal);}};

    function curMax(){{
      if(!wb||!wb.limits)return null;
      return curA==="TON"?(wb.limits.send_ton_max_nano/1e9):(wb.limits.send_usdt_max_units/1e6);
    }}
    function updateSendUI(){{
      var sym=curA==="TON"?"TON":"USDT";
      var balEl=document.getElementById("sn-bal"),bdEl=document.getElementById("sn-bd"),wEl=document.getElementById("sn-warn"),btn=document.getElementById("sn-tc");
      var amt=parseFloat((document.getElementById("sn-amt")||{{}}).value)||0;
      var gasTon=curA==="TON"?0.015:0.06;
      var maxV=curMax(),tonAvail=wb?(wb.ton_nano/1e9):null;
      if(balEl){{
        if(wb){{
          var avStr=curA==="TON"?(wb.ton_formatted+" TON"):(wb.usdt_formatted+" USDT");
          var mxStr=curA==="TON"?(wb.limits.send_ton_max+" TON"):(wb.limits.send_usdt_max+" USDT");
          balEl.innerHTML='<span>'+esc(t("avail_bal"))+': <b>'+esc(avStr)+'</b></span><span>'+esc(t("max_allowed"))+': <b>'+esc(mxStr)+'</b></span>';
        }}else{{
          balEl.innerHTML='<span>'+esc(addr?t("loading_bal"):t("conn_for_bal"))+'</span><b>—</b>';
        }}
      }}
      if(bdEl){{
        bdEl.innerHTML='<div class="bd-row hi"><span>'+esc(t("sending_net"))+'</span><b>'+(amt>0?(trimDec(amt,curA==="TON"?4:2)+" "+sym):"—")+'</b></div>'
          +'<div class="bd-row"><span>'+esc(t("gas_res_lbl"))+'</span><b>'+(curA==="TON"?"~0.015 TON":"0.05 TON")+'</b></div>'
          +'<div class="bd-row ok"><span>'+esc(t("bot_fee_lbl"))+'</span><b>0%</b></div>'
          +'<div style="font-size:.69rem;color:var(--mu);margin-top:2px">'+esc(t("gas_refund_hint"))+'</div>';
      }}
      var err="";
      if(wb&&tonAvail!==null&&tonAvail<gasTon){{
        err=t("err_low_gas")+" ("+gasTon+" TON · "+t("avail_bal")+": "+wb.ton_formatted+" TON)";
      }}else if(wb&&maxV!==null&&amt>0&&amt>maxV+1e-9){{
        err=t("err_over_max")+" ("+t("max_allowed")+": "+(curA==="TON"?wb.limits.send_ton_max:wb.limits.send_usdt_max)+" "+sym+")";
      }}
      if(wEl){{wEl.style.display=err?"block":"none";wEl.textContent=err;}}
      if(btn){{btn.disabled=!!err;btn.style.opacity=err?".55":"1";}}
    }}
    document.querySelectorAll("#sn-as button").forEach(function(b){{
      b.onclick=function(){{curA=b.getAttribute("data-a");haptic("sel");document.querySelectorAll("#sn-as button").forEach(function(x){{x.classList.toggle("on",x===b);}});updateSendUI();}};
    }});
    document.querySelectorAll("#sn-pct button").forEach(function(b){{
      b.onclick=function(){{
        var pc=parseFloat(b.getAttribute("data-pc"))||0,mx=curMax();
        if(mx===null||mx<=0){{toast(wb?t("err_low_gas"):t("conn_for_bal"));return;}}
        haptic("sel");
        var v=pc>=1?(curA==="TON"?wb.limits.send_ton_max:wb.limits.send_usdt_max):trimDec(mx*pc,curA==="TON"?4:2);
        document.getElementById("sn-amt").value=v;
        updateSendUI();
      }};
    }});
    document.getElementById("sn-amt").oninput=updateSendUI;
    var sc=document.getElementById("sn-conn");
    if(sc)sc.onclick=function(){{closeModal();toggleTonConnect();}};
    var st=document.getElementById("sn-tc");
    if(st)st.onclick=function(){{
      var to=(document.getElementById("sn-to").value||"").trim(),amt=(document.getElementById("sn-amt").value||"").trim(),cm=(document.getElementById("sn-cm").value||"").trim();
      toast(t("tc_signing"));
      api("POST","/api/app/send-tx",{{sender:S.tcAddr,to:to,asset:curA,amount:amt,comment:cm}}).then(function(res){{
        return tcUI.sendTransaction(res.tx);
      }}).then(function(){{
        haptic("ok");closeModal();toast(t("tc_sent"));
        setTimeout(function(){{loadBalances(true);}},6000);
      }}).catch(function(e){{toast((e&&e.message)||t("tc_rejected"));}});
    }};
    function goSend(kind){{
      var to=(document.getElementById("sn-to").value||"").trim(),amt=(document.getElementById("sn-amt").value||"").trim(),cm=(document.getElementById("sn-cm").value||"").trim();
      api("POST","/api/app/send-links",{{to:to,asset:curA,amount:amt,comment:cm}}).then(function(res){{
        haptic("ok");openExternal(res[kind]||res.tonkeeper);
      }}).catch(function(e){{toast(e.message);}});
    }}
    document.getElementById("sn-tk").onclick=function(){{goSend("tonkeeper");}};
    document.getElementById("sn-mtw").onclick=function(){{goSend("mytonwallet");}};
    updateSendUI();
    if(addr){{
      api("GET","/api/app/wallet-balance?address="+encodeURIComponent(addr)+"&force=1").then(function(res){{
        wb=res;updateSendUI();
      }}).catch(function(){{}});
    }}
  }}

  function openSwapModal(){{
    initTonConnect();
    var pair="TON_USDT",tm=null,lastLinks=null,lastQ=null,wb=null,addr=activeTonAddr();
    var primaryBtn=S.tcAddr
      ?'<button class="btn-main" id="sw-tc" type="button">'+svgIcon("swap")+'<span>'+esc(t("tc_swap_now"))+' ('+esc(shortAddr(S.tcAddr))+')</span></button>'
      :'<button class="btn-main" id="sw-conn" type="button">💎 '+esc(t("tc_connect"))+'</button>';
    openModal('<div class="modal-hd"><h3>'+esc(t("swap_title"))+'</h3><button type="button" class="info-btn" id="sw-info" aria-label="Info">i</button></div>'
      +'<div class="seg" id="sw-p" style="margin-bottom:10px"><button type="button" data-p="TON_USDT" class="on">TON → USDT</button><button type="button" data-p="USDT_TON">USDT → TON</button></div>'
      +'<div class="bal-bar" id="sw-bal"><span>'+esc(addr?t("loading_bal"):t("conn_for_bal"))+'</span><b>—</b></div>'
      +'<div class="fld"><label id="sw-lbl">'+esc(t("amount"))+' (TON)</label><input id="sw-amt" inputmode="decimal" placeholder="0.00" style="direction:ltr">'
      +'<div class="pct-row" id="sw-pct"><button type="button" class="pct-btn" data-pc="0.25">25%</button><button type="button" class="pct-btn" data-pc="0.5">50%</button><button type="button" class="pct-btn" data-pc="0.75">75%</button><button type="button" class="pct-btn" data-pc="1">MAX</button></div></div>'
      +'<div class="swap-box"><div><small style="display:block;font-size:.73rem;color:var(--mu)">'+esc(t("swap_est"))+'</small><small id="sw-src" style="font-size:.68rem;color:var(--mu)"></small></div><b id="sw-out">—</b></div>'
      +'<div class="bd-box" id="sw-bd"></div>'
      +'<div class="warn-box" id="sw-warn"></div>'
      +'<div style="display:flex;flex-direction:column;gap:8px;margin-top:10px">'
      +primaryBtn
      +'<div style="text-align:center;font-size:.7rem;color:var(--mu);margin:2px 0">'+esc(t("tc_or_ext"))+'</div>'
      +'<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">'
      +'<button class="btn-sec" id="sw-sf" type="button" style="font-size:.78rem;padding:10px 6px">'+esc(t("swap_sf"))+'</button>'
      +'<button class="btn-sec" id="sw-dd" type="button" style="font-size:.78rem;padding:10px 6px">'+esc(t("swap_dd"))+'</button>'
      +'</div>'
      +'<button class="btn-sec" id="sw-no" type="button">'+esc(t("close"))+'</button></div>');
    document.getElementById("sw-no").onclick=closeModal;
    document.getElementById("sw-info").onclick=function(){{haptic("tap");openInfoSheet("swap",openSwapModal);}};

    function curMax(){{
      if(!wb||!wb.limits)return null;
      return pair==="TON_USDT"?(wb.limits.swap_ton_max_nano/1e9):(wb.limits.swap_usdt_max_units/1e6);
    }}
    function updateSwapUI(){{
      var parts=pair.split("_"),f=parts[0],to=parts[1];
      var amt=parseFloat((document.getElementById("sw-amt")||{{}}).value)||0;
      var balEl=document.getElementById("sw-bal"),bdEl=document.getElementById("sw-bd"),wEl=document.getElementById("sw-warn"),btn=document.getElementById("sw-tc");
      var reqGasTon=f==="TON"?0.205:0.22;
      var gasLabel=f==="TON"?"0.185 TON":"0.20 TON";
      var maxV=curMax(),tonAvail=wb?(wb.ton_nano/1e9):null;
      if(balEl){{
        if(wb){{
          var avStr=f==="TON"?(wb.ton_formatted+" TON"):(wb.usdt_formatted+" USDT");
          var mxStr=f==="TON"?(wb.limits.swap_ton_max+" TON"):(wb.limits.swap_usdt_max+" USDT");
          balEl.innerHTML='<span>'+esc(t("avail_bal"))+': <b>'+esc(avStr)+'</b></span><span>'+esc(t("max_allowed"))+': <b>'+esc(mxStr)+'</b></span>';
        }}else{{
          balEl.innerHTML='<span>'+esc(addr?t("loading_bal"):t("conn_for_bal"))+'</span><b>—</b>';
        }}
      }}
      if(bdEl){{
        var minOut=(lastQ&&lastQ.min_amount_out)?(lastQ.min_amount_out+" "+to):"—";
        var pFee=(lastQ&&lastQ.pool_fee)||"~0.3%";
        bdEl.innerHTML='<div class="bd-row hi"><span>'+esc(t("min_recv"))+'</span><b>'+esc(minOut)+'</b></div>'
          +'<div class="bd-row"><span>'+esc(t("pool_fee_lbl"))+'</span><b>'+esc(pFee)+'</b></div>'
          +'<div class="bd-row"><span>'+esc(t("gas_res_lbl"))+'</span><b>'+esc(gasLabel)+'</b></div>'
          +'<div class="bd-row ok"><span>'+esc(t("bot_fee_lbl"))+'</span><b>0%</b></div>'
          +'<div style="font-size:.69rem;color:var(--mu);margin-top:2px">'+esc(t("gas_refund_hint"))+'</div>';
      }}
      var err="";
      if(wb&&tonAvail!==null&&tonAvail<reqGasTon){{
        err=t("err_low_gas")+" ("+reqGasTon+" TON · "+t("avail_bal")+": "+wb.ton_formatted+" TON)";
      }}else if(wb&&maxV!==null&&amt>0&&amt>maxV+1e-9){{
        err=t("err_over_max")+" ("+t("max_allowed")+": "+(f==="TON"?wb.limits.swap_ton_max:wb.limits.swap_usdt_max)+" "+f+")";
      }}
      if(wEl){{wEl.style.display=err?"block":"none";wEl.textContent=err;}}
      if(btn){{btn.disabled=!!err;btn.style.opacity=err?".55":"1";}}
    }}

    function fetchQuote(){{
      var parts=pair.split("_"),f=parts[0],to=parts[1],amt=(document.getElementById("sw-amt").value||"").trim();
      var outEl=document.getElementById("sw-out"),srcEl=document.getElementById("sw-src");
      updateSwapUI();
      if(!amt||!(parseFloat(amt)>0)){{lastQ=null;if(outEl)outEl.textContent="—";if(srcEl)srcEl.textContent="";updateSwapUI();return;}}
      if(outEl)outEl.textContent="…";
      api("GET","/api/app/swap/quote?from="+f+"&to="+to+"&amount="+encodeURIComponent(amt)).then(function(q){{
        lastLinks=q.links||null;lastQ=q;
        if(outEl)outEl.textContent=q.amount_out?(q.amount_out+" "+to):"—";
        if(srcEl)srcEl.textContent=q.rate?("1 "+f+" ≈ "+q.rate+" "+to+" · "+(q.source||"")):"";
        updateSwapUI();
      }}).catch(function(){{lastQ=null;if(outEl)outEl.textContent="—";updateSwapUI();}});
    }}
    document.querySelectorAll("#sw-pct button").forEach(function(b){{
      b.onclick=function(){{
        var pc=parseFloat(b.getAttribute("data-pc"))||0,mx=curMax();
        if(mx===null||mx<=0){{toast(wb?t("err_low_gas"):t("conn_for_bal"));return;}}
        haptic("sel");
        var v=pc>=1?(pair==="TON_USDT"?wb.limits.swap_ton_max:wb.limits.swap_usdt_max):trimDec(mx*pc,pair==="TON_USDT"?4:2);
        document.getElementById("sw-amt").value=v;
        fetchQuote();
      }};
    }});
    var sc=document.getElementById("sw-conn");
    if(sc)sc.onclick=function(){{closeModal();toggleTonConnect();}};
    var st=document.getElementById("sw-tc");
    if(st)st.onclick=function(){{
      var parts=pair.split("_"),f=parts[0],to=parts[1],amt=(document.getElementById("sw-amt").value||"").trim();
      if(!amt||!(parseFloat(amt)>0)){{toast("Invalid amount");return;}}
      toast(t("tc_signing"));
      api("POST","/api/app/swap/tx",{{sender:S.tcAddr,from:f,to:to,amount:amt}}).then(function(res){{
        return tcUI.sendTransaction(res.tx);
      }}).then(function(){{
        haptic("ok");closeModal();toast(t("tc_sent"));
        setTimeout(function(){{loadBalances(true);}},7000);
      }}).catch(function(e){{toast((e&&e.message)||t("tc_rejected"));}});
    }};
    document.querySelectorAll("#sw-p button").forEach(function(b){{
      b.onclick=function(){{
        pair=b.getAttribute("data-p");haptic("sel");
        document.querySelectorAll("#sw-p button").forEach(function(x){{x.classList.toggle("on",x===b);}});
        var lbl=document.getElementById("sw-lbl");if(lbl)lbl.textContent=t("amount")+" ("+pair.split("_")[0]+")";
        lastQ=null;
        var inp=document.getElementById("sw-amt");
        if(inp&&wb){{
          var mx=curMax();
          inp.value=(mx&&mx>0)?trimDec(mx*0.5,pair==="TON_USDT"?4:2):"";
        }}
        fetchQuote();
      }};
    }});
    document.getElementById("sw-amt").oninput=function(){{updateSwapUI();clearTimeout(tm);tm=setTimeout(fetchQuote,350);}};
    document.getElementById("sw-sf").onclick=function(){{haptic("ok");if(lastLinks&&lastLinks.stonfi)openExternal(lastLinks.stonfi);}};
    document.getElementById("sw-dd").onclick=function(){{haptic("ok");if(lastLinks&&lastLinks.dedust)openExternal(lastLinks.dedust);}};
    updateSwapUI();
    if(addr){{
      api("GET","/api/app/wallet-balance?address="+encodeURIComponent(addr)+"&force=1").then(function(res){{
        wb=res;
        var inp=document.getElementById("sw-amt"),mx=curMax();
        if(inp&&!inp.value&&mx&&mx>0){{inp.value=trimDec(mx*0.5,pair==="TON_USDT"?4:2);}}
        fetchQuote();
      }}).catch(function(){{updateSwapUI();}});
    }}
  }}

  function openDonateModal(){{
    var u=(S.data&&S.data.user)||{{}};
    openModal('<h3>'+esc(t("donate_sec"))+'</h3>'
      +'<div class="fld"><label>'+esc(t("donate_slug"))+'</label><input id="dn-sl" maxlength="32" value="'+esc(u.donate_slug||"")+'" placeholder="my_handle" style="direction:ltr"></div>'
      +'<div class="fld"><label>'+esc(t("donate_bio"))+'</label><input id="dn-bio" maxlength="200" value="'+esc(u.donate_bio||"")+'"></div>'
      +'<div style="display:flex;gap:8px;margin-top:14px"><button class="btn-main" id="dn-go" type="button">'+esc(t("donate_save"))+'</button>'
      +(u.donate_slug?'<button class="btn-sec" id="dn-off" type="button" style="color:var(--er)">'+esc(t("donate_off"))+'</button>':'')
      +'<button class="btn-sec" id="dn-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("dn-no").onclick=closeModal;
    document.getElementById("dn-go").onclick=function(){{
      var sl=(document.getElementById("dn-sl").value||"").trim(),bio=(document.getElementById("dn-bio").value||"").trim();
      api("POST","/api/app/donate",{{slug:sl,bio:bio}}).then(function(){{haptic("ok");closeModal();loadBootstrap();}}).catch(function(e){{toast(e.message);}});
    }};
    var off=document.getElementById("dn-off");
    if(off)off.onclick=function(){{
      api("POST","/api/app/donate",{{slug:null,bio:null}}).then(function(){{haptic("ok");closeModal();loadBootstrap();}}).catch(function(e){{toast(e.message);}});
    }};
  }}

  function openCreatePromo(){{
    openModal('<h3>'+esc(t("promo_create"))+'</h3>'
      +'<div class="fld"><label>'+esc(t("promo_code"))+'</label><input id="pr-cd" maxlength="24" placeholder="SAVE20" style="direction:ltr;text-transform:uppercase"></div>'
      +'<div class="fld"><label>'+esc(t("promo_pct"))+'</label><input id="pr-pc" inputmode="numeric" value="15" style="direction:ltr"></div>'
      +'<div class="fld"><label>'+esc(t("promo_max"))+'</label><input id="pr-mx" inputmode="numeric" placeholder="100" style="direction:ltr"></div>'
      +'<div class="fld"><label>'+esc(t("promo_days"))+'</label><input id="pr-dy" inputmode="numeric" placeholder="30" style="direction:ltr"></div>'
      +'<div style="display:flex;gap:9px;margin-top:14px"><button class="btn-main" id="pr-go" type="button">'+esc(t("promo_create"))+'</button><button class="btn-sec" id="pr-no" type="button">'+esc(t("cancel"))+'</button></div>');
    document.getElementById("pr-no").onclick=closeModal;
    document.getElementById("pr-go").onclick=function(){{
      var payload={{
        code:(document.getElementById("pr-cd").value||"").trim().toUpperCase(),
        discount_percent:Number(document.getElementById("pr-pc").value||0)
      }};
      var mx=(document.getElementById("pr-mx").value||"").trim();if(mx)payload.max_uses=Number(mx);
      var dy=(document.getElementById("pr-dy").value||"").trim();if(dy)payload.expires_days=Number(dy);
      api("POST","/api/app/promos",payload).then(function(){{haptic("ok");closeModal();loadBootstrap();}}).catch(function(e){{toast(e.message);}});
    }};
  }}

  function openReceiptModal(tracking){{
    var url="/api/o/"+encodeURIComponent(tracking)+"/receipt.svg";
    openModal('<h3>'+esc(t("receipt"))+' · '+esc(tracking)+'</h3>'
      +'<img class="rcpt-img" id="rcpt-img" src="'+esc(url)+'" alt="Receipt">'
      +'<div style="display:flex;gap:8px"><button class="btn-main" id="rcpt-dl" type="button">'+esc(t("dl_png"))+'</button><button class="btn-sec" id="rcpt-cl" type="button">'+esc(t("close"))+'</button></div>');
    document.getElementById("rcpt-cl").onclick=closeModal;
    document.getElementById("rcpt-dl").onclick=function(){{
      fetch(url).then(function(r){{return r.text();}}).then(function(svgTxt){{
        var img=new Image();
        var blob=new Blob([svgTxt],{{type:"image/svg+xml;charset=utf-8"}});
        var u=URL.createObjectURL(blob);
        img.onload=function(){{
          var c=document.createElement("canvas");
          c.width=img.width*2||1280;c.height=img.height*2||1640;
          var ctx=c.getContext("2d");ctx.scale(2,2);ctx.drawImage(img,0,0);
          URL.revokeObjectURL(u);
          var a=document.createElement("a");
          a.href=c.toDataURL("image/png");a.download="receipt-"+tracking+".png";
          a.click();haptic("ok");
        }};
        img.src=u;
      }}).catch(function(){{toast("Download failed");}});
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

  function loadBalances(force){{
    if(!S.initData||S.balLoading)return;
    S.balLoading=true;
    api("GET","/api/app/balances"+(force?"?force=1":"")).then(function(b){{
      S.balances=b;S.balLoading=false;
      if(S.data&&!S.modalOpen)render();
    }}).catch(function(){{S.balLoading=false;}});
  }}

  function loadBootstrap(){{
    if(!S.initData){{renderGuest();return;}}
    api("GET","/api/app/bootstrap").then(function(d){{
      S.data=d;
      if(d.user&&d.user.language&&I18N[d.user.language]){{S.lang=d.user.language;syncLangUI();}}
      if(!S.modalOpen)render();
      if(!S.balances)loadBalances(false);
    }}).catch(function(e){{
      toast(e.message);
      renderGuest();
    }});
  }}

  // Automatically re-sync whenever returning from Bot chat to Mini App so cleared history/orders update immediately.
  document.addEventListener("visibilitychange",function(){{
    if(!document.hidden&&S.initData){{loadBootstrap();}}
  }});

  syncLangUI();
  initTonConnect();
  loadBootstrap();
  loadMarkets(false);
  setInterval(function(){{if(!document.hidden)loadMarkets(false);}},30000);
}})();
</script>
</body>
</html>'''


def attach_miniapp(app: web.Application, *, store: Store, engine: PaymentEngine, settings: Settings,
                   generate_api_key_fn: Any, box: SecretBox | None = None,
                   balances: Any = None, swap: SwapService | None = None) -> None:
    """Register Mini App home (GET /app) and strictly initData-authenticated /api/app/* endpoints."""
    ip_limiter = RateLimiter(capacity=40, refill_per_second=1.5)
    user_limiter = RateLimiter(capacity=60, refill_per_second=2.0)
    swap_svc = swap if swap is not None else SwapService(prices=engine.prices)

    def _balance_svc() -> Any:
        return balances() if callable(balances) else balances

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
        g_now = time.gmtime(now)
        today_start = calendar.timegm((g_now.tm_year, g_now.tm_mon, g_now.tm_mday, 0, 0, 0))
        start_30 = today_start - 29 * 86400

        # Parallelize all independent reads to minimize tail latency under concurrency.
        async with asyncio.TaskGroup() as tg:
            t_ws = tg.create_task(store.list_wallets(user.telegram_id))
            t_ls = tg.create_task(store.list_links(user.telegram_id))
            t_ord = tg.create_task(store.page_user_payments(user.telegram_id, 0, 30))
            t_keys = tg.create_task(store.list_api_keys(user.telegram_id))
            t_promos = tg.create_task(store.list_promo_codes(user.telegram_id))
            t_st7 = tg.create_task(store.user_analytics(user.telegram_id, now - 7 * 86400))
            t_st30 = tg.create_task(store.user_analytics(user.telegram_id, now - 30 * 86400))
            t_inc = tg.create_task(store.user_income(user.telegram_id, start_30, now + 1))
        ws = t_ws.result()
        ls = t_ls.result()
        orders_raw, _ = t_ord.result()
        keys = t_keys.result()
        promos = t_promos.result()
        st7 = t_st7.result()
        st30 = t_st30.result()
        inc_rows = t_inc.result()
        base = _public_base(settings)

        # Single batched query for all link paid counts (zero N+1 queries).
        paid_map = await store.count_links_paid([lk.id for lk in ls]) if ls else {}

        # Build daily USD revenue series for 7D and 30D interactive charts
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
            paid_cnt = int(paid_map.get(lk.id, 0))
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

        don_slug = user.donate_slug
        return web.json_response({
            "user": {
                "telegram_id": user.telegram_id,
                "display_name": user.display_name or user.tg_name,
                "username": user.username,
                "show_username": bool(user.show_username),
                "language": user.language or lang,
                "verified_wallets": sum(1 for w in ws if w.status == "verified"),
                "donate_slug": don_slug,
                "donate_bio": user.donate_bio,
                "donate_bot_url": (f"https://t.me/{settings.bot_username}?start=d_{don_slug}"
                                   if don_slug and settings.bot_username else None),
                "donate_web_url": (f"{base}/d/{don_slug}" if don_slug and base
                                   else (f"/d/{don_slug}" if don_slug else None)),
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
            "promos": [{
                "id": p.id, "code": p.code, "discount_percent": p.discount_percent,
                "max_uses": p.max_uses, "used_count": p.used_count,
                "expires_at": int(p.expires_at) if p.expires_at else None,
            } for p in promos],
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
        }, headers={"Cache-Control": "no-store"})

    async def api_balances(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        svc = _balance_svc()
        force = request.query.get("force") == "1"
        raw_ws = sorted(
            (w for w in await store.list_wallets(user.telegram_id) if w.status == "verified"),
            key=lambda w: (not w.is_default, w.id),
        )
        # Deduplicate by canonical raw address so the same wallet can never be counted twice.
        seen_raw: set[str] = set()
        ws = []
        for w in raw_ws:
            if w.address_raw in seen_raw:
                continue
            seen_raw.add(w.address_raw)
            ws.append(w)
            if len(ws) >= 5:
                break
        if not ws or svc is None:
            return web.json_response(
                {"total_usd": 0.0 if ws else None, "totals": [], "wallets": [], "ts": int(time.time())},
                headers={"Cache-Control": "no-store"},
            )

        assets = sorted({a for w in ws for a in (("TRX", "USDT_TRON") if w.chain == "tron" else ("TON", "USDT_TON"))})

        async def _safe(coro: Any, fallback: Any) -> Any:
            try:
                return await asyncio.wait_for(coro, 4.0)
            except Exception:  # noqa: BLE001
                return fallback

        def _call_wallet(chain: str, addr: str) -> Any:
            return svc.wallet(chain, addr, force=True) if force else svc.wallet(chain, addr)

        def _call_rate(asset_code: str) -> Any:
            assert engine.prices is not None
            return engine.prices.usd_rate(asset_code, force=True) if force else engine.prices.usd_rate(asset_code)

        bal_tasks = [
            _safe(_call_wallet(w.chain, w.address_friendly),
                  {"TRX": None, "USDT_TRON": None} if w.chain == "tron" else {"TON": None, "USDT_TON": None})
            for w in ws
        ]
        rate_tasks = (
            [_safe(_call_rate(a), None) for a in assets]
            if engine.prices is not None else []
        )
        results = await asyncio.gather(*(bal_tasks + rate_tasks))
        bal_rows = results[:len(ws)]
        rates: dict[str, Any] = dict(zip(assets, results[len(ws):], strict=True)) if rate_tasks else {}

        totals_units: dict[str, int] = {}
        total_usd = Decimal(0)
        any_read = False
        wallets_out = []
        for w, bal in zip(ws, bal_rows, strict=True):
            w_assets = []
            w_usd = Decimal(0)
            w_has_usd = False
            for code, units in (bal or {}).items():
                if units is None:
                    continue
                any_read = True
                totals_units[code] = totals_units.get(code, 0) + int(units)
                rate = rates.get(code)
                v = usd_value(int(units), code, rate) if rate is not None else None
                if v is not None:
                    total_usd += v
                    w_usd += v
                    w_has_usd = True
                w_assets.append({
                    "asset": code,
                    "units": int(units),
                    "formatted": format_amount(int(units), code, symbol=True),
                    "usd": round(float(v), 2) if v is not None else None,
                    "rate_usd": round(float(rate), 4) if rate is not None else None,
                })
            wallets_out.append({
                "id": w.id, "chain": w.chain, "address": w.address_friendly,
                "total_usd": round(float(w_usd), 2) if w_has_usd else None,
                "assets": w_assets,
            })

        totals_out = []
        for code, units in sorted(totals_units.items()):
            rate = rates.get(code)
            v = usd_value(units, code, rate) if rate is not None else None
            totals_out.append({
                "asset": code,
                "units": units,
                "formatted": format_amount(units, code, symbol=True),
                "usd": round(float(v), 2) if v is not None else None,
                "rate_usd": round(float(rate), 4) if rate is not None else None,
            })

        return web.json_response({
            "total_usd": round(float(total_usd), 2) if any_read else None,
            "totals": totals_out,
            "wallets": wallets_out,
            "ts": int(time.time()),
        }, headers={"Cache-Control": "no-store"})

    async def api_wallet_balance(request: web.Request) -> web.Response:
        """Live TON & USDT balance + exact gas-adjusted MAX limits for the active Send/Swap wallet."""
        await _auth_webapp(request)
        svc = _balance_svc()
        if svc is None:
            return web.json_response({"error": "balance_service_unavailable"}, status=503)
        raw_addr = str(request.query.get("address") or "").strip()
        try:
            addr_obj, _ = parse_address(raw_addr)
        except AddressError:
            return web.json_response({"error": "invalid_address"}, status=400)
        friendly = addr_obj.friendly(bounceable=False)
        force = request.query.get("force") == "1"

        async def _safe(coro: Any, fallback: Any) -> Any:
            try:
                return await asyncio.wait_for(coro, 4.0)
            except Exception:  # noqa: BLE001
                return fallback

        bal_coro = svc.wallet("ton", friendly, force=True) if force else svc.wallet("ton", friendly)
        rate_coro = (
            (engine.prices.usd_rate("TON", force=True) if force else engine.prices.usd_rate("TON"))
            if engine.prices is not None else None
        )
        if rate_coro is not None:
            bal, ton_rate = await asyncio.gather(_safe(bal_coro, {"TON": None, "USDT_TON": None}), _safe(rate_coro, None))
        else:
            bal, ton_rate = await _safe(bal_coro, {"TON": None, "USDT_TON": None}), None

        ton_nano = int(bal.get("TON") or 0) if isinstance(bal, dict) and bal.get("TON") is not None else 0
        usdt_units = int(bal.get("USDT_TON") or 0) if isinstance(bal, dict) and bal.get("USDT_TON") is not None else 0

        # Exact integer gas reserves (attached gas + ~0.02 TON wallet execution fee buffer)
        send_ton_gas = TON_SEND_FEE_BUFFER_NANO                # 0.015 TON
        send_usdt_gas = JETTON_SEND_TON_NANO + 10_000_000      # 0.06 TON
        swap_ton_gas = STONFI_V1_TON_TO_JETTON_FWD + 20_000_000   # 0.205 TON
        swap_usdt_gas = STONFI_V1_JETTON_TO_TON_GAS + 20_000_000  # 0.22 TON

        send_ton_max = max(0, ton_nano - send_ton_gas)
        swap_ton_max = max(0, ton_nano - swap_ton_gas)
        send_usdt_max = usdt_units if ton_nano >= send_usdt_gas else 0
        swap_usdt_max = usdt_units if ton_nano >= swap_usdt_gas else 0

        ton_usd = usd_value(ton_nano, "TON", ton_rate) if ton_rate is not None else None
        usdt_usd = usd_value(usdt_units, "USDT_TON", Decimal(1))
        total_usd = (ton_usd or Decimal(0)) + (usdt_usd or Decimal(0))

        return web.json_response({
            "address": friendly,
            "ton_nano": ton_nano,
            "ton_formatted": format_amount(ton_nano, "TON", symbol=False),
            "usdt_units": usdt_units,
            "usdt_formatted": format_amount(usdt_units, "USDT_TON", symbol=False),
            "ton_usd": round(float(ton_usd), 2) if ton_usd is not None else None,
            "usdt_usd": round(float(usdt_usd), 2) if usdt_usd is not None else None,
            "total_usd": round(float(total_usd), 2),
            "ton_rate_usd": round(float(ton_rate), 4) if ton_rate is not None else None,
            "limits": {
                "send_ton_max_nano": send_ton_max,
                "send_ton_max": format_amount(send_ton_max, "TON", symbol=False),
                "send_ton_gas_nano": send_ton_gas,
                "send_usdt_max_units": send_usdt_max,
                "send_usdt_max": format_amount(send_usdt_max, "USDT_TON", symbol=False),
                "send_usdt_gas_nano": send_usdt_gas,
                "swap_ton_max_nano": swap_ton_max,
                "swap_ton_max": format_amount(swap_ton_max, "TON", symbol=False),
                "swap_ton_gas_nano": swap_ton_gas,
                "swap_usdt_max_units": swap_usdt_max,
                "swap_usdt_max": format_amount(swap_usdt_max, "USDT_TON", symbol=False),
                "swap_usdt_gas_nano": swap_usdt_gas,
            },
            "ts": int(time.time()),
        }, headers={"Cache-Control": "no-store"})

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
        url = (f"https://t.me/{settings.bot_username}?start={lk.code}" if settings.bot_username
               else (f"{base}/p/{lk.code}" if base else f"/p/{lk.code}"))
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

    async def api_set_privacy(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        show = bool((body or {}).get("show_username", False))
        await store.set_show_username(user.telegram_id, show)
        await store.audit(user.telegram_id, "miniapp.user.privacy", "user", str(user.telegram_id), {"show_username": show})
        return web.json_response({"show_username": show})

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

    async def tonconnect_manifest(request: web.Request) -> web.Response:
        base = _public_base(settings) or f"{request.scheme}://{request.host}"
        return web.json_response(
            {"url": base, "name": "TonGram Payment", "iconUrl": f"{base}/icon.svg"},
            headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=3600"},
        )

    async def icon_svg(request: web.Request) -> web.Response:
        return web.Response(
            text=LOGO_SVG,
            content_type="image/svg+xml",
            charset="utf-8",
            headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=86400"},
        )

    async def api_pos_create(request: web.Request) -> web.Response:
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
        ws = [w for w in await store.list_wallets(user.telegram_id)
              if w.status == "verified" and asset_code in NETWORK_ASSETS[w.chain]]
        w = next((x for x in ws if x.is_default), None) or (ws[0] if ws else None)
        if w is None:
            return web.json_response({"error": "verified_wallet_required"}, status=400)
        usd_cents: int | None = None
        amount_nano = 0
        if body.get("usd_cents") is not None:
            try:
                usd_cents = int(body["usd_cents"])
            except (ValueError, TypeError):
                return web.json_response({"error": "invalid_usd_cents"}, status=400)
            if not 50 <= usd_cents <= 100_000_000:
                return web.json_response({"error": "usd_cents_out_of_range"}, status=400)
        else:
            try:
                amount_nano = parse_amount(str(body.get("amount") or ""), get_asset(asset_code))
            except AmountError:
                return web.json_response({"error": "invalid_amount"}, status=400)
        try:
            it = await engine.create_direct_intent(
                user, w, asset_code, amount_nano,
                payer_label="POS Customer", usd_price_cents=usd_cents, actor="pos",
            )
        except PaymentError as exc:
            return web.json_response({"error": "payment_error", "detail": str(exc)}, status=400)
        if await store.get_cursor(w.address_raw) is None:
            await store.save_cursor(Cursor(w.address_raw, 0, None, min_utime=int(time.time()) - 60))
        ext = engine.external_links(it)
        qr_payload = ext.get("ton") or w.address_friendly
        return web.json_response({
            "tracking_code": it.tracking_code,
            "asset": it.asset,
            "formatted_amount": format_amount(it.amount_nano, it.asset, symbol=True),
            "address": w.address_friendly,
            "comment": it.comment,
            "pay_url": ext.get("tonkeeper") or ext.get("ton") or f"/o/{it.tracking_code}",
            "qr_svg": qr_svg(qr_payload, scale=5, border=3),
            "status": it.status,
            "expires_at": int(it.expires_at),
        }, status=201)

    async def api_swap_quote(request: web.Request) -> web.Response:
        await _auth_webapp(request)
        from_a = request.query.get("from", "TON")
        to_a = request.query.get("to", "USDT")
        amount_s = request.query.get("amount", "1")
        try:
            q = await swap_svc.quote(from_a, to_a, amount_s)
        except ValueError as exc:
            return web.json_response({"error": "invalid_swap", "detail": str(exc)}, status=400)
        return web.json_response(q)

    async def api_send_links(request: web.Request) -> web.Response:
        await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        to_addr = str(body.get("to") or "").strip()
        asset_code = str(body.get("asset") or "TON").upper()
        if asset_code not in ("TON", "USDT_TON", "USDT"):
            return web.json_response({"error": "unsupported_asset"}, status=400)
        real_asset = "USDT_TON" if asset_code in ("USDT", "USDT_TON") else "TON"
        try:
            parse_address(to_addr)
        except AddressError:
            return web.json_response({"error": "invalid_address"}, status=400)
        try:
            units = parse_amount(str(body.get("amount") or ""), get_asset(real_asset))
        except AmountError:
            return web.json_response({"error": "invalid_amount"}, status=400)
        if units <= 0:
            return web.json_response({"error": "invalid_amount"}, status=400)
        comment = str(body.get("comment") or "")[:120]
        return web.json_response(build_ton_send_links(to_addr, real_asset, units, comment))

    async def api_send_tx(request: web.Request) -> web.Response:
        await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        to_addr = str(body.get("to") or "").strip()
        asset_code = str(body.get("asset") or "TON").upper()
        if asset_code not in ("TON", "USDT_TON", "USDT"):
            return web.json_response({"error": "unsupported_asset"}, status=400)
        real_asset = "USDT_TON" if asset_code in ("USDT", "USDT_TON") else "TON"
        try:
            parse_address(to_addr)
        except AddressError:
            return web.json_response({"error": "invalid_address"}, status=400)
        try:
            units = parse_amount(str(body.get("amount") or ""), get_asset(real_asset))
        except AmountError:
            return web.json_response({"error": "invalid_amount"}, status=400)
        if units <= 0:
            return web.json_response({"error": "invalid_amount"}, status=400)
        comment = str(body.get("comment") or "")[:120]
        if real_asset == "TON":
            return web.json_response({"ok": True, "tx": build_ton_transfer_tx(to_addr, units, comment)})
        sender_raw_in = str(body.get("sender") or "").strip()
        try:
            sender_obj, _ = parse_address(sender_raw_in)
        except AddressError:
            return web.json_response({"error": "invalid_sender_address"}, status=400)
        sender_jw: str | None = None
        try:
            sender_jw = await engine.recipient_jetton_wallet(sender_obj.raw, "USDT_TON")
        except Exception:  # noqa: BLE001
            sender_jw = None
        if not sender_jw:
            sender_jw = await swap_svc.resolve_jetton_wallet(USDT_TON_MASTER, sender_obj.friendly(bounceable=False))
        if not sender_jw:
            return web.json_response({"error": "sender_jetton_wallet_unavailable"}, status=503)
        tx = build_jetton_transfer_tx(
            sender_jetton_wallet=sender_jw,
            to_address=to_addr,
            response_address=sender_obj.friendly(bounceable=False),
            jetton_amount=units,
            comment=comment,
            query_id=int(time.time() * 1000) & ((1 << 64) - 1),
        )
        return web.json_response({"ok": True, "tx": tx})

    async def api_swap_tx(request: web.Request) -> web.Response:
        await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        sender = str(body.get("sender") or "").strip()
        from_a = str(body.get("from") or "TON")
        to_a = str(body.get("to") or "USDT")
        amount_s = str(body.get("amount") or "").strip()

        async def _resolve_usdt_jw(owner_raw: str) -> str | None:
            return await engine.recipient_jetton_wallet(owner_raw, "USDT_TON")

        try:
            res = await swap_svc.build_swap_tx(
                from_a, to_a, amount_s, sender, jetton_wallet_resolver=_resolve_usdt_jw,
            )
        except (ValueError, AddressError) as exc:
            return web.json_response({"error": "swap_tx_failed", "detail": str(exc)}, status=400)
        return web.json_response(res)

    async def api_hide_history(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        tracking = str(body.get("tracking_code") or "").strip()
        rng = str(body.get("range") or "").strip().lower()
        now = time.time()
        if tracking:
            if not TRACKING_RE.match(tracking):
                return web.json_response({"error": "invalid_tracking_code"}, status=400)
            it = await store.get_intent_by_tracking(tracking)
            if it is None or user.telegram_id not in (it.payer_user_id, it.recipient_user_id):
                return web.json_response({"error": "not_found"}, status=404)
            n = await store.hide_payments(user.telegram_id, [it.id])
            await store.audit(user.telegram_id, "miniapp.history.hide", "payment", it.id, {"count": n})
            return web.json_response({"hidden": n})
        bounds: dict[str, tuple[float, float]] = {
            "1d": (now - 86400, now + 1),
            "7d": (now - 7 * 86400, now + 1),
            "30d": (now - 30 * 86400, now + 1),
            "old30": (0.0, now - 30 * 86400),
            "all": (0.0, now + 1),
        }
        if rng not in bounds:
            return web.json_response({"error": "invalid_range"}, status=400)
        since, until = bounds[rng]
        ids = await store.payments_in_range(user.telegram_id, since, until)
        n = await store.hide_payments(user.telegram_id, ids)
        await store.audit(user.telegram_id, "miniapp.history.hide_range", "user", str(user.telegram_id),
                          {"range": rng, "count": n})
        return web.json_response({"hidden": n})

    async def api_set_donate(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        raw_slug = body.get("slug")
        raw_bio = body.get("bio")
        slug: str | None = None
        if raw_slug is not None and str(raw_slug).strip():
            slug = str(raw_slug).strip().lower().lstrip("@")
            if not _DONATE_SLUG_RE.match(slug):
                return web.json_response({"error": "invalid_slug"}, status=400)
            ws = [w for w in await store.list_wallets(user.telegram_id) if w.status == "verified"]
            if not ws:
                return web.json_response({"error": "verified_wallet_required"}, status=400)
        bio = (str(raw_bio).strip()[:200] or None) if raw_bio is not None else None
        try:
            updated = await store.set_donate_profile(user.telegram_id, slug, bio)
        except DuplicateError:
            return web.json_response({"error": "slug_taken"}, status=409)
        await store.audit(user.telegram_id, "miniapp.donate.update", "user", str(user.telegram_id), {"slug": slug})
        base = _public_base(settings)
        return web.json_response({
            "donate_slug": updated.donate_slug,
            "donate_bio": updated.donate_bio,
            "donate_bot_url": (f"https://t.me/{settings.bot_username}?start=d_{updated.donate_slug}"
                               if updated.donate_slug and settings.bot_username else None),
            "donate_web_url": (f"{base}/d/{updated.donate_slug}" if updated.donate_slug and base
                               else (f"/d/{updated.donate_slug}" if updated.donate_slug else None)),
        })

    async def api_list_promos(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        promos = await store.list_promo_codes(user.telegram_id)
        return web.json_response({"promos": [{
            "id": p.id, "code": p.code, "discount_percent": p.discount_percent,
            "max_uses": p.max_uses, "used_count": p.used_count,
            "expires_at": int(p.expires_at) if p.expires_at else None,
        } for p in promos]})

    async def api_create_promo(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        if len(await store.list_promo_codes(user.telegram_id)) >= 25:
            return web.json_response({"error": "max_promos_reached"}, status=400)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        code = str(body.get("code") or "").strip().upper()
        if not _PROMO_CODE_RE.match(code):
            return web.json_response({"error": "invalid_code"}, status=400)
        try:
            pct = int(body.get("discount_percent") or 0)
        except (ValueError, TypeError):
            return web.json_response({"error": "invalid_discount"}, status=400)
        if not 1 <= pct <= 95:
            return web.json_response({"error": "discount_out_of_range"}, status=400)
        max_uses: int | None = None
        if body.get("max_uses") is not None:
            try:
                max_uses = int(body["max_uses"])
            except (ValueError, TypeError):
                return web.json_response({"error": "invalid_max_uses"}, status=400)
            if not 1 <= max_uses <= 1_000_000:
                return web.json_response({"error": "max_uses_out_of_range"}, status=400)
        expires_at: float | None = None
        if body.get("expires_days") is not None:
            try:
                days = int(body["expires_days"])
            except (ValueError, TypeError):
                return web.json_response({"error": "invalid_expires_days"}, status=400)
            if not 1 <= days <= 3650:
                return web.json_response({"error": "expires_days_out_of_range"}, status=400)
            expires_at = time.time() + days * 86400
        try:
            p = await store.create_promo_code(user.telegram_id, code, pct, max_uses=max_uses, expires_at=expires_at)
        except DuplicateError:
            return web.json_response({"error": "code_exists"}, status=409)
        await store.audit(user.telegram_id, "miniapp.promo.create", "promo", str(p.id), {"code": p.code, "pct": pct})
        return web.json_response({
            "id": p.id, "code": p.code, "discount_percent": p.discount_percent,
            "max_uses": p.max_uses, "used_count": p.used_count,
            "expires_at": int(p.expires_at) if p.expires_at else None,
        }, status=201)

    async def api_delete_promo(request: web.Request) -> web.Response:
        user, _ = await _auth_webapp(request)
        try:
            pid = int(request.match_info["id"])
        except ValueError:
            return web.json_response({"error": "invalid_id"}, status=400)
        ok = await store.delete_promo_code(user.telegram_id, pid)
        if not ok:
            return web.json_response({"error": "not_found"}, status=404)
        await store.audit(user.telegram_id, "miniapp.promo.delete", "promo", str(pid))
        return web.json_response({"deleted": True})

    app.router.add_get("/app", app_page)
    app.router.add_get("/app/", app_page)
    app.router.add_get("/tonconnect-manifest.json", tonconnect_manifest)
    app.router.add_get("/icon.svg", icon_svg)
    app.router.add_get("/api/app/bootstrap", api_bootstrap)
    app.router.add_get("/api/app/balances", api_balances)
    app.router.add_get("/api/app/wallet-balance", api_wallet_balance)
    app.router.add_get("/api/app/markets", api_markets)
    app.router.add_post("/api/app/pos", api_pos_create)
    app.router.add_get("/api/app/swap/quote", api_swap_quote)
    app.router.add_post("/api/app/swap/tx", api_swap_tx)
    app.router.add_post("/api/app/send-links", api_send_links)
    app.router.add_post("/api/app/send-tx", api_send_tx)
    app.router.add_post("/api/app/history/hide", api_hide_history)
    app.router.add_post("/api/app/donate", api_set_donate)
    app.router.add_get("/api/app/promos", api_list_promos)
    app.router.add_post("/api/app/promos", api_create_promo)
    app.router.add_delete("/api/app/promos/{id}", api_delete_promo)
    app.router.add_post("/api/app/links", api_create_link)
    app.router.add_post("/api/app/links/{id}/toggle", api_toggle_link)
    app.router.add_delete("/api/app/links/{id}", api_delete_link)
    app.router.add_get("/api/app/links/{code}/qr", api_link_qr)
    app.router.add_post("/api/app/orders/{tracking}/cancel", api_cancel_order)
    app.router.add_post("/api/app/api-keys", api_create_key)
    app.router.add_get("/api/app/api-keys/{id}/reveal", api_reveal_key)
    app.router.add_delete("/api/app/api-keys/{id}", api_revoke_key)
    app.router.add_post("/api/app/language", api_set_language)
    app.router.add_post("/api/app/privacy", api_set_privacy)
