# Merchant REST API, Webhooks & Embeddable Checkout Guide

Ton Gram Payment exposes a built-in, non-custodial Merchant REST API (`/api/v1/*`), signed outgoing webhooks, a Telegram Mini App / Web Checkout (`/p/{code}`, `/o/{tracking}`), and a one-line embeddable checkout script (`/checkout.js`) on the same HTTPS domain as your bot.

## 1. Getting an API Key

1. Open your bot in Telegram → **My Profile** (`👤 پروفایل من`) → **Merchant API Keys** (`🔑 کلید API فروشگاه`).
2. Tap **Create new API key**. Copy the `tgp_live_...` token (shown once, stored only as a SHA-256 hash).
3. Pass it in the `Authorization: Bearer tgp_live_...` header from your backend server (never expose it in frontend JavaScript).

## 2. REST API Endpoints

Base URL: `https://<your-domain>/api/v1`

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/me` | Bearer | Account info and verified wallets |
| `GET` | `/api/v1/links` | Bearer | List your payment links |
| `POST` | `/api/v1/links` | Bearer | Create a payment link (`asset`, `amount` or `usd_cents`, `title`, `webhook_url`, `return_url`, `max_uses`) |
| `POST` | `/api/v1/orders` | Bearer | Create a tracked payment order for a link (`link_code`, optional `amount`, `payer_label`) |
| `GET` | `/api/v1/orders/{tracking}` | Bearer | Full status and on-chain details of an order |
| `GET` | `/api/v1/public/orders/{tracking}?lang=en` | Public | Safe live status payload used by Web Checkout / Mini App |

### Example: Create an Order (cURL)

```bash
curl -X POST https://pay.example.com/api/v1/orders \
  -H "Authorization: Bearer tgp_live_YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"link_code": "PL12345678", "payer_label": "order-42"}'
```

Response (`201 Created`):

```json
{
  "intent_id": "a1b2c3d4-...",
  "tracking_code": "TP9X8Y7Z6W5V",
  "status": "created",
  "asset": "TON",
  "amount": "2.5",
  "recipient_address": "UQ...",
  "comment": "TP9X8Y7Z6W5V",
  "expires_at": 1766000000,
  "checkout_url": "https://pay.example.com/o/TP9X8Y7Z6W5V",
  "deep_links": {
    "ton": "ton://transfer/...",
    "tonkeeper": "https://app.tonkeeper.com/transfer/..."
  }
}
```

## 3. Verifying Outgoing Webhooks (`X-TGP-Signature`)

When you attach an HTTPS webhook URL to a payment link (in Telegram or via `POST /api/v1/links`), the bot generates a per-link signing secret (`whsec_...`) and sends signed JSON `POST` requests on payment events (`payment.confirmed`, `payment.overpaid`, `payment.underpaid`, `payment.expired`, `payment.failed`, `payment.bounced`, `payment.duplicate`).

Headers sent on every delivery:
- `X-TGP-Event`: e.g. `payment.confirmed`
- `X-TGP-Timestamp`: Unix timestamp (seconds)
- `X-TGP-Delivery`: unique delivery ID
- `X-TGP-Signature`: `sha256=<hex>` computed as `HMAC-SHA256(secret, f"{timestamp}.{raw_body}")`

### Python Verification

```python
import hashlib, hmac, time

def verify_tgp_webhook(secret: str, timestamp: str, raw_body: bytes, signature: str) -> bool:
    if abs(time.time() - int(timestamp)) > 300:
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)
```

### Node.js Verification

```js
const crypto = require("crypto");

function verifyTgpWebhook(secret, timestamp, rawBody, signature) {
  if (Math.abs(Date.now() / 1000 - Number(timestamp)) > 300) return false;
  const expected = "sha256=" + crypto
    .createHmac("sha256", secret)
    .update(`${timestamp}.`)
    .update(rawBody)
    .digest("hex");
  return crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signature));
}
```

## 4. One-Line Embeddable Checkout (`/checkout.js`)

Drop a single script tag on any HTML page, WordPress site, or storefront:

```html
<script src="https://pay.example.com/checkout.js" defer></script>
<button data-tgp-link="PL12345678" data-tgp-lang="en">
  Pay with TON / USDT
</button>
```

Clicking the button opens a responsive modal with QR code, live countdown timer, and automatic on-chain confirmation detection.
