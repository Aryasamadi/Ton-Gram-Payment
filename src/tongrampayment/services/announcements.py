"""Announcements & promotions management (shared between Mini App, Web Checkout, and Admin Panel).

Stored under the ``announcements`` key in the store settings table so changes from the Mini App
admin panel are immediately reflected across the Mini App and all public web checkout pages with
zero extra database migrations.
"""
from __future__ import annotations

import html
import ipaddress
import secrets
import time
from typing import Any
from urllib.parse import urlparse

from ..i18n import LANGS
from ..store.base import Store

SETTING_KEY = "announcements"
MAX_ANNOUNCEMENTS = 30
VALID_KINDS = frozenset({"banner", "card", "popup", "ticker"})
VALID_PLACEMENTS = frozenset({"app", "web", "both"})
VALID_STYLES = frozenset({"info", "promo", "warn", "success"})
VALID_LANGS = frozenset({"all", *LANGS})


def is_safe_https_url(url: str | None) -> bool:
    """Allow only clean public ``https://`` URLs (blocks javascript:, data:, loopback, and credentials)."""
    if not url:
        return False
    raw = url.strip()
    if len(raw) > 300 or any(ord(c) < 32 for c in raw):
        return False
    try:
        p = urlparse(raw)
    except ValueError:
        return False
    if p.scheme != "https" or not p.hostname or p.username or p.password:
        return False
    host = p.hostname.lower().strip(".")
    if host in ("localhost", "ip6-localhost") or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    except ValueError:
        if "." not in host:
            return False
    return True


def _clean_text(v: Any, max_len: int) -> str:
    s = str(v or "").strip()
    # Strip ASCII control characters except newline/tab
    s = "".join(ch for ch in s if ch in ("\n", "\t") or ord(ch) >= 32)
    return s[:max_len]


def _opt_ts(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        raise ValueError("invalid timestamp") from None
    if n <= 0:
        return None
    return n


def validate_announcement(payload: dict[str, Any], *, actor: int,
                          existing: dict[str, Any] | None = None,
                          now: float | None = None) -> dict[str, Any]:
    """Validate and normalize an announcement payload."""
    if not isinstance(payload, dict):
        raise ValueError("invalid payload")
    title = _clean_text(payload.get("title"), 120)
    body = _clean_text(payload.get("body"), 600)
    if not title and not body:
        raise ValueError("title or body is required")
    kind = str(payload.get("kind") or "banner").strip().lower()
    if kind not in VALID_KINDS:
        raise ValueError("invalid kind")
    placement = str(payload.get("placement") or "both").strip().lower()
    if placement not in VALID_PLACEMENTS:
        raise ValueError("invalid placement")
    style = str(payload.get("style") or "info").strip().lower()
    if style not in VALID_STYLES:
        raise ValueError("invalid style")
    lang = str(payload.get("lang") or "all").strip().lower()
    if lang not in VALID_LANGS:
        raise ValueError("invalid language")

    cta_text = _clean_text(payload.get("cta_text"), 48)
    cta_url = _clean_text(payload.get("cta_url"), 300)
    if cta_url and not is_safe_https_url(cta_url):
        raise ValueError("cta_url must be a valid public https:// URL")
    if cta_text and not cta_url:
        cta_text = ""

    image_url = _clean_text(payload.get("image_url"), 300)
    if image_url and not is_safe_https_url(image_url):
        raise ValueError("image_url must be a valid public https:// URL")

    starts_at = _opt_ts(payload.get("starts_at"))
    ends_at = _opt_ts(payload.get("ends_at"))
    if starts_at and ends_at and ends_at <= starts_at:
        raise ValueError("ends_at must be after starts_at")

    ts = int(time.time() if now is None else now)
    ann_id = str(existing["id"]) if existing and existing.get("id") else f"ann_{secrets.token_hex(5)}"
    return {
        "id": ann_id,
        "kind": kind,
        "placement": placement,
        "style": style,
        "title": title,
        "body": body,
        "cta_text": cta_text,
        "cta_url": cta_url,
        "image_url": image_url,
        "lang": lang,
        "active": bool(payload.get("active", True)),
        "pinned": bool(payload.get("pinned", False)),
        "starts_at": starts_at,
        "ends_at": ends_at,
        "created_at": int(existing["created_at"]) if existing and existing.get("created_at") else ts,
        "updated_at": ts,
        "created_by": int(existing["created_by"]) if existing and existing.get("created_by") else actor,
    }


_ANN_CACHE_TTL = 15.0
_ann_cache: dict[int, tuple[float, list[dict[str, Any]]]] = {}


def clear_announcements_cache(store: Store | None = None) -> None:
    if store is None:
        _ann_cache.clear()
    else:
        _ann_cache.pop(id(store), None)


async def list_announcements(store: Store) -> list[dict[str, Any]]:
    now_m = time.monotonic()
    key = id(store)
    hit = _ann_cache.get(key)
    if hit is not None and now_m - hit[0] < _ANN_CACHE_TTL:
        return hit[1]
    raw = await store.get_setting(SETTING_KEY)
    if not isinstance(raw, list):
        out: list[dict[str, Any]] = []
    else:
        out = [x for x in raw if isinstance(x, dict) and x.get("id")]
        out.sort(key=lambda x: (1 if x.get("pinned") else 0, int(x.get("created_at") or 0)), reverse=True)
    if len(_ann_cache) >= 64:
        _ann_cache.clear()
    _ann_cache[key] = (now_m, out)
    return out


async def save_announcements(store: Store, items: list[dict[str, Any]], actor: int) -> None:
    trimmed = items[:MAX_ANNOUNCEMENTS]
    await store.set_setting(SETTING_KEY, trimmed, actor)
    _ann_cache.pop(id(store), None)


async def active_announcements(store: Store, *, placement: str = "app", lang: str = "all",
                               now: float | None = None) -> list[dict[str, Any]]:
    """Return currently active announcements filtered by placement and language."""
    items = await list_announcements(store)
    ts = time.time() if now is None else now
    out: list[dict[str, Any]] = []
    for a in items:
        if not a.get("active", True):
            continue
        pl = str(a.get("placement") or "both")
        if pl != "both" and pl != placement:
            continue
        al = str(a.get("lang") or "all")
        if al != "all" and lang != "all" and al != lang:
            continue
        sa = a.get("starts_at")
        ea = a.get("ends_at")
        if sa and ts < float(sa):
            continue
        if ea and ts > float(ea):
            continue
        out.append(a)
        if len(out) >= 10:
            break
    return out


def render_web_announcements_html(items: list[dict[str, Any]]) -> str:
    """Render active announcements safely for public web checkout pages (/p/, /q/, /d/, /o/)."""
    if not items:
        return ""
    blocks: list[str] = []
    for a in items[:4]:
        aid = html.escape(str(a.get("id", "")))
        kind = str(a.get("kind", "banner"))
        style = str(a.get("style", "info"))
        if style not in VALID_STYLES:
            style = "info"
        title = html.escape(str(a.get("title", "")))
        body = html.escape(str(a.get("body", "")))
        cta_text = html.escape(str(a.get("cta_text", "")))
        cta_url = str(a.get("cta_url", ""))
        cta_html = ""
        if cta_text and is_safe_https_url(cta_url):
            cta_html = (
                f'<a class="ann-cta" href="{html.escape(cta_url)}" '
                f'target="_blank" rel="noopener noreferrer">{cta_text}</a>'
            )
        close_btn = (
            f'<button type="button" class="ann-x" data-ann-close="{aid}" '
            f'aria-label="Dismiss">&times;</button>'
        )
        if kind == "ticker":
            txt = f"{title} — {body}" if (title and body) else (title or body)
            blocks.append(
                f'<div class="ann ann-ticker ann-{style}" data-ann-id="{aid}">'
                f'<div class="ann-tick-in"><span>{txt}</span>{cta_html}</div>{close_btn}</div>'
            )
        else:
            img_url = str(a.get("image_url", ""))
            img_html = (
                f'<img class="ann-img" src="{html.escape(img_url)}" alt="" loading="lazy">'
                if kind == "card" and is_safe_https_url(img_url) else ""
            )
            blocks.append(
                f'<div class="ann ann-{html.escape(kind)} ann-{style}" data-ann-id="{aid}">'
                f'{img_html}<div class="ann-cnt">'
                f'{"<b>" + title + "</b>" if title else ""}'
                f'{"<p>" + body + "</p>" if body else ""}'
                f'{cta_html}</div>{close_btn}</div>'
            )
    return '<div class="ann-stack" id="ann-stack">' + "".join(blocks) + "</div>"
