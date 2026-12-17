"""Widget HTML. Widgets run offline in Telegram's QuickJS sandbox; they talk only to this bot.

Limits (core.telegram.org/bots/widgets): HTML <= 32768 bytes and <= 4096 bytes after zlib level 9;
chat_data <= 1024 bytes; request data 1-64 bytes; answer <= 1024 bytes. Tests enforce all of them.
"""
from __future__ import annotations

import json
from typing import Any
import zlib

_CSS = ("<style>body{margin:0;padding:10px 12px 0}.h{color:var(--tg-theme-hint-color)}"
        ".b{display:block;width:100%;margin:8px 0}.c{font-family:ui-monospace,monospace;font-size:.85em;"
        "user-select:text;-webkit-user-select:text;white-space:pre-wrap;overflow-wrap:anywhere}</style>")

_CHECKOUT_I18N: dict[str, dict[str, Any]] = {
    "fa": {
        "dir": "rtl",
        "title": "پرداخت TON",
        "pay": "پرداخت با کیف پول تلگرام",
        "check": "بررسی وضعیت",
        "track": "کد پیگیری: ",
        "sent_wait": "درخواست ارسال شد؛ پیش از پرداخت دوباره، وضعیت را بررسی کنید",
        "no_wallet": "کیف پول تلگرام اینجا در دسترس نیست؛ از دکمه‌های زیر پیام استفاده کنید",
        "prep": "در حال آماده‌سازی…",
        "pending": "ارسال شد؛ در حال بررسی روی بلاکچین…",
        "check_st": "وضعیت را بررسی کنید",
        "rejected": "لغو شد",
        "timeout": "پاسخ دیر رسید؛ ممکن است پرداخت انجام شده باشد. دوباره پرداخت نکنید و وضعیت را بررسی کنید",
        "err": "خطا: ",
        "unk": "نامشخص",
        "L": {
            "created": "آمادهٔ پرداخت", "awaiting_payment": "آمادهٔ پرداخت",
            "submitted": "ارسال شد؛ در حال بررسی…", "pending_verification": "در حال تأیید روی بلاکچین…",
            "confirmed": "✅ پرداخت روی بلاکچین تأیید شد", "overpaid": "✅ تأیید شد (بیش از مبلغ)",
            "underpaid": "⚠️ پرداخت ناقص", "failed": "❌ ناموفق", "bounced": "↩️ برگشت خورد",
            "expired": "⌛ منقضی شد", "manual_review": "🔎 نیازمند بررسی دستی", "duplicate": "پرداخت تکراری",
        },
        "E": {
            "checking": "پرداخت قبلی در حال بررسی است؛ کمی بعد دوباره تلاش کنید",
            "expired": "این پرداخت منقضی شده است",
            "state": "این پرداخت دیگر قابل انجام نیست",
            "not_found": "پرداخت یافت نشد",
            "busy": "دوباره تلاش کنید",
        },
    },
    "en": {
        "dir": "ltr",
        "title": "TON Payment",
        "pay": "Pay with Telegram Wallet",
        "check": "Check status",
        "track": "Tracking: ",
        "sent_wait": "Request sent; check status before paying again",
        "no_wallet": "Telegram Wallet is unavailable here; use the buttons below",
        "prep": "Preparing…",
        "pending": "Sent; verifying on the blockchain…",
        "check_st": "Check status",
        "rejected": "Cancelled",
        "timeout": "Timed out; the payment may have been sent. Do not pay again — check status first",
        "err": "Error: ",
        "unk": "unknown",
        "L": {
            "created": "Ready to pay", "awaiting_payment": "Ready to pay",
            "submitted": "Sent; checking…", "pending_verification": "Confirming on the blockchain…",
            "confirmed": "✅ Confirmed on the blockchain", "overpaid": "✅ Confirmed (overpaid)",
            "underpaid": "⚠️ Underpaid", "failed": "❌ Failed", "bounced": "↩️ Bounced",
            "expired": "⌛ Expired", "manual_review": "🔎 Needs manual review", "duplicate": "Duplicate payment",
        },
        "E": {
            "checking": "Previous attempt is being checked; try again shortly",
            "expired": "This payment has expired",
            "state": "This payment can no longer be completed",
            "not_found": "Payment not found",
            "busy": "Please try again",
        },
    },
    "ru": {
        "dir": "ltr",
        "title": "Оплата TON",
        "pay": "Оплатить через Telegram Wallet",
        "check": "Проверить статус",
        "track": "Код: ",
        "sent_wait": "Запрос отправлен; проверьте статус перед повторной оплатой",
        "no_wallet": "Кошелёк Telegram недоступен; используйте кнопки ниже",
        "prep": "Подготовка…",
        "pending": "Отправлено; проверяем в блокчейне…",
        "check_st": "Проверьте статус",
        "rejected": "Отменено",
        "timeout": "Время ожидания вышло; платёж мог уйти. Не платите повторно, проверьте статус",
        "err": "Ошибка: ",
        "unk": "неизвестно",
        "L": {
            "created": "Готово к оплате", "awaiting_payment": "Готово к оплате",
            "submitted": "Отправлено; проверка…", "pending_verification": "Подтверждение в блокчейне…",
            "confirmed": "✅ Подтверждено в блокчейне", "overpaid": "✅ Подтверждено (переплата)",
            "underpaid": "⚠️ Недоплата", "failed": "❌ Ошибка", "bounced": "↩️ Возврат",
            "expired": "⌛ Истёк срок", "manual_review": "🔎 Ручная проверка", "duplicate": "Повторный платёж",
        },
        "E": {
            "checking": "Предыдущая попытка проверяется; попробуйте позже",
            "expired": "Срок оплаты истёк",
            "state": "Этот платёж больше недоступен",
            "not_found": "Платёж не найден",
            "busy": "Попробуйте снова",
        },
    },
    "ar": {
        "dir": "rtl",
        "title": "دفع TON",
        "pay": "الدفع عبر محفظة تيليجرام",
        "check": "التحقق من الحالة",
        "track": "رمز التتبع: ",
        "sent_wait": "تم إرسال الطلب؛ تحقّق من الحالة قبل الدفع مرة أخرى",
        "no_wallet": "محفظة تيليجرام غير متاحة هنا؛ استخدم الأزرار أسفل الرسالة",
        "prep": "جارٍ التحضير…",
        "pending": "تم الإرسال؛ جارٍ التحقق على البلوكتشين…",
        "check_st": "تحقّق من الحالة",
        "rejected": "تم الإلغاء",
        "timeout": "انتهت المهلة؛ ربما تم الدفع. لا تدفع مرة أخرى وتحقّق من الحالة",
        "err": "خطأ: ",
        "unk": "غير معروف",
        "L": {
            "created": "جاهز للدفع", "awaiting_payment": "جاهز للدفع",
            "submitted": "تم الإرسال؛ جارٍ الفحص…", "pending_verification": "جارٍ التأكيد على البلوكتشين…",
            "confirmed": "✅ تم التأكيد على البلوكتشين", "overpaid": "✅ تم التأكيد (مبلغ زائد)",
            "underpaid": "⚠️ مبلغ ناقص", "failed": "❌ فشل", "bounced": "↩️ تم الارتداد",
            "expired": "⌛ منتهي الصلاحية", "manual_review": "🔎 يحتاج مراجعة يدوية", "duplicate": "دفع مكرر",
        },
        "E": {
            "checking": "المحاولة السابقة قيد الفحص؛ حاول بعد قليل",
            "expired": "انتهت صلاحية هذا الدفع",
            "state": "لم يعد هذا الدفع متاحاً",
            "not_found": "لم يتم العثور على الدفع",
            "busy": "حاول مرة أخرى",
        },
    },
}

_SIGN_I18N: dict[str, dict[str, Any]] = {
    "fa": {
        "dir": "rtl",
        "title": "تأیید کنترل کیف پول",
        "hint": "با امضای پیام زیر (بدون انتقال وجه) کنترل کیف پول را اثبات کنید.",
        "btn": "امضا با کیف پول تلگرام",
        "rejected": "لغو شد",
        "fail": "تأیید نشد",
        "no_wallet": "کیف پول تلگرام اینجا در دسترس نیست",
        "err": "خطا: ",
        "checking": "در حال بررسی امضا…",
        "M": {
            "verified": "✅ کیف پول تأیید شد",
            "checking": "در حال بررسی امضا…",
            "expired": "⌛ مهلت تمام شد؛ دوباره /wallets را بزنید",
        },
    },
    "en": {
        "dir": "ltr",
        "title": "Verify wallet ownership",
        "hint": "Sign the message below (no funds transferred) to prove wallet control.",
        "btn": "Sign with Telegram Wallet",
        "rejected": "Cancelled",
        "fail": "Verification failed",
        "no_wallet": "Telegram Wallet is unavailable here",
        "err": "Error: ",
        "checking": "Checking signature…",
        "M": {
            "verified": "✅ Wallet verified",
            "checking": "Checking signature…",
            "expired": "⌛ Expired; run /wallets again",
        },
    },
    "ru": {
        "dir": "ltr",
        "title": "Проверка владения кошельком",
        "hint": "Подпишите сообщение ниже (без перевода средств), чтобы подтвердить кошелёк.",
        "btn": "Подписать в Telegram Wallet",
        "rejected": "Отменено",
        "fail": "Не подтверждено",
        "no_wallet": "Кошелёк Telegram недоступен",
        "err": "Ошибка: ",
        "checking": "Проверка подписи…",
        "M": {
            "verified": "✅ Кошелёк подтверждён",
            "checking": "Проверка подписи…",
            "expired": "⌛ Срок истёк; повторите /wallets",
        },
    },
    "ar": {
        "dir": "rtl",
        "title": "تأكيد ملكية المحفظة",
        "hint": "وقّع الرسالة أدناه (دون تحويل أموال) لإثبات ملكية المحفظة.",
        "btn": "التوقيع عبر محفظة تيليجرام",
        "rejected": "تم الإلغاء",
        "fail": "فشل التحقق",
        "no_wallet": "محفظة تيليجرام غير متاحة هنا",
        "err": "خطأ: ",
        "checking": "جارٍ التحقق من التوقيع…",
        "M": {
            "verified": "✅ تم تأكيد المحفظة",
            "checking": "جارٍ التحقق من التوقيع…",
            "expired": "⌛ انتهت المهلة؛ أعد /wallets",
        },
    },
}


def _js(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def checkout_html(lang: str | None = None) -> str:
    t = _CHECKOUT_I18N.get(lang or "fa", _CHECKOUT_I18N["fa"])
    return _CSS + (
        f'<div dir="{t["dir"]}"><b>{t["title"]}</b><div id="a"></div><div class="h" id="r"></div>'
        f'<p id="m" class="h"></p><button id="p" class="b" hidden>{t["pay"]}</button>'
        f'<button id="c" class="b" hidden>{t["check"]}</button></div><script>'
        'var W=window.TelegramWidget,busy=0;function $(i){return document.getElementById(i)}'
        'function D(){try{return JSON.parse(W.chatData)||{}}catch(e){return{}}}'
        'function K(r){try{return localStorage.getItem("x"+r)}catch(e){return null}}'
        'function S(r){try{localStorage.setItem("x"+r,"1")}catch(e){}}'
        f'var L={_js(t["L"])};var E={_js(t["E"])};'
        'function F(n){n=String(n||"0");while(n.length<10)n="0"+n;var w=n.slice(0,-9).replace(/^0+(?=\\d)/,""),'
        'f=n.slice(-9).replace(/0+$/,"");return w+(f?"."+f:"")+" TON"}'
        'function R(){var d=D(),s=d.s||"",o=s=="created"||s=="awaiting_payment";$("a").textContent=d.a?F(d.a):"";'
        f'$("r").textContent=d.r?{_js(t["track"])}+d.r:"";$("m").textContent=L[s]||"";'
        f'if(o&&d.r&&K(d.r)){{o=0;$("m").textContent={_js(t["sent_wait"])}}}'
        '$("p").hidden=!(o&&W.wallet&&!busy);$("c").hidden=!d.r||!W.viewer;'
        f'if(o&&!W.wallet)$("m").textContent={_js(t["no_wallet"])}}}'
        '$("p").onclick=function(){var d=D();if(!d.r||busy)return;busy=1;$("p").disabled=true;'
        f'$("m").textContent={_js(t["prep"])};W.request("p:"+d.r).then(function(a){{var o={{}};'
        'try{o=JSON.parse(a.result||"{}")}catch(e){}if(!o.transaction)throw{code:o.error||"x"};'
        'return W.wallet.sendTransaction(o.transaction,"s:"+d.r)}).then(function(a){S(d.r);'
        f'$("m").textContent=a.result=="pending"?{_js(t["pending"])}:{_js(t["check_st"])}}})'
        f'.catch(function(e){{var c=e&&e.code;if(c=="TIMEOUT"||c=="FAILED")S(d.r);$("m").textContent=c=="REJECTED"?{_js(t["rejected"])}:'
        f'c=="TIMEOUT"?{_js(t["timeout"])}:(E[c]||{_js(t["err"])}+(c||{_js(t["unk"])}))}})'
        '.finally(function(){busy=0;$("p").disabled=false;var m=$("m").textContent;R();'
        'if(m)$("m").textContent=m})};'
        '$("c").onclick=function(){var d=D();W.request("q:"+d.r).then(function(a){var o={};try{o=JSON.parse(a.result||"{}")}'
        f'catch(e){{}}$("m").textContent=L[o.status]||E[o.error]||"—"}}).catch(function(e){{$("m").textContent={_js(t["err"])}+(e&&e.code)}})}};'
        'W.onEvent("chatDataChanged",R);R();</script>'
    )


def sign_html(lang: str | None = None) -> str:
    t = _SIGN_I18N.get(lang or "fa", _SIGN_I18N["fa"])
    return _CSS + (
        f'<div dir="{t["dir"]}"><b>{t["title"]}</b>'
        f'<p id="m" class="h">{t["hint"]}</p>'
        f'<div id="x" class="c" dir="ltr"></div><button id="b" class="b" hidden>{t["btn"]}</button></div><script>'
        'var W=window.TelegramWidget;function $(i){return document.getElementById(i)}'
        'function D(){try{return JSON.parse(W.chatData)||{}}catch(e){return{}}}'
        f'var M={_js(t["M"])};'
        'function R(){var d=D();$("x").textContent=d.t||"";$("b").hidden=!(d.s=="open"&&W.wallet);'
        f'if(d.s=="failed")$("m").textContent="❌ "+(d.e||{_js(t["fail"])});else if(M[d.s])$("m").textContent=M[d.s];'
        f'else if(!W.wallet)$("m").textContent={_js(t["no_wallet"])}}}'
        '$("b").onclick=function(){var d=D();$("b").disabled=true;W.wallet.signData({type:"text",text:d.t},"v:"+d.c)'
        f'.then(function(a){{$("m").textContent=M[a.result]||{_js(t["checking"])}}}).catch(function(e){{'
        f'$("m").textContent=e&&e.code=="REJECTED"?{_js(t["rejected"])}:{_js(t["err"])}+(e&&e.code)}}).finally(function(){{$("b").disabled=false}})}};'
        'W.onEvent("chatDataChanged",R);R();</script>'
    )


CHECKOUT_HTML = checkout_html("fa")
SIGN_HTML = sign_html("fa")


def compressed_size(html: str) -> int:
    return len(zlib.compress(html.encode("utf-8"), 9))


def check_widget(html: str) -> None:
    raw = len(html.encode("utf-8"))
    comp = compressed_size(html)
    if raw > 32768 or comp > 4096 or "\x00" in html:
        raise ValueError(f"widget exceeds limits: raw={raw} compressed={comp}")
