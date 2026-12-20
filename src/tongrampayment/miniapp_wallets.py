"""Multi-wallet linking & on-chain ownership verification API for the Telegram Mini App.

Mirrors the Telegram bot wallet workflow (``bot/handlers.py`` + ``services/micropay.py``):
- Users can link multiple TON and TRON wallets (up to ``MAX_WALLETS_PER_USER``).
- Ownership is proved on-chain via ``MicroPayVerifier`` (exact-amount self-transfer) with
  one-tap TON Connect, Telegram Money (``t.me/sendgrams``), ``ton://transfer``, or manual transfer.
- Wallets, default selection, and verification state are stored in the same ``Store`` as the bot.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Awaitable, Callable
from urllib.parse import quote

from aiohttp import web

from .assets import format_amount
from .config import Settings
from .i18n import get_lang, norm, set_lang
from .payments.engine import PaymentEngine
from .security.ratelimit import RateLimiter
from .services.micropay import MicroPayVerifier
from .store.base import Store
from .store.models import User, Wallet
from .ton.address import AddressError, validate_user_address
from .tron.address import TronAddressError, validate_tron_address

log = logging.getLogger(__name__)
MAX_WALLETS_PER_USER = 10


def _ser_wallet(w: Wallet) -> dict[str, Any]:
    return {
        "id": w.id,
        "chain": w.chain,
        "address": w.address_friendly,
        "address_raw": w.address_raw,
        "status": w.status,
        "is_default": bool(w.is_default),
        "label": w.label,
        "method": w.method,
    }


def attach_miniapp_wallets(
    app: web.Application,
    *,
    store: Store,
    engine: PaymentEngine,
    settings: Settings,
    auth_webapp: Callable[[web.Request], Awaitable[tuple[User, dict[str, Any]]]],
    micropay: MicroPayVerifier | Callable[[], MicroPayVerifier] | None = None,
) -> None:
    """Attach authenticated multi-wallet management & verification endpoints."""
    check_limiter = RateLimiter(capacity=12, refill_per_second=0.25)

    def _verifier() -> MicroPayVerifier:
        if callable(micropay):
            return micropay()
        if micropay is not None:
            return micropay
        return MicroPayVerifier(store, engine.pool, settings, tron=engine.tron)

    def _tron_enabled() -> bool:
        return bool({"TRX", "USDT_TRON"} & set(settings.enabled_assets))

    async def _json_body(request: web.Request) -> dict[str, Any]:
        raw = await request.read()
        if len(raw) > 16_384:
            raise web.HTTPRequestEntityTooLarge(max_size=16_384, actual_size=len(raw))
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

    async def api_list_wallets(request: web.Request) -> web.Response:
        user, _ = await auth_webapp(request)
        ws = await store.list_wallets(user.telegram_id)
        return web.json_response({
            "wallets": [_ser_wallet(w) for w in ws],
            "max_wallets": MAX_WALLETS_PER_USER,
            "tron_enabled": _tron_enabled(),
        }, headers={"Cache-Control": "no-store"})

    async def api_add_wallet(request: web.Request) -> web.Response:
        user, _ = await auth_webapp(request)
        body = await _json_body(request)
        addr_in = str(body.get("address") or "").strip()
        label = str(body.get("label") or "").strip()[:48] or None
        source = str(body.get("source") or "manual").strip().lower()
        method = "tonconnect" if source == "tonconnect" else "manual"
        if not addr_in or len(addr_in) > 128:
            return web.json_response({"error": "invalid_address", "detail": "Address is required"}, status=400)

        existing = await store.list_wallets(user.telegram_id)
        if addr_in.startswith("T") and _tron_enabled():
            try:
                tron_addr = validate_tron_address(addr_in)
            except TronAddressError as exc:
                return web.json_response({"error": "invalid_address", "detail": str(exc)}, status=400)
            raw, shown = tron_addr, tron_addr
        else:
            try:
                addr = validate_user_address(addr_in)
            except AddressError as exc:
                return web.json_response({"error": "invalid_address", "detail": str(exc)}, status=400)
            raw, shown = addr.raw, addr.friendly(bounceable=False)

        already = next((x for x in existing if x.address_raw == raw), None)
        if already is None and len(existing) >= MAX_WALLETS_PER_USER:
            return web.json_response(
                {"error": "wallet_limit", "detail": f"Maximum {MAX_WALLETS_PER_USER} wallets allowed"},
                status=400,
            )

        w = await store.add_wallet(
            user.telegram_id, raw, shown, label=label, status="unverified", method=method,
        )
        await store.audit(
            user.telegram_id, "miniapp.wallet.add", "wallet", str(w.id),
            {"address": raw, "chain": w.chain, "method": method},
        )
        return web.json_response({"wallet": _ser_wallet(w), "already_verified": w.status == "verified"}, status=201)

    async def api_wallet_verify_start(request: web.Request) -> web.Response:
        user, _ = await auth_webapp(request)
        try:
            wid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_wallet_id"}, status=400)
        w = await store.get_wallet(wid)
        if w is None or w.user_id != user.telegram_id or w.status == "removed":
            return web.json_response({"error": "not_found"}, status=404)
        if w.status == "verified":
            return web.json_response({"status": "already_verified", "wallet": _ser_wallet(w)})

        v = _verifier()
        ch, status = await v.start(user.telegram_id, w)
        if status == "busy":
            return web.json_response(
                {"error": "busy", "detail": "Another verification is currently active for this wallet"},
                status=409,
            )
        amount_units = int(ch.amount_nano or 0)
        if w.chain == "tron":
            asset = "USDT_TRON"
            amount_fmt = format_amount(amount_units, asset, symbol=True)
            amount_plain = format_amount(amount_units, asset, symbol=False)
            money_url = None
            ton_url = None
        else:
            asset = "TON"
            amount_fmt = format_amount(amount_units, asset, symbol=True)
            amount_plain = format_amount(amount_units, asset, symbol=False)
            money_url = f"https://t.me/sendgrams?to={quote(w.address_friendly, safe='')}&amount={quote(amount_plain, safe='')}"
            ton_url = f"ton://transfer/{quote(w.address_friendly, safe='')}?amount={amount_units}&text={quote(ch.id, safe='')}"
        return web.json_response({
            "status": status,
            "challenge_id": ch.id,
            "wallet": _ser_wallet(w),
            "chain": w.chain,
            "asset": asset,
            "address": w.address_friendly,
            "amount_units": amount_units,
            "amount_plain": amount_plain,
            "amount_formatted": amount_fmt,
            "expires_at": int(ch.expires_at),
            "now": int(time.time()),
            "money_url": money_url,
            "ton_url": ton_url,
        }, headers={"Cache-Control": "no-store"})

    async def api_wallet_verify_check(request: web.Request) -> web.Response:
        user, _ = await auth_webapp(request)
        if not check_limiter.allow(user.telegram_id):
            return web.json_response({"error": "rate_limited", "detail": "Please wait a few seconds"}, status=429)
        try:
            wid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_wallet_id"}, status=400)
        w = await store.get_wallet(wid)
        if w is None or w.user_id != user.telegram_id or w.status == "removed":
            return web.json_response({"error": "not_found"}, status=404)
        body = await _json_body(request)
        cid = str(body.get("challenge_id") or "").strip()
        if not cid:
            return web.json_response({"error": "challenge_id_required"}, status=400)

        lang = norm(request.query.get("lang")) or user.language or "fa"
        prev_lang = get_lang()
        set_lang(lang)
        try:
            res = await _verifier().check(user.telegram_id, cid)
        finally:
            set_lang(prev_lang)
        return web.json_response({
            "status": res.status,
            "message": res.message,
            "tx_hash": res.tx_hash,
            "wallet": _ser_wallet(res.wallet) if res.wallet else _ser_wallet(w),
        }, headers={"Cache-Control": "no-store"})

    async def api_wallet_set_default(request: web.Request) -> web.Response:
        user, _ = await auth_webapp(request)
        try:
            wid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_wallet_id"}, status=400)
        ok = await store.set_default_wallet(user.telegram_id, wid)
        if not ok:
            return web.json_response({"error": "not_found"}, status=404)
        await store.audit(user.telegram_id, "miniapp.wallet.default", "wallet", str(wid))
        return web.json_response({"id": wid, "is_default": True})

    async def api_wallet_delete(request: web.Request) -> web.Response:
        user, _ = await auth_webapp(request)
        try:
            wid = int(request.match_info["id"])
        except (KeyError, ValueError):
            return web.json_response({"error": "invalid_wallet_id"}, status=400)
        ok = await store.remove_wallet(user.telegram_id, wid)
        if not ok:
            return web.json_response({"error": "not_found"}, status=404)
        await store.audit(user.telegram_id, "miniapp.wallet.delete", "wallet", str(wid))
        return web.json_response({"id": wid, "deleted": True})

    app.router.add_get("/api/app/wallets", api_list_wallets)
    app.router.add_post("/api/app/wallets", api_add_wallet)
    app.router.add_post("/api/app/wallets/{id}/verify/start", api_wallet_verify_start)
    app.router.add_post("/api/app/wallets/{id}/verify/check", api_wallet_verify_check)
    app.router.add_post("/api/app/wallets/{id}/default", api_wallet_set_default)
    app.router.add_delete("/api/app/wallets/{id}", api_wallet_delete)
