"""Comprehensive Phase 2 tests: Promo codes (with atomic concurrency), Public Donate pages,
Telegram Inline Mode, POS Keypad mode, Branded Receipt Card SVG + privacy, Non-custodial Swap
quote & Send links (STON.fi + outage fallback), TON Connect manifest, and Caddyfile routing."""
from __future__ import annotations

import asyncio
from decimal import Decimal
from pathlib import Path
import time
import unittest
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import httpx

from tongrampayment.payments.codes import new_link_code, new_tracking_code
from tongrampayment.payments.engine import PaymentError
from tongrampayment.services.receipt_card import render_receipt_svg
from tongrampayment.services.swap import SwapService, build_ton_send_links
from tongrampayment.store.models import Intent, PaymentLink
from tongrampayment.ton.address import Address
from tongrampayment.web_gateway import attach_web_gateway
from tests.test_bot_flows import Base
from tests.test_miniapp import _sign_init_data


class _FakePrices:
    def __init__(self, ton_usd: Decimal = Decimal("5.0")) -> None:
        self._ton = ton_usd

    async def usd_rate(self, asset: str) -> Decimal | None:
        if asset in ("USDT_TON", "USDT_TRON"):
            return Decimal("1")
        if asset == "TON":
            return self._ton
        if asset == "TRX":
            return Decimal("0.20")
        return None

    async def market_snapshot(self, *, force: bool = False) -> list[dict[str, Any]]:
        return [{"symbol": "TON", "name": "Toncoin", "supported": True, "price": float(self._ton), "change_24h": 1.2}]


class Phase2Tests(Base):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.engine.prices = _FakePrices(Decimal("5.0"))
        self.recipient = Address(0, bytes([0x11] * 32))

    def _make_app(self, *, swap: SwapService | None = None) -> web.Application:
        app = web.Application()
        attach_web_gateway(
            app,
            store=self.store,
            engine=self.engine,
            settings=self.s,
            box=self.box,
            swap=swap,
        )
        return app

    async def _seed_merchant(self, uid: int = 2001, name: str = "Sara Creator", username: str = "sara_secret") -> Any:
        now = self.clock()
        await self.store.upsert_user(uid, username, "Sara", None)
        await self.store.set_language(uid, "fa")
        await self.store.accept_terms(uid, now)
        await self.store.register_user(uid, name)
        w = await self.store.add_wallet(
            uid, self.recipient.raw, self.recipient.friendly(bounceable=False),
            label="Main", status="verified", method="micro_payment",
        )
        await self.store.set_default_wallet(uid, w.id)
        return w

    def _hdr(self, uid: int = 2001, first_name: str = "Sara") -> dict[str, str]:
        return {"X-Telegram-Init-Data": _sign_init_data(self.s.bot_token, {"id": uid, "first_name": first_name})}

    # ------------------------------------------------------------ Promo Codes
    async def test_promo_crud_discount_checkout_and_expiry(self) -> None:
        w = await self._seed_merchant(2001)
        link = await self.store.create_link(PaymentLink(
            0, new_link_code(), 2001, w.id, w.address_raw, "Course",
            10_000_000_000, asset="TON",  # 10 TON
        ))
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            # Auth required
            r0 = await cli.get("/api/app/promos")
            self.assertEqual(r0.status, 401)

            # Create 20% off promo
            r1 = await cli.post("/api/app/promos", headers=self._hdr(2001),
                                json={"code": "SAVE20", "discount_percent": 20, "max_uses": 5})
            self.assertEqual(r1.status, 201)
            promo_id = (await r1.json())["id"]

            # Duplicate returns 409
            r_dup = await cli.post("/api/app/promos", headers=self._hdr(2001),
                                   json={"code": "save20", "discount_percent": 10})
            self.assertEqual(r_dup.status, 409)

            # Out of range discount returns 400
            r_bad = await cli.post("/api/app/promos", headers=self._hdr(2001),
                                   json={"code": "FREE100", "discount_percent": 99})
            self.assertEqual(r_bad.status, 400)

            # Checkout page shows collapsible promo input
            rp = await cli.get(f"/p/{link.code}?lang=en")
            self.assertEqual(rp.status, 200)
            html_p = await rp.text()
            self.assertIn('name="promo"', html_p)

            # Submit Web Checkout order with promo SAVE20 -> 10 TON * 80% = 8 TON
            ro = await cli.post(f"/p/{link.code}/order",
                                data={"payer": "Alice", "promo": "save20"}, allow_redirects=False)
            self.assertEqual(ro.status, 302)
            loc = ro.headers["Location"]
            tracking = loc.split("/o/")[1].split("?")[0]
            it = await self.store.get_intent_by_tracking(tracking)
            self.assertIsNotNone(it)
            assert it is not None
            self.assertEqual(it.amount_nano, 8_000_000_000)
            self.assertEqual(it.promo_code, "SAVE20")

            # Verify used_count incremented to 1
            rl = await cli.get("/api/app/promos", headers=self._hdr(2001))
            promos = (await rl.json())["promos"]
            self.assertEqual(len(promos), 1)
            self.assertEqual(promos[0]["used_count"], 1)

            # Delete disables promo
            rd = await cli.delete(f"/api/app/promos/{promo_id}", headers=self._hdr(2001))
            self.assertEqual(rd.status, 200)
            with self.assertRaises(PaymentError):
                await self.engine.create_guest_intent(link, 10_000_000_000, promo_code="SAVE20")

            # Expired promo rejected cleanly
            await self.store.create_promo_code(2001, "EXPIRED10", 10, expires_at=self.clock() - 10)
            with self.assertRaises(PaymentError):
                await self.engine.create_guest_intent(link, 10_000_000_000, promo_code="EXPIRED10")

    async def test_promo_atomic_concurrency_max_uses(self) -> None:
        w = await self._seed_merchant(2002)
        link = await self.store.create_link(PaymentLink(
            0, "PAYCONC12345", 2002, w.id, w.address_raw, "Limited Drop",
            10_000_000_000, asset="TON",
        ))
        await self.store.create_promo_code(2002, "FLASH50", 50, max_uses=3)

        async def _try_one(idx: int) -> bool:
            try:
                it = await self.engine.create_guest_intent(
                    link, 10_000_000_000, payer_label=f"Buyer-{idx}", promo_code="FLASH50",
                )
                self.assertEqual(it.amount_nano, 5_000_000_000)
                return True
            except PaymentError:
                return False

        results = await asyncio.gather(*(_try_one(i) for i in range(15)))
        self.assertEqual(sum(results), 3)
        p = await self.store.get_promo_code(2002, "FLASH50")
        assert p is not None
        self.assertEqual(p.used_count, 3)

    # ------------------------------------------------------------ Donate Page
    async def test_donate_page_api_web_and_bot_start(self) -> None:
        await self._seed_merchant(2010, name="Arya Studio", username="arya_private_handle")
        await self._seed_merchant(2011, name="Other User", username="other_u")
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            # Set donate profile via Mini App API
            r1 = await cli.post("/api/app/donate", headers=self._hdr(2010),
                                json={"slug": "arya_art", "bio": "Building open-source TON tools"})
            self.assertEqual(r1.status, 200)
            j1 = await r1.json()
            self.assertEqual(j1["donate_slug"], "arya_art")
            self.assertIn("start=d_arya_art", j1["donate_bot_url"])

            # Collision by another user returns 409
            r_col = await cli.post("/api/app/donate", headers=self._hdr(2011),
                                   json={"slug": "ARYA_ART", "bio": "stolen"})
            self.assertEqual(r_col.status, 409)

            # Public donate page renders privacy-safely (no telegram_id or hidden username!)
            rd = await cli.get("/d/arya_art?lang=en")
            self.assertEqual(rd.status, 200)
            html_d = await rd.text()
            self.assertIn("Arya Studio", html_d)
            self.assertIn("Building open-source TON tools", html_d)
            self.assertNotIn("2010", html_d)
            self.assertNotIn("arya_private_handle", html_d)

            # Create $10 TON donate order -> at $5/TON = 2 TON
            ro = await cli.post("/d/arya_art/order",
                                data={"usd": "10", "asset": "TON", "payer": "Fan1"}, allow_redirects=False)
            self.assertEqual(ro.status, 302)
            tracking = ro.headers["Location"].split("/o/")[1].split("?")[0]
            it = await self.store.get_intent_by_tracking(tracking)
            assert it is not None
            self.assertEqual(it.recipient_user_id, 2010)
            self.assertEqual(it.amount_nano, 2_000_000_000)
            self.assertEqual(it.payer_name_snapshot, "Fan1")

        # Bot deep link /start d_arya_art
        await self.store.upsert_user(3010, "supporter", "Sup", None)
        await self.store.set_language(3010, "fa")
        await self.store.accept_terms(3010, self.clock())
        await self.text(3010, "/start d_arya_art")
        sent = [txt for cid, txt, _ in self.api.sent if cid == 3010]
        self.assertTrue(any("Arya Studio" in s for s in sent))

    # ------------------------------------------------------------ Inline Mode
    async def test_inline_mode_verified_and_unverified(self) -> None:
        # 1. Unverified user gets switch_pm button
        await self.store.upsert_user(4001, "newbie", "New", None)
        await self.bot.handle_update(self.upd("inline_query", {
            "id": "iq_1", "from": {"id": 4001, "first_name": "New"}, "query": "5 TON",
        }))
        ans1 = [a for a in getattr(self.api, "inline_answers", []) if a["inline_query_id"] == "iq_1"]
        self.assertEqual(len(ans1), 1)
        self.assertEqual(ans1[0]["results"], [])
        self.assertIsNotNone(ans1[0]["button"])

        # 2. Verified user typing "10 TON Coffee" gets instant invoice with zero DB link pollution
        w = await self._seed_merchant(4002, name="Mina Shop", username="mina_hidden")
        await self.store.set_donate_profile(4002, "mina_tips", "Coffee fund")
        links_before = len(await self.store.list_links(4002))
        await self.bot.handle_update(self.upd("inline_query", {
            "id": "iq_2", "from": {"id": 4002, "first_name": "Mina"}, "query": "10 TON Coffee",
        }))
        ans2 = [a for a in getattr(self.api, "inline_answers", []) if a["inline_query_id"] == "iq_2"]
        self.assertEqual(len(ans2), 1)
        res2 = ans2[0]["results"]
        self.assertTrue(any("10 TON" in r["title"] for r in res2))
        self.assertEqual(len(await self.store.list_links(4002)), links_before)
        # Ensure privacy: numeric telegram_id 4002 never appears in inline start parameter or message!
        first_msg = res2[0]["input_message_content"]["message_text"]
        first_url = res2[0]["reply_markup"]["inline_keyboard"][0][0]["url"]
        self.assertNotIn("4002", first_msg)
        self.assertNotIn("4002", first_url)
        self.assertNotIn("mina_hidden", first_msg)
        self.assertIn(f"start=qi_{w.id}_TON_10000000000", first_url)

        # 3. Verified user typing "$25" gets USD TON & USDT_TON options
        await self.bot.handle_update(self.upd("inline_query", {
            "id": "iq_3", "from": {"id": 4002, "first_name": "Mina"}, "query": "$25",
        }))
        ans3 = [a for a in getattr(self.api, "inline_answers", []) if a["inline_query_id"] == "iq_3"]
        self.assertTrue(any("$25.00" in r["title"] for r in ans3[0]["results"]))

        # 4. Opening the inline quick-pay deep link /start qi_<wid>_TON_10000000000 works
        await self.store.upsert_user(4003, "buyer", "Buy", None)
        await self.store.set_language(4003, "en")
        await self.store.accept_terms(4003, self.clock())
        await self.text(4003, f"/start qi_{w.id}_TON_10000000000")
        sent_q = [txt for cid, txt, _ in self.api.sent if cid == 4003]
        self.assertTrue(any("Mina Shop" in s and "10 TON" in s for s in sent_q))

    # ------------------------------------------------------------ POS Mode
    async def test_pos_endpoint_creates_tracked_order_and_qr(self) -> None:
        await self._seed_merchant(2020, name="Cafe Ton")
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            # Unauthorized rejected
            r0 = await cli.post("/api/app/pos", json={"asset": "TON", "amount": "2"})
            self.assertEqual(r0.status, 401)

            # USD-priced POS order ($15 -> 3 TON at $5/TON)
            r1 = await cli.post("/api/app/pos", headers=self._hdr(2020),
                                json={"asset": "TON", "usd_cents": 1500})
            self.assertEqual(r1.status, 201)
            j = await r1.json()
            self.assertEqual(j["formatted_amount"], "3 TON")
            self.assertIn("<svg", j["qr_svg"])
            self.assertTrue(j["tracking_code"].startswith("TP"))

            # Public order status endpoint can poll it immediately
            rp = await cli.get(f"/api/v1/public/orders/{j['tracking_code']}")
            self.assertEqual(rp.status, 200)
            jp = await rp.json()
            self.assertEqual(jp["status"], "created")

    # ------------------------------------------------------------ Receipt SVG & Privacy
    async def test_receipt_svg_endpoint_and_privacy(self) -> None:
        w = await self._seed_merchant(2030, name="Public Alias", username="secret_tg_handle")
        now = self.clock()
        trk = new_tracking_code()
        it = Intent(
            id="11111111-2222-3333-4444-555555555555",
            tracking_code=trk,
            comment=trk,
            recipient_user_id=2030,
            recipient_address_raw=w.address_raw,
            amount_nano=4_000_000_000,
            status="confirmed",
            payer_user_id=99999999,
            payer_name_snapshot="Happy Buyer",
            recipient_name_snapshot="Public Alias",
            matched_tx_hash="a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2",
            received_nano=4_000_000_000,
            usd_rate="5.0",
            promo_code="VIP20",
            expires_at=now + 3600,
            created_at=now,
            confirmed_at=now + 10,
        )
        await self.store.create_intent(it, actor="test")

        # Direct renderer check
        svg = render_receipt_svg(it, verify_url=f"https://pay.example.com/o/{trk}")
        self.assertIn("<svg", svg)
        self.assertIn("TonGram Pay", svg)
        self.assertIn("CONFIRMED", svg)
        self.assertIn("4 TON", svg)
        self.assertIn(trk, svg)
        self.assertIn("Public Alias", svg)
        self.assertIn("VIP20", svg)
        self.assertNotIn("2030", svg)
        self.assertNotIn("99999999", svg)
        self.assertNotIn("secret_tg_handle", svg)

        # HTTP endpoint check + /o/{tracking} download button
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            r = await cli.get(f"/api/o/{trk}/receipt.svg")
            self.assertEqual(r.status, 200)
            self.assertEqual(r.content_type, "image/svg+xml")
            body = await r.text()
            self.assertIn(trk, body)
            self.assertNotIn("secret_tg_handle", body)

            ro = await cli.get(f"/o/{trk}?lang=en")
            self.assertEqual(ro.status, 200)
            ho = await ro.text()
            self.assertIn("dlReceipt()", ho)
            self.assertIn("VIP20", ho)

        # Bot pay:rc callback sends SVG document
        await self.cb(2030, f"pay:rc:{trk}")
        docs = [(cid, fn, data) for cid, fn, data in self.api.documents if cid == 2030]
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0][1], f"receipt-{trk}.svg")

    # ------------------------------------------------------------ Swap & Send Links
    async def test_swap_quote_stonfi_and_outage_fallback(self) -> None:
        await self._seed_merchant(2040)

        # 1. Mocked STON.fi success
        def _ok_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={
                "ask_units": "49850000",  # 49.85 USDT
                "price_impact": "0.0012",
            })

        async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as c_ok:
            swap_ok = SwapService(prices=_FakePrices(Decimal("5.0")), client=c_ok)
            app = self._make_app(swap=swap_ok)
            async with TestClient(TestServer(app)) as cli:
                r = await cli.get("/api/app/swap/quote?from=TON&to=USDT&amount=10", headers=self._hdr(2040))
                self.assertEqual(r.status, 200)
                j = await r.json()
                self.assertEqual(j["source"], "ston.fi")
                self.assertEqual(j["amount_out"], "49.85")
                self.assertIn("app.ston.fi/swap", j["links"]["stonfi"])
                self.assertIn("dedust.io/swap", j["links"]["dedust"])

        # 2. Simulated STON.fi total outage -> seamless fallback to PriceService
        def _fail_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("STON.fi unreachable")

        async with httpx.AsyncClient(transport=httpx.MockTransport(_fail_handler)) as c_fail:
            swap_fb = SwapService(prices=_FakePrices(Decimal("5.0")), client=c_fail)
            q = await swap_fb.quote("TON", "USDT", Decimal("10"))
            self.assertEqual(q["source"], "market_estimate")
            self.assertEqual(q["amount_out"], "49.85")
            self.assertIn("app.ston.fi/swap", q["links"]["stonfi"])

        # 3. Non-custodial Send Links API (TON & USDT_TON Jetton + validation)
        app2 = self._make_app()
        async with TestClient(TestServer(app2)) as cli:
            r_ton = await cli.post("/api/app/send-links", headers=self._hdr(2040), json={
                "to": self.recipient.friendly(bounceable=False),
                "asset": "TON",
                "amount": "2.5",
                "comment": "hello",
            })
            self.assertEqual(r_ton.status, 200)
            j_ton = await r_ton.json()
            self.assertIn("app.tonkeeper.com/transfer/", j_ton["tonkeeper"])
            self.assertIn("mytonwallet.app/transfer/", j_ton["mytonwallet"])
            self.assertIn("amount=2500000000", j_ton["ton"])

            r_usdt = await cli.post("/api/app/send-links", headers=self._hdr(2040), json={
                "to": self.recipient.friendly(bounceable=False),
                "asset": "USDT_TON",
                "amount": "12.5",
            })
            self.assertEqual(r_usdt.status, 200)
            j_usdt = await r_usdt.json()
            self.assertIn("jetton=", j_usdt["tonkeeper"])
            self.assertIn("amount=12500000", j_usdt["tonkeeper"])

            r_bad = await cli.post("/api/app/send-links", headers=self._hdr(2040), json={
                "to": "not-a-ton-address", "asset": "TON", "amount": "1",
            })
            self.assertEqual(r_bad.status, 400)

        # Direct helper sanity
        direct = build_ton_send_links(self.recipient.friendly(bounceable=False), "TON", 1_000_000_000, "hi")
        self.assertIn("text=hi", direct["tonkeeper"])

    # ------------------------------------------------------------ TON Connect Manifest & Caddyfile
    async def test_tonconnect_manifest_icon_and_caddyfile(self) -> None:
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            rm = await cli.get("/tonconnect-manifest.json")
            self.assertEqual(rm.status, 200)
            self.assertEqual(rm.headers.get("Access-Control-Allow-Origin"), "*")
            jm = await rm.json()
            self.assertIn("url", jm)
            self.assertTrue(jm["iconUrl"].endswith("/icon.svg"))

            ri = await cli.get("/icon.svg")
            self.assertEqual(ri.status, 200)
            self.assertEqual(ri.content_type, "image/svg+xml")
            self.assertIn("<svg", await ri.text())

    def test_caddyfile_routes(self) -> None:
        caddy = Path("deploy/Caddyfile").read_text(encoding="utf-8")
        for path_token in ("/d/*", "/api/o/*", "/tonconnect-manifest.json", "/icon.svg", "/app", "/api/app/*"):
            self.assertIn(path_token, caddy)

    # ------------------------------------------------------------ Bootstrap payload includes Phase 2
    async def test_bootstrap_includes_donate_and_promos(self) -> None:
        await self._seed_merchant(2050, name="Creator Boot")
        await self.store.set_donate_profile(2050, "boot_slug", "Hello world")
        await self.store.create_promo_code(2050, "BOOT15", 15, max_uses=10)
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            r = await cli.get("/api/app/bootstrap", headers=self._hdr(2050))
            self.assertEqual(r.status, 200)
            j = await r.json()
            self.assertEqual(j["user"]["donate_slug"], "boot_slug")
            self.assertEqual(j["user"]["donate_bio"], "Hello world")
            self.assertEqual(len(j["promos"]), 1)
            self.assertEqual(j["promos"][0]["code"], "BOOT15")
            self.assertLessEqual(j["user"]["telegram_id"], int(time.time()))


if __name__ == "__main__":
    unittest.main()
