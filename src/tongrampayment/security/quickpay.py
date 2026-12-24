"""HMAC-signed quick-pay payloads for /q/{payload} and /start qi_... deep links.

Prevents unauthenticated sequential wallet_id enumeration and amount tampering while staying
well within Telegram's 64-character start-parameter limit ([A-Za-z0-9_-]).
"""
from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Iterable

_QUICK_BODY_RE = re.compile(r"^(qi|qd|qdi|qdd)_(\d+)_(TON|USDT_TON|TRX)_(\d+)$")
_QUICK_SIGNED_RE = re.compile(r"^((?:qi|qd|qdi|qdd)_\d+_(?:TON|USDT_TON|TRX)_\d+)_([0-9a-f]{16})$")
_DOMAIN_SEP = "tgp-quickpay-v1:"


def _tag(body: str, secret: str) -> str:
    return hmac.new(
        (_DOMAIN_SEP + secret).encode("utf-8"),
        body.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()[:16]


def sign_quick_payload(kind: str, wallet_id: int, asset_code: str, val: int, secret: str) -> str:
    """Return an HMAC-authenticated quick-pay payload ``<kind>_<wallet_id>_<asset>_<val>_<16hex>``."""
    body = f"{kind}_{int(wallet_id)}_{asset_code}_{int(val)}"
    if not _QUICK_BODY_RE.match(body):
        raise ValueError(f"invalid quick-pay payload components: {body}")
    return f"{body}_{_tag(body, secret)}"


def verify_quick_payload(
    payload: str,
    secret: str,
    old_secrets: Iterable[str] = (),
) -> tuple[str, int, str, int] | None:
    """Verify an HMAC-signed quick-pay payload and return ``(kind, wallet_id, asset_code, val)`` or None."""
    m = _QUICK_SIGNED_RE.match((payload or "").strip())
    if not m:
        return None
    body, sig = m.group(1), m.group(2)
    keys = [secret, *(s for s in old_secrets if s)]
    if not any(hmac.compare_digest(_tag(body, k), sig) for k in keys):
        return None
    bm = _QUICK_BODY_RE.match(body)
    if not bm:
        return None
    return bm.group(1), int(bm.group(2)), bm.group(3), int(bm.group(4))
