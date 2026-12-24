"""Telegram webhook endpoint."""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import hmac
import json
import logging
from dataclasses import dataclass
from typing import Any, Mapping

from aiohttp import web

log = logging.getLogger(__name__)
MAX_BODY = 1 << 20
_COMPRESS_TYPES = ("text/html", "application/json", "application/javascript", "text/css", "image/svg+xml")
_GZIP_MIN_BYTES = 1024
_GZIP_THREAD_THRESHOLD = 32_768


@dataclass(frozen=True, slots=True)
class PreparedAsset:
    """Immutable in-memory HTTP asset with pre-computed gzip payload and strong ETag."""

    raw: bytes
    gz: bytes | None
    etag: str
    content_type: str
    charset: str | None
    headers: dict[str, str]


def prepare_asset(
    body: bytes | str,
    *,
    content_type: str,
    charset: str | None = "utf-8",
    headers: Mapping[str, str] | None = None,
    compress: bool = True,
) -> PreparedAsset:
    """Encode, hash, and pre-compress a static/shell payload once at startup (0 CPU per request)."""
    raw = body.encode(charset or "utf-8") if isinstance(body, str) else bytes(body)
    etag = f'"{hashlib.sha256(raw).hexdigest()[:16]}"'
    gz = gzip.compress(raw, compresslevel=6) if (compress and len(raw) >= 512) else None
    if gz is not None and len(gz) >= len(raw):
        gz = None
    hdrs = dict(headers or {})
    hdrs.setdefault("ETag", etag)
    if gz is not None:
        vary = hdrs.get("Vary", "")
        if "Accept-Encoding" not in vary:
            hdrs["Vary"] = f"{vary}, Accept-Encoding".lstrip(", ")
    return PreparedAsset(raw=raw, gz=gz, etag=etag, content_type=content_type, charset=charset, headers=hdrs)


def serve_prepared(request: web.Request, asset: PreparedAsset, status: int = 200) -> web.Response:
    """Serve a pre-rendered/pre-compressed asset with ETag 304 support and zero per-request CPU."""
    inm = request.headers.get("If-None-Match", "")
    if inm and (inm.strip() == asset.etag or asset.etag in inm or inm.strip() == "*"):
        return web.Response(status=304, headers=asset.headers)
    if asset.gz is not None and "gzip" in request.headers.get("Accept-Encoding", "").lower():
        hdrs = dict(asset.headers)
        hdrs["Content-Encoding"] = "gzip"
        return web.Response(
            body=asset.gz, status=status, content_type=asset.content_type, charset=asset.charset, headers=hdrs,
        )
    return web.Response(
        body=asset.raw, status=status, content_type=asset.content_type, charset=asset.charset, headers=asset.headers,
    )


@web.middleware
async def gzip_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
    """Compress dynamic HTML/JSON/JS responses (>= 1 KB) without stalling the asyncio event loop."""
    resp = await handler(request)
    if (
        isinstance(resp, web.Response)
        and isinstance(resp.body, (bytes, bytearray))
        and len(resp.body) >= _GZIP_MIN_BYTES
        and "gzip" in request.headers.get("Accept-Encoding", "").lower()
        and "Content-Encoding" not in resp.headers
        and any((resp.content_type or "").startswith(ct) for ct in _COMPRESS_TYPES)
    ):
        raw = bytes(resp.body)
        if len(raw) >= _GZIP_THREAD_THRESHOLD:
            resp.body = await asyncio.to_thread(gzip.compress, raw, 1)
        else:
            resp.body = gzip.compress(raw, compresslevel=1)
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
