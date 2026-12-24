"""Web Checkout (browser + Telegram Mini App payment pages with QR & live status) and Merchant REST API (/api/v1/*).

Mounted on the bot's HTTP server alongside ``/telegram/webhook`` so a single domain (Caddy) serves
Telegram updates, Mini App / browser checkout, embeddable ``/checkout.js``, and Merchant API without extra ports.
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import re
import secrets
import time
from decimal import Decimal
from typing import Any
from urllib.parse import quote_plus, urlparse

from aiohttp import web

from .assets import AmountError, NETWORK_ASSETS, format_amount, get_asset, label as asset_label, parse_amount
from .bot import texts as T
from .config import Settings
from .i18n import RTL, norm, tr_in
from .miniapp import LOGO_SVG, attach_miniapp
from .payments.codes import LINK_RE, TRACKING_RE, new_link_code
from .payments.engine import PaymentEngine, PaymentError
from .payments.states import label as status_label
from .security.crypto import SecretBox
from .security.quickpay import verify_quick_payload
from .security.ratelimit import RateLimiter
from .services.announcements import active_announcements, render_web_announcements_html
from .services.prices import fmt_usd
from .services.qr import qr_svg
from .services.receipt_card import render_receipt_svg
from .services.webhooks import (WebhookUrlError, generate_webhook_secret, validate_webhook_url,
                                webhook_secret_context)
from .store.base import DuplicateError, Store
from .store.models import Cursor, PaymentLink, User
from .version import VERSION
from .webhook import PreparedAsset, prepare_asset, serve_prepared

log = logging.getLogger(__name__)
API_KEY_PREFIX = "tgp_live_"
_DONATE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{2,31}$")

_SEC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
    "Content-Security-Policy": (
        "default-src 'none'; base-uri 'self'; object-src 'none'; "
        "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org https://t.me; "
        "style-src 'unsafe-inline'; "
        "script-src 'unsafe-inline' https://telegram.org; "
        "img-src 'self' https: data: blob:; connect-src 'self'; form-action 'self'"
    ),
}

# Used ONLY for /p/{code}?embed=1 and /o/{tracking}?embed=1 opened by /checkout.js on HTTPS merchant sites.
_EMBED_SEC_HEADERS = {
    **_SEC_HEADERS,
    "Content-Security-Policy": _SEC_HEADERS["Content-Security-Policy"].replace(
        "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org https://t.me;",
        "frame-ancestors 'self' https:;",
    ),
}


def generate_api_key() -> tuple[str, str, str]:
    """Return ``(plaintext_token, sha256_hex, masked_hint)``. Plaintext is shown once, never stored."""
    raw = API_KEY_PREFIX + secrets.token_urlsafe(32)
    h = hash_api_key(raw)
    hint = f"{API_KEY_PREFIX}••••{raw[-4:]}"
    return raw, h, hint


def hash_api_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _client_ip(request: web.Request) -> str:
    """Use the rightmost hop added by our local reverse proxy (Caddy/Nginx) to prevent XFF spoofing."""
    xff = [p.strip() for p in request.headers.get("X-Forwarded-For", "").split(",") if p.strip()]
    if xff:
        return xff[-1]
    return request.remote or "unknown"


def _pick_lang(request: web.Request, fallback: str = "en") -> str:
    q = norm(request.query.get("lang"))
    if q:
        return q
    al = request.headers.get("Accept-Language", "")
    for part in al.split(","):
        code = norm(part.split(";")[0].strip())
        if code:
            return code
    return norm(fallback) or "en"


_ICO_CHECK = (
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>'
)
_ICO_CLOCK = (
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>'
)
_ICO_WALLET = (
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/></svg>'
)
_ICO_EXT = (
    '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
    '<polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>'
)
_ICO_TON = (
    '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linejoin="round">'
    '<path d="M5.5 5h13a1.5 1.5 0 0 1 1.3 2.25L12 20.5 4.2 7.25A1.5 1.5 0 0 1 5.5 5z"/><path d="M12 5v15.5"/></svg>'
)
_ICO_BACK = (
    '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14L4 9l5-5"/>'
    '<path d="M20 20v-7a4 4 0 0 0-4-4H4"/></svg>'
)
_ICO_SEAT = (
    '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.2" stroke-linecap="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>'
    '<circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/></svg>'
)


_ICO_CHEV_BACK = (
    '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>'
)


def _brand_header(path: str, current: str, *, from_app: bool = False) -> str:
    cls = "back-btn show" if from_app else "back-btn"
    return (
        f'<div class="brand"><div class="b-left">'
        f'<button type="button" id="back-btn" class="{cls}" onclick="goBack()" aria-label="Back">'
        f'{_ICO_CHEV_BACK}</button>'
        f'{LOGO_SVG}<b>Ton Gram Payment</b></div>'
        f'{_lang_bar(path, current, from_app=from_app)}</div>'
    )


def _page_shell(title: str, body: str, lang: str, *, from_app: bool = False,
                announcements_html: str = "") -> str:
    direction = "rtl" if lang in RTL else "ltr"
    from_flag = "true" if from_app else "false"
    return (
        f'<!DOCTYPE html><html lang="{lang}" dir="{direction}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<title>{html.escape(title)} — Ton Gram Payment</title>'
        '<script src="https://telegram.org/js/telegram-web-app.js"></script>'
        '<style>'
        ':root{'
        '--bg-mesh:linear-gradient(160deg,#ffffff 0%,#edf6ff 52%,#dceeff 100%);'
        '--a1:radial-gradient(circle,rgba(0,152,234,.32) 0%,rgba(56,189,248,.12) 42%,transparent 72%);'
        '--a2:radial-gradient(circle,rgba(56,189,248,.30) 0%,rgba(186,230,253,.16) 45%,transparent 74%);'
        '--a3:radial-gradient(circle,rgba(37,99,235,.20) 0%,rgba(0,168,255,.10) 44%,transparent 72%);'
        '--card:rgba(255,255,255,.78);--card2:rgba(255,255,255,.90);--bd:rgba(0,140,235,.20);'
        '--bdw:rgba(255,255,255,.96);--st:rgba(255,255,255,.98);--sb:rgba(0,120,225,.10);'
        '--tx:#081c38;--mu:#446182;--ac:#0084e6;--ac2:#00b0ff;--actx:#ffffff;'
        '--ok:#059669;--wn:#d97706;--er:#e11d48;'
        '--sh:0 16px 40px rgba(0,104,214,.12),inset 0 1.5px 0 var(--st),inset 0 -1px 0 var(--sb);'
        '--sh-sm:0 6px 18px rgba(0,104,214,.09),inset 0 1.5px 0 var(--st)}'
        'html[data-theme="dark"]{'
        '--bg-mesh:linear-gradient(160deg,#041022 0%,#081c3a 52%,#0c2a56 100%);'
        '--a1:radial-gradient(circle,rgba(0,168,255,.32) 0%,rgba(0,120,230,.12) 44%,transparent 72%);'
        '--a2:radial-gradient(circle,rgba(56,189,248,.24) 0%,rgba(30,64,175,.12) 45%,transparent 74%);'
        '--a3:radial-gradient(circle,rgba(37,99,235,.26) 0%,rgba(14,165,233,.10) 44%,transparent 72%);'
        '--card:rgba(14,35,68,.76);--card2:rgba(18,44,86,.88);--bd:rgba(56,189,248,.28);'
        '--bdw:rgba(165,220,255,.26);--st:rgba(210,240,255,.22);--sb:rgba(0,0,0,.32);'
        '--tx:#f2f8ff;--mu:#9dc0e6;--ac:#29b6ff;--ac2:#0098ea;'
        '--sh:0 18px 44px rgba(0,0,0,.40),inset 0 1.5px 0 var(--st),inset 0 -1px 0 var(--sb);'
        '--sh-sm:0 8px 22px rgba(0,0,0,.28),inset 0 1.5px 0 var(--st)}'
        '*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}body{margin:0;padding:18px 14px 36px;'
        'font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg-mesh);'
        'background-attachment:fixed;color:var(--tx);display:flex;justify-content:center;min-height:100vh;overflow-x:hidden}'
        '.bg-scene{position:fixed;inset:0;pointer-events:none;overflow:hidden;z-index:0}'
        '.aur{position:absolute;border-radius:50%;opacity:.88;will-change:transform}'
        '.aur.a1{width:540px;height:540px;top:-200px;left:-180px;background:var(--a1);animation:wa 38s ease-in-out infinite}'
        '.aur.a2{width:500px;height:500px;top:16%;right:-190px;background:var(--a2);animation:wb 44s ease-in-out infinite}'
        '.aur.a3{width:520px;height:520px;bottom:-200px;left:4%;background:var(--a3);animation:wc 50s ease-in-out infinite}'
        '@media (prefers-reduced-motion:reduce){.aur,.dot,.qr::before,.done-box,.tgp-spark{animation:none!important}}'
        '@keyframes wa{0%,100%{transform:translate3d(0,0,0) scale(1)}35%{transform:translate3d(56px,36px,0) scale(1.09)}'
        '70%{transform:translate3d(-24px,60px,0) scale(.94)}}'
        '@keyframes wb{0%,100%{transform:translate3d(0,0,0) scale(1)}33%{transform:translate3d(-60px,40px,0) scale(1.08)}'
        '66%{transform:translate3d(-18px,-44px,0) scale(.94)}}'
        '@keyframes wc{0%,100%{transform:translate3d(0,0,0) scale(1)}40%{transform:translate3d(48px,-36px,0) scale(1.08)}'
        '75%{transform:translate3d(-30px,-48px,0) scale(.95)}}'
        '@keyframes rise{from{opacity:.96;transform:translateY(4px)}to{opacity:1;transform:none}}'
        '@keyframes tgpPop{0%{transform:scale(.94) translateY(6px);opacity:.2}100%{transform:none;opacity:1}}'
        '@keyframes tgpHalo{0%,100%{transform:scale(1);opacity:.78}50%{transform:scale(1.07);opacity:1}}'
        '@keyframes tgpSparkFly{0%{opacity:1;transform:translate3d(0,0,0) scale(1) rotate(0deg)}'
        '100%{opacity:0;transform:translate3d(var(--dx),var(--dy),0) scale(.2) rotate(var(--rot))}}'
        '.wrap{position:relative;z-index:1;width:100%;max-width:440px}'
        '.card{position:relative;background:var(--card);backdrop-filter:blur(12px) saturate(150%);'
        '-webkit-backdrop-filter:blur(12px) saturate(150%);border:1px solid var(--bdw);border-radius:26px;'
        'padding:20px;box-shadow:var(--sh)}'
        '.card::before{content:"";position:absolute;top:0;left:22px;right:22px;height:2px;border-radius:999px;'
        'background:linear-gradient(90deg,transparent,rgba(255,255,255,.85),rgba(56,189,248,.62),transparent);'
        'pointer-events:none;opacity:.88}'
        '.brand{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:16px}'
        '.b-left{display:flex;align-items:center;gap:8px;font-size:.92rem;min-width:0}'
        '.back-btn{display:none;align-items:center;justify-content:center;width:36px;height:36px;border-radius:13px;'
        'border:1px solid var(--bdw);background:var(--card2);color:var(--tx);cursor:pointer;box-shadow:var(--sh-sm);'
        'flex-shrink:0;transition:transform .2s cubic-bezier(.34,1.56,.64,1)}'
        '.back-btn.show{display:inline-flex}.back-btn:active{transform:scale(.88)}'
        'html[dir="rtl"] .back-btn svg{transform:scaleX(-1)}'
        '.tgp-logo{width:32px;height:32px;flex-shrink:0;filter:drop-shadow(0 4px 12px rgba(0,136,232,.32))}'
        '.lang-dd{position:relative}.lang-t{display:inline-flex;align-items:center;gap:5px;'
        'border:1px solid var(--bdw);background:var(--card2);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);'
        'color:var(--tx);border-radius:12px;padding:7px 11px;font-size:.76rem;font-weight:800;cursor:pointer;'
        'box-shadow:var(--sh-sm);transition:transform .18s cubic-bezier(.34,1.56,.64,1)}.lang-t:active{transform:scale(.92)}'
        '.lang-pop{position:absolute;top:calc(100% + 7px);inset-inline-end:0;min-width:142px;'
        'background:var(--card2);backdrop-filter:blur(14px) saturate(155%);-webkit-backdrop-filter:blur(14px) saturate(155%);'
        'border:1px solid var(--bdw);border-radius:16px;padding:6px;display:none;flex-direction:column;'
        'gap:3px;box-shadow:var(--sh);z-index:40;animation:rise .16s ease}.lang-pop.open{display:flex}'
        '.lang-pop a{display:flex;justify-content:space-between;padding:8px 11px;border-radius:10px;'
        'text-decoration:none;color:var(--tx);font-size:.82rem;font-weight:700;transition:background .15s}'
        '.lang-pop a.on,.lang-pop a:hover{background:rgba(0,152,234,.16);color:var(--ac)}'
        'h1{margin:0 0 8px;font-size:1.28rem;line-height:1.3;font-weight:900;letter-spacing:-.015em}'
        '.sub{color:var(--mu);font-size:.9rem;margin:0 0 16px;line-height:1.55}'
        '.amt{font-size:1.95rem;font-weight:900;letter-spacing:-.025em;margin:10px 0 4px}'
        '.usd{color:var(--mu);font-size:.92rem;margin-bottom:14px;font-weight:600}'
        '.pills{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}'
        '.badge{display:inline-flex;align-items:center;gap:6px;padding:5px 12px;border-radius:999px;'
        'font-size:.78rem;font-weight:800;background:rgba(0,152,234,.15);color:var(--ac);'
        'border:1px solid rgba(0,152,234,.20)}'
        '.badge.ok{background:rgba(5,150,105,.15);color:var(--ok);border-color:rgba(5,150,105,.24)}'
        '.badge.wn{background:rgba(217,119,6,.15);color:var(--wn);border-color:rgba(217,119,6,.24)}'
        '.badge.er{background:rgba(225,29,72,.13);color:var(--er);border-color:rgba(225,29,72,.24)}'
        '.dot{width:8px;height:8px;border-radius:50%;background:currentColor;animation:pulse 1.6s infinite}'
        '@keyframes pulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.4;transform:scale(.85)}}'
        '.timer{display:flex;justify-content:space-between;align-items:center;font-size:.82rem;color:var(--mu);'
        'margin:6px 0 8px;font-weight:700}.timer span{display:inline-flex;align-items:center;gap:5px}'
        '.bar{height:6px;border-radius:999px;background:rgba(0,140,235,.14);overflow:hidden;margin-bottom:14px}'
        '.bar>i{display:block;height:100%;background:linear-gradient(90deg,var(--ac2),var(--ac));transition:width 1s linear}'
        '.qr{position:relative;display:flex;justify-content:center;align-items:center;margin:16px 0;padding:8px 0}'
        '.qr::before{content:"";position:absolute;width:248px;height:248px;border-radius:50%;pointer-events:none;'
        'background:radial-gradient(circle,rgba(0,168,255,.26) 0%,rgba(56,189,248,.10) 48%,transparent 72%);'
        'animation:tgpHalo 5.5s ease-in-out infinite}'
        '.qr svg{position:relative;z-index:1;border-radius:22px;background:#fff;padding:12px;max-width:222px;height:auto;'
        'box-shadow:0 16px 36px rgba(0,98,204,.22),0 0 0 5px rgba(255,255,255,.35);border:1px solid rgba(255,255,255,.95);'
        'transition:transform .24s cubic-bezier(.34,1.56,.64,1)}'
        '.qr svg:hover{transform:scale(1.025)}'
        '.row{margin:11px 0}.lbl{font-size:.76rem;color:var(--mu);margin-bottom:5px;font-weight:800}'
        '.box{display:flex;align-items:center;gap:8px;background:var(--card2);'
        'border:1px solid var(--bdw);border-radius:15px;padding:10px 12px;'
        'box-shadow:var(--sh-sm);transition:border-color .18s}.box:hover{border-color:rgba(0,152,234,.45)}'
        '.code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;'
        'font-size:.84rem;word-break:break-all;flex:1;direction:ltr;text-align:left}'
        '.cp{border:0;background:linear-gradient(135deg,var(--ac2),var(--ac));color:var(--actx);border-radius:10px;'
        'padding:7px 13px;font-size:.78rem;cursor:pointer;font-weight:800;'
        'box-shadow:0 6px 14px rgba(0,136,232,.26),inset 0 1px 0 rgba(255,255,255,.4);'
        'transition:transform .16s cubic-bezier(.34,1.56,.64,1)}.cp:active{transform:scale(.92)}'
        '.btn{position:relative;overflow:hidden;display:flex;align-items:center;justify-content:center;gap:8px;'
        'width:100%;text-align:center;text-decoration:none;border:0;border-radius:16px;padding:14px 16px;'
        'font-size:.94rem;font-weight:800;cursor:pointer;margin-top:10px;'
        'background:linear-gradient(135deg,var(--ac2) 0%,var(--ac) 55%,#0068d6 100%);color:var(--actx);'
        'box-shadow:0 12px 26px rgba(0,136,232,.30),inset 0 1.5px 0 rgba(255,255,255,.42);'
        'transition:transform .2s cubic-bezier(.34,1.56,.64,1),box-shadow .2s}'
        '.btn::after{content:"";position:absolute;inset:0;background:linear-gradient(120deg,transparent 25%,'
        'rgba(255,255,255,.32) 50%,transparent 75%);transform:translateX(-120%);transition:transform .6s ease}'
        '.btn:hover::after{transform:translateX(120%)}.btn:active{transform:scale(.96)}'
        '.btn.ok{background:linear-gradient(135deg,#10b981,#059669);color:#fff;box-shadow:0 10px 22px rgba(5,150,105,.28)}'
        '.btn.sec{background:var(--card2);border:1px solid var(--bdw);color:var(--tx);box-shadow:var(--sh-sm)}'
        'input{width:100%;padding:13px 14px;border-radius:15px;border:1px solid var(--bdw);'
        'background:var(--card2);color:var(--tx);font-size:.98rem;margin-top:4px;'
        'outline:none;box-shadow:inset 0 2px 5px rgba(8,28,56,.05);transition:border-color .18s,box-shadow .18s}'
        'input:focus{border-color:var(--ac);box-shadow:0 0 0 4px rgba(0,152,234,.18)}'
        '.note{margin-top:14px;font-size:.8rem;color:var(--mu);line-height:1.58}'
        '.err{color:var(--er);font-size:.86rem;font-weight:700;margin:8px 0;padding:11px 13px;border-radius:14px;'
        'background:rgba(225,29,72,.12);border:1px solid rgba(225,29,72,.22)}'
        '.done-box{display:none;align-items:center;justify-content:center;gap:8px;padding:14px;'
        'border-radius:16px;background:rgba(5,150,105,.14);border:1px solid rgba(5,150,105,.24);'
        'margin:12px 0;color:var(--ok);font-weight:800;animation:tgpPop .38s cubic-bezier(.34,1.56,.64,1)}'
        '.tgp-burst{position:fixed;inset:0;pointer-events:none;z-index:200;overflow:hidden}'
        '.tgp-spark{position:absolute;width:8px;height:8px;border-radius:2px;'
        'animation:tgpSparkFly .8s cubic-bezier(.16,.84,.44,1) forwards;will-change:transform,opacity}'
        '.toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%) translateY(80px);'
        'background:rgba(8,28,56,.88);backdrop-filter:blur(16px);color:#fff;padding:10px 20px;border-radius:999px;'
        'font-size:.82rem;font-weight:700;opacity:0;transition:all .24s cubic-bezier(.34,1.56,.64,1);'
        'pointer-events:none;z-index:99;box-shadow:0 12px 28px rgba(0,0,0,.28)}'
        '.toast.show{transform:translateX(-50%) translateY(0);opacity:1}'
        'details.promo{margin:10px 0 4px}details.promo summary{cursor:pointer;font-size:.82rem;font-weight:800;'
        'color:var(--ac);list-style:none}details.promo summary::-webkit-details-marker{display:none}'
        '.presets{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;margin:10px 0}'
        '.pset{border:1px solid var(--bdw);background:var(--card2);color:var(--tx);border-radius:13px;'
        'padding:10px 6px;font-size:.88rem;font-weight:800;cursor:pointer;box-shadow:var(--sh-sm);'
        'transition:transform .16s}.pset.on{background:linear-gradient(135deg,var(--ac2),var(--ac));color:#fff}'
        '.pset:active{transform:scale(.94)}'
        'select{width:100%;padding:12px 14px;border-radius:15px;border:1px solid var(--bdw);'
        'background:var(--card2);color:var(--tx);font-size:.94rem;margin-top:4px;outline:none}'
        '.ft{text-align:center;color:var(--mu);font-size:.74rem;font-weight:600;margin-top:14px}'
        '.ann-stack{display:flex;flex-direction:column;gap:8px;margin-bottom:12px}'
        '.ann{position:relative;display:flex;align-items:flex-start;gap:10px;padding:11px 32px 11px 13px;'
        'border-radius:18px;border:1px solid var(--bdw);background:var(--card2);box-shadow:var(--sh-sm)}'
        'html[dir="rtl"] .ann{padding:11px 13px 11px 32px}'
        '.ann-info{border-color:rgba(0,152,234,.32)}.ann-promo{border-color:rgba(124,58,237,.32)}'
        '.ann-warn{border-color:rgba(217,119,6,.34)}.ann-success{border-color:rgba(5,150,105,.32)}'
        '.ann-cnt{flex:1;min-width:0}.ann-cnt b{display:block;font-size:.86rem;font-weight:900}'
        '.ann-cnt p{margin:3px 0 0;font-size:.78rem;color:var(--mu);line-height:1.5}'
        '.ann-img{width:50px;height:50px;border-radius:12px;object-fit:cover;flex-shrink:0}'
        '.ann-cta{display:inline-flex;margin-top:7px;padding:5px 11px;border-radius:10px;'
        'background:linear-gradient(135deg,var(--ac2),var(--ac));color:#fff;font-size:.75rem;font-weight:800;text-decoration:none}'
        '.ann-x{position:absolute;top:7px;inset-inline-end:8px;width:22px;height:22px;border-radius:999px;border:0;'
        'background:rgba(100,116,139,.14);color:var(--mu);font-size:14px;cursor:pointer}'
        '.ann-ticker{padding:8px 32px 8px 12px;align-items:center}'
        '.ann-tick-in{display:flex;gap:8px;flex-wrap:wrap;font-size:.78rem;font-weight:800}'
        '</style></head><body>'
        '<div class="bg-scene" aria-hidden="true">'
        '<div class="aur a1"></div><div class="aur a2"></div><div class="aur a3"></div></div>'
        f'<div class="wrap">{announcements_html}<div class="card">{body}</div>'
        '<div class="ft">Non-custodial on-chain verification · Ton Gram Payment</div></div>'
        '<div id="toast" class="toast"></div>'
        '<script>'
        f'var PAGE_LANG={json.dumps(lang)},FROM_APP={from_flag};'
        'function goBack(){haptic("tap");var tg=window.Telegram&&window.Telegram.WebApp;'
        'try{if(document.referrer&&new URL(document.referrer).origin===location.origin&&history.length>1){'
        'history.back();return;}}catch(e){}'
        'if(FROM_APP||(tg&&tg.initData)){location.href="/app?lang="+encodeURIComponent(PAGE_LANG);return;}'
        'if(history.length>1){history.back();return;}'
        'if(tg&&tg.close){tg.close();return;}'
        'location.href="/app?lang="+encodeURIComponent(PAGE_LANG);}'
        'function openWallet(el){haptic("tap");var tg=window.Telegram&&window.Telegram.WebApp;'
        'var httpsUrl=el.getAttribute("data-https")||el.getAttribute("href")||"";'
        'var tonUrl=el.getAttribute("data-ton")||"";'
        'if(tg&&typeof tg.openLink==="function"&&httpsUrl.indexOf("https://")===0){'
        'tg.openLink(httpsUrl);return false;}'
        'if(tonUrl&&!(tg&&tg.initData)){location.href=tonUrl;return false;}'
        'return true;}'
        '(function(){var tg=window.Telegram&&window.Telegram.WebApp;'
        'var dark=(tg&&tg.colorScheme==="dark")||(!tg&&matchMedia("(prefers-color-scheme:dark)").matches);'
        'if(dark)document.documentElement.setAttribute("data-theme","dark");'
        'if(tg){tg.ready();tg.expand();'
        'if(tg.BackButton){tg.BackButton.onClick(goBack);tg.BackButton.show();}}'
        'var bb=document.getElementById("back-btn");'
        'if(bb&&(FROM_APP||(tg&&tg.initData)||history.length>1))bb.classList.add("show");'
        'document.addEventListener("click",function(e){var pop=document.getElementById("lpop");'
        'if(pop&&!e.target.closest(".lang-dd"))pop.classList.remove("open");});'
        'try{var dis=JSON.parse(localStorage.getItem("tgp_ann_dismissed_v1")||"{}");'
        'document.querySelectorAll("[data-ann-id]").forEach(function(el){if(dis[el.getAttribute("data-ann-id")])el.remove();});'
        'document.querySelectorAll("[data-ann-close]").forEach(function(b){b.onclick=function(){'
        'var id=b.getAttribute("data-ann-close");dis[id]=1;localStorage.setItem("tgp_ann_dismissed_v1",JSON.stringify(dis));'
        'var c=b.closest("[data-ann-id]");if(c)c.remove();};});}catch(e){}})();'
        'function toggleLang(e){e.stopPropagation();var p=document.getElementById("lpop");if(p)p.classList.toggle("open");}'
        'function haptic(k){var tg=window.Telegram&&window.Telegram.WebApp;if(!tg||!tg.HapticFeedback)return;'
        'if(k=="ok")tg.HapticFeedback.notificationOccurred("success");else tg.HapticFeedback.impactOccurred("light");}'
        'function showToast(m){var t=document.getElementById("toast");if(!t)return;t.textContent=m;t.classList.add("show");'
        'clearTimeout(t._tm);t._tm=setTimeout(function(){t.classList.remove("show")},1800);}'
        'function tgpBurst(){try{if(matchMedia&&matchMedia("(prefers-reduced-motion:reduce)").matches)return;'
        'var b=document.createElement("div");b.className="tgp-burst";var cx=innerWidth/2,cy=innerHeight*.36;'
        'var pal=["#0098ea","#38bdf8","#10b981","#6366f1","#ffffff"];'
        'for(var i=0;i<16;i++){var s=document.createElement("i");s.className="tgp-spark";'
        'var a=(Math.PI*2*i/16)+(Math.random()-.5)*.28,d=64+Math.random()*92;'
        's.style.cssText="left:"+cx+"px;top:"+cy+"px;background:"+pal[i%pal.length]+";--dx:"+'
        '(Math.cos(a)*d).toFixed(1)+"px;--dy:"+(Math.sin(a)*d-16).toFixed(1)+"px;--rot:"+'
        'Math.round((Math.random()-.5)*360)+"deg";b.appendChild(s);}'
        'document.body.appendChild(b);setTimeout(function(){b.remove();},860);}catch(e){}}'
        '</script></body></html>'
    )


def _lang_bar(path: str, current: str, *, from_app: bool = False) -> str:
    labels = (("en", "English"), ("ru", "Русский"), ("ar", "العربية"), ("fa", "فارسی"))
    extra = "&from=app" if from_app else ""
    items = [
        f'<a href="{html.escape(path)}?lang={c}{extra}" class="{"on" if c == current else ""}">'
        f'<span>{lbl}</span><span>{c.upper()}</span></a>'
        for c, lbl in labels
    ]
    globe = (
        '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">'
        '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 '
        '15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>'
    )
    chev = (
        '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">'
        '<path d="M6 9l6 6 6-6"/></svg>'
    )
    return (
        f'<div class="lang-dd"><button type="button" class="lang-t" onclick="toggleLang(event)">'
        f'{globe}<span>{html.escape(current.upper())}</span>{chev}</button>'
        f'<div id="lpop" class="lang-pop">{"".join(items)}</div></div>'
    )


def _status_class(st: str) -> str:
    if st in ("confirmed", "overpaid"):
        return "ok"
    if st in ("underpaid", "manual_review", "duplicate"):
        return "wn"
    if st in ("failed", "bounced", "expired"):
        return "er"
    return ""


def _public_base(settings: Settings) -> str | None:
    return settings.webhook_public_url.rstrip("/") if settings.webhook_public_url else None


def attach_web_gateway(app: web.Application, *, store: Store, engine: PaymentEngine, settings: Settings,
                       box: SecretBox, balances: Any = None, swap: Any = None,
                       api: Any = None, micropay: Any = None, stocks: Any = None,
                       on_settings_changed: Any = None) -> None:
    """Register Web Checkout, Mini App, and Merchant REST API routes on ``app`` with security hardening."""
    ip_limiter = RateLimiter(capacity=30, refill_per_second=1.0)
    static_ip_limiter = RateLimiter(capacity=400, refill_per_second=40.0)
    order_limiter = RateLimiter(capacity=10, refill_per_second=0.2)
    api_limiter = RateLimiter(capacity=60, refill_per_second=2.0)

    started_at = time.time()
    max_inflight = max(16, int(getattr(settings, "web_max_inflight", 200)))
    queue_timeout = max(0.1, float(getattr(settings, "web_queue_timeout_seconds", 1.5)))
    inflight_sem = asyncio.Semaphore(max_inflight)
    inflight_now = 0
    _fast_paths = frozenset({
        "/", "/app", "/app/", "/health", "/healthz", "/checkout.js",
        "/icon.svg", "/inline-icon.png", "/tonconnect-manifest.json",
        settings.webhook_path,
    })

    @web.middleware
    async def backpressure_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
        nonlocal inflight_now
        path = request.path
        if path in _fast_paths or path.startswith("/static/"):
            return await handler(request)
        try:
            await asyncio.wait_for(inflight_sem.acquire(), timeout=queue_timeout)
        except TimeoutError:
            return web.json_response(
                {"error": "server_busy"},
                status=503,
                headers={"Retry-After": "2", "Cache-Control": "no-store"},
            )
        inflight_now += 1
        try:
            return await handler(request)
        finally:
            inflight_now -= 1
            inflight_sem.release()

    pub_host = urlparse(settings.webhook_public_url).netloc.lower() if settings.webhook_public_url else ""

    @web.middleware
    async def security_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
        # CSRF same-origin defense on browser checkout form POSTs when Origin is sent.
        if request.method == "POST" and request.path.endswith("/order"):
            origin = (request.headers.get("Origin") or "").strip()
            if origin and origin != "null":
                o_host = urlparse(origin).netloc.lower()
                allowed = {request.host.lower()}
                if pub_host:
                    allowed.add(pub_host)
                if o_host and o_host not in allowed:
                    return web.Response(status=403, text="Cross-origin form submission blocked")
        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            exc.headers.setdefault("X-Content-Type-Options", "nosniff")
            exc.headers.setdefault("Referrer-Policy", "no-referrer")
            raise
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        if request.scheme == "https" or request.headers.get("X-Forwarded-Proto", "").lower() == "https":
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp

    if not any(getattr(m, "__name__", "") == "backpressure_middleware" for m in app.middlewares):
        app.middlewares.append(backpressure_middleware)
    if not any(getattr(m, "__name__", "") == "security_middleware" for m in app.middlewares):
        app.middlewares.append(security_middleware)

    # Cached real DB health probe (2s TTL + single-flight) so 2,000 concurrent /health probes
    # never stampede PostgreSQL while still reporting real DB reachability and pool headroom.
    _health_cache: dict[str, Any] = {"ts": 0.0, "ok": True, "db_ms": 0.0, "err": ""}
    _health_task: asyncio.Task[None] | None = None

    async def _probe_db() -> None:
        try:
            ms = await asyncio.wait_for(store.ping(), 2.5)
            _health_cache.update({"ts": time.monotonic(), "ok": True, "db_ms": round(float(ms), 1), "err": ""})
        except Exception as exc:  # noqa: BLE001
            _health_cache.update({"ts": time.monotonic(), "ok": False, "db_ms": 0.0, "err": str(exc)[:100]})

    async def health_endpoint(_request: web.Request) -> web.Response:
        nonlocal _health_task
        now_m = time.monotonic()
        if now_m - float(_health_cache["ts"]) >= 2.0:
            if _health_task is None or _health_task.done():
                _health_task = asyncio.create_task(_probe_db())
            await asyncio.shield(_health_task)
        ok = bool(_health_cache["ok"])
        payload: dict[str, Any] = {
            "ok": ok,
            "version": VERSION,
            "uptime": int(time.time() - started_at),
            "db_ok": ok,
            "db_ms": _health_cache["db_ms"],
            "in_flight": inflight_now,
            "max_inflight": max_inflight,
        }
        if not ok:
            payload["db_error"] = _health_cache["err"]
        pool_fn = getattr(store, "pool_stats", None)
        if callable(pool_fn):
            payload["db_pool"] = pool_fn()
        return web.json_response(payload, status=200 if ok else 503, headers={"Cache-Control": "no-store"})

    async def _web_anns(lang: str) -> str:
        items = await active_announcements(store, placement="web", lang=lang)
        return render_web_announcements_html(items)

    def _html(content: str, status: int = 200, *, embed: bool = False) -> web.Response:
        return web.Response(text=content, status=status, content_type="text/html", charset="utf-8",
                            headers=_EMBED_SEC_HEADERS if embed else _SEC_HEADERS)

    async def _auth_merchant(request: web.Request) -> User | None:
        hdr = request.headers.get("Authorization", "")
        if not hdr.startswith("Bearer "):
            return None
        token = hdr[7:].strip()
        if not token.startswith(API_KEY_PREFIX) or len(token) < 20:
            return None
        rec = await store.authenticate_api_key(hash_api_key(token))
        if rec is None:
            return None
        if not api_limiter.allow(rec.id):
            raise web.HTTPTooManyRequests(text=json.dumps({"error": "rate_limited"}), content_type="application/json")
        user = await store.get_user(rec.user_id)
        if user is None or user.status == "blocked":
            return None
        return user

    # ------------------------------------------------------------------ Web Checkout: link page
    async def link_page(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        code = request.match_info.get("code", "")
        lang = _pick_lang(request)
        from_app = request.query.get("from") == "app"
        embed = request.query.get("embed") == "1"
        not_found = html.escape(tr_in(lang, "این لینک پرداخت معتبر نیست یا حذف شده است."))
        if not LINK_RE.match(code):
            nf = f'{_brand_header(f"/p/{code}", lang, from_app=from_app)}<h1>{not_found}</h1>'
            return _html(_page_shell("Not found", nf, lang, from_app=from_app), 404, embed=embed)
        link = await store.get_link_by_code(code)
        if link is None or link.status != "active":
            nf = f'{_brand_header(f"/p/{code}", lang, from_app=from_app)}<h1>{not_found}</h1>'
            return _html(_page_shell("Not found", nf, lang, from_app=from_app), 404, embed=embed)
        owner = await store.get_user(link.owner_user_id)
        lang = _pick_lang(request, fallback=(owner.language if owner and owner.language else "en"))
        w = await store.get_wallet(link.wallet_id)
        verified = bool(w and w.status == "verified" and w.address_raw == link.recipient_address_raw)
        name = html.escape(owner.public_label if owner else "Merchant")
        ver_badge = (f'<span class="badge ok">{_ICO_CHECK} {html.escape(tr_in(lang, "✅ تأییدشده").lstrip("✅ "))}</span>'
                     if verified else "")
        seats_badge = ""
        sold_out = False
        if link.max_uses is not None:
            paid_cnt = await store.count_link_paid(link.id)
            rem = max(0, link.max_uses - paid_cnt)
            sold_out = rem == 0
            seats_cls = "er" if sold_out else ""
            seats_badge = f'<span class="badge {seats_cls}">{_ICO_SEAT} {paid_cnt} / {link.max_uses}</span>'
        err_msg = html.escape(request.query.get("err", ""))
        err_html = f'<div class="err">{err_msg}</div>' if err_msg else ""

        if sold_out:
            sold_txt = html.escape(tr_in(lang, "ظرفیت این لینک پرداخت تکمیل شده است."))
            body = (
                f'{_brand_header(f"/p/{link.code}", lang, from_app=from_app)}'
                f'<h1>{name}</h1><div class="pills">{ver_badge}{seats_badge}</div>'
                f'<p class="sub">{sold_txt}</p>'
            )
            return _html(_page_shell(f"Pay {name}", body, lang, from_app=from_app), embed=embed)

        if link.asset == "USDT_TRON":
            tg_url = f"https://t.me/{settings.bot_username}?start={link.code}" if settings.bot_username else ""
            tg_btn = (f'<a class="btn" href="{html.escape(tg_url)}">{html.escape(tr_in(lang, "ادامه در تلگرام"))}</a>'
                      if tg_url else "")
            tron_note = html.escape(tr_in(lang, "پرداخت USDT روی ترون فقط از طریق ربات تلگرام (با کیف پول تأییدشده) ممکن است."))
            body = (
                f'{_brand_header(f"/p/{link.code}", lang, from_app=from_app)}'
                f'<h1>{name}</h1><div class="pills">{ver_badge}{seats_badge}</div><p class="sub">{tron_note}</p>{tg_btn}'
            )
            return _html(_page_shell(f"Pay {name}", body, lang, from_app=from_app), embed=embed)

        price_block = ""
        amount_input = ""
        if link.usd_price_cents is not None:
            usd_str = html.escape(fmt_usd(Decimal(link.usd_price_cents) / 100))
            price_block = f'<div class="amt">{usd_str}</div><div class="usd">{html.escape(asset_label(link.asset))}</div>'
        elif link.fixed_amount_nano is not None:
            price_block = f'<div class="amt">{html.escape(format_amount(link.fixed_amount_nano, link.asset, symbol=True))}</div>'
        else:
            amount_input = (
                f'<div class="row"><div class="lbl">{html.escape(tr_in(lang, "مبلغ ({p0})", p0=asset_label(link.asset)))}</div>'
                f'<input name="amount" inputmode="decimal" required placeholder="1.5"></div>'
            )
        payer_input = (
            f'<div class="row"><div class="lbl">{html.escape(tr_in(lang, "نام یا ایمیل شما (اختیاری)"))}</div>'
            '<input name="payer" maxlength="64" placeholder="Alex"></div>'
        )
        promo_input = (
            f'<details class="promo"><summary>🏷 {html.escape(tr_in(lang, "کد تخفیف دارید؟"))}</summary>'
            '<div class="row"><input name="promo" maxlength="24" placeholder="SAVE20" '
            'style="direction:ltr;text-transform:uppercase"></div></details>'
        )
        tg_btn = ""
        if settings.bot_username:
            tg_url = f"https://t.me/{settings.bot_username}?start={link.code}"
            tg_btn = f'<a class="btn sec" href="{html.escape(tg_url)}">{html.escape(tr_in(lang, "پرداخت داخل تلگرام"))}</a>'

        q_extra = ("&from=app" if from_app else "") + ("&embed=1" if embed else "")
        body = (
            f'{_brand_header(f"/p/{link.code}", lang, from_app=from_app)}'
            f'<h1>{name}</h1><div class="pills">{ver_badge}{seats_badge}</div>'
            f'{price_block}{err_html}'
            f'<form method="post" action="/p/{html.escape(link.code)}/order?lang={lang}{q_extra}">'
            f'{amount_input}{payer_input}{promo_input}'
            f'<button class="btn" type="submit">{html.escape(tr_in(lang, "ادامه و دریافت آدرس پرداخت"))}</button>'
            f'</form>{tg_btn}'
        )
        return _html(_page_shell(f"Pay {name}", body, lang, from_app=from_app,
                                 announcements_html=await _web_anns(lang)), embed=embed)

    async def create_web_order(request: web.Request) -> web.Response:
        if not order_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        code = request.match_info.get("code", "")
        lang = _pick_lang(request)
        q_extra = (("&from=app" if request.query.get("from") == "app" else "")
                   + ("&embed=1" if request.query.get("embed") == "1" else ""))
        if not LINK_RE.match(code):
            return web.Response(status=404, text="Not found")
        link = await store.get_link_by_code(code)
        if link is None or link.status != "active":
            return web.Response(status=404, text="Link inactive")
        form = await request.post()
        payer_label = str(form.get("payer") or "").strip() or None
        promo_code = str(form.get("promo") or "").strip().upper() or None
        amount = 0
        if link.fixed_amount_nano is not None:
            amount = link.fixed_amount_nano
        elif link.usd_price_cents is None:
            raw_amt = str(form.get("amount") or "").strip()
            try:
                amount = parse_amount(raw_amt, get_asset(link.asset))
            except AmountError:
                raise web.HTTPFound(f"/p/{code}?lang={lang}{q_extra}&err={quote_plus('Invalid amount')}") from None
        try:
            it = await engine.create_guest_intent(link, amount, payer_label=payer_label, promo_code=promo_code)
        except PaymentError as exc:
            raise web.HTTPFound(f"/p/{code}?lang={lang}{q_extra}&err={quote_plus(str(exc)[:120])}") from None
        raise web.HTTPFound(f"/o/{it.tracking_code}?lang={lang}{q_extra}")

    # ------------------------------------------------------------------ Web Checkout & Mini App: live order page
    async def order_page(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        tracking = request.match_info.get("tracking", "")
        lang = _pick_lang(request)
        from_app = request.query.get("from") == "app"
        embed = request.query.get("embed") == "1"
        if not TRACKING_RE.match(tracking):
            nf = f'{_brand_header(f"/o/{tracking}", lang, from_app=from_app)}<h1>Order not found</h1>'
            return _html(_page_shell("Not found", nf, lang, from_app=from_app), 404, embed=embed)
        it = await store.get_intent_by_tracking(tracking)
        if it is None:
            nf = f'{_brand_header(f"/o/{tracking}", lang, from_app=from_app)}<h1>Order not found</h1>'
            return _html(_page_shell("Not found", nf, lang, from_app=from_app), 404, embed=embed)
        link = await store.get_link(it.link_id) if it.link_id is not None else None
        ret_url = link.return_url if link and link.return_url else ""
        addr = T.friendly(it.recipient_address_raw, bounceable=False)
        amt_plain = format_amount(it.amount_nano, it.asset, symbol=False)
        amt_str = format_amount(it.amount_nano, it.asset, symbol=True)
        links = engine.external_links(it)
        qr_payload = links.get("ton") or addr
        svg = qr_svg(qr_payload, scale=5, border=3)
        st_lbl = tr_in(lang, status_label(it.status))
        st_cls = _status_class(it.status)
        is_paid = it.status in ("confirmed", "overpaid")
        wallet_btns = ""
        tk_url = links.get("tonkeeper", "")
        ton_url = links.get("ton", "")
        if tk_url:
            eh = html.escape(tk_url)
            wallet_btns += (
                f'<a class="btn" href="{eh}" data-https="{eh}" onclick="return openWallet(this)" '
                f'target="_blank" rel="noopener">{_ICO_TON} Tonkeeper</a>'
            )
        if ton_url:
            # Never put raw ton:// directly into href (crashes Telegram WebView with ERR_UNKNOWN_URL_SCHEME).
            # Use universal HTTPS Tonhub/Tonkeeper fallback in href, and route ton:// only in standard browsers.
            safe_https = tk_url or ton_url.replace("ton://", "https://app.tonkeeper.com/", 1)
            mtw_https = ton_url.replace("ton://", "https://mytonwallet.app/", 1)
            wallet_btns += (
                f'<a class="btn sec" href="{html.escape(mtw_https)}" data-https="{html.escape(safe_https)}" '
                f'data-ton="{html.escape(ton_url)}" onclick="return openWallet(this)" '
                f'target="_blank" rel="noopener">{_ICO_WALLET} {html.escape(tr_in(lang, "باز کردن در کیف پول"))}</a>'
            )
        exp_url = T.explorer_url(it, settings)
        exp_html = (f'<a id="exp" class="btn sec" href="{html.escape(exp_url)}" target="_blank" rel="noopener">'
                    f'{_ICO_EXT} {html.escape(tr_in(lang, "مشاهده در اکسپلورر"))}</a>'
                    if exp_url else f'<a id="exp" class="btn sec" style="display:none" target="_blank" rel="noopener">'
                    f'{_ICO_EXT} Explorer</a>')
        ret_html = (f'<a id="ret" class="btn ok" style="display:{"flex" if is_paid else "none"}" '
                    f'href="{html.escape(ret_url)}">{_ICO_BACK} {html.escape(tr_in(lang, "بازگشت به فروشگاه"))}</a>'
                    if ret_url else "")
        rcpt_lbl = html.escape(tr_in(lang, "دانلود رسید (PNG)"))
        rcpt_html = (
            f'<button id="rcpt" type="button" class="btn ok" style="display:{"flex" if is_paid else "none"}" '
            f'onclick="dlReceipt()">🖼 {rcpt_lbl}</button>'
        )
        promo_pill = (f'<span class="badge ok">🏷 {html.escape(it.promo_code)}</span>' if it.promo_code else "")
        cp_lbl = html.escape(tr_in(lang, "کپی"))
        copied_lbl = tr_in(lang, "کپی شد ✓")
        paid_msg = html.escape(tr_in(lang, "✅ پرداخت شما روی بلاکچین تأیید شد!").lstrip("✅ "))
        note_txt = html.escape(tr_in(
            lang,
            "کد پیگیری را دقیقاً در فیلد Comment / Memo تراکنش وارد کنید. "
            "این صفحه به‌صورت خودکار وضعیت تأیید روی بلاکچین را بررسی می‌کند.",
        ))
        ttl_total = max(60, int(it.expires_at - it.created_at) if it.created_at else settings.intent_ttl_seconds)
        dot_html = "" if st_cls in ("ok", "er") else '<span class="dot"></span>'
        body = (
            f'{_brand_header(f"/o/{it.tracking_code}", lang, from_app=from_app)}'
            f'<div class="pills"><span id="st" class="badge {st_cls}">{dot_html}'
            f'<span id="stxt">{html.escape(st_lbl)}</span></span>{promo_pill}</div>'
            f'<div class="amt">{html.escape(amt_str)}</div>'
            f'<div id="trow" class="timer"><span>{_ICO_CLOCK} {html.escape(tr_in(lang, "زمان باقی‌مانده"))}</span><b id="cd">--:--</b></div>'
            f'<div id="tbar" class="bar"><i id="barf" style="width:100%"></i></div>'
            f'<div id="done" class="done-box" style="display:{"flex" if is_paid else "none"}">{_ICO_CHECK} {paid_msg}</div>'
            f'<div class="qr">{svg}</div>'
            f'<div class="row"><div class="lbl">{html.escape(tr_in(lang, "مبلغ دقیق"))}</div>'
            f'<div class="box"><span class="code" id="amt">{html.escape(amt_plain)}</span>'
            f'<button class="cp" onclick="cp(\'amt\',this)">{cp_lbl}</button></div></div>'
            f'<div class="row"><div class="lbl">{html.escape(tr_in(lang, "آدرس کیف پول"))}</div>'
            f'<div class="box"><span class="code" id="addr">{html.escape(addr)}</span>'
            f'<button class="cp" onclick="cp(\'addr\',this)">{cp_lbl}</button></div></div>'
            f'<div class="row"><div class="lbl">{html.escape(tr_in(lang, "کد پیگیری (Memo / Comment)"))}</div>'
            f'<div class="box"><span class="code" id="memo">{html.escape(it.comment)}</span>'
            f'<button class="cp" onclick="cp(\'memo\',this)">{cp_lbl}</button></div></div>'
            f'{rcpt_html}{ret_html}{wallet_btns}{exp_html}'
            f'<div class="note">{note_txt}</div>'
            '<script>'
            'function cp(id,b){var t=document.getElementById(id).textContent;'
            'if(navigator.clipboard)navigator.clipboard.writeText(t);haptic("tap");'
            f'showToast({json.dumps(copied_lbl)});b.textContent="✓";setTimeout(function(){{b.textContent='
            f'{json.dumps(cp_lbl)}}},1400)}}'
            f'var trk={json.dumps(it.tracking_code)},lng={json.dumps(lang)},expAt={int(it.expires_at)},ttl={ttl_total};'
            'function dlReceipt(){fetch("/api/o/"+encodeURIComponent(trk)+"/receipt.svg")'
            '.then(function(r){return r.text()}).then(function(svg){'
            'var img=new Image(),u=URL.createObjectURL(new Blob([svg],{type:"image/svg+xml;charset=utf-8"}));'
            'img.onload=function(){var c=document.createElement("canvas");'
            'c.width=(img.width||640)*2;c.height=(img.height||820)*2;'
            'var ctx=c.getContext("2d");ctx.scale(2,2);ctx.drawImage(img,0,0);URL.revokeObjectURL(u);'
            'var a=document.createElement("a");a.href=c.toDataURL("image/png");'
            'a.download="receipt-"+trk+".png";a.click();haptic("ok");};img.src=u;});}'
            'var fin={"confirmed":1,"overpaid":1,"underpaid":1,"failed":1,"bounced":1,"expired":1};'
            'function cls(s){return s=="confirmed"||s=="overpaid"?"ok":'
            '(s=="expired"||s=="failed"||s=="bounced"?"er":(s=="underpaid"||s=="manual_review"?"wn":""))}'
            'function tick(){var r=Math.max(0,expAt-Math.floor(Date.now()/1000));'
            'var m=Math.floor(r/60),s=r%60;var el=document.getElementById("cd");'
            'if(el)el.textContent=(m<10?"0":"")+m+":"+(s<10?"0":"")+s;'
            'var bf=document.getElementById("barf");if(bf)bf.style.width=Math.max(0,Math.min(100,Math.round(r/ttl*100)))+"%";'
            'if(r>0&&!window._done)setTimeout(tick,1000);}'
            'function poll(){fetch("/api/v1/public/orders/"+trk+"?lang="+encodeURIComponent(lng))'
            '.then(function(r){return r.json()}).then(function(d){'
            'if(!d||!d.status)return;var el=document.getElementById("st"),tx=document.getElementById("stxt");'
            'var c=cls(d.status);el.className="badge "+c;if(tx)tx.textContent=d.status_label||d.status;'
            'if(d.explorer_url){var x=document.getElementById("exp");if(x){x.href=d.explorer_url;x.style.display="flex";}}'
            'if(d.status=="confirmed"||d.status=="overpaid"){if(!window._done)tgpBurst();window._done=1;haptic("ok");'
            'var db=document.getElementById("done");if(db)db.style.display="flex";'
            'var rb=document.getElementById("ret");if(rb)rb.style.display="flex";'
            'var rc=document.getElementById("rcpt");if(rc)rc.style.display="flex";'
            'var tr=document.getElementById("trow"),tb=document.getElementById("tbar");'
            'if(tr)tr.style.display="none";if(tb)tb.style.display="none";}'
            'if(!fin[d.status])setTimeout(poll,4000);else window._done=1;}).catch(function(){setTimeout(poll,6000);})}'
            'var _origPoll=poll;poll=function(){if(window._done)return;if(document.hidden){window._pollPaused=1;return;}_origPoll();};'
            'document.addEventListener("visibilitychange",function(){if(!document.hidden&&window._pollPaused&&!window._done){window._pollPaused=0;poll();}});'
            f'window._done={1 if st_cls in ("ok", "er") else 0};'
            'if(!window._done){tick();setTimeout(poll,4000);}'
            'else{var tr=document.getElementById("trow"),tb=document.getElementById("tbar");'
            'if(tr)tr.style.display="none";if(tb)tb.style.display="none";}'
            '</script>'
        )
        return _html(_page_shell(f"Order {it.tracking_code}", body, lang, from_app=from_app,
                                 announcements_html=await _web_anns(lang)), embed=embed)

    # ------------------------------------------------------------------ Embeddable 1-line Checkout Script
    _checkout_js_cache: dict[str, PreparedAsset] = {}

    async def checkout_js(request: web.Request) -> web.Response:
        if not static_ip_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        base = _public_base(settings) or f"{request.scheme}://{request.host}"
        asset = _checkout_js_cache.get(base)
        if asset is None:
            if len(_checkout_js_cache) >= 32:
                _checkout_js_cache.clear()
            js = (
                "(function(){"
                f"var BASE={json.dumps(base)};"
                "function openModal(code,lang){"
                "var ov=document.createElement('div');"
                "ov.style.cssText='position:fixed;inset:0;background:rgba(4,16,34,.68);backdrop-filter:blur(6px);z-index:999999;"
                "display:flex;align-items:center;justify-content:center;padding:14px';"
                "var box=document.createElement('div');"
                "box.style.cssText='position:relative;width:100%;max-width:460px;height:min(720px,92vh);"
                "border-radius:22px;overflow:hidden;background:#0b1120;box-shadow:0 24px 60px rgba(0,0,0,.45)';"
                "var cls=document.createElement('button');"
                "cls.textContent='×';cls.setAttribute('aria-label','Close');"
                "cls.style.cssText='position:absolute;top:10px;right:12px;z-index:2;border:0;"
                "background:rgba(0,0,0,.45);color:#fff;width:32px;height:32px;border-radius:50%;font-size:20px;cursor:pointer';"
                "cls.onclick=function(){ov.remove()};"
                "var ifr=document.createElement('iframe');"
                "ifr.src=BASE+'/p/'+encodeURIComponent(code)+'?embed=1'+(lang?'&lang='+encodeURIComponent(lang):'');"
                "ifr.setAttribute('allow','clipboard-write');"
                "ifr.style.cssText='width:100%;height:100%;border:0';"
                "ov.onclick=function(e){if(e.target===ov)ov.remove()};"
                "box.appendChild(cls);box.appendChild(ifr);ov.appendChild(box);document.body.appendChild(ov);}"
                "window.TonGramPay={open:openModal};"
                "document.addEventListener('click',function(e){"
                "var el=e.target&&e.target.closest?e.target.closest('[data-tgp-link]'):null;"
                "if(!el)return;e.preventDefault();openModal(el.getAttribute('data-tgp-link'),el.getAttribute('data-tgp-lang')||'');});"
                "})();"
            )
            asset = prepare_asset(
                js,
                content_type="application/javascript",
                charset="utf-8",
                headers={
                    "Cache-Control": "public, max-age=86400, stale-while-revalidate=86400",
                    "X-Content-Type-Options": "nosniff",
                    "Cross-Origin-Resource-Policy": "cross-origin",
                },
            )
            _checkout_js_cache[base] = asset
        return serve_prepared(request, asset)

    # ------------------------------------------------------------------ Public Order Status API
    async def public_order_status(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.json_response({"error": "rate_limited"}, status=429)
        tracking = request.match_info.get("tracking", "")
        if not TRACKING_RE.match(tracking):
            return web.json_response({"error": "not_found"}, status=404)
        it = await store.get_intent_by_tracking(tracking)
        if it is None:
            return web.json_response({"error": "not_found"}, status=404)
        lang = _pick_lang(request)
        ret_url = None
        if it.status in ("confirmed", "overpaid") and it.link_id is not None:
            lk = await store.get_link(it.link_id)
            ret_url = lk.return_url if lk else None
        return web.json_response({
            "tracking_code": it.tracking_code,
            "status": it.status,
            "status_label": tr_in(lang, status_label(it.status)),
            "asset": it.asset,
            "amount_units": it.amount_nano,
            "amount": format_amount(it.amount_nano, it.asset),
            "received_units": it.received_nano,
            "received": format_amount(it.received_nano, it.asset) if it.received_nano is not None else None,
            "expires_at": int(it.expires_at),
            "tx_hash": it.matched_tx_hash,
            "explorer_url": T.explorer_url(it, settings),
            "return_url": ret_url,
        })

    # ------------------------------------------------------------------ Merchant REST API (/api/v1/*)
    async def api_me(request: web.Request) -> web.Response:
        user = await _auth_merchant(request)
        if user is None:
            return web.json_response({"error": "unauthorized"}, status=401)
        ws = await store.list_wallets(user.telegram_id)
        return web.json_response({
            "telegram_id": user.telegram_id,
            "display_name": user.display_name,
            "wallets": [{"id": w.id, "chain": w.chain, "address": w.address_friendly,
                         "status": w.status, "is_default": w.is_default} for w in ws],
        })

    async def api_list_links(request: web.Request) -> web.Response:
        user = await _auth_merchant(request)
        if user is None:
            return web.json_response({"error": "unauthorized"}, status=401)
        base = _public_base(settings)
        ls = await store.list_links(user.telegram_id)
        return web.json_response({"links": [{
            "id": x.id,
            "code": x.code,
            "asset": x.asset,
            "status": x.status,
            "fixed_amount_units": x.fixed_amount_nano,
            "usd_price_cents": x.usd_price_cents,
            "webhook_url": x.webhook_url,
            "return_url": x.return_url,
            "max_uses": x.max_uses,
            "telegram_url": f"https://t.me/{settings.bot_username}?start={x.code}" if settings.bot_username else None,
            "web_url": f"{base}/p/{x.code}" if base else None,
        } for x in ls]})

    async def api_create_link(request: web.Request) -> web.Response:
        user = await _auth_merchant(request)
        if user is None:
            return web.json_response({"error": "unauthorized"}, status=401)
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
        elif body.get("amount") is not None:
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
        wh_url: str | None = None
        wh_secret: str | None = None
        wh_secret_enc: bytes | None = None
        code = new_link_code()
        if body.get("webhook_url"):
            try:
                wh_url = validate_webhook_url(str(body["webhook_url"]))
            except WebhookUrlError as exc:
                return web.json_response({"error": "invalid_webhook_url", "detail": str(exc)}, status=400)
            wh_secret = generate_webhook_secret()
            wh_secret_enc = box.encrypt(wh_secret, webhook_secret_context(code))
        link: PaymentLink | None = None
        for _ in range(5):
            try:
                link = await store.create_link(PaymentLink(
                    0, code, user.telegram_id, w.id, w.address_raw,
                    str(body.get("title") or "")[:64] or None, amount, asset=asset_code,
                    usd_price_cents=usd_cents, webhook_url=wh_url, webhook_secret_enc=wh_secret_enc,
                    return_url=ret_url, max_uses=max_uses))
                break
            except DuplicateError:
                code = new_link_code()
                if wh_secret is not None:
                    wh_secret_enc = box.encrypt(wh_secret, webhook_secret_context(code))
        if link is None:
            return web.json_response({"error": "could_not_create_link"}, status=500)
        if await store.get_cursor(w.address_raw) is None:
            await store.save_cursor(Cursor(w.address_raw, 0, None, min_utime=int(time.time()) - 60))
        await store.audit(user.telegram_id, "api.link.create", "link", str(link.id), {"asset": asset_code})
        base = _public_base(settings)
        resp: dict[str, Any] = {
            "id": link.id,
            "code": link.code,
            "asset": link.asset,
            "fixed_amount_units": link.fixed_amount_nano,
            "usd_price_cents": link.usd_price_cents,
            "telegram_url": f"https://t.me/{settings.bot_username}?start={link.code}" if settings.bot_username else None,
            "web_url": f"{base}/p/{link.code}" if base else None,
            "webhook_url": link.webhook_url,
            "return_url": link.return_url,
            "max_uses": link.max_uses,
        }
        if wh_secret is not None:
            resp["webhook_secret"] = wh_secret
        return web.json_response(resp, status=201)

    async def api_create_order(request: web.Request) -> web.Response:
        user = await _auth_merchant(request)
        if user is None:
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            body = await request.json()
        except ValueError:
            return web.json_response({"error": "invalid_json"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid_json"}, status=400)
        code = str(body.get("link_code") or "").strip()
        link = await store.get_link_by_code(code) if LINK_RE.match(code) else None
        if link is None or link.owner_user_id != user.telegram_id or link.status != "active":
            return web.json_response({"error": "link_not_found"}, status=404)
        amount = 0
        if link.fixed_amount_nano is not None:
            amount = link.fixed_amount_nano
        elif link.usd_price_cents is None:
            try:
                amount = parse_amount(str(body.get("amount") or ""), get_asset(link.asset))
            except AmountError:
                return web.json_response({"error": "invalid_amount"}, status=400)
        try:
            it = await engine.create_guest_intent(
                link, amount,
                payer_label=str(body.get("payer_label") or "") or None,
                promo_code=str(body.get("promo_code") or "") or None,
            )
        except PaymentError as exc:
            return web.json_response({"error": "payment_error", "detail": str(exc)}, status=400)
        base = _public_base(settings)
        return web.json_response({
            "intent_id": it.id,
            "tracking_code": it.tracking_code,
            "status": it.status,
            "asset": it.asset,
            "network": it.network,
            "amount_units": it.amount_nano,
            "amount": format_amount(it.amount_nano, it.asset),
            "promo_code": it.promo_code,
            "recipient_address": T.friendly(it.recipient_address_raw, bounceable=False),
            "comment": it.comment,
            "expires_at": int(it.expires_at),
            "checkout_url": f"{base}/o/{it.tracking_code}" if base else None,
            "deep_links": engine.external_links(it),
        }, status=201)

    async def api_get_order(request: web.Request) -> web.Response:
        user = await _auth_merchant(request)
        if user is None:
            return web.json_response({"error": "unauthorized"}, status=401)
        tracking = request.match_info.get("tracking", "")
        it = await store.get_intent_by_tracking(tracking) if TRACKING_RE.match(tracking) else None
        if it is None or it.recipient_user_id != user.telegram_id:
            return web.json_response({"error": "not_found"}, status=404)
        return web.json_response({
            "intent_id": it.id,
            "tracking_code": it.tracking_code,
            "status": it.status,
            "asset": it.asset,
            "network": it.network,
            "amount_units": it.amount_nano,
            "amount": format_amount(it.amount_nano, it.asset),
            "received_units": it.received_nano,
            "received": format_amount(it.received_nano, it.asset) if it.received_nano is not None else None,
            "usd_rate": it.usd_rate,
            "promo_code": it.promo_code,
            "tx_hash": it.matched_tx_hash,
            "sender_address": it.sender_address_raw,
            "payer_identity": it.payer_identity,
            "payer_name": it.payer_name_snapshot,
            "expires_at": int(it.expires_at),
            "confirmed_at": int(it.confirmed_at) if it.confirmed_at else None,
            "explorer_url": T.explorer_url(it, settings),
        })

    # ------------------------------------------------------------------ Phase 2: Receipt SVG & Public Donate Page
    async def order_receipt_svg(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        tracking = request.match_info.get("tracking", "")
        if not TRACKING_RE.match(tracking):
            return web.Response(status=404, text="Not found")
        it = await store.get_intent_by_tracking(tracking)
        if it is None:
            return web.Response(status=404, text="Not found")
        base = _public_base(settings)
        verify_url = f"{base}/o/{it.tracking_code}" if base else None
        svg = render_receipt_svg(it, verify_url=verify_url, explorer_url=T.explorer_url(it, settings))
        return web.Response(
            text=svg,
            content_type="image/svg+xml",
            charset="utf-8",
            headers={
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                "Cache-Control": "no-store",
            },
        )

    async def donate_page(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        slug = (request.match_info.get("slug", "") or "").strip().lower()
        lang = _pick_lang(request)
        from_app = request.query.get("from") == "app"
        not_found = html.escape(tr_in(lang, "صفحهٔ دونیت مورد نظر یافت نشد."))
        if not _DONATE_SLUG_RE.match(slug):
            nf = f'{_brand_header(f"/d/{slug}", lang, from_app=from_app)}<h1>{not_found}</h1>'
            return _html(_page_shell("Not found", nf, lang, from_app=from_app), 404)
        creator = await store.get_user_by_donate_slug(slug)
        if creator is None or creator.status == "blocked":
            nf = f'{_brand_header(f"/d/{slug}", lang, from_app=from_app)}<h1>{not_found}</h1>'
            return _html(_page_shell("Not found", nf, lang, from_app=from_app), 404)
        lang = _pick_lang(request, fallback=(creator.language or "en"))
        ws = [w for w in await store.list_wallets(creator.telegram_id) if w.status == "verified"]
        avail_assets: list[str] = []
        for a in ("TON", "USDT_TON", "TRX"):
            if a in settings.enabled_assets and any(a in NETWORK_ASSETS[w.chain] for w in ws):
                avail_assets.append(a)
        name = html.escape(creator.public_label)
        if not avail_assets:
            no_w = html.escape(tr_in(lang, "گیرنده هنوز کیف پول تأییدشده ندارد."))
            body = f'{_brand_header(f"/d/{slug}", lang, from_app=from_app)}<h1>{name}</h1><p class="sub">{no_w}</p>'
            return _html(_page_shell(f"Support {name}", body, lang, from_app=from_app))
        bio_html = f'<p class="sub">{html.escape(creator.donate_bio)}</p>' if creator.donate_bio else ""
        err_msg = html.escape(request.query.get("err", ""))
        err_html = f'<div class="err">{err_msg}</div>' if err_msg else ""
        ver_lbl = html.escape(tr_in(lang, "✅ تأییدشده").lstrip("✅ "))
        asset_opts = "".join(
            f'<option value="{a}">{html.escape(asset_label(a))}</option>' for a in avail_assets
        )
        tg_btn = ""
        if settings.bot_username:
            tg_url = f"https://t.me/{settings.bot_username}?start=d_{slug}"
            tg_btn = f'<a class="btn sec" href="{html.escape(tg_url)}">{html.escape(tr_in(lang, "حمایت داخل تلگرام"))}</a>'
        q_extra = "&from=app" if from_app else ""
        body = (
            f'{_brand_header(f"/d/{slug}", lang, from_app=from_app)}'
            f'<h1>🎁 {name}</h1>'
            f'<div class="pills"><span class="badge ok">{_ICO_CHECK} {ver_lbl}</span></div>'
            f'{bio_html}{err_html}'
            f'<form method="post" action="/d/{html.escape(slug)}/order?lang={lang}{q_extra}">'
            f'<div class="lbl">{html.escape(tr_in(lang, "مبلغ حمایت (دلار USD)"))}</div>'
            '<div class="presets">'
            '<button type="button" class="pset" onclick="pickUsd(2,this)">$2</button>'
            '<button type="button" class="pset on" onclick="pickUsd(5,this)">$5</button>'
            '<button type="button" class="pset" onclick="pickUsd(10,this)">$10</button>'
            '<button type="button" class="pset" onclick="pickUsd(25,this)">$25</button>'
            '</div>'
            '<div class="row"><input id="d-usd" name="usd" inputmode="decimal" value="5" required></div>'
            f'<div class="row"><div class="lbl">{html.escape(tr_in(lang, "ارز پرداختی"))}</div>'
            f'<select name="asset">{asset_opts}</select></div>'
            f'<div class="row"><div class="lbl">{html.escape(tr_in(lang, "نام یا پیام کوتاه شما (اختیاری)"))}</div>'
            '<input name="payer" maxlength="64" placeholder="Alex"></div>'
            f'<button class="btn" type="submit">{html.escape(tr_in(lang, "ادامه و حمایت مستقیم"))}</button>'
            f'</form>{tg_btn}'
            '<script>function pickUsd(v,b){document.getElementById("d-usd").value=String(v);'
            'document.querySelectorAll(".pset").forEach(function(x){x.classList.toggle("on",x===b)});'
            'haptic("tap");}</script>'
        )
        return _html(_page_shell(f"Support {name}", body, lang, from_app=from_app,
                                 announcements_html=await _web_anns(lang)))

    async def create_donate_order(request: web.Request) -> web.Response:
        if not order_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        slug = (request.match_info.get("slug", "") or "").strip().lower()
        lang = _pick_lang(request)
        q_extra = "&from=app" if request.query.get("from") == "app" else ""
        if not _DONATE_SLUG_RE.match(slug):
            return web.Response(status=404, text="Not found")
        creator = await store.get_user_by_donate_slug(slug)
        if creator is None or creator.status == "blocked":
            return web.Response(status=404, text="Not found")
        form = await request.post()
        asset_code = str(form.get("asset") or "TON").strip().upper()
        payer_label = str(form.get("payer") or "").strip() or None
        raw_usd = str(form.get("usd") or "").strip()
        try:
            usd_dec = Decimal(raw_usd)
            usd_cents = int((usd_dec * 100).to_integral_value())
        except Exception:  # noqa: BLE001
            raise web.HTTPFound(f"/d/{slug}?lang={lang}{q_extra}&err={quote_plus('Invalid amount')}") from None
        if not 50 <= usd_cents <= 100_000_000:
            raise web.HTTPFound(f"/d/{slug}?lang={lang}{q_extra}&err={quote_plus('Amount out of range')}") from None
        ws = [w for w in await store.list_wallets(creator.telegram_id)
              if w.status == "verified" and asset_code in NETWORK_ASSETS[w.chain]]
        w = next((x for x in ws if x.is_default), None) or (ws[0] if ws else None)
        if w is None:
            raise web.HTTPFound(f"/d/{slug}?lang={lang}{q_extra}&err={quote_plus('Wallet unavailable')}") from None
        try:
            it = await engine.create_direct_intent(
                creator, w, asset_code, 0,
                payer_label=payer_label or "Supporter", usd_price_cents=usd_cents, actor="donate",
            )
        except PaymentError as exc:
            raise web.HTTPFound(f"/d/{slug}?lang={lang}{q_extra}&err={quote_plus(str(exc)[:120])}") from None
        if await store.get_cursor(w.address_raw) is None:
            await store.save_cursor(Cursor(w.address_raw, 0, None, min_utime=int(time.time()) - 60))
        raise web.HTTPFound(f"/o/{it.tracking_code}?lang={lang}{q_extra}")

    async def _resolve_quick_payload(payload: str) -> tuple[str, Any, Any, str, int] | None:
        parsed = verify_quick_payload(payload, settings.master_key, settings.old_master_keys.values())
        if parsed is None:
            return None
        qkind, wid, asset_code, val = parsed
        if asset_code not in settings.enabled_assets:
            return None
        w = await store.get_wallet(wid)
        if w is None or w.status != "verified" or asset_code not in NETWORK_ASSETS[w.chain]:
            return None
        owner = await store.get_user(w.user_id)
        if owner is None or owner.status == "blocked":
            return None
        if qkind in ("qd", "qdd"):
            if not 50 <= val <= 100_000_000:
                return None
        else:
            lo, hi = engine.amount_limits(asset_code)
            if not lo <= val <= hi:
                return None
        return qkind, owner, w, asset_code, val

    async def quick_pay_page(request: web.Request) -> web.Response:
        if not ip_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        payload = (request.match_info.get("payload", "") or "").strip()
        lang = _pick_lang(request)
        from_app = request.query.get("from") == "app"
        resolved = await _resolve_quick_payload(payload)
        if resolved is None:
            not_found = html.escape(tr_in(lang, "این لینک پرداخت نامعتبر است یا دیگر وجود ندارد."))
            nf = f'{_brand_header(f"/q/{html.escape(payload)}", lang, from_app=from_app)}<h1>{not_found}</h1>'
            return _html(_page_shell("Not found", nf, lang, from_app=from_app), 404)
        qkind, owner, _w, asset_code, val = resolved
        lang = _pick_lang(request, fallback=(owner.language or "en"))
        is_donate = qkind in ("qdi", "qdd")
        name = html.escape(owner.public_label)
        ver_lbl = html.escape(tr_in(lang, "✅ تأییدشده").lstrip("✅ "))
        if qkind in ("qd", "qdd"):
            usd_str = html.escape(fmt_usd(Decimal(val) / 100))
            price_block = f'<div class="amt">{usd_str}</div><div class="usd">{html.escape(asset_label(asset_code))}</div>'
        else:
            price_block = f'<div class="amt">{html.escape(format_amount(val, asset_code, symbol=True))}</div>'
        bio_html = f'<p class="sub">{html.escape(owner.donate_bio)}</p>' if (is_donate and owner.donate_bio) else ""
        err_msg = html.escape(request.query.get("err", ""))
        err_html = f'<div class="err">{err_msg}</div>' if err_msg else ""
        payer_lbl = tr_in(lang, "نام یا پیام کوتاه شما (اختیاری)") if is_donate else tr_in(lang, "نام یا ایمیل شما (اختیاری)")
        cta_lbl = tr_in(lang, "ادامه و حمایت مستقیم") if is_donate else tr_in(lang, "ادامه و دریافت آدرس پرداخت")
        tg_btn = ""
        if settings.bot_username:
            tg_url = f"https://t.me/{settings.bot_username}?start={payload}"
            tg_txt = tr_in(lang, "حمایت داخل تلگرام") if is_donate else tr_in(lang, "پرداخت داخل تلگرام")
            tg_btn = f'<a class="btn sec" href="{html.escape(tg_url)}">{html.escape(tg_txt)}</a>'
        q_extra = "&from=app" if from_app else ""
        heading = f"🎁 {name}" if is_donate else name
        body = (
            f'{_brand_header(f"/q/{html.escape(payload)}", lang, from_app=from_app)}'
            f'<h1>{heading}</h1>'
            f'<div class="pills"><span class="badge ok">{_ICO_CHECK} {ver_lbl}</span></div>'
            f'{bio_html}{price_block}{err_html}'
            f'<form method="post" action="/q/{html.escape(payload)}/order?lang={lang}{q_extra}">'
            f'<div class="row"><div class="lbl">{html.escape(payer_lbl)}</div>'
            '<input name="payer" maxlength="64" placeholder="Alex"></div>'
            f'<button class="btn" type="submit">{html.escape(cta_lbl)}</button>'
            f'</form>{tg_btn}'
        )
        title_prefix = "Support" if is_donate else "Pay"
        return _html(_page_shell(f"{title_prefix} {name}", body, lang, from_app=from_app,
                                 announcements_html=await _web_anns(lang)))

    async def create_quick_pay_order(request: web.Request) -> web.Response:
        if not order_limiter.allow(_client_ip(request)):
            return web.Response(status=429, text="Too many requests")
        payload = (request.match_info.get("payload", "") or "").strip()
        lang = _pick_lang(request)
        q_extra = "&from=app" if request.query.get("from") == "app" else ""
        resolved = await _resolve_quick_payload(payload)
        if resolved is None:
            return web.Response(status=404, text="Not found")
        qkind, owner, w, asset_code, val = resolved
        is_donate = qkind in ("qdi", "qdd")
        form = await request.post()
        payer_label = str(form.get("payer") or "").strip() or ("Supporter" if is_donate else "Web Payer")
        try:
            if qkind in ("qd", "qdd"):
                it = await engine.create_direct_intent(
                    owner, w, asset_code, 0,
                    payer_label=payer_label, usd_price_cents=val,
                    actor="donate" if is_donate else "inline",
                )
            else:
                it = await engine.create_direct_intent(
                    owner, w, asset_code, val,
                    payer_label=payer_label,
                    actor="donate" if is_donate else "inline",
                )
        except PaymentError as exc:
            raise web.HTTPFound(f"/q/{payload}?lang={lang}{q_extra}&err={quote_plus(str(exc)[:120])}") from None
        if await store.get_cursor(w.address_raw) is None:
            await store.save_cursor(Cursor(w.address_raw, 0, None, min_utime=int(time.time()) - 60))
        raise web.HTTPFound(f"/o/{it.tracking_code}?lang={lang}{q_extra}")

    existing_paths = {getattr(r, "canonical", "") for r in app.router.resources()}
    if "/health" not in existing_paths:
        app.router.add_get("/health", health_endpoint)
    if "/healthz" not in existing_paths:
        app.router.add_get("/healthz", health_endpoint)
    app.router.add_get("/p/{code}", link_page)
    app.router.add_post("/p/{code}/order", create_web_order)
    app.router.add_get("/q/{payload}", quick_pay_page)
    app.router.add_post("/q/{payload}/order", create_quick_pay_order)
    app.router.add_get("/o/{tracking}", order_page)
    app.router.add_get("/api/o/{tracking}/receipt.svg", order_receipt_svg)
    app.router.add_get("/d/{slug}", donate_page)
    app.router.add_post("/d/{slug}/order", create_donate_order)
    app.router.add_get("/checkout.js", checkout_js)
    app.router.add_get("/api/v1/public/orders/{tracking}", public_order_status)
    app.router.add_get("/api/v1/me", api_me)
    app.router.add_get("/api/v1/links", api_list_links)
    app.router.add_post("/api/v1/links", api_create_link)
    app.router.add_post("/api/v1/orders", api_create_order)
    app.router.add_get("/api/v1/orders/{tracking}", api_get_order)
    attach_miniapp(app, store=store, engine=engine, settings=settings, generate_api_key_fn=generate_api_key,
                   box=box, balances=balances, swap=swap, api=api, micropay=micropay, stocks=stocks,
                   on_settings_changed=on_settings_changed)
