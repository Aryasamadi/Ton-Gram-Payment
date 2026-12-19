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
    y = 352
    for idx, (label, val) in enumerate(rows):
        if idx > 0:
            row_svg_parts.append(
                f'<line x1="56" y1="{y - 24}" x2="584" y2="{y - 24}" stroke="#E6EFFA" stroke-width="1"/>'
            )
        mono = ' font-family="ui-monospace,SFMono-Regular,Menlo,monospace"' if label in (
            "Tracking Code", "Transaction Hash", "Promo Applied"
        ) else ""
        row_svg_parts.append(
            f'<text x="56" y="{y}" fill="#5A7290" font-size="13.5" font-weight="600">{_esc(label)}</text>'
            f'<text x="584" y="{y}" text-anchor="end" fill="#081C38" font-size="14.5" font-weight="700"{mono}>'
            f'{_esc(val)}</text>'
        )
        y += 42

    qr_y = max(y + 18, 634)
    total_h = qr_y + 178
    qr_svg = _qr_group(qr_target, 456, qr_y, size=128)
    notch_y = qr_y - 20

    # Exact Ton Gram Payment logo (512x512 geometry scaled to 60x60 at x=48, y=52)
    logo_svg = (
        '<g transform="translate(48 52) scale(0.1172)">'
        '<rect x="24" y="24" width="464" height="464" rx="116" fill="url(#tgp-lbg)"/>'
        '<rect x="24" y="24" width="464" height="464" rx="116" fill="url(#tgp-lglow)"/>'
        '<rect x="30" y="30" width="452" height="452" rx="110" fill="none" stroke="#FFFFFF" stroke-opacity="0.72" stroke-width="8"/>'
        '<circle cx="256" cy="256" r="168" fill="#FFFFFF" fill-opacity="0.10"/>'
        '<path d="M148 158 H256 V382 C249 382 242 378 238 371 L128 190 C120 176 130 158 148 158 Z" fill="#FFFFFF"/>'
        '<path d="M364 158 H256 V382 C263 382 270 378 274 371 L384 190 C392 176 382 158 364 158 Z" fill="#E0F2FE"/>'
        '<path d="M148 158 H364 M256 158 V380" fill="none" stroke="#0082D6" '
        'stroke-opacity="0.22" stroke-width="10" stroke-linecap="round"/>'
        '<g transform="translate(362 356)">'
        '<circle r="58" fill="#FFFFFF"/>'
        '<path d="M-22 2 L-6 18 L24 -16" fill="none" stroke="#0088E8" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>'
        "</g></g>"
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 {total_h}" width="640" height="{total_h}" '
        f'font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica,Arial,sans-serif">'
        "<defs>"
        '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#EFF7FF"/>'
        '<stop offset="100%" stop-color="#DCEEFF"/>'
        "</linearGradient>"
        '<linearGradient id="hdr" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#00A8FF"/>'
        '<stop offset="52%" stop-color="#0084E6"/>'
        '<stop offset="100%" stop-color="#0052CC"/>'
        "</linearGradient>"
        '<linearGradient id="amt-bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#F5FAFF"/>'
        '<stop offset="100%" stop-color="#EAF4FF"/>'
        "</linearGradient>"
        '<linearGradient id="tgp-lbg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#38BDF8"/>'
        '<stop offset="48%" stop-color="#0098EA"/>'
        '<stop offset="100%" stop-color="#0055D4"/>'
        "</linearGradient>"
        '<radialGradient id="tgp-lglow" cx="28%" cy="22%" r="72%">'
        '<stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.44"/>'
        '<stop offset="100%" stop-color="#0055D4" stop-opacity="0"/>'
        "</radialGradient>"
        '<clipPath id="hdr-clip"><rect x="20" y="20" width="600" height="128" rx="24"/></clipPath>'
        "</defs>"
        # Outer luminous background & main white receipt card
        f'<rect width="640" height="{total_h}" rx="30" fill="url(#bg)"/>'
        f'<rect x="20" y="20" width="600" height="{total_h - 40}" rx="26" fill="#FFFFFF" '
        'stroke="#CFE4FA" stroke-width="2"/>'
        # Header banner with soft silk light waves
        '<g clip-path="url(#hdr-clip)">'
        '<rect x="20" y="20" width="600" height="128" fill="url(#hdr)"/>'
        '<circle cx="560" cy="36" r="118" fill="#FFFFFF" fill-opacity="0.12"/>'
        '<circle cx="105" cy="148" r="96" fill="#7DD3FC" fill-opacity="0.18"/>'
        "</g>"
        '<rect x="20" y="120" width="600" height="28" fill="url(#hdr)"/>'
        # Exact Ton Gram Payment logo + brand title
        + logo_svg
        + '<text x="122" y="78" fill="#FFFFFF" font-size="22" font-weight="900" letter-spacing="-0.3">'
        'Ton Gram Payment</text>'
        '<text x="122" y="102" fill="#E0F2FE" font-size="13" font-weight="600">'
        'Verified On-Chain Payment Receipt</text>'
        # Status pill with dot
        f'<rect x="444" y="64" width="150" height="36" rx="18" fill="{badge_bg}"/>'
        f'<circle cx="464" cy="82" r="4.5" fill="{badge_fg}"/>'
        f'<text x="525" y="87" text-anchor="middle" fill="{badge_fg}" font-size="12.5" font-weight="800">'
        f'{_esc(badge_text)}</text>'
        # Amount showcase card
        '<rect x="48" y="172" width="544" height="124" rx="20" fill="url(#amt-bg)" '
        'stroke="#CFE4FA" stroke-width="1.5"/>'
        '<text x="320" y="201" text-anchor="middle" fill="#4B6A8E" font-size="12.5" font-weight="700" '
        'letter-spacing="1.1">AMOUNT PAID</text>'
        f'<text x="320" y="246" text-anchor="middle" fill="#081C38" font-size="35" font-weight="900" '
        f'letter-spacing="-0.6">{_esc(amt_str)}</text>'
        + (
            '<rect x="228" y="260" width="184" height="24" rx="12" fill="#FFFFFF" stroke="#CBE3FA" stroke-width="1"/>'
            f'<text x="320" y="276" text-anchor="middle" fill="#0077CC" font-size="13.5" font-weight="800">'
            f'{_esc(usd_line)}</text>'
            if usd_line else ""
        )
        # Key-value rows
        + "".join(row_svg_parts)
        # Ticket-style side notches + dashed perforation line
        + f'<line x1="42" y1="{notch_y}" x2="598" y2="{notch_y}" stroke="#CBD5E1" '
        'stroke-dasharray="6,6" stroke-width="1.5"/>'
        + f'<circle cx="20" cy="{notch_y}" r="14" fill="url(#bg)"/>'
        + f'<circle cx="620" cy="{notch_y}" r="14" fill="url(#bg)"/>'
        # QR code + trust footer
        + qr_svg
        + f'<g transform="translate(56 {qr_y + 12})">'
        '<circle cx="13" cy="13" r="13" fill="#E0F2FE"/>'
        '<path d="M8 13.5 L11.5 17 L18.5 9.5" fill="none" stroke="#0084E6" stroke-width="2.4" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
        "</g>"
        + f'<text x="90" y="{qr_y + 30}" fill="#081C38" font-size="16" font-weight="800">'
        'Verified On-Chain</text>'
        + f'<text x="56" y="{qr_y + 58}" fill="#446182" font-size="13">'
        'Non-custodial direct wallet transfer.</text>'
        + f'<text x="56" y="{qr_y + 80}" fill="#446182" font-size="13">'
        'Scan QR to inspect status &amp; explorer proof.</text>'
        + f'<text x="56" y="{qr_y + 116}" fill="#0077CC" font-size="12.5" font-weight="800">'
        'Ton Gram Payment · 0% Bot Fee · Privacy-Protected</text>'
        "</svg>"
    )
