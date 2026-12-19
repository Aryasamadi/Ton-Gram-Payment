"""Zero-dependency branded SVG receipt card renderer (v2.2.0).

Generates a crisp white-and-TON-blue vector receipt with embedded QR code (via ``services.qr``).
Never includes private user identifiers (numeric Telegram IDs or hidden usernames); uses only
privacy-safe snapshots already stored on the Intent.
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import html

from ..assets import format_amount, get_asset
from ..store.models import Intent
from .prices import fmt_usd, usd_value
from .qr import encode_matrix

_STATUS_META: dict[str, tuple[str, str, str]] = {
    "confirmed": ("CONFIRMED", "#059669", "#ECFDF5"),
    "overpaid": ("OVERPAID", "#059669", "#ECFDF5"),
    "underpaid": ("UNDERPAID", "#D97706", "#FFFBEB"),
    "pending_verification": ("VERIFYING", "#0284C7", "#F0F9FF"),
    "submitted": ("SUBMITTED", "#0284C7", "#F0F9FF"),
    "awaiting_payment": ("AWAITING", "#0284C7", "#F0F9FF"),
    "created": ("CREATED", "#64748B", "#F1F5F9"),
    "expired": ("EXPIRED", "#DC2626", "#FEF2F2"),
    "failed": ("FAILED", "#DC2626", "#FEF2F2"),
    "needs_review": ("IN REVIEW", "#D97706", "#FFFBEB"),
    "refund_required": ("REFUND REQ", "#DC2626", "#FEF2F2"),
}


def _esc(val: str | None) -> str:
    return html.escape((val or "—").strip() or "—", quote=True)


def _short_hash(h: str | None) -> str:
    if not h:
        return "—"
    if len(h) <= 18:
        return h
    return f"{h[:10]}…{h[-8:]}"


def _qr_group(payload: str, x0: int, y0: int, size: int = 124) -> str:
    """Render QR modules as a single SVG <g> positioned at (x0, y0) with exact pixel width."""
    try:
        mat = encode_matrix(payload[:240])
    except ValueError:
        mat = encode_matrix(payload[:64])
    n = len(mat)
    border = 2
    total = n + 2 * border
    cell = size / total
    rects: list[str] = []
    for r, row in enumerate(mat):
        y = y0 + (r + border) * cell
        for c, dark in enumerate(row):
            if dark:
                x = x0 + (c + border) * cell
                rects.append(f"M{x:.2f},{y:.2f}h{cell:.2f}v{cell:.2f}h-{cell:.2f}z")
    return (
        f'<rect x="{x0}" y="{y0}" width="{size}" height="{size}" rx="12" fill="#FFFFFF" '
        f'stroke="#E2E8F0" stroke-width="1.5"/>'
        f'<path fill="#0F172A" d="{"".join(rects)}"/>'
    )


def render_receipt_svg(
    it: Intent,
    *,
    verify_url: str | None = None,
    explorer_url: str | None = None,
) -> str:
    """Render a self-contained 640x820 SVG receipt card for ``it``."""
    asset = get_asset(it.asset)
    paid_units = it.received_nano if it.received_nano is not None else it.amount_nano
    amt_str = f"{format_amount(paid_units, it.asset)} {asset.symbol}"

    usd_line = ""
    if it.usd_rate:
        try:
            uv = usd_value(paid_units, it.asset, Decimal(it.usd_rate))
            usd_line = f"≈ {fmt_usd(uv)} USD" if uv is not None else ""
        except Exception:  # noqa: BLE001
            usd_line = ""
    elif it.usd_price_cents:
        usd_line = f"≈ ${it.usd_price_cents / 100:.2f} USD"

    badge_text, badge_fg, badge_bg = _STATUS_META.get(
        it.status, (it.status.upper()[:14], "#475569", "#F1F5F9")
    )

    ts = it.confirmed_at or it.updated_at or it.created_at
    date_str = datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%d %H:%M UTC") if ts else "—"

    rows: list[tuple[str, str]] = [
        ("Tracking Code", it.tracking_code),
        ("Recipient", (it.recipient_name_snapshot or "—")[:34]),
        ("Payer", (it.payer_name_snapshot or "—")[:34]),
        ("Asset / Network", f"{asset.symbol} · {asset.network.upper()}"),
    ]
    if it.promo_code:
        rows.append(("Promo Applied", it.promo_code))
    if it.matched_tx_hash:
        rows.append(("Transaction Hash", _short_hash(it.matched_tx_hash)))
    rows.append(("Timestamp", date_str))

    qr_target = verify_url or explorer_url or it.tracking_code

    row_svg_parts: list[str] = []
    y = 332
    for idx, (label, val) in enumerate(rows):
        if idx > 0:
            row_svg_parts.append(
                f'<line x1="56" y1="{y - 24}" x2="584" y2="{y - 24}" stroke="#E2E8F0" stroke-width="1"/>'
            )
        mono = ' font-family="ui-monospace,SFMono-Regular,Menlo,monospace"' if label in (
            "Tracking Code", "Transaction Hash", "Promo Applied"
        ) else ""
        row_svg_parts.append(
            f'<text x="56" y="{y}" fill="#64748B" font-size="14" font-weight="600">{_esc(label)}</text>'
            f'<text x="584" y="{y}" text-anchor="end" fill="#0F172A" font-size="15" font-weight="700"{mono}>'
            f'{_esc(val)}</text>'
        )
        y += 44

    qr_y = max(y + 12, 626)
    total_h = qr_y + 168
    qr_svg = _qr_group(qr_target, 456, qr_y, size=128)

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 {total_h}" width="640" height="{total_h}" '
        f'font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica,Arial,sans-serif">'
        "<defs>"
        '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#F8FAFC"/>'
        '<stop offset="100%" stop-color="#EFF6FF"/>'
        "</linearGradient>"
        '<linearGradient id="hdr" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#0088CC"/>'
        '<stop offset="100%" stop-color="#005599"/>'
        "</linearGradient>"
        "</defs>"
        f'<rect width="640" height="{total_h}" rx="28" fill="url(#bg)"/>'
        f'<rect x="20" y="20" width="600" height="{total_h - 40}" rx="24" fill="#FFFFFF" '
        'stroke="#DBEAFE" stroke-width="2"/>'
        # Header banner
        '<rect x="20" y="20" width="600" height="124" rx="24" fill="url(#hdr)"/>'
        '<rect x="20" y="116" width="600" height="28" fill="url(#hdr)"/>'
        # TON emblem circle
        '<circle cx="76" cy="82" r="26" fill="rgba(255,255,255,0.18)"/>'
        '<path d="M76 64 L90 79 L76 102 L62 79 Z" fill="none" stroke="#FFFFFF" stroke-width="2.6" '
        'stroke-linejoin="round"/>'
        '<line x1="76" y1="64" x2="76" y2="102" stroke="#FFFFFF" stroke-width="2" opacity="0.85"/>'
        '<text x="116" y="76" fill="#FFFFFF" font-size="22" font-weight="800">TonGram Pay</text>'
        '<text x="116" y="100" fill="#DBEAFE" font-size="13" font-weight="500">'
        'On-Chain Payment Receipt</text>'
        # Status pill
        f'<rect x="448" y="64" width="144" height="34" rx="17" fill="{badge_bg}"/>'
        f'<text x="520" y="86" text-anchor="middle" fill="{badge_fg}" font-size="13" font-weight="800">'
        f'{_esc(badge_text)}</text>'
        # Amount showcase
        '<rect x="48" y="168" width="544" height="114" rx="18" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1.5"/>'
        '<text x="320" y="198" text-anchor="middle" fill="#64748B" font-size="13" font-weight="600">'
        'AMOUNT PAID</text>'
        f'<text x="320" y="242" text-anchor="middle" fill="#0F172A" font-size="34" font-weight="800">'
        f'{_esc(amt_str)}</text>'
        + (
            f'<text x="320" y="268" text-anchor="middle" fill="#0284C7" font-size="15" font-weight="700">'
            f'{_esc(usd_line)}</text>'
            if usd_line else ""
        )
        # Key-value rows
        + "".join(row_svg_parts)
        # Footer divider + QR + trust note
        + f'<line x1="48" y1="{qr_y - 16}" x2="592" y2="{qr_y - 16}" stroke="#CBD5E1" '
        'stroke-dasharray="5,5" stroke-width="1.5"/>'
        + qr_svg
        + f'<text x="56" y="{qr_y + 34}" fill="#0F172A" font-size="16" font-weight="800">'
        'Verified On-Chain</text>'
        + f'<text x="56" y="{qr_y + 60}" fill="#475569" font-size="13">'
        'Non-custodial direct wallet transfer.</text>'
        + f'<text x="56" y="{qr_y + 82}" fill="#475569" font-size="13">'
        'Scan QR to inspect status &amp; explorer proof.</text>'
        + f'<text x="56" y="{qr_y + 114}" fill="#94A3B8" font-size="12" font-weight="600">'
        '0% Bot Fee · Privacy-Protected Receipt</text>'
        "</svg>"
    )
