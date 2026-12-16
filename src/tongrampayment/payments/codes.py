"""Unguessable identifiers.

Tracking codes and challenge IDs use Crockford base32 (no I, L, O, U) because users may read or type them.
Payment-link codes are only ever clicked, so they use a larger case-sensitive alphabet (v1.1.0): 24 random
characters from [A-Za-z0-9] = ~143 bits, far beyond guessing. Older 16-character upper-case link codes
remain valid so links already published keep working.
"""
from __future__ import annotations

import re
import secrets
import string

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_LINK_ALPHABET = string.ascii_letters + string.digits
LINK_CODE_LEN = 24
TRACKING_RE = re.compile(r"^TP[0-9A-HJKMNP-TV-Z]{10}$")
LINK_RE = re.compile(r"^PAY_(?:[0-9A-HJKMNP-TV-Z]{16}|[A-Za-z0-9]{24})$")
CHALLENGE_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{16}$")


def _rand(n: int) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(n))


def new_tracking_code() -> str:
    """'TP' + 50 random bits. Also used verbatim as the on-chain comment (invoice payload)."""
    return "TP" + _rand(10)


def new_link_code() -> str:
    """'PAY_' + 24 mixed-case letters/digits. Always contains upper, lower and a digit (fits /start's 64 chars)."""
    while True:
        code = "".join(secrets.choice(_LINK_ALPHABET) for _ in range(LINK_CODE_LEN))
        if any(c.islower() for c in code) and any(c.isupper() for c in code) and any(c.isdigit() for c in code):
            return "PAY_" + code


def new_challenge_id() -> str:
    return _rand(16)
