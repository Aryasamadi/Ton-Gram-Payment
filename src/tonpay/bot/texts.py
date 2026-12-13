"""CrypTon Manage: user-facing Persian texts and formatting helpers (Telegram HTML parse mode).

Style rules: short screens, one idea per line, bold for labels, <code> for anything the user copies
(addresses, amounts, codes), <blockquote> for warnings and explanations. Every screen stays well under
Telegram's 4096-character limit. Persian sentences never start with a Latin word (it breaks RTL
layout): put a Persian word first.
"""
from __future__ import annotations

import html
import time

from ..assets import format_amount, is_tron_asset, label as asset_label
from ..i18n import N_, tr
from ..payments.states import PAID, label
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
    "telegram_attested": N_("✅ اثبات‌شده توسط تلگرام (پرداخت از Widget و تطبیق با بلاکچین)"),
    "wallet_verified": N_("✅ اثبات‌شده: از کیف پول تأییدشدهٔ همین کاربر پرداخت شد"),
    "unproven": N_("⚠️ اثبات‌نشده: کاربر ربات است، ولی پرداخت با Widget یا کیف پول تأییدشده نبود"),
    "anonymous": N_("❔ پرداخت‌کنندهٔ ناشناس"),
    "pending": N_("⏳ هنوز مشخص نیست"),
}

WALLET_STATUS = {"verified": N_("✅ تأییدشده"), "unverified": N_("⚠️ تأییدنشده"), "removed": N_("حذف‌شده")}
WALLET_METHOD = {"sign_data": N_("با امضای کیف پول"), "micro_payment": N_("با پرداخت آزمایشی از همین کیف پول")}

def NEVER_SEED() -> str:
    return tr("🔒 ربات هرگز عبارت بازیابی (Seed) یا کلید خصوصی نمی‌خواهد. آن را برای هیچ‌کس نفرستید.")

# ------------------------------------------------------------------ onboarding
def WELCOME() -> str:
    return tr("👋 <b>به CrypTon Manage خوش آمدید</b>\n\n<b>این ربات چه می‌کند؟</b>\n"
              "پرداخت ارز دیجیتال بین دو نفر در تلگرام را <b>قابل‌اثبات</b> می‌کند: دریافت‌کننده با کیف پول تأییدشدهٔ "
              "خودش لینک پرداخت می‌سازد، پرداخت‌کننده با نام خودش پول را مستقیم به همان آدرس می‌فرستد و ربات پرداخت "
              "را روی بلاکچین بررسی می‌کند و برای هر دو طرف رسید با کد رهگیری صادر می‌کند.\n"
              "\n<b>ارزها:</b> ارز TON، تتر (USDT) روی شبکهٔ TON، ارز TRX و تتر (USDT) روی شبکهٔ ترون.\n"
              "<blockquote>ربات پولی نگه نمی‌دارد، به کیف پول شما دسترسی ندارد و کارمزدی نمی‌گیرد؛ فقط شبکه کارمزد "
              "می‌گیرد.</blockquote>\nراهنمای کامل: /help")

def ASK_NAME() -> str:
    return tr("✍️ <b>نام شما در ربات</b>\n\n"
                "نامی را بفرستید که طرف مقابل در رسیدها ببیند (۱ تا ۳۲ نویسه).\n"
                "<blockquote>این نام انتخابی شماست و در همهٔ رسیدها کنار Telegram ID شما نمایش داده می‌شود. "
                "استفاده از نام گمراه‌کننده یا جعل هویت دیگران باعث مسدودشدن حساب می‌شود.</blockquote>")

def NAME_INVALID() -> str:
    return tr("❌ نام نامعتبر است (۱ تا ۳۲ نویسه، بدون &lt; و &gt;). دوباره بفرستید یا /cancel.")

def TERMS() -> str:
    return tr("📜 <b>قوانین استفاده از CrypTon Manage</b>\n\n"
             "<b>۱. ربات امانت‌دار نیست.</b> ربات هیچ پولی دریافت یا نگهداری نمی‌کند و به کیف پول شما دسترسی ندارد. "
             "پول مستقیم از کیف پول شما به آدرس دریافت‌کننده روی بلاکچین TON می‌رود.\n"
             "<b>۲. ربات کارمزد نمی‌گیرد.</b> تنها هزینه، کارمزد شبکهٔ TON است که شبکه دریافت می‌کند، نه ربات.\n"
             "<b>۳. تراکنش برگشت‌ناپذیر است.</b> پیش از ارسال، نام، آدرس و مبلغ را بررسی کنید.\n"
             "<b>۴. همه‌چیز قابل رهگیری است.</b> هر پرداخت با کد پیگیری، Telegram ID، نام شما و شناسهٔ تراکنش "
             "بلاکچین ثبت می‌شود.\n"
             "<b>۵. فعالیت مجرمانه یا مشکوک</b> (کلاهبرداری، جعل هویت، پول‌شویی) باعث محدود یا مسدودشدن دائمی "
             "حساب می‌شود و قابل بازگشت نیست.\n"
             "<b>۶.</b> ربات هرگز Seed Phrase یا کلید خصوصی نمی‌خواهد.\n\n"
             "<blockquote>بدون پذیرش این قوانین امکان استفاده از خدمات ربات وجود ندارد.</blockquote>")

def TERMS_REJECTED() -> str:
    return tr("⛔️ <b>قوانین پذیرفته نشد</b>\n\n"
                      "تا وقتی قوانین را نپذیرید، ساخت لینک، ثبت کیف پول و پرداخت ممکن نیست.\n"
                      "هر زمان خواستید دوباره مرور کنید.")


def ready_text(user: User) -> str:
    return (tr("✅ حساب شما آماده است، <b>{p0}</b>.\n\n• برای <b>دریافت پول</b>: اول کیف پول خود را تأیید کنید، سپس لینک پرداخت "
               "بسازید.\n• برای <b>پرداخت</b>: لینک پرداختی را که دریافت‌کننده فرستاده باز کنید.",
               p0=e(user.display_name or user.tg_name)))


def home_text(user: User) -> str:
    return (tr("🏠 <b>منوی اصلی</b>\n👤 {p0} · <code>{p1}</code>\n\nبرای پرداخت، لینک پرداختی را که دریافت‌کننده "
               "فرستاده باز کنید. راهنما: /help",
               p0=e(user.display_name or user.tg_name), p1=user.telegram_id))


def profile_text(user: User, wallets: list[Wallet]) -> str:
    verified = sum(1 for w in wallets if w.status == "verified")
    uname = f"@{e(user.username)}" if user.username else "—"
    return (tr("👤 <b>پروفایل من</b>\n\n<b>نام در ربات:</b> {p0}\n<b>شناسهٔ تلگرام:</b> <code>{p1}</code>\n<b>نام کاربری تلگرام:</b> "
               "{p2}\n<b>عضویت از:</b> {p3}\n<b>کیف پول‌ها:</b> {p4} ({p5} تأییدشده)\n<b>قوانین:</b> {p6}\n\n<blockquote>نام شما در "
               "رسید طرف مقابل نمایش داده می‌شود.</blockquote>",
               p0=e(user.display_name or "—"), p1=user.telegram_id, p2=uname, p3=day(user.registered_at), p4=len(wallets), p5=verified,
               p6=tr('✅ پذیرفته‌شده') if user.terms_accepted_at else tr('⛔️ پذیرفته‌نشده')))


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
                   "آدرس کیف پول TON خود را بفرستید (مثلاً با <code>UQ</code> یا <code>EQ</code> شروع می‌شود).\n"
                   "<blockquote>فقط آدرس را بفرستید؛ هرگز Seed یا کلید خصوصی نفرستید. "
                   "آدرس کیف پول امانی (مثل @wallet) قابل تأیید نیست؛ /help را ببینید.</blockquote>")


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


def link_view(x: PaymentLink, url: str, paid_count: int) -> str:
    return (tr("🔗 <b>جزئیات لینک پرداخت</b>\n\n<b>وضعیت:</b> {p0}\n<b>مبلغ:</b> {p1}\n<b>آدرس دریافت:</b>\n<code>{p2}</code>\n"
               "<b>پرداخت‌های موفق:</b> {p3}\n<b>ساخت:</b> {p4}\n\n<b>لینک:</b>\n<code>{p5}</code>",
               p0=link_status(x), p1=e(link_amount(x)), p2=e(friendly(x.recipient_address_raw)), p3=paid_count, p4=day(x.created_at),
               p5=e(url)))


def link_created(url: str, x: PaymentLink) -> str:
    return (tr("✅ <b>لینک پرداخت ساخته شد</b>\n\n<b>مبلغ:</b> {p0}\n<b>لینک:</b>\n{p1}\n\n<blockquote>این لینک را منتشر کنید. آدرس "
               "دریافت آن ثابت است و تغییر نمی‌کند.</blockquote>",
               p0=e(link_amount(x)), p1=e(url)))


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
    return tr("💰 <b>مبلغ لینک</b>\n\nمبلغ ثابت را به {p0} بفرستید (مثلاً <code>2.5</code>)\nیا «مبلغ آزاد» را بزنید تا پرداختکننده "
              "مبلغ را وارد کند.", p0=unit(asset))


def ASK_LINK_ASSET() -> str:
    return tr("💱 <b>ارز لینک</b>\n\nاین لینک به کدام ارز پول دریافت کند؟\n<blockquote>آدرس دریافت همان کیف پول تأییدشدهٔ شما روی شبکهٔ "
              "TON است. برای USDT فقط USDT اصلی (قرارداد رسمی Tether) پذیرفته میشود؛ توکنهای همنام جعلی نادیده گرفته "
              "میشوند.</blockquote>")

# ------------------------------------------------------------------ paying
def recipient_card(owner: User | None, address_raw: str, verified: bool, fixed_amount: int | None,
                   asset: str = "TON") -> str:
    name = e(owner.display_name) if owner and owner.display_name else "—"
    lines = [
        tr("💳 <b>پرداخت {p0}</b>\n", p0=unit(asset)),
        tr("<b>دریافت‌کننده:</b> {p0}", p0=name),
        f"<b>Telegram ID:</b> <code>{owner.telegram_id if owner else '—'}</code>",
        tr("<b>عضو از:</b> {p0}", p0=day(owner.registered_at) if owner else '—'),
        tr("<b>آدرس دریافت:</b>\n<code>{p0}</code>", p0=e(friendly(address_raw))),
        tr("<b>وضعیت آدرس:</b> ") + (tr("✅ کنترل آن توسط دریافت‌کننده اثبات شده") if verified else
                                 tr("⚠️ تأییدنشده — آدرس را با دریافت‌کننده چک کنید")),
    ]
    if fixed_amount:
        lines.append(tr("<b>مبلغ:</b> <code>{p0}</code> {p1}", p0=amt(fixed_amount, asset), p1=unit(asset)))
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


def checkout_text(it: Intent, payer_has_verified: bool) -> str:
    comment_note = (tr("اگر از <b>کیف پول تأییدشدهٔ خودتان</b> پرداخت کنید، Comment لازم نیست.")
                    if payer_has_verified else
                    tr("⚠️ در خانهٔ «Comment» کیف پول <b>دقیقاً همین کد</b> را بنویسید: <code>{p0}</code> (روی آن بزنید تا کپی "
                       "شود). نام، پیام یا هر متن دیگری <b>نیست</b>؛ بدون این کد پرداخت به نام شما شناخته نمی‌شود. برای "
                       "پرداخت بدون Comment، اول کیف پول خود را در ربات تأیید کنید.", p0=e(it.comment)))
    if it.asset == "TON":
        how = tr("<b>پرداخت با Money تلگرام:</b> دکمهٔ «💎 پرداخت با Money تلگرام» فرم ارسال را با آدرس و مبلغ آماده باز "
                  "میکند؛ این فرم Comment را خودش پر نمیکند، پس کد <code>{p0}</code> را در آن بچسبانید. با «📋 پرداخت "
                  "دستی» لینک Tonkeeper کد را خودکار میگذارد.", p0=e(it.comment))
    else:
        how = tr("<b>پرداخت USDT:</b> با دکمهٔ «💵 پرداخت USDT با Tonkeeper» یا هر کیف پولی که USDT روی شبکهٔ TON دارد، دقیقاً "
                  "همین مبلغ USDT را به همین آدرس بفرستید و Comment را بنویسید. برای کارمزد شبکه کمی TON هم در کیف پول لازم "
                  "است.")
    return (tr("🧾 <b>آمادهٔ پرداخت</b>\n\n<b>مبلغ:</b> <code>{p0}</code> {p6}\n<b>به "
               "آدرس:</b>\n<code>{p1}</code>\n<b>متن پیام (Comment):</b> "
               "<code>{p2}</code>\n<b>کد پیگیری:</b> <code>{p3}</code>\n<b>مهلت:</b> تا {p4}\n\n{p7}\n\n<blockquote>{p5}\nکارمزد را "
               "شبکهٔ TON میگیرد، نه ربات. پس از پرداخت، «بررسی وضعیت» را بزنید.</blockquote>",
               p0=amt(it.amount_nano, it.asset), p1=e(friendly(it.recipient_address_raw)), p2=e(it.comment),
               p3=e(it.tracking_code), p4=ts(it.expires_at), p5=comment_note, p6=unit(it.asset), p7=how))


def intent_caption(it: Intent) -> str:
    return tr("کد پیگیری: <code>{p0}</code>\nمبلغ: <b>{p1} {p3}</b>\nبه: <code>{p2}</code>\nاگر Widget نمایش داده نمیشود، از دکمههای "
              "زیر استفاده کنید.",
              p0=e(it.tracking_code), p1=amt(it.amount_nano, it.asset), p2=e(friendly(it.recipient_address_raw)),
              p3=unit(it.asset))


def manual_pay_text(it: Intent, ton_link: str) -> str:
    return tr("📋 <b>پرداخت دستی با هر کیف پول TON</b>\n\n<b>آدرس:</b>\n<code>{p0}</code>\n<b>مبلغ دقیق:</b> <code>{p1}</code> {p4}\n"
              "<b>متن پیام (Comment):</b> <code>{p2}</code>\n\n<b>لینک "
              "انتقال:</b>\n<code>{p3}</code>\n\n<blockquote>روی هر مقدار بزنید تا کپی "
              "شود. بدون Comment، پرداخت فقط وقتی به نام شما ثبت میشود که از کیف پول تأییدشدهٔ خودتان باشد.</blockquote>",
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
    return "\n".join([head + (tr(" · صفحهٔ {p0} از {p1}", p0=page + 1, p1=pages) if pages > 1 else ""), ""] + lines +
                     [tr("\nبرای رسید کامل، روی پرداخت بزنید.")])


def PAYMENT_SEARCH_PROMPT() -> str:
    return tr("🔎 <b>جستجوی پرداخت</b>\n\nیکی از این‌ها را بفرستید:\n• کد رهگیری، مثل <code>TPABCDEFGHJK</code>\n"
              "• نام طرف مقابل در ربات\n• نام کاربری تلگرام او، مثل <code>@name</code>\n• شناسهٔ عددی تلگرام او\n\n"
              "<blockquote>فقط پرداخت‌های خودتان جستجو می‌شود.</blockquote>")


def payment_line(it: Intent, *, outgoing: bool, other: str) -> str:
    arrow = tr("⬆️ پرداخت به") if outgoing else tr("⬇️ دریافت از")
    return f"{arrow} <b>{e(other)}</b> · <code>{amt(it.amount_nano, it.asset)}</code> {unit(it.asset)} · {e(label(it.status))}"


def receipt(it: Intent, *, for_recipient: bool, explorer_tx_url: str, payer: User | None) -> str:
    paid = it.status in {s.value for s in PAID}
    head = tr("🧾 <b>رسید پرداخت</b>") if paid else tr("ℹ️ <b>وضعیت پرداخت</b>")
    payer_name = it.payer_name_snapshot or (payer.tg_name if payer else None)
    lines = [
        head,
        tr("<b>کد پیگیری:</b> <code>{p0}</code>", p0=e(it.tracking_code)),
        tr("<b>وضعیت:</b> {p0}", p0=e(label(it.status))),
        "",
        tr("<b>پرداخت‌کننده</b>"),
        tr("نام در ربات: <b>{p0}</b>", p0=e(payer.display_name) if payer and payer.display_name else '—'),
        tr("نام تلگرام: {p0}", p0=e(payer_name) if it.payer_user_id else '—'),
        f"Telegram ID: <code>{it.payer_user_id or '—'}</code>",
        tr("هویت: {p0}", p0=tr(IDENTITY.get(it.payer_identity, it.payer_identity))),
        tr("کیف پول فرستنده (از بلاکچین): <code>{p0}</code>", p0=e(friendly(it.sender_address_raw, bounceable=False))),
        "",
        tr("<b>دریافت‌کننده</b>"),
        tr("نام در ربات: <b>{p0}</b>", p0=e(it.recipient_name_snapshot or '—')),
        tr("آدرس: <code>{p0}</code>", p0=e(friendly(it.recipient_address_raw))),
        "",
        tr("<b>مبلغ سفارش:</b> {p0} {p1}", p0=amt(it.amount_nano, it.asset), p1=unit(it.asset)),
    ]
    if it.received_nano is not None:
        lines.append(tr("<b>مبلغ دریافتشده روی بلاکچین:</b> <b>{p0} {p1}</b>", p0=amt(it.received_nano, it.asset), p1=unit(it.asset)))
    lines.append(tr("<b>زمان ثبت روی بلاکچین:</b> {p0}", p0=ts(it.chain_time)))
    if it.matched_tx_hash:
        url = explorer_tx_url.replace("{hash}", it.matched_tx_hash)  # no str.format on config values
        lines.append(tr("<b>شناسهٔ تراکنش:</b> <code>{p0}</code>", p0=e(it.matched_tx_hash)))
        lines.append(tr("<a href=\"{p0}\">🔍 مشاهدهٔ تراکنش در اکسپلورر</a>", p0=e(url)))
    if it.status_reason and not paid:
        lines.append(tr("<b>توضیح:</b> {p0}", p0=e(it.status_reason)))
    if not paid:
        lines.append(tr("\n<blockquote>⚠️ این پیام رسید پرداخت موفق نیست.</blockquote>"))
    return "\n".join(lines)


# ------------------------------------------------------------------ v1.5.0: one clear message per payment
# Headline (first line) per outcome: the reader knows the result before reading anything else.
_HEAD = {
    "confirmed": N_("✅ <b>پرداخت تأیید شد</b>"),
    "overpaid": N_("✅ <b>پرداخت تأیید شد</b> (بیشتر از مبلغ سفارش رسید)"),
    "manual_review": N_("⏳ <b>در انتظار بررسی مدیر</b>"),
    "underpaid": N_("⚠️ <b>پرداخت ناقص؛ تأیید نشد</b>"),
    "duplicate": N_("♻️ <b>پرداخت تکراری؛ دوباره تأیید نمیشود</b>"),
    "bounced": N_("❌ <b>پرداخت برگشت خورد؛ تأیید نشد</b>"),
    "failed": N_("❌ <b>پرداخت انجام نشد</b>"),
    "expired": N_("⌛ <b>مهلت پرداخت تمام شد؛ پرداختی نرسید</b>"),
}
_WHY = {
    "overpaid": N_("مبلغ اضافه را ربات برنمیگرداند؛ دریافتکننده باید خودش برگرداند."),
    "manual_review": N_("پول روی بلاکچین رسیده، ولی باید مدیر آن را با سفارش تطبیق دهد. نیازی به پرداخت دوباره نیست."),
    "underpaid": N_("کمتر از مبلغ سفارش رسید. مدیر بررسی میکند."),
    "duplicate": N_("این سفارش قبلاً پرداخت شده بود. مبلغ اضافه را دریافتکننده باید برگرداند."),
    "bounced": N_("کیف پول مقصد پول را پس فرستاد."),
    "failed": N_("تراکنش روی بلاکچین ناموفق بود."),
    "expired": N_("اگر هنوز میخواهید پرداخت کنید، سفارش تازهای بسازید."),
}


def payment_message(it: Intent, *, for_recipient: bool, payer: User | None) -> str:
    """The single message a side receives for a payment outcome (short; details are in «My payments»)."""
    if it.status == "anonymous":
        return tr("📥 <b>پولی به آدرس شما رسید که به هیچ سفارشی وصل نیست.</b>\nفرستنده معلوم نیست و این رسید پرداخت "
                  "نیست.\n\n<b>مبلغ:</b> {p0} {p1}\n<b>از کیف پول:</b> <code>{p2}</code>\n<b>زمان:</b> {p3}",
                  p0=amt(it.received_nano, it.asset), p1=unit(it.asset),
                  p2=e(friendly(it.sender_address_raw, bounceable=False)), p3=ts(it.chain_time))
    lines = [tr(_HEAD.get(it.status, N_("ℹ️ <b>وضعیت پرداخت تغییر کرد</b>")))]
    if it.status in _WHY:
        lines.append(tr(_WHY[it.status]))
    lines.append("")
    lines.append(tr("<b>کد پیگیری:</b> <code>{p0}</code>", p0=e(it.tracking_code)))
    lines.append(tr("<b>مبلغ سفارش:</b> {p0} {p1}", p0=amt(it.amount_nano, it.asset), p1=unit(it.asset)))
    if it.received_nano is not None and it.received_nano != it.amount_nano:
        lines.append(tr("<b>مبلغ رسیده:</b> {p0} {p1}", p0=amt(it.received_nano, it.asset), p1=unit(it.asset)))
    if for_recipient:
        name = (payer.display_name if payer and payer.display_name else None) or it.payer_name_snapshot or "—"
        user = f" · @{e(it.payer_username_snapshot)}" if it.payer_username_snapshot else ""
        lines.append(tr("<b>از:</b> {p0}{p1} · <code>{p2}</code>", p0=e(name), p1=user, p2=it.payer_user_id or "—"))
        lines.append(tr("<b>هویت:</b> {p0}", p0=tr(IDENTITY.get(it.payer_identity, it.payer_identity))))
    else:
        lines.append(tr("<b>به:</b> {p0}", p0=e(it.recipient_name_snapshot or "—")))
    if it.sender_address_raw:
        lines.append(tr("<b>از کیف پول:</b> <code>{p0}</code>", p0=e(friendly(it.sender_address_raw, bounceable=False))))
    if it.chain_time:
        lines.append(tr("<b>زمان:</b> {p0}", p0=ts(it.chain_time)))
    return "\n".join(lines)


def intent_short(it: Intent) -> str:
    return f"{e(it.tracking_code)} · {money(it.amount_nano, it.asset)} · {e(label(it.status))}"


def UPDATE_GAVE_UP() -> str:
    return tr("❌ پردازش این درخواست ممکن نشد. لطفاً چند دقیقه بعد دوباره تلاش کنید.")

# ------------------------------------------------------------------ help (/help only)
def HELP() -> str:
    return tr("📘 <b>راهنمای CrypTon Manage</b>\n\n<b>🎯 هدف ربات</b>\nوقتی دو نفر در تلگرام با ارز دیجیتال معامله میکنند، "
               "هر دو بدانند <b>طرف مقابل کیست</b> و پول <b>دقیقاً به چه کسی</b> رفته، و هر دو یک <b>رسید قابل پیگیری</b> "
               "داشته باشند.\n<blockquote>کیف پول فقط پول را جابهجا میکند؛ این ربات معلوم میکند چه کسی به چه کسی پول "
               "داده است.</blockquote>\n\n<b>✨ چه میکند؟</b>\n• <b>آدرس تأییدشده:</b> دریافتکننده ثابت میکند آدرس مال "
               "خودش است.\n• <b>پرداخت به نام شخص:</b> نام، شناسهٔ تلگرام و آدرس واقعی پرداختکننده ثبت و روی بلاکچین بررسی "
               "میشود.\n• <b>رسید برای هر دو طرف</b> با کد پیگیری و لینک تراکنش.\n• <b>تشخیص</b> پرداخت ناقص، اضافه و "
               "تکراری.\n<blockquote>🔒 ربات امانتدار نیست: پولی نگه نمیدارد، به کیف پول شما دسترسی ندارد و کارمزدی "
               "نمیگیرد. فقط شبکهٔ بلاکچین کارمزد میگیرد. ربات هویت قانونی را ثابت نمیکند؛ فقط ثابت میکند صاحب این حساب "
               "تلگرام، صاحب این کیف پول هم هست.</blockquote>\n\n<b>💎 کدام کیف پول؟</b>\n• کیف پول <b>Money</b> داخل تلگرام "
               "(موجودی به GRAM؛ منوی کناری ← Money): مال خود شماست و <b>قابل تأیید است</b>.\n• کیف پولهای مستقل مثل "
               "<b>Tonkeeper</b> و <b>MyTonWallet</b>: <b>قابل تأیید هستند</b>.\n• کیف پول امانی مثل <b>@wallet</b> و کیف "
               "پول صرافیها: <b>قابل تأیید نیستند</b>، چون پول از آدرس مشترک ارسال میشود.\n• ارز و شبکهٔ <b>TON</b> همان "
               "چیزی است که کیف پول Money با نام GRAM نشان میدهد.\n• <b>ارزها:</b> TON و USDT روی شبکهٔ TON. فقط USDT اصلی "
               "(قرارداد رسمی Tether) پذیرفته میشود؛ USDT را با Tonkeeper یا هر کیف پولی که USDT روی TON دارد بفرستید، نه "
               "با Money تلگرام.\n\n<b>✅ تأیید کیف پول</b>\n۱. از منوی «کیف پولهای من» گزینهٔ «افزودن کیف پول» را بزنید؛ "
               "ربات آدرس کیف پول Money را از پروفایل شما پیدا میکند یا آدرس را دستی بفرستید.\n۲. یک مبلغ کوچک و یکتا "
               "(حدود 0.1) را <b>از همان کیف پول به خودش</b> بفرستید؛ دکمهٔ پرداخت آماده است. پول به خودتان برمیگردد و فقط "
               "کارمزد شبکه کم میشود.\n۳. دکمهٔ «بررسی پرداخت آزمایشی» را بزنید.\n\n<b>⬇️ دریافت و ⬆️ پرداخت</b>\n"
               "دریافتکننده بعد از تأیید کیف پول، لینک پرداخت میسازد و منتشر میکند. پرداختکننده لینک را باز میکند، نام "
               "و آدرس را بررسی میکند و با دکمهٔ «پرداخت با Money تلگرام» پرداخت میکند.\n\n<b>⛔️ هرگز</b>\n• عبارت "
               "بازیابی (Seed) یا کلید خصوصی را برای هیچکس نفرستید.\n• به آدرسی جز آدرس نمایشدادهشده پول نفرستید.\n• با "
               "نام جعلی فعالیت نکنید؛ حسابهای مشکوک برای همیشه مسدود میشوند.\n\n<b>📌 دستورها</b>\nمنوی اصلی: /start · "
               "زبان: /lang\nکیف پول‌ها: /wallets · لینک‌های پرداخت: /links\n"
               "تاریخچه و جستجوی پرداخت‌ها: /payments · ارتباط با مدیریت: /man · لغو: /cancel") + tr(HELP_TRON)


HELP_TRON = N_("\n\n<b>🔴 شبکهٔ ترون (TRON)</b>\n• ارزها: ارز TRX و تتر (USDT) روی TRC-20 (فقط "
               "قرارداد رسمی Tether).\n• تأیید کیف پول ترون: کمی "
               "USDT (حدود 0.1) را از همان کیف پول به خودش بفرستید؛ کارمزد شبکه با TRX پرداخت میشود.\n• پرداخت USDT روی ترون "
               "متن پیام ندارد؛ فقط از کیف پول ترون تأییدشدهٔ خودتان به نام شما ثبت میشود.")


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
    return tr("✉️ <b>ارتباط با مدیریت</b>\n\nپیام خود را در یک پیام کوتاه بفرستید (۵ تا ۱۰۰۰ نویسه). اگر دربارهٔ یک پرداخت است، "
              "کد رهگیری آن را هم بنویسید.\n\n<blockquote>🔒 هرگز عبارت بازیابی (Seed) یا کلید خصوصی نفرستید؛ مدیران هرگز "
              "آن را نمی‌خواهند.</blockquote>")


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

