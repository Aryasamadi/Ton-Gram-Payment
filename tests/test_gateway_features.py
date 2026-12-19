"""v2.1.0 tests: QR generator, Web Checkout, Merchant REST API, HMAC outgoing webhooks, VIP paywall, and price fallback."""
from __future__ import annotations

import json
import re
import unittest
from dataclasses import replace
from decimal import Decimal

import httpx
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from tests.fakes import msg, rand_addr, tx
from tests.test_bot_flows import Base
from tongrampayment.services.notifier import Notifier
from tongrampayment.services.prices import PriceService
from tongrampayment.services.qr import encode_matrix, qr_png, qr_svg
from tongrampayment.services.webhooks import (WebhookDispatcher, WebhookUrlError, sign_payload,
                                              validate_webhook_url)
from tongrampayment.store.models import Cursor
from tongrampayment.web_gateway import attach_web_gateway, generate_api_key

TON = 10 ** 9


class QrTests(unittest.TestCase):
    def test_qr_svg_and_png(self):
        payload = "ton://transfer/UQBSzBN6cnxDwDjn_IQXqgU8OJXUMcol9pxyL-yLkpKzYpKR?amount=1000000000&text=TP0000000001"
        mat = encode_matrix(payload)
        self.assertEqual(len(mat), len(mat[0]))
        self.assertGreaterEqual(len(mat), 21)
        svg = qr_svg(payload)
        self.assertTrue(svg.startswith("<svg "))
        self.assertIn("</svg>", svg)
        png = qr_png(payload)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(png), 200)


class WebhookSecurityTests(unittest.TestCase):
    def test_validate_webhook_url_blocks_ssrf(self):
        self.assertEqual(validate_webhook_url("https://shop.example.com/hook"), "https://shop.example.com/hook")
        for bad in (
            "http://shop.example.com/hook",
            "https://localhost/hook",
            "https://127.0.0.1/hook",
            "https://10.0.0.5/hook",
            "https://192.168.1.10/hook",
            "https://user:pass@shop.example.com/hook",
            "https://internal-service/hook",
        ):
            with self.assertRaises(WebhookUrlError, msg=bad):
                validate_webhook_url(bad)

    def test_hmac_signature(self):
        sig = sign_payload("whsec_abc", 1700000000, b'{"event":"payment.confirmed"}')
        self.assertTrue(sig.startswith("sha256="))
        self.assertEqual(len(sig), 7 + 64)


class PriceFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_binance_fallback_for_trx(self):
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.host)
            if request.url.host == "data-api.binance.vision":
                return httpx.Response(200, json={
                    "symbol": "TRXUSDT", "lastPrice": "0.2450",
                    "bidPrice": "0.2449", "askPrice": "0.2451",
                })
            return httpx.Response(429)

        ps = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        try:
            self.assertEqual(await ps.usd_rate("TRX"), Decimal("0.2450"))
            self.assertEqual(calls, ["api.coingecko.com", "data-api.binance.vision"])
        finally:
            await ps.aclose()


class GatewayAndPaywallFlowTests(Base):
    async def test_web_checkout_and_merchant_rest_api(self):
        addr, link = await self.make_receiver()
        self.s = replace(self.s, webhook_public_url="https://pay.example.com")
        app = web.Application()
        attach_web_gateway(app, store=self.store, engine=self.engine, settings=self.s, box=self.box)
        async with TestClient(TestServer(app)) as client:
            # 1. Public Web Checkout page
            r = await client.get(f"/p/{link.code}?lang=en")
            self.assertEqual(r.status, 200)
            html_body = await r.text()
            self.assertIn("1 TON", html_body)
            self.assertIn("Continue to payment address", html_body)

            # 2. Guest payer creates an order from browser
            r2 = await client.post(f"/p/{link.code}/order?lang=en", data={"payer": "Browser Guest"}, allow_redirects=False)
            self.assertEqual(r2.status, 302)
            loc = r2.headers["Location"]
            self.assertTrue(loc.startswith("/o/"))
            tracking = loc.split("/o/")[1].split("?")[0]

            # 3. Live order checkout page has inline SVG QR & polling
            r3 = await client.get(loc)
            self.assertEqual(r3.status, 200)
            order_html = await r3.text()
            self.assertIn("<svg ", order_html)
            self.assertIn(tracking, order_html)

            # 4. Public status API returns non-sensitive order status
            r4 = await client.get(f"/api/v1/public/orders/{tracking}")
            self.assertEqual(r4.status, 200)
            st = await r4.json()
            self.assertEqual(st["tracking_code"], tracking)
            self.assertEqual(st["status"], "created")
            self.assertEqual(st["amount_units"], TON)

            # 5. Merchant REST API auth & endpoints
            r_unauth = await client.get("/api/v1/me")
            self.assertEqual(r_unauth.status, 401)

            raw_key, key_hash, hint = generate_api_key()
            k = await self.store.create_api_key(2, "shop", key_hash, hint)
            hdr = {"Authorization": f"Bearer {raw_key}"}

            r_me = await client.get("/api/v1/me", headers=hdr)
            self.assertEqual(r_me.status, 200)
            self.assertEqual((await r_me.json())["telegram_id"], 2)

            r_lnk = await client.post("/api/v1/links", headers=hdr, json={
                "asset": "TON", "amount": "2.5", "webhook_url": "https://shop.example.com/wh",
            })
            self.assertEqual(r_lnk.status, 201)
            lnk_data = await r_lnk.json()
            self.assertTrue(lnk_data["web_url"].startswith("https://pay.example.com/p/"))
            self.assertTrue(lnk_data["webhook_secret"].startswith("whsec_"))

            r_ord = await client.post("/api/v1/orders", headers=hdr, json={
                "link_code": lnk_data["code"], "payer_label": "Order #42",
            })
            self.assertEqual(r_ord.status, 201)
            ord_data = await r_ord.json()
            self.assertEqual(ord_data["amount"], "2.5")
            self.assertTrue(ord_data["checkout_url"].startswith("https://pay.example.com/o/"))

            r_get = await client.get(f"/api/v1/orders/{ord_data['tracking_code']}", headers=hdr)
            self.assertEqual(r_get.status, 200)
            self.assertEqual((await r_get.json())["payer_name"], "Order #42")

            # Revoked key is rejected
            await self.store.revoke_api_key(2, k.id)
            r_rev = await client.get("/api/v1/me", headers=hdr)
            self.assertEqual(r_rev.status, 401)

    async def test_telegram_qr_webhook_vip_and_api_key_flows(self):
        addr, link = await self.make_receiver()
        received: list[tuple[str, dict[str, str], bytes]] = []

        def wh_handler(req: httpx.Request) -> httpx.Response:
            received.append((str(req.url), dict(req.headers), req.content))
            return httpx.Response(200, text="ok")

        dispatcher = WebhookDispatcher(
            self.store, self.box,
            client=httpx.AsyncClient(transport=httpx.MockTransport(wh_handler)),
            clock=self.clock, check_dns=False,
        )
        self.bot.webhooks = dispatcher
        try:
            # 1. Link QR code button sends PNG photo
            await self.cb(2, f"l:qr:{link.id}")
            self.assertEqual(len(self.api.photos), 1)
            self.assertTrue(self.api.photos[0][2].startswith(b"\x89PNG\r\n\x1a\n"))

            # 2. Configure webhook from Telegram + test ping
            await self.cb(2, f"l:wh:{link.id}")
            await self.cb(2, f"l:whs:{link.id}")
            await self.text(2, "https://merchant.example.com/tgp")
            m = re.search(r"whsec_[A-Za-z0-9_-]+", self.api.last_text())
            self.assertIsNotNone(m)
            secret = m.group(0)
            await self.cb(2, f"l:wht:{link.id}")
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0][1]["x-tgp-event"], "webhook.test")
            ts_hdr = int(received[0][1]["x-tgp-timestamp"])
            self.assertEqual(received[0][1]["x-tgp-signature"], sign_payload(secret, ts_hdr, received[0][2]))

            # 3. Connect VIP channel from Telegram: non-admin caller must be rejected!
            self.api.chats[-1001234567890] = {"id": -1001234567890, "title": "Alpha VIP"}
            self.api.members[(-1001234567890, 123456789)] = "administrator"
            await self.cb(2, f"l:vip:{link.id}")
            await self.cb(2, f"l:vips:{link.id}")
            await self.text(2, "-1001234567890")
            self.assertIsNone((await self.store.get_link(link.id)).vip_chat_id)

            # Now make caller (user 2) admin of the channel -> succeeds
            self.api.members[(-1001234567890, 2)] = "administrator"
            await self.text(2, "-1001234567890")
            updated_link = await self.store.get_link(link.id)
            self.assertEqual(updated_link.vip_chat_id, -1001234567890)
            self.assertEqual(updated_link.vip_chat_title, "Alpha VIP")

            # Set 30-day VIP duration
            await self.cb(2, f"l:vipdur:{link.id}:30")
            self.assertEqual((await self.store.get_link(link.id)).vip_duration_days, 30)

            # 4. Payer pays -> confirms on-chain -> receives VIP single-use invite + timed membership + signed webhook!
            await self.text(1, f"/start {link.code}")
            await self.cb(1, f"pay:go:{link.id}")
            it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
            await self.cb(1, f"pay:qr:{it.tracking_code}")
            self.assertEqual(len(self.api.photos), 2)

            await self.store.save_cursor(Cursor(addr.raw, 0, None, min_utime=0))
            self.engine.s = replace(self.engine.s, allow_comment_only_confirmation=True)
            self.chain.add(tx(account=addr.raw, utime=int(self.clock()),
                              in_msg=msg(src=rand_addr("buyer").raw, dst=addr.raw, value=TON, comment=it.comment)))
            await self.engine.scan_account(addr.raw)

            notifier = Notifier(self.api, self.store, self.s, clock=self.clock, webhooks=dispatcher)
            n0 = len(self.api.sent)
            await notifier.run_once()
            payer_msgs = [(t, mk) for c, t, mk in self.api.sent[n0:] if c == 1]
            self.assertTrue(any("Alpha VIP" in t for t, _ in payer_msgs))
            self.assertTrue(any("https://t.me/+vip_" in json.dumps(mk) for _, mk in payer_msgs))
            self.assertEqual(len(self.api.invite_links), 1)
            self.assertEqual(self.api.invite_links[0][1], 1)  # member_limit=1
            self.assertEqual(len(self.store.vip_memberships), 1)

            # Worker dispatches the signed payment.confirmed webhook
            sent = await dispatcher.run_once()
            self.assertEqual(sent, 1)
            self.assertEqual(received[-1][1]["x-tgp-event"], "payment.confirmed")
            ev_body = json.loads(received[-1][2])
            self.assertEqual(ev_body["tracking_code"], it.tracking_code)
            self.assertEqual(ev_body["status"], "confirmed")

            # 5. Merchant Analytics screen in Telegram
            await self.cb(2, "u:stats:30")
            self.assertIn("100.0%", self.api.last_text())

            # 6. Merchant API key create (optional name prompt) & revoke (2-step confirm) from Telegram
            await self.cb(2, "api:menu")
            await self.cb(2, "api:new")
            await self.text(2, "Main Shop")
            self.assertIn("tgp_live_", self.api.last_text())
            self.assertIn("Main Shop", self.api.last_text())
            keys = await self.store.list_api_keys(2)
            self.assertEqual(len(keys), 1)
            self.assertEqual(keys[0].label, "Main Shop")
            await self.cb(2, f"api:revc:{keys[0].id}")
            self.assertEqual(len(await self.store.list_api_keys(2)), 1)  # not revoked before confirmation
            await self.cb(2, f"api:rev:{keys[0].id}")
            self.assertEqual(await self.store.list_api_keys(2), [])
        finally:
            await dispatcher.aclose()

    async def test_checkout_js_limited_seats_and_api_validation(self):
        _, link = await self.make_receiver()
        raw_key, key_hash, hint = generate_api_key()
        await self.store.create_api_key(2, "shop", key_hash, hint)
        hdr = {"Authorization": f"Bearer {raw_key}"}

        app = web.Application()
        attach_web_gateway(app, store=self.store, engine=self.engine, settings=self.s, box=self.box)
        async with TestClient(TestServer(app)) as client:
            # /checkout.js serves embeddable widget script
            r_js = await client.get("/checkout.js")
            self.assertEqual(r_js.status, 200)
            self.assertIn("TonGramPay", await r_js.text())

            # Invalid integer inputs return 400 (never 500)
            r_bad_w = await client.post("/api/v1/links", headers=hdr, json={"asset": "TON", "wallet_id": "abc"})
            self.assertEqual(r_bad_w.status, 400)
            r_bad_u = await client.post("/api/v1/links", headers=hdr, json={"asset": "TON", "usd_cents": "xyz"})
            self.assertEqual(r_bad_u.status, 400)

            # Create link with max_uses=1 and return_url
            r_lk = await client.post("/api/v1/links", headers=hdr, json={
                "asset": "TON", "amount": "1", "max_uses": 1, "return_url": "https://shop.example.com/done",
            })
            self.assertEqual(r_lk.status, 201)
            lk_data = await r_lk.json()
            self.assertEqual(lk_data["max_uses"], 1)
            self.assertEqual(lk_data["return_url"], "https://shop.example.com/done")

            # Order page includes Telegram Mini App SDK, countdown, and ?lang= in polling
            r_ord = await client.post("/api/v1/orders", headers=hdr, json={"link_code": lk_data["code"]})
            self.assertEqual(r_ord.status, 201)
            trk = (await r_ord.json())["tracking_code"]
            r_pg = await client.get(f"/o/{trk}?lang=fa")
            html_pg = await r_pg.text()
            self.assertEqual(r_pg.status, 200)
            self.assertIn("telegram-web-app.js", html_pg)
            self.assertIn("?lang=", html_pg)
            self.assertIn("https://shop.example.com/done", html_pg)

    async def test_trongrid_automatic_system_fallback(self):
        from tongrampayment.tron.trongrid import TronGrid

        calls: list[str | None] = []

        def handler(req: httpx.Request) -> httpx.Response:
            key_hdr = req.headers.get("tron-pro-api-key")
            calls.append(key_hdr)
            if key_hdr == "user-bad-key":
                return httpx.Response(429, json={"error": "rate limited"})
            return httpx.Response(200, json={"block_header": {"raw_data": {"number": 777777, "timestamp": 1_800_000_000_000}}})

        tg = TronGrid("https://api.trongrid.io", "user-bad-key", transport=httpx.MockTransport(handler))
        try:
            num, ts = await tg.solid_head()
            self.assertEqual(num, 777777)
            self.assertEqual(ts, 1_800_000_000)
            self.assertEqual(calls, ["user-bad-key", None])  # primary keyed -> fallback public
        finally:
            await tg.aclose()
