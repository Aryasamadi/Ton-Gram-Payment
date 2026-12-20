"""Admin Panel REST API for the Telegram Mini App (/api/app/admin/*) & public announcements endpoint.

Security model:
- Every ``/api/app/admin/*`` route requires a cryptographically verified Telegram WebApp ``initData``
  whose Telegram user ID is in ``settings.admin_ids``. Non-admins always receive HTTP 403.
- Dedicated stricter rate limiter protects admin routes against abuse.
- Every state-changing admin action writes an audit entry to ``store.audit`` so bot-side and
  Mini App admin trails stay unified and fully traceable.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable

from aiohttp import web

from .assets import format_amount
from .bot import texts as T
from .config import Settings
from .i18n import get_lang, norm, set_lang, tr_in
from .payments.engine import PaymentEngine
from .payments.states import PaymentStatus as S, label as status_label
from .security.ratelimit import RateLimiter
from .services.announcements import (
    MAX_ANNOUNCEMENTS,
    active_announcements,
    is_safe_https_url,
    list_announcements,
    save_announcements,
    validate_announcement,
)
from .store.base import Store
from .store.models import Intent, User
from .telegram.client import BotApi, TelegramError

log = logging.getLogger(__name__)

_PAY_GROUP_STATUSES: dict[str, list[str] | None] = {
    "all": None,
    "open": ["created", "awaiting_payment", "submitted", "pending_verification"],
    "review": ["manual_review"],
    "done": ["confirmed", "overpaid"],
    "bad": ["underpaid", "duplicate", "bounced", "expired", "failed"],
    "anon": ["anonymous"],
}
_CHANNEL_ID_RE = re.compile(r"^-100\d{5,15}$")
_CHANNEL_USER_RE = re.compile(r"^@?[A-Za-z][A-Za-z0-9_]{4,31}$")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(v: Any) -> str:
    s = "" if v is None else str(v)
    if s and s[0] in _CSV_FORMULA_PREFIXES:
        return "'" + s
    return s


def _ser_user(u: User) -> dict[str, Any]:
    return {
        "telegram_id": u.telegram_id,
        "username": u.username,
        "display_name": u.display_name or u.tg_name,
        "first_name": u.first_name,
        "last_name": u.last_name,
        "status": u.status,
        "language": u.language,
        "bot_blocked": bool(u.bot_blocked),
        "donate_slug": u.donate_slug,
        "created_at": int(u.created_at),
    }


def _ser_intent(it: Intent, lang: str, settings: Settings) -> dict[str, Any]:
    return {
        "id": it.id,
        "tracking_code": it.tracking_code,
        "status": it.status,
        "status_label": tr_in(lang, status_label(it.status)),
        "asset": it.asset,
        "amount_nano": int(it.amount_nano),
        "formatted_amount": format_amount(it.amount_nano, it.asset, symbol=True),
        "received_nano": int(it.received_nano) if it.received_nano is not None else None,
        "formatted_received": (
            format_amount(it.received_nano, it.asset, symbol=True) if it.received_nano is not None else None
        ),
        "payer_user_id": it.payer_user_id,
        "payer_name": it.payer_name_snapshot or "—",
        "recipient_user_id": it.recipient_user_id,
        "recipient_name": it.recipient_name_snapshot or "—",
        "recipient_address": it.recipient_address_raw,
        "comment": it.comment,
        "matched_tx_hash": it.matched_tx_hash,
        "can_approve": bool(
            it.status == S.MANUAL_REVIEW.value and it.matched_tx_hash and it.received_nano is not None
        ),
        "can_reject": bool(it.status == S.MANUAL_REVIEW.value),
        "explorer_url": T.explorer_url(it, settings),
        "created_at": int(it.created_at),
        "confirmed_at": int(it.confirmed_at) if it.confirmed_at else None,
        "expires_at": int(it.expires_at),
    }


def attach_miniapp_admin(
    app: web.Application,
    *,
    store: Store,
    engine: PaymentEngine,
    settings: Settings,
    auth_webapp: Callable[[web.Request], Awaitable[tuple[User, dict[str, Any]]]],
    client_ip: Callable[[web.Request], str],
    ip_limiter: RateLimiter,
    api: BotApi | None = None,
    on_settings_changed: Callable[[], None] | None = None,
) -> None:
    """Attach admin panel endpoints and public announcements endpoint to ``app``."""
    admin_limiter = RateLimiter(capacity=40, refill_per_second=1.2)

    async def _auth_admin(request: web.Request) -> User:
        user, _ = await auth_webapp(request)
        if user.telegram_id not in settings.admin_ids:
            await store.audit(user.telegram_id, "miniapp.admin.denied", "route", request.path)
            raise web.HTTPForbidden(
                text=json.dumps({"error": "forbidden", "detail": "Admin access required"}),
                content_type="application/json",
            )
        if not admin_limiter.allow(user.telegram_id):
            raise web.HTTPTooManyRequests(
                text=json.dumps({"error": "rate_limited"}),
                content_type="application/json",
            )
        return user

    async def _json_body(request: web.Request) -> dict[str, Any]:
        raw = await request.read()
        if len(raw) > 65_536:
            raise web.HTTPRequestEntityTooLarge(max_size=65_536, actual_size=len(raw))
        try:
            obj = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            raise web.HTTPBadRequest(
                text=json.dumps({"error": "invalid_json"}), content_type="application/json"
            ) from None
        if not isinstance(obj, dict):
            raise web.HTTPBadRequest(
                text=json.dumps({"error": "invalid_json"}), content_type="application/json"
            )
        return obj

    # ---- Public announcements --------------------------------------------------
    async def api_public_announcements(request: web.Request) -> web.Response:
        if not ip_limiter.allow(client_ip(request)):
            return web.json_response({"error": "rate_limited"}, status=429)
        placement = str(request.query.get("placement") or "app").strip().lower()
        if placement not in ("app", "web"):
            placement = "app"
        lang = norm(request.query.get("lang")) or "all"
        items = await active_announcements(store, placement=placement, lang=lang)
        return web.json_response({"items": items, "ts": int(time.time())}, headers={"Cache-Control": "no-store"})

    # ---- Admin overview --------------------------------------------------------
    async def api_admin_overview(request: web.Request) -> web.Response:
        await _auth_admin(request)
        now = time.time()
        async with asyncio.TaskGroup() as tg:
            t_counts = tg.create_task(store.admin_counts())
            t_ping = tg.create_task(store.ping())
            t_tks = tg.create_task(store.list_tickets("open", 0, 50))
            t_anns = tg.create_task(list_announcements(store))
            t_chan = tg.create_task(store.get_setting("required_channel"))
            t_provs = tg.create_task(store.list_providers())
            t_daily = tg.create_task(store.daily_income(now - 86400, now + 1))
        counts = t_counts.result()
        ping_ms = round(float(t_ping.result()) * 1000.0, 2)
        open_tks = t_tks.result()
        anns = t_anns.result()
        chan = t_chan.result() if isinstance(t_chan.result(), dict) else {}
        provs = t_provs.result()
        daily_rows = t_daily.result()

        by_st = counts.get("by_status") or {}
        open_orders = sum(int(by_st.get(k, 0)) for k in ("created", "awaiting_payment", "submitted", "pending_verification"))
        paid_orders = sum(int(by_st.get(k, 0)) for k in ("confirmed", "overpaid"))
        review_orders = int(by_st.get("manual_review", 0))
        daily_by_asset: dict[str, int] = {}
        for it in daily_rows:
            got = int(it.received_nano if it.received_nano is not None else it.amount_nano)
            daily_by_asset[it.asset] = daily_by_asset.get(it.asset, 0) + got
        daily_fmt = [
            {"asset": a, "units": u, "formatted": format_amount(u, a, symbol=True)}
            for a, u in sorted(daily_by_asset.items())
        ]
        healthy_provs = sum(1 for p in provs if p.enabled and p.consecutive_failures == 0)
        return web.json_response({
            "users": int(counts.get("users", 0)),
            "total_orders": sum(int(v) for v in by_st.values()),
            "paid_orders": paid_orders,
            "open_orders": open_orders,
            "review_orders": review_orders,
            "by_status": by_st,
            "open_tickets": len(open_tks),
            "jobs_queued": int(counts.get("jobs_queued", 0)),
            "jobs_dead": int(counts.get("jobs_dead", 0)),
            "notif_failed": int(counts.get("notif_failed", 0)),
            "errors_24h": int(counts.get("errors_24h", 0)),
            "db_ping_ms": ping_ms,
            "announcements_total": len(anns),
            "announcements_active": sum(1 for a in anns if a.get("active")),
            "providers_total": len(provs),
            "providers_healthy": healthy_provs,
            "channel": {
                "enabled": bool(chan.get("enabled") and chan.get("chat")),
                "chat": chan.get("chat"),
                "title": chan.get("title"),
                "url": chan.get("url"),
            },
            "daily_24h_count": len(daily_rows),
            "daily_24h_volume": daily_fmt,
            "ts": int(now),
        }, headers={"Cache-Control": "no-store"})

    # ---- Admin users -----------------------------------------------------------
    async def api_admin_users(request: web.Request) -> web.Response:
        await _auth_admin(request)
        q = str(request.query.get("q") or "").strip()[:80]
        status = str(request.query.get("status") or "all").strip().lower()
        if status not in ("all", "active", "suspicious", "blocked"):
            status = "all"
        try:
            offset = max(0, int(request.query.get("offset", "0")))
            limit = min(50, max(1, int(request.query.get("limit", "25"))))
        except ValueError:
            offset, limit = 0, 25
        if q:
            users = await store.admin_search_users(q, limit=limit)
        else:
            users = await store.admin_list_users(status, offset, limit)
        return web.json_response({"users": [_ser_user(u) for u in users]}, headers={"Cache-Control": "no-store"})

    async def api_admin_user_detail(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        lang = norm(request.query.get("lang")) or admin.language or "fa"
        try:
            uid = int(request.match_info["uid"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_user_id"}, status=400)
        u = await store.get_user(uid)
        if u is None:
            return web.json_response({"error": "not_found"}, status=404)
        async with asyncio.TaskGroup() as tg:
            t_ws = tg.create_task(store.list_wallets(uid, include_removed=True))
            t_ls = tg.create_task(store.list_links(uid))
            t_ord = tg.create_task(store.page_user_payments(uid, 0, 15))
            t_tks = tg.create_task(store.list_user_tickets(uid, 10))
            t_obs = tg.create_task(store.list_wallet_observations(uid))
        ws = t_ws.result()
        ls = t_ls.result()
        ords, ord_total = t_ord.result()
        tks = t_tks.result()
        obs = t_obs.result()
        return web.json_response({
            "user": _ser_user(u),
            "is_admin": uid in settings.admin_ids,
            "wallets": [{
                "id": w.id, "chain": w.chain, "address": w.address_friendly,
                "status": w.status, "is_default": w.is_default, "method": w.method, "label": w.label,
            } for w in ws],
            "links": [{
                "id": lk.id, "code": lk.code, "title": lk.title, "asset": lk.asset,
                "status": lk.status, "amount_display": T.link_amount(lk),
            } for lk in ls],
            "orders_total": ord_total,
            "orders": [_ser_intent(it, lang, settings) for it in ords],
            "tickets": [{
                "id": tk.id, "status": tk.status, "body": tk.body, "answer": tk.answer,
                "created_at": int(tk.created_at),
            } for tk in tks],
            "observations": obs[:15],
        }, headers={"Cache-Control": "no-store"})

    async def api_admin_user_status(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        try:
            uid = int(request.match_info["uid"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_user_id"}, status=400)
        body = await _json_body(request)
        new_status = str(body.get("status") or "").strip().lower()
        if new_status not in ("active", "suspicious", "blocked"):
            return web.json_response({"error": "invalid_status"}, status=400)
        if uid == admin.telegram_id and new_status == "blocked":
            return web.json_response({"error": "cannot_block_self"}, status=400)
        if uid in settings.admin_ids and new_status == "blocked":
            return web.json_response({"error": "cannot_block_admin"}, status=400)
        u = await store.get_user(uid)
        if u is None:
            return web.json_response({"error": "not_found"}, status=404)
        await store.set_user_status(uid, new_status)
        await store.audit(admin.telegram_id, f"miniapp.admin.user.{new_status}", "user", str(uid))
        return web.json_response({"telegram_id": uid, "status": new_status})

    # ---- Admin payments --------------------------------------------------------
    async def api_admin_payments(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        lang = norm(request.query.get("lang")) or admin.language or "fa"
        q = str(request.query.get("q") or "").strip()[:120]
        group = str(request.query.get("group") or "all").strip().lower()
        if group not in _PAY_GROUP_STATUSES:
            group = "all"
        try:
            offset = max(0, int(request.query.get("offset", "0")))
            limit = min(50, max(1, int(request.query.get("limit", "25"))))
        except ValueError:
            offset, limit = 0, 25
        if q:
            items: list[Intent] = []
            seen: set[str] = set()
            fields = ["tracking", "comment", "tx"]
            if q.isdigit():
                fields.insert(0, "user")
            for f in fields:
                found = await store.admin_find_payments(f, q, limit=limit)
                for it in found:
                    if it.id not in seen:
                        seen.add(it.id)
                        items.append(it)
            total = len(items)
        else:
            items, total = await store.admin_list_payments_in(_PAY_GROUP_STATUSES[group], offset, limit)
        return web.json_response({
            "total": total,
            "items": [_ser_intent(it, lang, settings) for it in items],
        }, headers={"Cache-Control": "no-store"})

    async def api_admin_payment_detail(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        lang = norm(request.query.get("lang")) or admin.language or "fa"
        iid = str(request.match_info.get("id") or "").strip()
        it = await store.get_intent(iid) or await store.get_intent_by_tracking(iid)
        if it is None:
            return web.json_response({"error": "not_found"}, status=404)
        async with asyncio.TaskGroup() as tg:
            t_ev = tg.create_task(store.list_events(it.id))
            t_rc = tg.create_task(store.admin_recon_logs(it.id, 15))
            t_rp = tg.create_task(store.list_sent_reports(it.id))
        return web.json_response({
            "payment": _ser_intent(it, lang, settings),
            "events": [{
                "from": e.from_status, "to": e.to_status, "reason": e.reason,
                "actor": e.actor, "at": int(e.at),
            } for e in t_ev.result()],
            "recon": t_rc.result(),
            "reports": [{
                "id": r.id, "status": r.status, "tx_hash": r.msg_hash,
                "detail": r.detail, "at": int(r.received_at),
            } for r in t_rp.result()],
        }, headers={"Cache-Control": "no-store"})

    async def api_admin_payment_approve(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        iid = str(request.match_info.get("id") or "").strip()
        it = await store.get_intent(iid)
        if it is None or it.status != S.MANUAL_REVIEW.value or not it.matched_tx_hash or it.received_nano is None:
            return web.json_response({"error": "cannot_approve"}, status=400)
        tx = await store.get_tx(it.matched_tx_hash)
        if tx is None or tx.intent_id != it.id:
            return web.json_response({"error": "tx_mismatch"}, status=400)
        got = it.received_nano
        target = S.CONFIRMED if got == it.amount_nano else (S.OVERPAID if got > it.amount_nano else S.UNDERPAID)
        notify_raw = (
            [("payer_receipt", it.payer_user_id, ""), ("recipient_receipt", it.recipient_user_id, ""),
             ("widget_update", it.payer_user_id, "")]
            if target in (S.CONFIRMED, S.OVERPAID)
            else [("payer_notice", it.payer_user_id, ""), ("recipient_notice", it.recipient_user_id, "")]
        )
        notify_list: list[tuple[str, int, str]] = [(k, u, s) for k, u, s in notify_raw if u is not None]
        res = await store.transition(
            it.id, target.value,
            f"approved by admin {admin.telegram_id} via miniapp (on-chain tx verified)",
            f"admin:{admin.telegram_id}",
            expected={S.MANUAL_REVIEW.value},
            notify=notify_list,
        )
        if not res:
            return web.json_response({"error": "transition_failed"}, status=409)
        await store.audit(
            admin.telegram_id, "miniapp.admin.payment.approve", "payment", it.id,
            {"status": target.value, "tx": it.matched_tx_hash},
        )
        return web.json_response({"id": it.id, "status": target.value})

    async def api_admin_payment_reject(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        iid = str(request.match_info.get("id") or "").strip()
        it = await store.get_intent(iid)
        if it is None or it.status != S.MANUAL_REVIEW.value:
            return web.json_response({"error": "cannot_reject"}, status=400)
        notify_raw = [("payer_notice", it.payer_user_id, ""), ("recipient_notice", it.recipient_user_id, "")]
        notify_list: list[tuple[str, int, str]] = [(k, u, s) for k, u, s in notify_raw if u is not None]
        res = await store.transition(
            it.id, S.FAILED.value,
            f"rejected by admin {admin.telegram_id} via miniapp",
            f"admin:{admin.telegram_id}",
            expected={S.MANUAL_REVIEW.value},
            notify=notify_list,
        )
        if not res:
            return web.json_response({"error": "transition_failed"}, status=409)
        await store.audit(admin.telegram_id, "miniapp.admin.payment.reject", "payment", it.id)
        return web.json_response({"id": it.id, "status": S.FAILED.value})

    # ---- Admin tickets ---------------------------------------------------------
    async def api_admin_tickets(request: web.Request) -> web.Response:
        await _auth_admin(request)
        status = str(request.query.get("status") or "open").strip().lower()
        if status not in ("open", "answered", "closed", "all"):
            status = "open"
        try:
            offset = max(0, int(request.query.get("offset", "0")))
            limit = min(50, max(1, int(request.query.get("limit", "25"))))
        except ValueError:
            offset, limit = 0, 25
        rows = await store.list_tickets(status, offset, limit)
        out = []
        for tk in rows:
            u = await store.get_user(tk.user_id)
            out.append({
                "id": tk.id,
                "user_id": tk.user_id,
                "user_name": (u.display_name or u.tg_name) if u else str(tk.user_id),
                "username": u.username if u else None,
                "status": tk.status,
                "body": tk.body,
                "answer": tk.answer,
                "created_at": int(tk.created_at),
                "answered_at": int(tk.answered_at) if tk.answered_at else None,
            })
        return web.json_response({"tickets": out}, headers={"Cache-Control": "no-store"})

    async def api_admin_ticket_answer(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        try:
            tid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_ticket_id"}, status=400)
        body = await _json_body(request)
        answer = str(body.get("answer") or "").strip()[:2000]
        if not answer:
            return web.json_response({"error": "answer_required"}, status=400)
        tk = await store.answer_ticket(tid, admin.telegram_id, answer)
        if tk is None:
            return web.json_response({"error": "ticket_not_open"}, status=409)
        await store.audit(admin.telegram_id, "miniapp.admin.ticket.answer", "ticket", str(tid))
        delivered = False
        if api is not None:
            target = await store.get_user(tk.user_id)
            prev_lang = get_lang()
            set_lang(target.language if target else None)
            try:
                await api.send_message(tk.user_id, T.ticket_answer(tk))
                delivered = True
            except TelegramError as exc:
                if exc.blocked:
                    await store.set_bot_blocked(tk.user_id, True)
            finally:
                set_lang(prev_lang)
        return web.json_response({"id": tk.id, "status": tk.status, "delivered": delivered})

    async def api_admin_ticket_close(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        try:
            tid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_ticket_id"}, status=400)
        ok = await store.close_ticket(tid)
        if not ok:
            return web.json_response({"error": "not_found"}, status=404)
        await store.audit(admin.telegram_id, "miniapp.admin.ticket.close", "ticket", str(tid))
        return web.json_response({"id": tid, "closed": True})

    # ---- Admin broadcast -------------------------------------------------------
    async def api_admin_broadcast_create(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        body = await _json_body(request)
        text = str(body.get("text") or "").strip()
        if not text or len(text) > 3500:
            return web.json_response({"error": "invalid_broadcast_text"}, status=400)
        bid = await store.create_broadcast(admin.telegram_id, text)
        await store.audit(admin.telegram_id, "miniapp.admin.broadcast", "broadcast", str(bid), {"len": len(text)})
        return web.json_response({"id": bid, "queued": True}, status=201)

    async def api_admin_broadcast_get(request: web.Request) -> web.Response:
        await _auth_admin(request)
        try:
            bid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_id"}, status=400)
        b = await store.get_broadcast(bid)
        if b is None:
            return web.json_response({"error": "not_found"}, status=404)
        return web.json_response({"broadcast": b}, headers={"Cache-Control": "no-store"})

    # ---- Admin channel ---------------------------------------------------------
    async def api_admin_channel_get(request: web.Request) -> web.Response:
        await _auth_admin(request)
        cfg = await store.get_setting("required_channel")
        return web.json_response({"channel": cfg if isinstance(cfg, dict) else {}}, headers={"Cache-Control": "no-store"})

    async def api_admin_channel_set(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        body = await _json_body(request)
        cur = await store.get_setting("required_channel")
        cfg: dict[str, Any] = dict(cur) if isinstance(cur, dict) else {}
        if "chat" in body:
            raw = str(body.get("chat") or "").strip()
            if not raw:
                cfg["chat"] = None
                cfg["enabled"] = False
            elif _CHANNEL_ID_RE.fullmatch(raw):
                cfg["chat"] = int(raw)
            elif _CHANNEL_USER_RE.fullmatch(raw):
                cfg["chat"] = "@" + raw.lstrip("@")
                cfg.setdefault("url", f"https://t.me/{raw.lstrip('@')}")
            else:
                return web.json_response({"error": "invalid_channel"}, status=400)
        if "title" in body:
            cfg["title"] = str(body.get("title") or "").strip()[:100] or None
        if "url" in body:
            url = str(body.get("url") or "").strip()
            if url and not is_safe_https_url(url):
                return web.json_response({"error": "invalid_url"}, status=400)
            cfg["url"] = url or None
        if "enabled" in body:
            cfg["enabled"] = bool(body["enabled"]) and bool(cfg.get("chat"))
        await store.set_setting("required_channel", cfg, admin.telegram_id)
        if on_settings_changed:
            on_settings_changed()
        await store.audit(admin.telegram_id, "miniapp.admin.channel.set", "setting", "required_channel",
                          {"chat": cfg.get("chat"), "enabled": cfg.get("enabled")})
        return web.json_response({"channel": cfg})

    # ---- Admin providers -------------------------------------------------------
    async def api_admin_providers(request: web.Request) -> web.Response:
        await _auth_admin(request)
        rows = await store.list_providers()
        return web.json_response({
            "providers": [{
                "id": p.id, "name": p.name, "kind": p.kind, "role": p.role,
                "priority": p.priority, "enabled": bool(p.enabled),
                "has_key": bool(p.api_key_enc), "key_hint": p.api_key_hint,
                "consecutive_failures": int(p.consecutive_failures),
                "last_error": (p.last_error or "")[:160] or None,
                "last_success_at": int(p.last_success_at) if p.last_success_at else None,
            } for p in rows],
        }, headers={"Cache-Control": "no-store"})

    async def api_admin_provider_toggle(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        try:
            pid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_provider_id"}, status=400)
        p = await store.get_provider(pid)
        if p is None:
            return web.json_response({"error": "not_found"}, status=404)
        new_en = not bool(p.enabled)
        await store.update_provider(pid, enabled=new_en)
        await store.set_setting("providers_version", int(time.time() * 1000), admin.telegram_id)
        await store.audit(admin.telegram_id, "miniapp.admin.provider.toggle", "provider", str(pid), {"enabled": new_en})
        return web.json_response({"id": pid, "enabled": new_en})

    # ---- Admin logs & export ---------------------------------------------------
    async def api_admin_logs(request: web.Request) -> web.Response:
        await _auth_admin(request)
        async with asyncio.TaskGroup() as tg:
            t_au = tg.create_task(store.list_audit(40))
            t_ev = tg.create_task(store.list_system_events(40))
            t_jb = tg.create_task(store.admin_list_jobs(20))
            t_nf = tg.create_task(store.admin_failed_notifications(20))
        return web.json_response({
            "audit": t_au.result(),
            "events": t_ev.result(),
            "jobs": [{
                "id": j.id, "kind": j.kind, "ref": j.ref, "status": j.status,
                "attempts": j.attempts, "last_error": j.last_error,
            } for j in t_jb.result()],
            "failed_notifications": [{
                "id": n.id, "kind": n.kind, "user_id": n.user_id, "status": n.status, "last_error": n.last_error,
            } for n in t_nf.result()],
        }, headers={"Cache-Control": "no-store"})

    async def api_admin_export(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        try:
            days = min(365, max(1, int(request.query.get("days", "30"))))
        except ValueError:
            days = 30
        rows = await store.export_payments(time.time() - days * 86400)
        buf = io.StringIO()
        cols = ["tracking_code", "status", "asset", "amount_nano", "received_nano",
                "payer_user_id", "recipient_user_id", "matched_tx_hash", "created_at", "confirmed_at"]
        writer = csv.writer(buf)
        writer.writerow(cols)
        for r in rows[:10000]:
            writer.writerow([_safe_csv_cell(r.get(c)) for c in cols])
        await store.audit(admin.telegram_id, "miniapp.admin.export", "payments", f"{days}d", {"rows": len(rows)})
        return web.Response(
            text=buf.getvalue(),
            content_type="text/csv",
            charset="utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="tgp-payments-{days}d.csv"',
                "Cache-Control": "no-store",
            },
        )

    # ---- Admin announcements CRUD ----------------------------------------------
    async def api_admin_ann_list(request: web.Request) -> web.Response:
        await _auth_admin(request)
        items = await list_announcements(store)
        return web.json_response({"items": items}, headers={"Cache-Control": "no-store"})

    async def api_admin_ann_upsert(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        body = await _json_body(request)
        items = await list_announcements(store)
        edit_id = str(body.get("id") or "").strip()
        existing = next((x for x in items if x.get("id") == edit_id), None) if edit_id else None
        if existing is None and len(items) >= MAX_ANNOUNCEMENTS:
            return web.json_response({"error": "limit_reached", "detail": f"Max {MAX_ANNOUNCEMENTS} announcements"}, status=400)
        try:
            ann = validate_announcement(body, actor=admin.telegram_id, existing=existing)
        except ValueError as exc:
            return web.json_response({"error": "invalid_announcement", "detail": str(exc)}, status=400)
        new_items = [ann if x.get("id") == ann["id"] else x for x in items] if existing else [ann, *items]
        await save_announcements(store, new_items, admin.telegram_id)
        await store.audit(admin.telegram_id, "miniapp.admin.announcement.save", "announcement", ann["id"],
                          {"kind": ann["kind"], "placement": ann["placement"], "active": ann["active"]})
        return web.json_response({"announcement": ann}, status=200 if existing else 201)

    async def api_admin_ann_toggle(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        aid = str(request.match_info.get("id") or "").strip()
        items = await list_announcements(store)
        target = next((x for x in items if x.get("id") == aid), None)
        if target is None:
            return web.json_response({"error": "not_found"}, status=404)
        target["active"] = not bool(target.get("active", True))
        target["updated_at"] = int(time.time())
        await save_announcements(store, items, admin.telegram_id)
        await store.audit(admin.telegram_id, "miniapp.admin.announcement.toggle", "announcement", aid,
                          {"active": target["active"]})
        return web.json_response({"announcement": target})

    async def api_admin_ann_delete(request: web.Request) -> web.Response:
        admin = await _auth_admin(request)
        aid = str(request.match_info.get("id") or "").strip()
        items = await list_announcements(store)
        new_items = [x for x in items if x.get("id") != aid]
        if len(new_items) == len(items):
            return web.json_response({"error": "not_found"}, status=404)
        await save_announcements(store, new_items, admin.telegram_id)
        await store.audit(admin.telegram_id, "miniapp.admin.announcement.delete", "announcement", aid)
        return web.json_response({"deleted": True, "id": aid})

    # Register routes
    app.router.add_get("/api/app/announcements", api_public_announcements)
    app.router.add_get("/api/app/admin/overview", api_admin_overview)
    app.router.add_get("/api/app/admin/users", api_admin_users)
    app.router.add_get("/api/app/admin/users/{uid}", api_admin_user_detail)
    app.router.add_post("/api/app/admin/users/{uid}/status", api_admin_user_status)
    app.router.add_get("/api/app/admin/payments", api_admin_payments)
    app.router.add_get("/api/app/admin/payments/{id}", api_admin_payment_detail)
    app.router.add_post("/api/app/admin/payments/{id}/approve", api_admin_payment_approve)
    app.router.add_post("/api/app/admin/payments/{id}/reject", api_admin_payment_reject)
    app.router.add_get("/api/app/admin/tickets", api_admin_tickets)
    app.router.add_post("/api/app/admin/tickets/{id}/answer", api_admin_ticket_answer)
    app.router.add_post("/api/app/admin/tickets/{id}/close", api_admin_ticket_close)
    app.router.add_post("/api/app/admin/broadcast", api_admin_broadcast_create)
    app.router.add_get("/api/app/admin/broadcast/{id}", api_admin_broadcast_get)
    app.router.add_get("/api/app/admin/channel", api_admin_channel_get)
    app.router.add_post("/api/app/admin/channel", api_admin_channel_set)
    app.router.add_get("/api/app/admin/providers", api_admin_providers)
    app.router.add_post("/api/app/admin/providers/{id}/toggle", api_admin_provider_toggle)
    app.router.add_get("/api/app/admin/logs", api_admin_logs)
    app.router.add_get("/api/app/admin/export", api_admin_export)
    app.router.add_get("/api/app/admin/announcements", api_admin_ann_list)
    app.router.add_post("/api/app/admin/announcements", api_admin_ann_upsert)
    app.router.add_post("/api/app/admin/announcements/{id}/toggle", api_admin_ann_toggle)
    app.router.add_delete("/api/app/admin/announcements/{id}", api_admin_ann_delete)
