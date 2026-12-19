"""Interface languages (v1.2.0): fa (source), en, ru, ar.

Source texts are the Persian strings in the code. ``tr(text, **kw)`` returns the translation for the
language of the current update (a context variable set per update/notification) and fills ``{p0}``-style
placeholders. A missing translation falls back to Persian, so a new text can never crash the bot.
Commands (/start, /lang, ...) are English in every language.
"""
from __future__ import annotations

import contextvars
import re
from typing import Any

from . import ar, en, ru

LANGS = ("en", "ru", "ar", "fa")
DEFAULT = "fa"
NAMES = {"en": "🇬🇧 English", "ru": "🇷🇺 Русский", "ar": "🇸🇦 العربية", "fa": "🇮🇷 فارسی"}
RTL = frozenset({"fa", "ar"})
_ZW = str.maketrans("", "", "\u200c\u200f\u200e")


def _key(text: str) -> str:
    """Lookup key: invisible joiners/marks removed, so a copy-paste that drops them still matches."""
    return text.translate(_ZW)


CATALOGS: dict[str, dict[str, str]] = {code: {_key(k): v for k, v in cat.T.items()}
                                       for code, cat in (("en", en), ("ru", ru), ("ar", ar))}
_current: contextvars.ContextVar[str] = contextvars.ContextVar("lang", default=DEFAULT)


def norm(code: str | None) -> str | None:
    if not code:
        return None
    c = code.lower().split("-")[0]
    return c if c in LANGS else None


def set_lang(code: str | None) -> contextvars.Token[str]:
    return _current.set(norm(code) or DEFAULT)


def get_lang() -> str:
    return _current.get()


_FIELD = re.compile(r"\{\{|\}\}|\{(p\d+)(?::([^{}]*))?\}")


def _fill(template: str, kw: dict[str, Any]) -> str:
    """Placeholder substitution limited to ``{pN}``/``{pN:spec}`` (plus ``{{``/``}}`` escapes).

    Deliberately not ``str.format``: a template can never reach attributes or indexes of its arguments."""
    def sub(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok == "{{":
            return "{"
        if tok == "}}":
            return "}"
        value = kw[m.group(1)]
        return format(value, m.group(2)) if m.group(2) else str(value)
    return _FIELD.sub(sub, template)


def tr(text: str, **kw: Any) -> str:
    lang = _current.get()
    out = text if lang == DEFAULT else CATALOGS.get(lang, {}).get(_key(text), text)
    return _fill(out, kw)


def N_(text: str) -> str:
    """Marks a text for translation without translating it now (looked up later with ``tr``)."""
    return text


def tr_in(lang: str, text: str, **kw: Any) -> str:
    tok = set_lang(lang)
    try:
        return tr(text, **kw)
    finally:
        _current.reset(tok)
