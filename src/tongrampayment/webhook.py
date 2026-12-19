"""Telegram webhook endpoint."""
from __future__ import annotations

import gzip
import hmac
import json
import logging
from typing import Any

from aiohttp import web

log = logging.getLogger(__name__)
MAX_BODY = 1 << 20
_COMPRESS_TYPES = ("text/html", "application/json", "application/javascript", "text/css", "image/svg+xml")


@web.middleware
async def gzip_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
    """Compress eligible HTML/JSON/JS responses (>= 512 B) when client accepts gzip."""
    resp = await handler(request)
    if (
        isinstance(resp, web.Response)
        and isinstance(resp.body, (bytes, bytearray))
        and len(resp.body) >= 512
        and "gzip" in request.headers.get("Accept-Encoding", "").lower()
        and "Content-Encoding" not in resp.headers
        and any((resp.content_type or "").startswith(ct) for ct in _COMPRESS_TYPES)
    ):
        raw = bytes(resp.body)
        resp.body = gzip.compress(raw, compresslevel=5)
        resp.headers["Content-Encoding"] = "gzip"
        vary = resp.headers.get("Vary", "")
        if "Accept-Encoding" not in vary:
            resp.headers["Vary"] = f"{vary}, Accept-Encoding".lstrip(", ")
    return resp


def make_webhook_app(handlers: Any, secret_token: str, path: str) -> web.Application:
    """Webhook endpoint: constant-time secret check, bounded body, 500 on failure so Telegram redelivers."""
    app = web.Application(client_max_size=MAX_BODY, middlewares=[gzip_middleware])
    secret = secret_token.encode()

    async def webhook(request: web.Request) -> web.Response:
        got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "").encode()
        if not secret or not hmac.compare_digest(got, secret):
            return web.Response(status=401)
        try:
            update = json.loads(await request.read())
        except ValueError:
            return web.Response(status=400)
        if not isinstance(update, dict):
            return web.Response(status=400)
        try:
            await handlers.handle_update(update)
        except Exception:  # noqa: BLE001 - ask Telegram to redeliver; handlers are idempotent
            log.exception("update processing failed")
            return web.Response(status=500)
        return web.Response(text="ok")

    app.router.add_post(path, webhook)
    return app
