"""Outgoing merchant webhooks: SSRF-safe HTTPS validation, HMAC-SHA256 signing, and durable delivery.

Every webhook is signed with HMAC-SHA256 over ``f"{timestamp}.{body}"`` using a per-link secret
stored AES-256-GCM encrypted in the database. Receivers verify ``X-TGP-Signature: sha256=<hex>``.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import time
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

from ..assets import format_amount
from ..security.crypto import CryptoError, SecretBox
from ..security.redact import register_secret
from ..store.base import Store
from ..store.models import Intent, PaymentLink, WebhookDelivery

log = logging.getLogger(__name__)
MAX_WEBHOOK_ATTEMPTS = 8
WEBHOOK_EVENTS = frozenset({"confirmed", "overpaid", "underpaid", "duplicate", "bounced", "failed", "expired"})


class WebhookUrlError(ValueError):
    """Raised when a merchant webhook URL fails safety validation."""


def webhook_secret_context(link_code: str) -> str:
    return f"link-webhook:{link_code}"


def generate_webhook_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
            or ip.is_reserved or ip.is_unspecified)


def validate_webhook_url(url: str) -> str:
    """Validate a merchant webhook URL: HTTPS only, non-local hostname, no embedded credentials."""
    u = (url or "").strip()
    if not u or len(u) > 500:
        raise WebhookUrlError("URL must be 1 to 500 characters")
    parsed = urlparse(u)
    if parsed.scheme != "https":
        raise WebhookUrlError("Webhook URL must start with https://")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal")):
        raise WebhookUrlError("Local or internal hostnames are not allowed")
    if parsed.username or parsed.password:
        raise WebhookUrlError("Credentials in webhook URL are not allowed")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:
            raise WebhookUrlError("Webhook host must be a valid public domain") from None
    else:
        if _is_forbidden_ip(host):
            raise WebhookUrlError("Private or loopback IP addresses are not allowed")
    return u


async def _check_dns_safe(url: str) -> None:
    """Resolve hostname and reject any private/loopback/link-local target (SSRF protection)."""
    host = (urlparse(url).hostname or "").strip()
    if not host:
        raise WebhookUrlError("missing host")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if _is_forbidden_ip(host):
            raise WebhookUrlError("forbidden IP target")
        return
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebhookUrlError(f"DNS lookup failed: {exc}") from None
    if not infos:
        raise WebhookUrlError("DNS returned no addresses")
    for info in infos:
        addr = info[4][0]
        if isinstance(addr, str) and _is_forbidden_ip(addr):
            raise WebhookUrlError("webhook host resolves to a private/internal IP")


def sign_payload(secret: str, timestamp: int, body: bytes) -> str:
    """Return ``sha256=<hex>`` HMAC-SHA256 signature over ``<timestamp>.<body>``."""
    mac = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


def build_event_payload(it: Intent, link: PaymentLink, *, event: str) -> dict[str, Any]:
    return {
        "event": event,
        "tracking_code": it.tracking_code,
        "intent_id": it.id,
        "link_code": link.code,
        "status": it.status,
        "asset": it.asset,
        "network": it.network,
        "amount_units": it.amount_nano,
        "amount": format_amount(it.amount_nano, it.asset),
        "received_units": it.received_nano,
        "received": format_amount(it.received_nano, it.asset) if it.received_nano is not None else None,
        "usd_rate": it.usd_rate,
        "usd_price_cents": it.usd_price_cents,
        "tx_hash": it.matched_tx_hash,
        "sender_address": it.sender_address_raw,
        "recipient_address": it.recipient_address_raw,
        "payer_identity": it.payer_identity,
        "payer_telegram_id": it.payer_user_id,
        "payer_name": it.payer_name_snapshot,
        "chain_time": it.chain_time,
        "confirmed_at": int(it.confirmed_at) if it.confirmed_at else None,
    }


class WebhookDispatcher:
    def __init__(self, store: Store, box: SecretBox, *, client: httpx.AsyncClient | None = None,
                 clock: Callable[[], float] = time.time, check_dns: bool = True) -> None:
        self.store = store
        self.box = box
        self._client = client or httpx.AsyncClient(timeout=10.0, follow_redirects=False)
        self.clock = clock
        self.check_dns = check_dns

    async def aclose(self) -> None:
        await self._client.aclose()

    async def enqueue_for_intent(self, it: Intent) -> WebhookDelivery | None:
        if it.link_id is None or it.status not in WEBHOOK_EVENTS:
            return None
        link = await self.store.get_link(it.link_id)
        if link is None or not link.webhook_url:
            return None
        event = f"payment.{it.status}"
        payload = build_event_payload(it, link, event=event)
        return await self.store.enqueue_webhook(it.id, link.id, event, link.webhook_url, payload, self.clock())

    def _decrypt_secret(self, link: PaymentLink) -> str | None:
        if not link.webhook_secret_enc:
            return None
        try:
            sec = self.box.decrypt(link.webhook_secret_enc, webhook_secret_context(link.code))
            register_secret(sec)
            return sec
        except CryptoError:
            return None

    async def send_test(self, link: PaymentLink) -> tuple[bool, str]:
        """Send a signed ``webhook.test`` ping to the link's configured webhook URL."""
        if not link.webhook_url:
            return False, "No webhook URL configured"
        secret = self._decrypt_secret(link) or ""
        payload = {"event": "webhook.test", "link_code": link.code, "timestamp": int(self.clock())}
        ok, status, err = await self._post(link.webhook_url, "webhook.test", "test", payload, secret)
        return ok, (f"HTTP {status}" if ok else (err or f"HTTP {status}"))

    async def _post(self, url: str, event: str, delivery_id: str, payload: dict[str, Any],
                    secret: str) -> tuple[bool, int | None, str | None]:
        try:
            validate_webhook_url(url)
            if self.check_dns:
                await _check_dns_safe(url)
        except WebhookUrlError as exc:
            return False, None, str(exc)
        ts = int(self.clock())
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "TonGramPayment-Webhook/2.1",
            "X-TGP-Event": event,
            "X-TGP-Timestamp": str(ts),
            "X-TGP-Delivery": delivery_id,
        }
        if secret:
            headers["X-TGP-Signature"] = sign_payload(secret, ts, body)
        try:
            resp = await self._client.post(url, content=body, headers=headers)
        except httpx.HTTPError as exc:
            return False, None, f"network error: {type(exc).__name__}"
        if 200 <= resp.status_code < 300:
            return True, resp.status_code, None
        return False, resp.status_code, f"HTTP {resp.status_code}"

    async def run_once(self, limit: int = 20) -> int:
        sent = 0
        for d in await self.store.due_webhooks(self.clock(), limit):
            link = await self.store.get_link(d.link_id)
            secret = self._decrypt_secret(link) if link else None
            ok, status, err = await self._post(d.url, d.event, str(d.id), d.payload, secret or "")
            if ok:
                await self.store.mark_webhook(d.id, "sent", status, None, None)
                sent += 1
            elif d.attempts + 1 >= MAX_WEBHOOK_ATTEMPTS:
                await self.store.mark_webhook(d.id, "failed", status, (err or "failed")[:300], None)
                await self.store.add_system_event("WARNING", "webhooks",
                                                  f"webhook {d.id} ({d.event}) gave up: {err}"[:500])
            else:
                delay = min(1800, 10 * (2 ** d.attempts))
                await self.store.mark_webhook(d.id, "pending", status, (err or "error")[:300], self.clock() + delay)
        return sent
