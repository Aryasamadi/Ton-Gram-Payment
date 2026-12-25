"""Ton Gram Payment: user-facing Persian texts and formatting helpers (Telegram HTML parse mode).

Style rules: short screens, one idea per line, bold for labels, <code> for anything the user copies
(addresses, amounts, codes), <blockquote> for warnings and explanations. Every screen stays well under
Telegram's 4096-character limit. Persian sentences never start with a Latin word (it breaks RTL
layout): put a Persian word first.
"""
from __future__ import annotations

import html
from decimal import Decimal
from urllib.parse import quote
import time

from ..assets import format_amount, get_asset, is_tron_asset, label as asset_label
from ..i18n import N_, tr
from ..payments.states import label
from ..services.prices import fmt_usd, usd_value
from ..store.models import Intent, PaymentLink, User, Wallet
from ..ton.address import parse_address
from ..ton.units import format_ton


def e(v: object) -> str:
    return html.escape("" if v is None else str(v), quote=False)


def ts(t: float | int | None) -> str:
    if not t:
        return "—"
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(float(t)))


def day(t: float | int | None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(float(t))) if t else "—"


def friendly(raw: str | None, bounceable: bool = True) -> str:
    if not raw:
        return "—"
    try:
        return parse_address(raw)[0].friendly(bounceable=bounceable)
    except ValueError:
        return raw


def explorer_for(it: Intent, s: object) -> str:
    """Transaction explorer URL template for the payment's network (TON or TRON)."""
    if is_tron_asset(it.asset):
        return str(getattr(s, "tron_explorer_tx_url", "https://tronscan.org/#/transaction/{hash}"))
    return str(getattr(s, "explorer_tx_url", "https://tonviewer.com/transaction/{hash}"))


def explorer_url(it: Intent, s: object) -> str | None:
    """Public page of the payment's on-chain transaction (Tonviewer / Tronscan), or None before it is matched.

    Only https URLs are returned (Telegram url buttons require it); the hash is the chain's own hex id."""
    h = it.matched_tx_hash
    if not h or not all(c in "0123456789abcdefABCDEF" for c in h):
        return None
    url = explorer_for(it, s).replace("{hash}", h)  # no str.format on config values
    return url if url.startswith("https://") else None


def short_addr(addr: str | None) -> str:
    return f"{addr[:6]}…{addr[-6:]}" if addr and len(addr) > 14 else (addr or "—")


def ton(nano: int | None) -> str:
    return f"{format_ton(nano)} TON" if nano is not None else "—"


def money(units: int | None, asset: str | None = "TON") -> str:
    """Amount with its unit, e.g. ``12.5 USDT`` (smallest units -> decimal, asset-aware)."""
    return format_amount(units, asset or "TON", symbol=True) if units is not None else "—"


def amt(units: int | None, asset: str | None = "TON") -> str:
    return format_amount(units, asset or "TON") if units is not None else "—"


def unit(asset: str | None) -> str:
    return asset_label(asset or "TON")


# ------------------------------------------------------------------ identity labels
IDENTITY = {
    "telegram_attested": N_("✅ تأییدشده (پرداخت از داخل تلگرام)"),
    "wallet_verified": N_("✅ تأییدشده (از کیف پول تأییدشدهٔ خودش)"),
    "unproven": N_("☑️ کاربر ربات (با کد پیگیری پرداخت کرد)"),
    "anonymous": N_("❔ ناشناس"),
    "pending": "—",
}

WALLET_STATUS = {"verified": N_("✅ تأییدشده"), "unverified": N_("⚠️ تأییدنشده"), "removed": N_("حذف‌شده")}
WALLET_METHOD = {"sign_data": N_("با امضای کیف پول"), "micro_payment": N_("با پرداخت آزمایشی از همین کیف پول")}

# ------------------------------------------------------------------ onboarding
def WELCOME() -> str:
    return tr(
        "💎 <b>به Ton Gram Payment خوش آمدید</b>\n"
        "\n"
        "پلتفرم <b>مدیریت درآمد، دارایی و تسویهٔ مستقیم رمزارزی</b> روی شبکه‌های <b>TON</b> و <b>TRON</b> در دل تلگرام. فرقی "
        "ندارد دریافت‌کننده باشید یا پرداخت‌کننده؛ هر انتقال بدون واسطه بین کیف پول‌ها انجام می‌شود، روی بلاکچین قطعی می‌گردد "
        "و با رسید رسمی برای هر دو طرف ثبت می‌شود.\n"
        "\n"
        "<blockquote>غیرامانی · کارمزد ۰٪ · شفاف و آنی</blockquote>\n"
        "📘 راهنما: /help"
    )


def ASK_NAME() -> str:
    return tr("✍️ <b>نام شما در ربات</b>\n\n"
              "نامی را بفرستید که طرف مقابل در رسیدها ببیند (۱ تا ۳۲ نویسه). نام مستعار هم مجاز است.\n"
              "<blockquote>نام هر کاربر یکتاست و هر ۳ روز یک بار قابل تغییر است.</blockquote>")
def NAME_TAKEN() -> str:
    return tr("❌ این نام را کاربر دیگری انتخاب کرده است. نام دیگری بفرستید یا /cancel.")


def NAME_SAME() -> str:
    return tr("ℹ️ نام شما همین است و تغییری نکرد.")


def NAME_LOCKED(until: float) -> str:
    return tr("⏳ نام را هر ۳ روز فقط یک بار میتوانید تغییر دهید.\nتغییر بعدی از {p0} ممکن است.", p0=day(until))


def NAME_INVALID() -> str:
    return tr("❌ نام نامعتبر است (۱ تا ۳۲ نویسه، بدون &lt; و &gt;). دوباره بفرستید یا /cancel.")

def TERMS() -> str:
    return tr(
        "📜 <b>قوانین و شرایط استفاده از Ton Gram Payment</b>\n"
        "\n"
        "با استفاده از این پلتفرم برای <b>مدیریت درآمد، دارایی و تسویهٔ مستقیم رمزارزی</b>، شرایط زیر را می‌پذیرید:\n"
        "\n"
        "<b>۱. کاملاً غیرامانی و بدون کارمزد:</b> ربات هرگز وجهی نزد خود نگه نمی‌دارد، کارمزدی نمی‌گیرد و به کیف پول یا کلید "
        "خصوصی شما دسترسی ندارد؛ تمام انتقال‌ها مستقیم روی بلاکچین انجام می‌شود و فقط کارمزد عادی شبکه پرداخت می‌گردد.\n"
        "<b>۲. برگشت‌ناپذیری تراکنش‌ها:</b> مسئولیت بررسی دقیق آدرس، شبکه (TON یا TRON)، مبلغ و کد پیگیری (Memo) پیش از ارسال "
        "بر عهدهٔ کاربر است؛ تراکنش‌های بلاکچین قابل لغو یا بازگشت نیستند.\n"
        "<b>۳. ثبت سوابق و حریم خصوصی:</b> جزئیات سفارش و شناسهٔ تراکنش برای صدور رسید و گزارش‌های مالی ثبت می‌شود. طرف مقابل "
        "تنها نام نمایشی شما را می‌بیند و شناسهٔ عددی تلگرام شما هرگز به دیگران نمایش داده نمی‌شود.\n"
        "<b>۴. استفادهٔ قانونی:</b> استفاده از سرویس برای کلاهبرداری، فیشینگ، پول‌شویی یا هرگونه فعالیت غیرقانونی مجاز نیست؛ "
        "در صورت گزارش یا مشاهدهٔ تخلف، دسترسی به‌طور موقت محدود می‌شود و بررسی و رفع محدودیت توسط مدیریت انجام خواهد شد.\n"
        "\n"
        "<blockquote>برای شروع و استفاده از امکانات ربات، پذیرش این قوانین الزامی است.</blockquote>"
    )


def TERMS_REJECTED() -> str:
    return tr("⛔️ <b>قوانین پذیرفته نشد</b>\n\n"
                      "تا وقتی قوانین را نپذیرید، ساخت لینک، ثبت کیف پول و پرداخت ممکن نیست.\n"
                      "هر زمان خواستید دوباره مرور کنید.")


def ready_text(user: User) -> str:
    return (tr("✅ حساب شما آماده است، <b>{p0}</b>.\n\n• برای <b>دریافت پول</b>: اول کیف پول خود را تأیید کنید، سپس لینک پرداخت "
               "بسازید.\n• برای <b>پرداخت</b>: لینک پرداختی را که دریافت‌کننده فرستاده باز کنید.",
               p0=e(user.display_name or user.tg_name)))


def home_text(user: User, today: str = "—", open_count: int = 0, links: int = 0) -> str:
    """v1.8.0: a friendlier main menu with a small report (today's income, open orders, active links)."""
    return tr("💎 <b>Ton Gram Payment</b>\n👋 سلام <b>{p0}</b>\n\n"
              "<blockquote>📊 <b>گزارش امروز</b>\n"
              "💰 دریافتی: {p1}\n"
              "⏳ سفارش‌های باز: {p2}\n"
              "🔗 لینک‌های فعال: {p3}</blockquote>\n\n"
              "<i>برای پرداخت، لینک پرداخت فرستاده‌شده را باز کنید.</i>\n"
              "<i>📘 راهنمای کامل: /help</i>",
              p0=e(user.display_name or user.tg_name), p1=today, p2=open_count, p3=links)


def profile_text(user: User, wallets: list[Wallet], today: str = "") -> str:
    """Structured profile card: alias, ID, @username, privacy mode, member since, wallets, today's income."""
    verified = sum(1 for w in wallets if w.status == "verified")
    uname = f"@{e(user.username)}" if user.username else "—"
    priv = tr("🔓 نام مستعار + نام کاربری") if user.show_username else tr("🔒 فقط نام مستعار (هویت تلگرام مخفی)")
    lines = [
        tr("👤 <b>پروفایل من</b>"),
        "",
        "<blockquote>" + "\n".join([
            tr("🏷 <b>نام نمایشی:</b> {p0}", p0=e(user.display_name or "—")),
            tr("🆔 <b>شناسهٔ تلگرام:</b> <code>{p0}</code>", p0=user.telegram_id),
            tr("📎 <b>نام کاربری:</b> {p0}", p0=uname),
            tr("📅 <b>عضویت از:</b> {p0}", p0=day(user.registered_at)),
            tr("🛡 <b>حریم خصوصی:</b> {p0}", p0=priv),
        ]) + "</blockquote>",
        "",
        tr("📊 <b>وضعیت حساب</b>"),
        tr("👛 کیف پول‌ها: <b>{p0}</b> ({p1} تأییدشده)", p0=len(wallets), p1=verified),
    ]
    if today:
        lines.append(tr("💰 دریافتی امروز: <b>{p0}</b>", p0=today))
    return "\n".join(lines)


def income_text(totals: dict[str, int], usd: object) -> str:
    """«1 TON + 5 USDT (≈ $7.00)» or «—» when nothing was received."""
    parts = [format_amount(v, a, symbol=True) for a, v in sorted(totals.items()) if v > 0]
    if not parts:
        return "—"
    return " + ".join(parts) + (f" (≈ {fmt_usd(usd)})" if usd is not None else "")  # type: ignore[arg-type]


def assets_text(rows: list[tuple[Wallet, dict[str, int | None]]], rates: dict[str, object]) -> str:
    """v1.7.0: «My assets» block of the profile: the live balance of each verified wallet, with its USD value."""
    if not rows:
        return tr("\n\n💎 <b>موجودی کیف پول‌ها</b>\n<blockquote>هنوز کیف پول تأییدشده‌ای ندارید.</blockquote>")
    body: list[str] = []
    total = Decimal(0)
    for w, bal in rows:
        body.append(f"👛 <code>{e(short_addr(w.address_friendly))}</code>")
        for asset, units in bal.items():
            if units is None:
                body.append(f"  • {unit(asset)}: —")
                continue
            v = usd_value(units, asset, rates.get(asset))  # type: ignore[arg-type]
            if v is not None:
                total += v
            usd_part = f" (≈ {fmt_usd(v)})" if v is not None else ""
            body.append(f"  • <b>{amt(units, asset)} {unit(asset)}</b>{usd_part}")
    body.append("━━━━━━━━━━")
    body.append(tr("💵 <b>مجموع تقریبی:</b> <b>{p0}</b>", p0=fmt_usd(total)))
    return tr("\n\n💎 <b>موجودی کیف پول‌ها</b>\n") + "<blockquote>" + "\n".join(body) + "</blockquote>"


# ------------------------------------------------------------------ wallets
def wallet_line(w: Wallet) -> str:
    star = "⭐ " if w.is_default else ""
    lbl = f" — {e(w.label)}" if w.label else ""
    how = f" ({tr(WALLET_METHOD[w.method])})" if w.status == "verified" and w.method in WALLET_METHOD else ""
    return f"{star}<code>{e(w.address_friendly)}</code>{lbl}\n    {tr(WALLET_STATUS.get(w.status, w.status))}{how}"


def wallets_text(ws: list[Wallet], page: int, pages: int) -> str:
    head = tr("👛 <b>کیف پول‌های من</b>")
    if not ws:
        return (head + tr("\n\nهنوز کیف پولی ثبت نکرده‌اید.\n\n"
                "<blockquote>برای دریافت پول، آدرس کیف پول TON خود را اضافه و سپس تأیید کنید. "
                "فرق کیف پول‌ها در /help توضیح داده شده است.</blockquote>"))
    lines = [head + (tr(" · صفحهٔ {p0} از {p1}", p0=page + 1, p1=pages) if pages > 1 else ""), ""]
    for w in ws:
        star = "⭐ " if w.is_default else ""
        lines.append(f"{star}{tr(WALLET_STATUS.get(w.status, w.status))} <code>{e(short_addr(w.address_friendly))}</code>")
    lines.append(tr("\nبرای مدیریت، روی کیف پول بزنید."))
    return "\n".join(lines)


def wallet_view(w: Wallet) -> str:
    how = tr(WALLET_METHOD.get(w.method, N_("ورود دستی"))) if w.status == "verified" else tr("هنوز تأیید نشده")
    text = (tr("👛 <b>جزئیات کیف پول</b>\n\n<b>آدرس:</b>\n<code>{p0}</code>\n\n<b>وضعیت:</b> {p1}\n<b>روش تأیید:</b> {p2}\n"
               "<b>پیش‌فرض:</b> {p3}\n<b>ثبت:</b> {p4}",
               p0=e(w.address_friendly), p1=tr(WALLET_STATUS.get(w.status, w.status)), p2=how,
               p3=tr('بله ⭐') if w.is_default else tr('خیر'), p4=day(w.created_at)))
    if w.status != "verified":
        text += (tr("\n\n<blockquote>تا تأیید نشود، نمی‌توانید با این آدرس لینک پرداخت بسازید و پرداخت‌های شما از "
                 "این کیف پول «اثبات‌نشده» ثبت می‌شوند.</blockquote>"))
    return text


def ASK_ADDRESS() -> str:
    return tr("➕ <b>افزودن کیف پول</b>\n\n"
              "آدرس کیف پول TON خود را بفرستید (با <code>UQ</code> یا <code>EQ</code> شروع میشود).\n"
              "<blockquote>کیف پول امانی (مثل @wallet) قابل تأیید نیست؛ /help را ببینید.</blockquote>")
def ask_address(tron: bool = False) -> str:
    text = ASK_ADDRESS()
    if tron:
        text += tr("\n\n🔴 <b>کیف پول ترون</b>\nآدرس ترون (۳۴ نویسه، با <code>T</code> شروع میشود) را هم میتوانید بفرستید. برای تأیید "
                   "آن باید کمی USDT روی ترون و مقداری TRX برای کارمزد شبکه داشته باشید.")
    return text


def tron_micropay_instructions(address: str, amount_units: int, expires_at: float) -> str:
    return tr("💸 <b>تأیید کیف پول ترون با پرداخت آزمایشی</b>\n\n<b>از این کیف پول:</b>\n<code>{p0}</code>\n\n<b>دقیقاً این "
              "مقدار USDT (TRC-20) را بفرستید:</b>\n<code>{p1}</code> USDT\n\n<b>به همین آدرس (به خودتان):</b>\n"
              "<code>{p0}</code>\n\n<blockquote>• فقط USDT اصلی روی ترون (TRC-20) قبول است؛ TRX یا توکن دیگر حساب نمیشود.\n"
              "• همهٔ ارقام اعشار را دقیق وارد کنید؛ همین مبلغ یکتا اثبات است.\n• مبلغ به خودتان برمیگردد؛ فقط کارمزد "
              "شبکهٔ ترون (TRX یا Energy) کم میشود. کارمزد را شبکه میگیرد، نه ربات.\n• تأیید پس از نهایی شدن بلوک (حدود "
              "یک دقیقه) انجام میشود.\n• مهلت: تا {p2}</blockquote>\n\nپس از ارسال، «بررسی پرداخت آزمایشی» را بزنید.",
              p0=e(address), p1=format_amount(amount_units, "USDT_TRON"), p2=ts(expires_at))


def ASK_LINK_ASSET_TRON() -> str:
    return tr("💱 <b>ارز لینک</b>\n\nاین لینک به کدام ارز پول دریافت کند؟\n<blockquote>آدرس دریافت همان کیف پول تأییدشدهٔ شما روی "
              "شبکهٔ ترون است. برای USDT فقط USDT اصلی (قرارداد رسمی Tether روی TRC-20) پذیرفته میشود؛ توکنهای همنام "
              "جعلی نادیده گرفته میشوند.</blockquote>")


def tron_checkout_text(it: Intent) -> str:
    if it.asset == "TRX":
        how = tr("<b>یادداشت (Memo):</b> <code>{p0}</code>\n\n<blockquote>• اگر کیف پول شما فیلد یادداشت (Memo/Note) دارد، همین "
                 "کد را بنویسید؛ بدون آن، پرداخت فقط وقتی به نام شما ثبت میشود که از کیف پول ترون تأییدشدهٔ خودتان باشد.\n"
                 "• دقیقاً همین مقدار TRX را بفرستید. کارمزد را شبکهٔ ترون میگیرد، نه ربات.</blockquote>", p0=e(it.comment))
    else:
        how = tr("<blockquote>• فقط USDT اصلی روی ترون (TRC-20) را <b>از کیف پول ترون تأییدشدهٔ خودتان</b> بفرستید؛ این انتقال "
                 "متن پیام ندارد و فقط از همان کیف پول به نام شما ثبت میشود.\n• برای کارمزد شبکه کمی TRX (یا Energy) لازم است؛ "
                 "کارمزد را شبکه میگیرد، نه ربات.</blockquote>")
    return tr("🧾 <b>آمادهٔ پرداخت روی ترون</b>\n\n<b>مبلغ:</b> <code>{p0}</code> {p1}\n<b>به آدرس:</b>\n<code>{p2}</code>\n"
              "<b>کد پیگیری:</b> <code>{p3}</code>\n<b>مهلت:</b> تا {p4}\n\n{p5}\n\nپس از پرداخت و نهایی شدن بلوک (حدود یک "
              "دقیقه)، «بررسی وضعیت» را بزنید.",
              p0=amt(it.amount_nano, it.asset), p1=unit(it.asset), p2=e(it.recipient_address_raw),
              p3=e(it.tracking_code), p4=ts(it.expires_at), p5=how)


def wallet_added(address: str) -> str:
    return (tr("✅ <b>کیف پول اضافه شد</b>\n<code>{p0}</code>\n\nوضعیت: ⚠️ تأییدنشده\nبرای تأیید، یک «پرداخت آزمایشی» کوچک از همین کیف "
               "پول به خودش بفرستید. مبلغ به خودتان برمی‌گردد و فقط کارمزد شبکه کم می‌شود.",
               p0=e(address)))


def WALLET_DELETE_CONFIRM() -> str:
    return tr("🗑 <b>حذف کیف پول؟</b>\n\n"
                             "<blockquote>⚠️ با حذف، تأیید این آدرس از بین می‌رود و برای استفادهٔ دوباره باید دوباره "
                             "تأییدش کنید. لینک‌های قبلی همچنان به همان آدرس پول دریافت می‌کنند؛ اگر نمی‌خواهید، "
                             "آن‌ها را هم غیرفعال کنید.</blockquote>")


def micropay_instructions(address_friendly: str, amount_nano: int, code: str, expires_at: float) -> str:
    return (tr("💸 <b>تأیید کیف پول با پرداخت آزمایشی</b>\n\n<b>از این کیف پول:</b>\n<code>{p0}</code>\n\n<b>دقیقاً این مبلغ را "
               "بفرستید:</b>\n<code>{p1}</code> TON\n\n<blockquote>• بهتر است به <b>آدرس خودتان</b> بفرستید تا مبلغ به خودتان برگردد "
               "و فقط کارمزد شبکه کم شود.\n• همهٔ ارقام اعشار را دقیق وارد کنید؛ همین مبلغ یکتا اثبات است. مبلغ گرد (مثلاً 0.1) "
               "پذیرفته نمی‌شود.\n• اگر کیف پول فیلد پیام (Comment) دارد، این کد را هم بنویسید (اختیاری): <code>{p2}</code>\n• "
               "مهلت: تا {p3}</blockquote>\n\nپس از ارسال، «بررسی پرداخت آزمایشی» را بزنید.",
               p0=e(address_friendly), p1=format_ton(amount_nano), p2=e(code), p3=ts(expires_at)))


def MICROPAY_PICK() -> str:
    return tr("💸 <b>تأیید با پرداخت آزمایشی</b>\n\n"
                     "کدام کیف پول را می‌خواهید تأیید کنید؟")
def MICROPAY_BUSY() -> str:
    return tr("⏳ برای این آدرس یک درخواست تأیید باز از حساب دیگری وجود دارد. پس از پایان مهلت آن دوباره "
                     "تلاش کنید.")

def WIDGET_UNAVAILABLE_SIGN() -> str:
    return tr("⚠️ <b>تأیید با امضا فعلاً در دسترس نیست</b>\n\n"
        "تلگرام اجازهٔ ارسال Widget را به این چت نمی‌دهد و امضا (signData) فقط داخل Widget کار می‌کند.\n\n"
        "<blockquote>به‌جای آن از «💸 تأیید با پرداخت آزمایشی» استفاده کنید؛ بدون Widget و بدون امضا کار می‌کند.</blockquote>")

# ------------------------------------------------------------------ links
def link_status(x: PaymentLink) -> str:
    return tr("🟢 فعال") if x.status == "active" else tr("⏸ غیرفعال")


def link_amount(x: PaymentLink) -> str:
    if x.usd_price_cents is not None:
        return f"{fmt_usd(Decimal(x.usd_price_cents) / 100)} · {unit(x.asset)}"
    if x.fixed_amount_nano:
        return money(x.fixed_amount_nano, x.asset)
    return tr("مبلغ آزاد") + (f" · {unit(x.asset)}" if x.asset != "TON" else "")


def links_text(ls: list[PaymentLink], page: int, pages: int) -> str:
    head = tr("🔗 <b>لینک‌های پرداخت</b>")
    if not ls:
        return (head + tr("\n\nهنوز لینکی نساخته‌اید.\n\n"
                "<blockquote>لینک پرداخت را در کانال یا برای پرداخت‌کننده بفرستید؛ او با باز کردن لینک، "
                "نام و آدرس تأییدشدهٔ شما را می‌بیند و پرداخت می‌کند.</blockquote>"))
    lines = [head + (tr(" · صفحهٔ {p0} از {p1}", p0=page + 1, p1=pages) if pages > 1 else ""), ""]
    for x in ls:
        lines.append(f"{link_status(x)} · <b>{e(link_amount(x))}</b> · <code>…{e(x.code[-6:])}</code>")
    lines.append(tr("\nبرای مشاهده و مدیریت، روی لینک بزنید."))
    return "\n".join(lines)


def link_view(x: PaymentLink, url: str, paid_count: int, *, web_url: str | None = None) -> str:
    _ = web_url  # web payment page is accessed via the inline button, no duplicate URL line needed
    text = tr("🔗 <b>جزئیات لینک پرداخت</b>\n\n<b>وضعیت:</b> {p0}\n<b>مبلغ:</b> {p1}\n<b>آدرس دریافت:</b>\n<code>{p2}</code>\n"
              "<b>پرداخت‌های موفق:</b> {p3}\n<b>ساخت:</b> {p4}\n\n<b>لینک:</b>\n<code>{p5}</code>",
              p0=link_status(x), p1=e(link_amount(x)), p2=e(friendly(x.recipient_address_raw)), p3=paid_count, p4=day(x.created_at),
              p5=e(url))
    if x.webhook_url:
        text += "\n" + tr("<b>🌐 وب‌هوک:</b> <code>{p0}</code>", p0=e(x.webhook_url))
    if x.vip_chat_id is not None:
        text += "\n" + tr("<b>🎟 کانال VIP:</b> {p0}", p0=e(x.vip_chat_title or str(x.vip_chat_id)))
    return text


def link_created(url: str, x: PaymentLink, usd_now: str = "", *, web_url: str | None = None) -> str:
    _ = web_url
    return tr("✅ <b>لینک پرداخت ساخته شد</b>\n\n<b>مبلغ:</b> {p0}\n<b>لینک:</b>\n{p1}\n\n<blockquote>این لینک را منتشر کنید. آدرس "
              "دریافت آن ثابت است و تغییر نمی‌کند.</blockquote>",
              p0=e(link_amount(x)) + usd_now, p1=e(url))


def usd_now(units: int | None, asset: str, rate: object) -> str:
    """v1.8.0: « (≈ $1.00 now)» at the current rate, for amounts that are not paid yet; empty without a rate."""
    v = usd_value(units, asset, rate) if units and rate is not None else None  # type: ignore[arg-type]
    return tr(" (≈ {p0} به نرخ فعلی)", p0=fmt_usd(v)) if v is not None else ""


def LINK_INVALID() -> str:
    return tr("⛔️ <b>این لینک پرداخت معتبر یا فعال نیست.</b>\n\nممکن است لینک قدیمی باشد، حذف یا غیرفعال شده باشد، یا کامل کپی "
              "نشده باشد. از دریافتکننده بخواهید لینک تازه بفرستد و همان را باز کنید.")


def LINK_DELETE_CONFIRM() -> str:
    return tr("🗑 <b>حذف لینک؟</b>\n\n"
                           "<blockquote>⚠️ لینک حذف‌شده دیگر کار نمی‌کند و قابل بازگرداندن نیست. تاریخچهٔ پرداخت‌های "
                           "آن حفظ می‌شود. اگر فقط موقتاً نمی‌خواهید پول دریافت کنید، «غیرفعال‌سازی» را بزنید.</blockquote>")

def NEED_VERIFIED() -> str:
    return tr("🔐 <b>کیف پول تأییدشده لازم است</b>\n\n"
                     "برای ساخت لینک پرداخت، اول یکی از کیف پول‌های خود را تأیید کنید.")

def ask_link_amount(asset: str = "TON") -> str:
    return tr("💰 <b>مبلغ لینک</b>\n\n• مبلغ ثابت به {p0}: مثلاً <code>2.5</code>\n• قیمت به دلار: مثلاً <code>$10</code>؛ هنگام "
              "پرداخت با نرخ همان لحظه به {p0} تبدیل میشود.\n• یا «مبلغ آزاد» را بزنید تا پرداختکننده مبلغ را وارد کند.",
              p0=unit(asset))


def ASK_LINK_ASSET() -> str:
    return tr("💱 <b>ارز لینک</b>\n\nاین لینک به کدام ارز پول دریافت کند؟\n<blockquote>آدرس دریافت همان کیف پول تأییدشدهٔ شما روی شبکهٔ "
              "TON است. برای USDT فقط USDT اصلی (قرارداد رسمی Tether) پذیرفته میشود؛ توکنهای همنام جعلی نادیده گرفته "
              "میشوند.</blockquote>")

# ------------------------------------------------------------------ paying
def recipient_card(owner: User | None, address_raw: str, verified: bool, fixed_amount: int | None,
                   asset: str = "TON", usd: str = "") -> str:
    name = e(owner.public_label) if owner else "—"
    lines = [
        tr("💳 <b>پرداخت {p0}</b>\n", p0=unit(asset)),
        tr("<b>دریافت‌کننده:</b> {p0}", p0=name),
        tr("<b>عضو از:</b> {p0}", p0=day(owner.registered_at) if owner else '—'),
        tr("<b>آدرس دریافت:</b>\n<code>{p0}</code>", p0=e(friendly(address_raw))),
        tr("<b>وضعیت آدرس:</b> ") + (tr("✅ کنترل آن توسط دریافت‌کننده اثبات شده") if verified else
                                 tr("⚠️ تأییدنشده — آدرس را با دریافت‌کننده چک کنید")),
    ]
    if fixed_amount:
        lines.append(tr("<b>مبلغ:</b> <code>{p0}</code> {p1}", p0=amt(fixed_amount, asset), p1=unit(asset)) + usd)
    if is_tron_asset(asset):
        lines.append(tr("<blockquote>⚠️ این آدرس روی شبکهٔ ترون (TRON) است. فقط از کیف پول ترون بفرستید؛ انتقال از شبکهٔ "
                        "دیگر به این آدرس نمیرسد. برای USDT فقط USDT اصلی (قرارداد رسمی Tether روی TRC-20) حساب "
                        "میشود.</blockquote>"))
    elif asset != "TON":
        lines.append(tr("<blockquote>⚠️ فقط USDT اصلی روی شبکهٔ TON پذیرفته میشود. ارز USDT روی شبکههای دیگر (مثلاً TRON یا اتریوم) یا "
                        "توکن جعلی همنام به این آدرس نمیرسد یا پرداخت حساب نمیشود.</blockquote>"))
    lines.append(tr("\n<blockquote>نام دریافت‌کننده انتخابی خود اوست؛ مطمئن شوید همان کسی است که می‌خواهید به او "
                 "پول بدهید.</blockquote>"))
    return "\n".join(lines)


def ask_pay_amount(asset: str = "TON") -> str:
    return tr("💰 مبلغ را به {p0} بفرستید (مثلاً <code>2.5</code>) یا /cancel.", p0=unit(asset))


def checkout_text(it: Intent, payer_has_verified: bool, usd: str = "") -> str:
    if it.asset == "TON":
        tip = (tr("کیف پول شما تأییدشده است؛ بدون Comment هم می‌توانید واریز کنید. پس از ارسال، «بررسی وضعیت» را بزنید.")
               if payer_has_verified else
               tr("کد <code>{p0}</code> را در فیلد Comment قرار دهید (در «پرداخت دستی» خودکار پر می‌شود). "
                  "پس از ارسال، «بررسی وضعیت» را بزنید.", p0=e(it.comment)))
    else:
        tip = tr("دقیقاً همین مبلغ USDT (شبکهٔ TON) را ارسال کنید و کد <code>{p0}</code> را در Comment بگذارید.",
                 p0=e(it.comment))
    return (tr("💎 <b>آمادهٔ پرداخت</b>\n\n"
               "<b>مبلغ:</b> <code>{p0}</code> {p1}\n"
               "<b>آدرس مقصد:</b>\n<code>{p2}</code>\n"
               "<b>کد پیگیری (Comment):</b> <code>{p3}</code>\n"
               "<b>مهلت پرداخت:</b> {p4}\n\n"
               "<blockquote>{p5}</blockquote>",
               p0=amt(it.amount_nano, it.asset), p1=unit(it.asset) + usd,
               p2=e(friendly(it.recipient_address_raw)), p3=e(it.comment),
               p4=ts(it.expires_at), p5=tip))


def intent_caption(it: Intent, usd: str = "") -> str:
    return tr("کد پیگیری: <code>{p0}</code>\nمبلغ: <b>{p1} {p3}</b>\nبه: <code>{p2}</code>\nاگر Widget نمایش داده نمیشود، از دکمههای "
              "زیر استفاده کنید.",
              p0=e(it.tracking_code), p1=amt(it.amount_nano, it.asset), p2=e(friendly(it.recipient_address_raw)),
              p3=unit(it.asset) + usd)


def manual_pay_text(it: Intent, ton_link: str) -> str:
    return tr("📋 <b>پرداخت دستی</b>\n\n<b>آدرس:</b>\n<code>{p0}</code>\n<b>مبلغ دقیق:</b> <code>{p1}</code> {p4}\n"
              "<b>کد پیگیری (Comment):</b> <code>{p2}</code>\n\n<b>لینک "
              "انتقال:</b>\n<code>{p3}</code>\n\n<blockquote>روی هر مقدار بزنید تا کپی شود.</blockquote>",
              p0=e(friendly(it.recipient_address_raw)), p1=amt(it.amount_nano, it.asset), p2=e(it.comment),
              p3=e(ton_link), p4=unit(it.asset))


def WIDGET_UNAVAILABLE_PAY() -> str:
    return tr("<blockquote>ابزار پرداخت داخل چت (Widget) در اینجا در دسترس نیست؛ از دکمه‌های زیر استفاده کنید.</blockquote>")

# ------------------------------------------------------------------ history & receipts
def payments_text(lines: list[str], page: int, pages: int, query: str | None = None) -> str:
    head = tr("🧾 <b>تاریخچهٔ پرداخت‌ها</b>")
    if query:
        head += "\n" + tr("🔎 نتیجهٔ جستجو برای: <code>{p0}</code>", p0=e(query))
    if not lines:
        return head + (tr("\n\nپرداختی با این مشخصات پیدا نشد.") if query else tr("\n\nهنوز پرداختی ندارید."))
    return "\n\n".join([head + (tr(" · صفحهٔ {p0} از {p1}", p0=page + 1, p1=pages) if pages > 1 else "")] + lines)


def HISTORY_TOOLS() -> str:
    return tr("⚙️ <b>ابزارهای تاریخچه</b>\n\nجستجو، گزارش Excel یا پاکسازی تاریخچه را انتخاب کنید.")


def EDIT_LINK_AMOUNT(x: PaymentLink) -> str:
    return tr("✏️ <b>ویرایش مبلغ لینک</b>\n\n<b>مبلغ فعلی:</b> {p0}\n\nمبلغ تازه را به {p1} بفرستید (مثلاً <code>2.5</code>) یا قیمت "
              "دلاری مثل <code>$10</code>.\n<blockquote>پرداختهایی که قبلاً شروع شدهاند با همان مبلغ قبلی میمانند.</blockquote>",
              p0=e(link_amount(x)), p1=unit(x.asset))


def CLEANUP_ONE_CONFIRM(code: str) -> str:
    return tr("🗑 <b>حذف از تاریخچهٔ من؟</b>\n\nپرداخت <code>{p0}</code> از تاریخچه، جستجو و گزارشهای شما حذف میشود. رسید طرف مقابل "
              "و ثبت روی بلاکچین دستنخورده میماند. این کار برگشت ندارد.", p0=e(code))


def CLEANUP_MENU() -> str:
    return tr("🧹 <b>پاکسازی سریع تاریخچه</b>\n\nبازهٔ مورد نظر را با یک لمس انتخاب کنید (فقط از تاریخچهٔ شما پاک می‌شود؛ "
              "رسید طرف مقابل و ثبت روی بلاکچین دست‌نخورده می‌ماند).\n\n"
              "<blockquote>همچنین می‌توانید بازهٔ دلخواه به میلادی بفرستید، مثلاً: <code>2026-01-01 2026-03-31</code></blockquote>")


def CLEANUP_RANGE_PROMPT() -> str:
    return tr("🧹 <b>پاکسازی تاریخچه</b>\n\nبازهٔ تاریخ را به میلادی بفرستید، مثلاً:\n<code>2026-01-01 2026-03-31</code>\n\n"
              "<blockquote>برای حذف یک پرداخت، آن را از تاریخچه باز کنید و «حذف از تاریخچهٔ من» را بزنید.</blockquote>")


def CLEANUP_RANGE_CONFIRM(n: int, rng: str) -> str:
    return tr("🧹 <b>{p0} پرداخت در این بازه</b>\n<code>{p1}</code>\n\nهمه از تاریخچه، جستجو و گزارشهای شما حذف میشوند. رسید طرف مقابل "
              "دستنخورده میماند. این کار برگشت ندارد.", p0=n, p1=e(rng))


def REPORT_MENU() -> str:
    return tr("📊 <b>گزارش Excel پرداختها</b>\n\nبازهٔ زمانی را انتخاب کنید. فایل شامل جمع درآمد هر ارز و معادل دلاری آن، و "
              "جزئیات هر پرداخت (تاریخ، نام پرداختکننده، شناسهٔ تلگرام، مبلغ، کد پیگیری و تراکنش) است.")


def REPORT_RANGE_PROMPT() -> str:
    return tr("📅 <b>بازهٔ دلخواه</b>\n\nتاریخ شروع و پایان را به میلادی بفرستید، مثلاً:\n<code>2026-01-01 2026-03-31</code>")


def REPORT_RANGE_INVALID() -> str:
    return tr("❌ تاریخ نامعتبر است. مثال: <code>2026-01-01 2026-03-31</code> — یا /cancel")


def PAYMENT_SEARCH_PROMPT() -> str:
    return tr("🔎 <b>جستجوی پرداخت</b>\n\nیکی از این‌ها را بفرستید:\n• کد رهگیری، مثل <code>TPABCDEFGHJK</code>\n"
              "• نام طرف مقابل در ربات\n• نام کاربری تلگرام او، مثل <code>@name</code>\n• شناسهٔ عددی تلگرام او\n\n"
              "<blockquote>فقط پرداخت‌های خودتان جستجو می‌شود.</blockquote>")


def payment_line(it: Intent, *, outgoing: bool, other: str) -> str:
    """v1.8.0: one record in two short lines: direction, other side, amount; then status and date."""
    arrow = tr("⬆️ پرداخت به") if outgoing else tr("⬇️ دریافت از")
    return (f"{arrow} <b>{e(other)}</b>\n<code>{amt(it.amount_nano, it.asset)}</code> {unit(it.asset)} · "
            f"{e(label(it.status))} · {day(it.chain_time or it.created_at)}")


def receipt(it: Intent, *, for_recipient: bool, explorer_tx_url: str, payer: User | None) -> str:
    """v1.8.0: the full view of one payment («Details», history). Same plain layout for every outcome: the result
    first, one plain sentence of what it means, then who paid whom, the amount and (if there is one) the transaction.
    No internal reason codes, no "identity unknown" next to a known name."""
    has_tx = bool(it.matched_tx_hash)
    head = tr(_HEAD.get(it.status, _OPEN_HEAD.get(it.status, N_("ℹ️ <b>وضعیت پرداخت</b>"))))
    lines = [head]
    why = _WHY.get(it.status) or _OPEN_WHY.get(it.status)
    if why:
        lines.append(tr(why))
    lines += ["", tr("<b>کد پیگیری:</b> <code>{p0}</code>", p0=e(it.tracking_code)), ""]
    public_payer = (payer.public_label if payer else None) or it.payer_name_snapshot or "—"
    lines.append(tr("<b>پرداختکننده</b>"))
    if it.payer_user_id:
        lines.append(tr("نام در ربات: <b>{p0}</b>", p0=e(public_payer)))
    else:
        lines.append(tr("ناشناس (به هیچ کاربر ربات وصل نیست)"))
    if has_tx:
        lines.append(tr("هویت: {p0}", p0=_identity(it.payer_identity)))
        if it.sender_address_raw:
            lines.append(tr("از کیف پول: <code>{p0}</code>", p0=e(friendly(it.sender_address_raw, bounceable=False))))
    lines += ["", tr("<b>دریافتکننده</b>"), tr("نام در ربات: <b>{p0}</b>", p0=e(it.recipient_name_snapshot or "—")),
              tr("آدرس: <code>{p0}</code>", p0=e(friendly(it.recipient_address_raw))), ""]
    lines.append(tr("<b>مبلغ سفارش:</b> {p0} {p1}", p0=amt(it.amount_nano, it.asset), p1=unit(it.asset))
                 + (usd_suffix(it, it.amount_nano) if it.received_nano is None else ""))
    if it.received_nano is not None:
        lines.append(tr("<b>مبلغ رسیده:</b> {p0} {p1}", p0=amt(it.received_nano, it.asset), p1=unit(it.asset))
                     + usd_suffix(it, it.received_nano))
    if it.usd_rate is not None and has_tx:
        lines.append(tr("<b>نرخ دلار در زمان پرداخت:</b> 1 {p0} = {p1}", p0=unit(it.asset),
                        p1=fmt_usd(usd_value(get_asset(it.asset).unit, it.asset, it.usd_rate))))
    if has_tx:
        lines.append(tr("<b>زمان پرداخت:</b> {p0}", p0=ts(it.chain_time)))
        url = explorer_tx_url.replace("{hash}", it.matched_tx_hash or "")  # no str.format on config values
        lines.append(tr("<b>شناسهٔ تراکنش:</b> <code>{p0}</code>", p0=e(it.matched_tx_hash)))
        lines.append(tr("<a href=\"{p0}\">🔍 مشاهدهٔ تراکنش در اکسپلورر</a>", p0=e(url)))
        tk = tonkeeper_tx_url(it)
        if tk:
            lines.append(tr("<a href=\"{p0}\">💎 مشاهدهٔ تراکنش در Tonkeeper</a>", p0=e(tk)))
    else:
        lines.append(tr("<b>ساخته شده:</b> {p0}", p0=ts(it.created_at)))
    return "\n".join(lines)


def _identity(key: str | None) -> str:
    v = IDENTITY.get(key or "", key or "—")
    return tr(v) if v != "—" else v


# Orders that are still open (no outcome yet): shown in history and «Details».
_OPEN_HEAD = {
    "created": N_("🕐 <b>در انتظار پرداخت</b>"),
    "awaiting_payment": N_("🕐 <b>در انتظار پرداخت</b>"),
    "submitted": N_("🔄 <b>پرداخت ارسال شد؛ در حال بررسی</b>"),
    "pending_verification": N_("🔄 <b>در حال بررسی روی بلاکچین</b>"),
    "anonymous": N_("📥 <b>واریز بدون سفارش</b>"),
}
_OPEN_WHY = {
    "created": N_("هنوز پولی نرسیده است."),
    "awaiting_payment": N_("هنوز پولی نرسیده است."),
    "submitted": N_("چند لحظه صبر کنید؛ نتیجه خودکار اعلام میشود."),
    "pending_verification": N_("چند لحظه صبر کنید؛ نتیجه خودکار اعلام میشود."),
    "anonymous": N_("پولی به این آدرس رسید که به هیچ سفارشی وصل نیست. این رسید پرداخت نیست."),
}

# ------------------------------------------------------------------ v1.5.0: one clear message per payment
# Headline (first line) per outcome: the reader knows the result before reading anything else.
_HEAD = {
    "confirmed": N_("✅ <b>پرداخت تأیید شد</b>"),
    "overpaid": N_("✅ <b>پرداخت تأیید شد</b> (بیشتر از مبلغ سفارش رسید)"),
    "manual_review": N_("⏳ <b>در حال بررسی</b>"),
    "underpaid": N_("⚠️ <b>پرداخت ناقص؛ تأیید نشد</b>"),
    "duplicate": N_("♻️ <b>پرداخت تکراری؛ دوباره تأیید نمیشود</b>"),
    "bounced": N_("❌ <b>پرداخت برگشت خورد؛ تأیید نشد</b>"),
    "failed": N_("❌ <b>پرداخت انجام نشد</b>"),
    "expired": N_("⌛ <b>لغو شد: مهلت پرداخت تمام شد</b>"),
}
_WHY = {
    "overpaid": N_("مبلغ اضافه را ربات برنمیگرداند؛ دریافتکننده باید خودش برگرداند."),
    "manual_review": N_("پول روی بلاکچین رسیده و در حال بررسی است. نیازی به پرداخت دوباره نیست."),
    "underpaid": N_("کمتر از مبلغ سفارش رسید. مابقی را با دریافتکننده هماهنگ کنید."),
    "duplicate": N_("این سفارش قبلاً پرداخت شده بود. مبلغ اضافه را دریافتکننده باید برگرداند."),
    "bounced": N_("کیف پول مقصد پول را پس فرستاد."),
    "failed": N_("تراکنش روی بلاکچین ناموفق بود."),
    "expired": N_("در مهلت تعیینشده پولی نرسید و سفارش خودکار لغو شد. اگر هنوز میخواهید پرداخت کنید، لینک را دوباره باز کنید."),
}


def payment_message(it: Intent, *, for_recipient: bool, payer: User | None) -> str:
    """Short outcome message sent to each side; respects counterparty privacy (no Telegram ID exposed)."""
    if it.status == "anonymous":
        return direct_deposit_message(it)
    lines = [tr(_HEAD.get(it.status, N_("ℹ️ <b>وضعیت پرداخت تغییر کرد</b>")))]
    if it.status in _WHY:
        lines.append(tr(_WHY[it.status]))
    lines.append("")
    public_payer = (payer.public_label if payer else None) or it.payer_name_snapshot or "—"
    lines.append(tr("<b>پرداختکننده:</b> {p0}", p0=e(public_payer)))
    lines.append(tr("<b>کد پیگیری:</b> <code>{p0}</code>", p0=e(it.tracking_code)))
    shown = it.received_nano if it.received_nano is not None else it.amount_nano
    lines.append(tr("<b>مبلغ:</b> {p0} {p1}", p0=amt(shown, it.asset), p1=unit(it.asset)) + usd_suffix(it, shown))
    return "\n".join(lines)


def direct_deposit_message(it: Intent, settings: object = None) -> str:
    """v2.0.0: money sent straight to the recipient's address, not through a payment link or order.

    The sender is named only when the record carries a bot user who verified control of the sending wallet
    (see ``PaymentEngine.record_no_order``); otherwise the sender stays unknown. Never a payment receipt."""
    amount = amt(it.received_nano, it.asset)
    asset = unit(it.asset) + usd_suffix(it, it.received_nano)
    sender = e(friendly(it.sender_address_raw, bounceable=False))
    to = e(friendly(it.recipient_address_raw, bounceable=False))
    tx_link = explorer_url(it, settings) if settings is not None else explorer_url(it, object())
    tx_line = (
        "\n" + tr('🔗 <a href="{p0}">مشاهدهٔ دقیق تراکنش در اکسپلورر</a>', p0=e(tx_link))
        if tx_link else ""
    )
    if it.payer_user_id and it.payer_name_snapshot:
        return tr(
            "📥 <b>واریز مستقیم به کیف پول شما</b>\n\n"
            "<blockquote>💰 <b>مبلغ:</b> <code>{p2}</code> {p3}\n"
            "👤 <b>فرستنده:</b> کاربر <b>{p0}</b>\n"
            "🕒 <b>زمان:</b> {p5}</blockquote>\n\n"
            "📤 <b>از کیف پول:</b>\n<code>{p1}</code>\n"
            "📥 <b>به کیف پول:</b>\n<code>{p4}</code>\n\n"
            "<i>ℹ️ از لینک پرداخت ربات انجام نشده و به هیچ سفارشی وصل نیست (رسید پرداخت نیست).</i>",
            p0=e(it.payer_name_snapshot), p1=sender, p2=amount, p3=asset, p4=to, p5=ts(it.chain_time),
        ) + tx_line
    return tr(
        "📥 <b>واریز مستقیم به کیف پول شما</b>\n\n"
        "<blockquote>💰 <b>مبلغ:</b> <code>{p0}</code> {p1}\n"
        "👤 <b>فرستنده:</b> ناشناس (فرستنده معلوم نیست)\n"
        "🕒 <b>زمان:</b> {p4}</blockquote>\n\n"
        "📤 <b>از کیف پول:</b>\n<code>{p2}</code>\n"
        "📥 <b>به کیف پول:</b>\n<code>{p3}</code>\n\n"
        "<i>ℹ️ از لینک پرداخت ربات انجام نشده و به هیچ سفارشی وصل نیست (رسید پرداخت نیست).</i>",
        p0=amount, p1=asset, p2=sender, p3=to, p4=ts(it.chain_time),
    ) + tx_line


def usd_suffix(it: Intent, units: int | None) -> str:
    """v1.7.0: « (≈ $1.00)» at the USD rate stored when the payment was confirmed; empty when no rate is stored."""
    v = usd_value(units, it.asset, it.usd_rate)
    return f" (≈ {fmt_usd(v)})" if v is not None else ""


def tonkeeper_tx_url(it: Intent) -> str | None:
    """v1.7.0: the transaction opened from Tonkeeper. Tonkeeper has no public web page per transaction
    (tonkeeper.com/transaction/<hash> showed an error); its own "view in explorer" opens Tonviewer, by Tonkeeper's
    team, so this link uses Tonviewer's transaction page. TON assets only; None before the payment has a transaction."""
    h = it.matched_tx_hash
    if not h or is_tron_asset(it.asset) or not all(c in "0123456789abcdefABCDEF" for c in h):
        return None
    # Opens the Tonviewer transaction page inside Tonkeeper (Tonkeeper's universal "dapp" link); Tonviewer is
    # Tonkeeper's own explorer, so the page always exists for a final TON transaction.
    return "https://app.tonkeeper.com/dapp/" + quote(f"https://tonviewer.com/transaction/{h.lower()}", safe="")

def intent_short(it: Intent) -> str:
    return f"{e(it.tracking_code)} · {money(it.amount_nano, it.asset)} · {e(label(it.status))}"


def UPDATE_GAVE_UP() -> str:
    return tr("❌ پردازش این درخواست ممکن نشد. لطفاً چند دقیقه بعد دوباره تلاش کنید.")

# ------------------------------------------------------------------ help (/help only)
def HELP() -> str:
    return tr(
        "📘 <b>Ton Gram Payment چیست؟</b>\n"
        "ابزار <b>مدیریت درآمد، دارایی و پرداخت مستقیم ارز دیجیتال</b> در تلگرام روی شبکه‌های <b>TON</b> و <b>TRON</b>.\n"
        "پول مستقیم به کیف پول خودتان می‌رود، کارمزد ربات <b>۰٪</b> است و هر پرداخت با تأیید قطعی بلاکچین و رسید رسمی ثبت "
        "می‌شود.\n"
        "\n"
        "<i>روی هر کادر بزنید تا باز شود 👇</i>\n"
        "\n"
        "<blockquote expandable>👛 <b>۱. کیف پول و تأیید مالکیت (TON و TRX)</b>\n"
        "• <b>هدف تأیید:</b> اثبات مالکیت آدرس بدون گرفتن کلید خصوصی یا ۱۲ کلمه.\n"
        "• <b>کیف پول‌های مجاز:</b> شخصی و غیرامانی مثل <code>Tonkeeper</code>، <code>MyTonWallet</code>، <code>Money</code> "
        "تلگرام و کیف پول <code>TRON</code>. کیف پول <code>@wallet</code> و صرافی‌ها تأیید نمی‌شوند.\n"
        "• <b>تأیید TON:</b> در «کیف پول‌های من» آدرس را ثبت و با امضا یا ارسال آزمایشی کوچک به خودتان تأیید کنید (پول به "
        "خودتان برمی‌گردد).\n"
        "• <b>تأیید TRON و لینک TRX:</b> آدرس ترون (<code>T...</code>) را ثبت و با ارسال مبلغ دقیق <code>USDT (TRC-20)</code> "
        "به خودتان تأیید کنید (کارمزد شبکه با <code>TRX</code>). پس از تأیید، ساخت لینک <code>TRX</code> و <code>USDT "
        "(TRC-20)</code> باز می‌شود.</blockquote>\n"
        "<blockquote expandable>💳 <b>۲. لینک پرداخت، قیمت دلاری و کد تخفیف</b>\n"
        "• <b>ساخت لینک:</b> مبلغ ثابت ارزی، <b>قیمت دلاری</b> (تبدیل خودکار با نرخ لحظه‌ای) یا مبلغ آزاد.\n"
        "• <b>کد تخفیف و ظرفیت:</b> تخفیف درصدی، سقف تعداد فروش و آدرس بازگشت <code>HTTPS</code>. اگر سفارشی منقضی شود، کد "
        "تخفیف دوباره آزاد می‌شود.\n"
        "• <b>ارسال فوری در چت:</b> در هر گفت‌وگو بنویسید <code>@TonGramPaymentBot 10 TON</code>، <code>@TonGramPaymentBot "
        "$25</code> یا <code>@TonGramPaymentBot 50 TRX</code> تا کارت پرداخت آنی ساخته شود.</blockquote>\n"
        "<blockquote expandable>💎 <b>۳. مینی‌اپ، مدیریت دارایی، POS و تبدیل</b>\n"
        "• <b>داشبورد درآمد و دارایی:</b> از دکمهٔ منو وارد مینی‌اپ شوید؛ موجودی زندهٔ کیف پول‌ها، نمودار درآمد ۷ و ۳۰ روزه، "
        "نرخ رمزارزها و سهام و هشدار قیمت یکجا در دسترس است.\n"
        "• <b>کارت‌خوان (POS):</b> مبلغ را به دلار، <code>TON</code>، <code>USDT</code> یا <code>TRX</code> بزنید تا QR فوری و "
        "تأیید زنده بگیرید.\n"
        "• <b>ارسال و Swap:</b> با <code>TON Connect</code> مستقیم از داخل مینی‌اپ ارز بفرستید یا روی <code>STON.fi</code> "
        "تبدیل کنید.</blockquote>\n"
        "<blockquote expandable>🎟 <b>۴. کانال VIP، حمایت (Donate) و سایت</b>\n"
        "• <b>کانال و گروه VIP:</b> ربات را با دسترسی ساخت لینک دعوت ادمین کنید و یک پیام از کانال بفرستید؛ لینک دعوت "
        "یک‌بارمصرف می‌سازد و اشتراک ۳۰ یا ۹۰ روزه را خودکار مدیریت می‌کند.\n"
        "• <b>صفحهٔ Donate:</b> لینک حمایت با مبالغ آماده و کارمزد ۰٪ در مینی‌اپ بسازید.\n"
        "• <b>سایت و API:</b> در بخش توسعه‌دهندگان کلید <code>API</code>، وب‌هوک <code>HMAC-SHA256</code> و کد یک‌خطی درگاه وب "
        "بگیرید.</blockquote>\n"
        "<blockquote expandable>⛓️ <b>۵. تأیید پرداخت، رسید و گزارش</b>\n"
        "• <b>معیار تأیید:</b> فقط تراکنش نهایی‌شده با مبلغ، آدرس و <b>کد پیگیری Memo</b> دقیق تأیید می‌شود؛ اسکرین‌شات اعتبار "
        "ندارد.\n"
        "• <b>نکتهٔ USDT روی TRON:</b> چون TRC-20 فیلد کامنت ندارد، برای ثبت خودکار فقط از داخل ربات و از کیف پول ترون "
        "تأییدشده بپردازید.\n"
        "• <b>رسید و حسابداری:</b> رسید تصویری <code>PNG</code> با QR، خروجی <code>Excel</code>، خلاصهٔ روزانه و گزارش واریز "
        "مستقیم بدون لینک.</blockquote>\n"
        "<blockquote expandable>🔒 <b>۶. سرعت، امنیت و سوالات رایج</b>\n"
        "• <b>سرعت تأیید:</b> معمولاً فقط چند ثانیه (حدود ۵ ثانیه پس از نهایی‌شدن در شبکه).\n"
        "• <b>کد پیگیری اشتباه یا مبلغ ناقص:</b> هیچ پولی گم نمی‌شود؛ سفارش به بررسی دستی می‌رود.\n"
        "• <b>امنیت و حریم خصوصی:</b> بدون دسترسی به پول یا کلید خصوصی. طرف مقابل فقط نام مستعار شما را می‌بیند؛ نمایش "
        "<code>@username</code> اختیاری و آیدی عددی همیشه مخفی است.</blockquote>\n"
        "\n"
        "📌 <b>دستورهای سریع</b>\n"
        "/start منو · /wallets کیف پول‌ها · /links لینک‌ها · /payments پرداخت‌ها\n"
        "/rates نرخ‌ها · /lang زبان · /cancel لغو\n"
        "\n"
        "✉️ <b>پشتیبانی و مدیریت:</b> /man"
    )


# ------------------------------------------------------------------ required channel (v1.1.0)
def join_required(channel: str, title: str | None) -> str:
    name = e(title) if title else e(channel)
    return (tr("📢 <b>عضویت در کانال لازم است</b>\n\nبرای استفاده از ربات، ابتدا عضو کانال <b>{p0}</b> شوید و سپس دکمهٔ «عضو شدم» را "
               "بزنید.",
               p0=name))


def JOIN_NOT_YET() -> str:
    return tr("⏳ هنوز عضویت شما در کانال دیده نمی‌شود. پس از عضویت دوباره امتحان کنید.")

# ------------------------------------------------------------------ wallet from profile (v1.1.0)
def profile_wallet_found(address: str) -> str:
    return (tr("🔎 <b>کیف پول پروفایل شما پیدا شد</b>\n\n<code>{p0}</code>\n\nآیا این کیف پول Money تلگرام شماست؟\n<blockquote>برای "
               "تأیید، یک مبلغ کوچک و یکتا را از همین کیف پول به خودش می‌فرستید؛ پول به خودتان برمی‌گردد و فقط کارمزد شبکه کم "
               "می‌شود.</blockquote>",
               p0=e(address)))


def PROFILE_WALLET_NONE() -> str:
    return tr("ℹ️ در پروفایل تلگرام شما کیف پولی دیده نشد.\n"
                           "آدرس کیف پول را دستی بفرستید.")


# ------------------------------------------------------------------ /man (contact the admins), v1.3.2
def TICKET_PROMPT() -> str:
    return tr("✉️ <b>ارتباط با مدیریت</b>\n\nپیام خود را در یک پیام کوتاه بفرستید (۵ تا ۱۰۰۰ نویسه). اگر دربارهٔ یک پرداخت "
              "است، کد پیگیری آن را هم بنویسید.")
def TICKET_LENGTH() -> str:
    return tr("❌ پیام باید ۵ تا ۱۰۰۰ نویسه باشد. دوباره بفرستید یا /cancel.")


def ticket_sent(t: object) -> str:
    return tr("✅ <b>پیام شما به مدیریت رسید.</b>\n<b>شمارهٔ پیگیری:</b> <code>#{p0}</code>\n\n<blockquote>پاسخ در همین چت "
              "برایتان فرستاده می‌شود. تا پاسخ نیامده، پیام تازه‌ای ثبت نمی‌شود.</blockquote>", p0=getattr(t, "id", "—"))


def ticket_pending(t: object) -> str:
    return tr("⏳ <b>پیام قبلی شما هنوز در انتظار پاسخ است.</b>\n<b>شمارهٔ پیگیری:</b> <code>#{p0}</code>\n\n<blockquote>بعد از "
              "پاسخ مدیریت می‌توانید پیام تازه بفرستید.</blockquote>", p0=getattr(t, "id", "—"))


def ticket_answer(t: object) -> str:
    return tr("📬 <b>پاسخ مدیریت</b> · <code>#{p0}</code>\n\n<b>پیام شما:</b>\n<blockquote>{p1}</blockquote>\n<b>پاسخ:</b>\n{p2}\n\n"
              "برای پیام تازه: /man", p0=getattr(t, "id", "—"), p1=e(getattr(t, "body", "")[:500]),
              p2=e(getattr(t, "answer", "") or ""))

