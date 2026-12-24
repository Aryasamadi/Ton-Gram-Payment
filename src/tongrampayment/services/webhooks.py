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
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global


def validate_webhook_url(url: str) -> str:
    """Validate a merchant webhook URL: HTTPS on port 443 only, public hostname, no embedded credentials."""
    u = (url or "").strip()
    if not u or len(u) > 500:
        raise WebhookUrlError("URL must be 1 to 500 characters")
    parsed = urlparse(u)
    if parsed.scheme != "https":
        raise WebhookUrlError("Webhook URL must start with https://")
    try:
        port = parsed.port
    except ValueError:
        raise WebhookUrlError("Invalid port in webhook URL") from None
    if port not in (None, 443):
        raise WebhookUrlError("Webhook URL must use standard HTTPS port 443")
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
            raise WebhookUrlError("Private or non-global IP addresses are not allowed")
    return u


async def _resolve_safe_ips(url: str) -> tuple[str, list[str]]:
    """Resolve hostname once and reject any non-global IP (anti-SSRF + DNS-rebinding pinning)."""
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
        return host, [host]
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebhookUrlError(f"DNS lookup failed: {exc}") from None
    if not infos:
        raise WebhookUrlError("DNS returned no addresses")
    ips: list[str] = []
    for info in infos:
        addr = info[4][0]
        if not isinstance(addr, str) or _is_forbidden_ip(addr):
            raise WebhookUrlError("webhook host resolves to a private/internal IP")
        if addr not in ips:
            ips.append(addr)
    if not ips:
        raise WebhookUrlError("DNS returned no valid global addresses")
    return host, ips


async def _check_dns_safe(url: str) -> None:
    """Backwards-compatible wrapper that validates DNS resolution against SSRF."""
    await _resolve_safe_ips(url)


def _pin_url_to_ip(url: str, ip: str) -> str:
    """Rewrite a validated HTTPS URL to connect directly to ``ip`` (eliminating TOCTOU DNS rebinding)."""
    parsed = urlparse(url)
    host_lit = f"[{ip}]" if ":" in ip else ip
    path = parsed.path or "/"
    query = f"?{parsed.query}" if parsed.query else ""
    return f"https://{host_lit}:443{path}{query}"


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
        self._owns_client = client is None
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

    def _decrypt_secret(self, link: PaymentLink | None) -> tuple[str | None, str | None]:
        """Return ``(secret, error)``. Fail closed: if an encrypted secret exists but cannot be decrypted,
        return an error so the webhook is NEVER sent unsigned."""
        if link is None or not link.webhook_secret_enc:
            return None, None
        try:
            sec = self.box.decrypt(link.webhook_secret_enc, webhook_secret_context(link.code))
            return sec, None
        except CryptoError:
            log.error("webhook secret decryption failed for link %s (fail closed)", link.code)
            return None, "webhook secret decryption failed"

    async def send_test(self, link: PaymentLink) -> tuple[bool, str]:
        """Send a signed ``webhook.test`` ping to the link's configured webhook URL."""
        if not link.webhook_url:
            return False, "No webhook URL configured"
        secret, dec_err = self._decrypt_secret(link)
        if dec_err:
            return False, dec_err
        payload = {"event": "webhook.test", "link_code": link.code, "timestamp": int(self.clock())}
        ok, status, err = await self._post(link.webhook_url, "webhook.test", "test", payload, secret or "")
        return ok, (f"HTTP {status}" if ok else (err or f"HTTP {status}"))

    async def _post(self, url: str, event: str, delivery_id: str, payload: dict[str, Any],
                    secret: str) -> tuple[bool, int | None, str | None]:
        pinned_host: str | None = None
        pinned_ip: str | None = None
        try:
            validate_webhook_url(url)
            if self.check_dns:
                pinned_host, safe_ips = await _resolve_safe_ips(url)
                pinned_ip = safe_ips[0]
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
        target_url = url
        extensions: dict[str, Any] | None = None
        if self._owns_client and pinned_host and pinned_ip and pinned_ip != pinned_host:
            # Pin TCP connection directly to the validated IP while preserving TLS SNI & HTTP Host header.
            target_url = _pin_url_to_ip(url, pinned_ip)
            headers["Host"] = pinned_host
            extensions = {"sni_hostname": pinned_host}
        try:
            resp = await self._client.post(target_url, content=body, headers=headers, extensions=extensions)
        except httpx.HTTPError as exc:
            return False, None, f"network error: {type(exc).__name__}"
        if 200 <= resp.status_code < 300:
            return True, resp.status_code, None
        return False, resp.status_code, f"HTTP {resp.status_code}"

    async def run_once(self, limit: int = 20) -> int:
        due = await self.store.due_webhooks(self.clock(), limit)
        if not due:
            return 0
        sem = asyncio.Semaphore(6)

        async def _deliver_one(d: Any) -> int:
            async with sem:
                link = await self.store.get_link(d.link_id)
                secret, dec_err = self._decrypt_secret(link)
                err: str | None
                if dec_err:
                    ok, status, err = False, None, dec_err
                else:
                    ok, status, err = await self._post(d.url, d.event, str(d.id), d.payload, secret or "")
                if ok:
                    await self.store.mark_webhook(d.id, "sent", status, None, None)
                    return 1
                if d.attempts + 1 >= MAX_WEBHOOK_ATTEMPTS:
                    await self.store.mark_webhook(d.id, "failed", status, (err or "failed")[:300], None)
                    await self.store.add_system_event("WARNING", "webhooks",
                                                      f"webhook {d.id} ({d.event}) gave up: {err}"[:500])
                else:
                    delay = min(1800, 10 * (2 ** d.attempts))
                    await self.store.mark_webhook(d.id, "pending", status, (err or "error")[:300],
                                                  self.clock() + delay)
                return 0

        results = await asyncio.gather(*(_deliver_one(d) for d in due))
        return sum(results)
