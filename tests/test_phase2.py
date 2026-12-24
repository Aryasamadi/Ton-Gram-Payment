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

from tongrampayment.assets import USDT_TON_MASTER_RAW
from tongrampayment.payments.codes import new_link_code, new_tracking_code
from tongrampayment.payments.engine import PaymentError
from tongrampayment.services.balances import BalanceService
from tongrampayment.services.receipt_card import render_receipt_svg
from tongrampayment.services.swap import (
    OP_JETTON_TRANSFER,
    OP_STONFI_V1_SWAP,
    STONFI_PTON_V1_WALLET,
    STONFI_ROUTER_V1,
    SwapService,
    build_ton_send_links,
)
from tongrampayment.store.models import Intent, PaymentLink
from tongrampayment.ton.address import Address, parse_address
from tongrampayment.ton.cell import CellBuilder, boc_from_base64, boc_to_base64
from tongrampayment.ton.comment import parse_comment_boc
from tongrampayment.web_gateway import attach_web_gateway
from tests.test_bot_flows import Base
from tests.test_miniapp import _sign_init_data


class _FakePrices:
    def __init__(self, ton_usd: Decimal = Decimal("5.0")) -> None:
        self._ton = ton_usd

    async def usd_rate(self, asset: str, *, force: bool = False) -> Decimal | None:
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

    def _make_app(self, *, swap: SwapService | None = None, balances: Any = None) -> web.Application:
        app = web.Application()
        attach_web_gateway(
            app,
            store=self.store,
            engine=self.engine,
            settings=self.s,
            box=self.box,
            balances=balances,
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

        # 2. Verified user typing "10 TON Coffee" gets ONLY instant invoice + exact-amount donate (with thumbnail & direct /q/ link)
        from dataclasses import replace as _dc_replace
        self.bot.s = _dc_replace(self.bot.s, webhook_public_url="https://pay.example.com")
        w = await self._seed_merchant(4002, name="Mina Shop", username="mina_hidden")
        await self.store.set_donate_profile(4002, "mina_tips", "Coffee fund")
        await self.store.create_link(PaymentLink(
            id=0, code="PAYOLD99", owner_user_id=4002, wallet_id=w.id,
            recipient_address_raw=w.address_raw, title="Old Saved Link",
            fixed_amount_nano=10_000_000_000, asset="TON",
        ))
        links_before = len(await self.store.list_links(4002))
        await self.bot.handle_update(self.upd("inline_query", {
            "id": "iq_2", "from": {"id": 4002, "first_name": "Mina"}, "query": "10 TON Coffee",
        }))
        ans2 = [a for a in getattr(self.api, "inline_answers", []) if a["inline_query_id"] == "iq_2"]
        self.assertEqual(len(ans2), 1)
        res2 = ans2[0]["results"]
        # Exactly 2 results: instant invoice + exact-amount donate — NO old saved links!
        self.assertEqual(len(res2), 2)
        self.assertFalse(any(r["id"].startswith("lk_") for r in res2))
        self.assertTrue(any("10 TON" in r["title"] for r in res2))
        self.assertTrue(any(r["id"].startswith("in_don_c_") for r in res2))
        self.assertEqual(len(await self.store.list_links(4002)), links_before)
        # Thumbnails present on every inline result
        for r in res2:
            self.assertEqual(r["thumbnail_url"], "https://pay.example.com/inline-icon.png")
            self.assertEqual(r["thumbnail_width"], 256)
        # Ensure privacy: numeric telegram_id 4002 never appears in inline start parameter or message!
        first_msg = res2[0]["input_message_content"]["message_text"]
        first_kb = res2[0]["reply_markup"]["inline_keyboard"]
        first_url = first_kb[0][0]["url"]
        self.assertNotIn("4002", first_msg)
        self.assertNotIn("4002", first_url)
        self.assertNotIn("mina_hidden", first_msg)
        self.assertIn(f"start=qi_{w.id}_TON_10000000000_", first_url)
        signed_qi = first_url.split("start=", 1)[1]
        # Unified branded card format with a single clean Telegram bot payment button
        self.assertIn("Ton Gram Payment", first_msg)
        self.assertIn("<blockquote>", first_msg)
        self.assertIn("Coffee", first_msg)
        self.assertEqual(len(first_kb), 1)
        # Donate card points directly to signed qdi_ bot deep link
        don_kb = res2[1]["reply_markup"]["inline_keyboard"]
        self.assertEqual(len(don_kb), 1)
        don_url_val = don_kb[0][0]["url"]
        self.assertIn(f"start=qdi_{w.id}_TON_10000000000_", don_url_val)
        signed_qdi = don_url_val.split("start=", 1)[1]

        # 2b. Persian digits ("۵ تون") work cleanly and hide old saved links
        await self.bot.handle_update(self.upd("inline_query", {
            "id": "iq_2fa", "from": {"id": 4002, "first_name": "Mina"}, "query": "۵ تون",
        }))
        ans2fa = [a for a in getattr(self.api, "inline_answers", []) if a["inline_query_id"] == "iq_2fa"]
        res2fa = ans2fa[0]["results"]
        self.assertEqual(len(res2fa), 2)
        self.assertFalse(any(r["id"].startswith("lk_") for r in res2fa))
        self.assertTrue(any("5 TON" in r["title"] for r in res2fa))

        # 2c. Empty query lists saved links in unified card format with single bot button & thumbnail
        await self.bot.handle_update(self.upd("inline_query", {
            "id": "iq_2c", "from": {"id": 4002, "first_name": "Mina"}, "query": "",
        }))
        ans2c = [a for a in getattr(self.api, "inline_answers", []) if a["inline_query_id"] == "iq_2c"]
        lk_cards = [r for r in ans2c[0]["results"] if r["id"].startswith("lk_")]
        self.assertGreaterEqual(len(lk_cards), 1)
        for card in lk_cards:
            self.assertEqual(card["thumbnail_url"], "https://pay.example.com/inline-icon.png")
            self.assertIn("Ton Gram Payment", card["input_message_content"]["message_text"])
            self.assertIn("<blockquote>", card["input_message_content"]["message_text"])
            self.assertEqual(len(card["reply_markup"]["inline_keyboard"]), 1)
            self.assertIn("start=PAYOLD99", card["reply_markup"]["inline_keyboard"][0][0]["url"])

        # 3. Verified user typing "$25" gets USD TON, USDT_TON & exact-amount USD Donate (no saved links)
        await self.bot.handle_update(self.upd("inline_query", {
            "id": "iq_3", "from": {"id": 4002, "first_name": "Mina"}, "query": "$25",
        }))
        ans3 = [a for a in getattr(self.api, "inline_answers", []) if a["inline_query_id"] == "iq_3"]
        res3 = ans3[0]["results"]
        self.assertTrue(any("$25.00" in r["title"] for r in res3))
        self.assertTrue(any(r["id"].startswith("in_don_usd_") for r in res3))
        self.assertFalse(any(r["id"].startswith("lk_") for r in res3))

        # 4. Opening /start <signed_qi> and /start <signed_qdi> shows direct native web_app button to /q/{payload}
        await self.store.upsert_user(4003, "buyer", "Buy", None)
        await self.store.set_language(4003, "en")
        await self.store.accept_terms(4003, self.clock())
        await self.text(4003, f"/start {signed_qi}")
        cid_q, txt_q, mk_q = self.api.sent[-1]
        self.assertEqual(cid_q, 4003)
        self.assertIn("Mina Shop", txt_q)
        self.assertIn("10 TON", txt_q)
        self.assertEqual(
            mk_q["inline_keyboard"][1][0]["web_app"]["url"],
            f"https://pay.example.com/q/{signed_qi}?from=app",
        )
        await self.text(4003, f"/start {signed_qdi}")
        cid_d, txt_d, mk_d = self.api.sent[-1]
        self.assertEqual(cid_d, 4003)
        self.assertIn("Mina Shop", txt_d)
        self.assertEqual(
            mk_d["inline_keyboard"][1][0]["web_app"]["url"],
            f"https://pay.example.com/q/{signed_qdi}?from=app",
        )

        # 5. Direct /q/{signed_payload} checkout page works; unsigned enumeration payload returns 404
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            r_unsigned = await cli.get(f"/q/qi_{w.id}_TON_10000000000?lang=en")
            self.assertEqual(r_unsigned.status, 404)
            rq = await cli.get(f"/q/{signed_qi}?lang=en")
            self.assertEqual(rq.status, 200)
            q_html = await rq.text()
            self.assertIn("Mina Shop", q_html)
            self.assertIn("10 TON", q_html)
            ro = await cli.post(
                f"/q/{signed_qi}/order?lang=en&from=app",
                data={"payer": "InlineBuyer"},
                allow_redirects=False,
            )
            self.assertEqual(ro.status, 302)
            loc = ro.headers["Location"]
            self.assertTrue(loc.startswith("/o/TP"))
            self.assertIn("from=app", loc)

        # 6. Opening /start app shows native web_app Mini App launch button
        await self.text(4003, "/start app")
        last_cid, last_txt, last_mk = self.api.sent[-1]
        self.assertEqual(last_cid, 4003)
        self.assertIn("Ton Gram Payment", last_txt)
        self.assertEqual(
            last_mk["inline_keyboard"][0][0]["web_app"]["url"],
            "https://pay.example.com/app",
        )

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
        self.assertIn("Ton Gram Payment", svg)
        self.assertIn("tgp-lbg", svg)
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

            rp = await cli.get("/inline-icon.png")
            self.assertEqual(rp.status, 200)
            self.assertEqual(rp.content_type, "image/png")
            self.assertTrue((await rp.read()).startswith(b"\x89PNG"))

            rroot = await cli.get("/", allow_redirects=False)
            self.assertEqual(rroot.status, 302)
            self.assertEqual(rroot.headers.get("Location"), "/app")

    def test_caddyfile_routes(self) -> None:
        caddy = Path("deploy/Caddyfile").read_text(encoding="utf-8")
        for path_token in ("/d/*", "/q/*", "/api/o/*", "/tonconnect-manifest.json", "/icon.svg", "/inline-icon.png", "/app", "/api/app/*"):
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

    # ------------------------------------------------------------ Phase 2.1: Balance Accuracy & Force Refresh
    async def test_balance_ignores_spam_jetton_and_falls_back_to_account_states(self) -> None:
        await self._seed_merchant(2060, name="Bal User")
        calls = {"n": 0}
        spam_master = Address(0, bytes([0xEE] * 32)).raw
        owner_raw = self.recipient.raw
        ton_val = [246_000_000]  # 0.246 TON = $1.23 at $5/TON
        include_real_usdt = [False]

        def _tc_handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            path = request.url.path
            if path.endswith("/walletStates"):
                return httpx.Response(200, json={"wallets": []})  # e.g. W5 / Telegram Wallet
            if path.endswith("/accountStates"):
                return httpx.Response(200, json={"accounts": [{"balance": str(ton_val[0])}]})
            if path.endswith("/jetton/wallets"):
                items = [{"balance": "1270000", "jetton": spam_master, "owner": owner_raw}]
                if include_real_usdt[0]:
                    items.append({"balance": "500000", "jetton": USDT_TON_MASTER_RAW, "owner": owner_raw})
                return httpx.Response(200, json={"jetton_wallets": items})
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(_tc_handler)) as cli_http:
            bsvc = BalanceService(client=cli_http, clock=self.clock)
            app = self._make_app(balances=bsvc)
            async with TestClient(TestServer(app)) as cli:
                r1 = await cli.get("/api/app/balances", headers=self._hdr(2060))
                self.assertEqual(r1.status, 200)
                self.assertEqual(r1.headers.get("Cache-Control"), "no-store")
                j1 = await r1.json()
                # Spam jetton MUST be ignored; total is exactly 0.246 * $5 = $1.23 (NOT $2.50!)
                self.assertEqual(j1["total_usd"], 1.23)
                self.assertEqual(j1["wallets"][0]["total_usd"], 1.23)
                usdt_row = next(a for a in j1["totals"] if a["asset"] == "USDT_TON")
                self.assertEqual(usdt_row["units"], 0)

                # Update on-chain state; cached call returns old $1.23, ?force=1 fetches live $1.73
                include_real_usdt[0] = True
                r_cached = await cli.get("/api/app/balances", headers=self._hdr(2060))
                self.assertEqual((await r_cached.json())["total_usd"], 1.23)

                r_force = await cli.get("/api/app/balances?force=1", headers=self._hdr(2060))
                j_force = await r_force.json()
                self.assertEqual(j_force["total_usd"], 1.73)

    # ------------------------------------------------------------ Phase 2.1: History Sync (Bot <-> Mini App)
    async def test_history_cleanup_syncs_bot_and_miniapp_stats_and_chart(self) -> None:
        w = await self._seed_merchant(2070, name="Hist Owner")
        now = time.time()
        trk1, trk2 = new_tracking_code(), new_tracking_code()
        it1 = Intent(
            id="22222222-2222-3333-4444-555555555551", tracking_code=trk1, comment=trk1,
            recipient_user_id=2070, recipient_address_raw=w.address_raw,
            amount_nano=2_000_000_000, status="confirmed", payer_user_id=9001,
            matched_tx_hash="f" * 64,
            received_nano=2_000_000_000, usd_rate="5.0",
            expires_at=now + 3600, created_at=now - 100, confirmed_at=now - 50,
        )
        it2 = Intent(
            id="22222222-2222-3333-4444-555555555552", tracking_code=trk2, comment=trk2,
            recipient_user_id=2070, recipient_address_raw=w.address_raw,
            amount_nano=1_000_000_000, status="expired", payer_user_id=9002,
            expires_at=now - 10, created_at=now - 200,
        )
        await self.store.create_intent(it1, actor="test")
        await self.store.create_intent(it2, actor="test")
        self.store.intents[it1.id].created_at = now - 100
        self.store.intents[it2.id].created_at = now - 200

        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            # Before clearing: both orders and $10 revenue appear in bootstrap
            r0 = await cli.get("/api/app/bootstrap", headers=self._hdr(2070))
            j0 = await r0.json()
            self.assertEqual(r0.headers.get("Cache-Control"), "no-store")
            self.assertEqual(len(j0["orders"]), 2)
            self.assertEqual(j0["stats_30d"]["paid_orders"], 1)
            self.assertEqual(j0["stats_30d"]["total_orders"], 2)
            self.assertGreater(sum(p["usd"] for p in j0["chart_30d"]), 0)

            # Another user cannot hide 2070's order
            r_forb = await cli.post("/api/app/history/hide", headers=self._hdr(9999),
                                    json={"tracking_code": trk1})
            self.assertEqual(r_forb.status, 404)

            # Clear one order via Mini App API -> immediately excluded from orders, stats & chart
            r_one = await cli.post("/api/app/history/hide", headers=self._hdr(2070),
                                   json={"tracking_code": trk1})
            self.assertEqual(r_one.status, 200)
            self.assertEqual((await r_one.json())["hidden"], 1)

            r1 = await cli.get("/api/app/bootstrap", headers=self._hdr(2070))
            j1 = await r1.json()
            self.assertEqual(len(j1["orders"]), 1)
            self.assertEqual(j1["stats_30d"]["paid_orders"], 0)
            self.assertEqual(sum(p["usd"] for p in j1["chart_30d"]), 0)

            # Clear remaining via range="all" -> completely empty
            r_all = await cli.post("/api/app/history/hide", headers=self._hdr(2070), json={"range": "all"})
            self.assertEqual(r_all.status, 200)
            self.assertEqual((await r_all.json())["hidden"], 1)

            r2 = await cli.get("/api/app/bootstrap", headers=self._hdr(2070))
            j2 = await r2.json()
            self.assertEqual(j2["orders"], [])
            self.assertEqual(j2["stats_30d"]["total_orders"], 0)

    # ------------------------------------------------------------ Phase 2.1: CellBuilder & TON Connect 2.0 Send/Swap
    def test_cell_builder_coins_and_address_roundtrip(self) -> None:
        a0 = Address(0, bytes([0x22] * 32))
        am1 = Address(-1, bytes([0x33] * 32))
        cell = (
            CellBuilder()
            .store_coins(0)
            .store_coins(1)
            .store_coins(1_234_567_890)
            .store_address(None)
            .store_address(a0)
            .store_address(am1)
            .end()
        )
        decoded = boc_from_base64(boc_to_base64(cell))
        rd = decoded.reader()
        self.assertEqual(rd.read_coins(), 0)
        self.assertEqual(rd.read_coins(), 1)
        self.assertEqual(rd.read_coins(), 1_234_567_890)
        self.assertIsNone(rd.read_address())
        self.assertEqual(rd.read_address(), a0)
        self.assertEqual(rd.read_address(), am1)

    async def test_inapp_tonconnect_send_tx_and_stonfi_swap_tx(self) -> None:
        await self._seed_merchant(2080)
        sender = Address(0, bytes([0x44] * 32))
        sender_usdt_jw = Address(0, bytes([0x55] * 32))
        router_usdt_jw = Address(0, bytes([0x66] * 32))
        router_raw = parse_address(STONFI_ROUTER_V1)[0].raw
        self.chain.jetton_wallets[(USDT_TON_MASTER_RAW, sender.raw)] = sender_usdt_jw.raw
        self.chain.jetton_wallets[(USDT_TON_MASTER_RAW, router_raw)] = router_usdt_jw.raw

        def _ston_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/v1/swap/simulate"):
                self.assertEqual(request.url.params.get("dex_v2"), "false")
                return httpx.Response(200, json={
                    "ask_units": "49850000",
                    "min_ask_units": "49351500",
                    "router_address": STONFI_ROUTER_V1,
                    "price_impact": "0.001",
                })
            if "/v1/routers/" in request.url.path:
                return httpx.Response(200, json={
                    "router": {
                        "address": STONFI_ROUTER_V1,
                        "major_version": 1,
                        "pton_wallet_address": STONFI_PTON_V1_WALLET,
                    }
                })
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(_ston_handler)) as cli_http:
            swap = SwapService(prices=_FakePrices(Decimal("5.0")), client=cli_http, clock=self.clock)
            app = self._make_app(swap=swap)
            async with TestClient(TestServer(app)) as cli:
                # 1. Native TON in-app send tx with comment
                r_ton = await cli.post("/api/app/send-tx", headers=self._hdr(2080), json={
                    "sender": sender.friendly(bounceable=False),
                    "to": self.recipient.friendly(bounceable=False),
                    "asset": "TON",
                    "amount": "1.5",
                    "comment": "Invoice #7",
                })
                self.assertEqual(r_ton.status, 200)
                tx_ton = (await r_ton.json())["tx"]
                self.assertEqual(tx_ton["messages"][0]["amount"], "1500000000")
                self.assertEqual(parse_comment_boc(tx_ton["messages"][0]["payload"]), "Invoice #7")

                # 2. USDT Jetton in-app send tx -> verify TEP-74 BoC bit-by-bit
                r_usdt = await cli.post("/api/app/send-tx", headers=self._hdr(2080), json={
                    "sender": sender.friendly(bounceable=False),
                    "to": self.recipient.friendly(bounceable=False),
                    "asset": "USDT_TON",
                    "amount": "12.5",
                    "comment": "USDT test",
                })
                self.assertEqual(r_usdt.status, 200)
                msg_u = (await r_usdt.json())["tx"]["messages"][0]
                self.assertEqual(parse_address(msg_u["address"])[0].raw, sender_usdt_jw.raw)
                rd = boc_from_base64(msg_u["payload"]).reader()
                self.assertEqual(rd.read_uint(32), OP_JETTON_TRANSFER)
                _ = rd.read_uint(64)
                self.assertEqual(rd.read_coins(), 12_500_000)
                self.assertEqual(rd.read_address(), self.recipient)
                self.assertEqual(rd.read_address(), sender)
                self.assertEqual(rd.read_bit(), 0)
                self.assertEqual(rd.read_coins(), 1)
                self.assertEqual(rd.read_bit(), 1)
                self.assertEqual(parse_comment_boc(boc_to_base64(rd.read_ref())), "USDT test")

                # 3. STON.fi v1 TON -> USDT in-app swap tx -> verify outer TEP-74 + inner 0x25938561 swap cell
                r_sw1 = await cli.post("/api/app/swap/tx", headers=self._hdr(2080), json={
                    "sender": sender.friendly(bounceable=False),
                    "from": "TON", "to": "USDT", "amount": "10",
                })
                self.assertEqual(r_sw1.status, 200)
                j_sw1 = await r_sw1.json()
                self.assertEqual(j_sw1["dex"], "stonfi_v1")
                msg_s1 = j_sw1["tx"]["messages"][0]
                self.assertEqual(parse_address(msg_s1["address"])[0].raw, parse_address(STONFI_PTON_V1_WALLET)[0].raw)
                self.assertEqual(int(msg_s1["amount"]), 10_000_000_000 + 185_000_000)
                r_out = boc_from_base64(msg_s1["payload"]).reader()
                self.assertEqual(r_out.read_uint(32), OP_JETTON_TRANSFER)
                _ = r_out.read_uint(64)
                self.assertEqual(r_out.read_coins(), 10_000_000_000)
                self.assertEqual(r_out.read_address(), parse_address(STONFI_ROUTER_V1)[0])
                self.assertEqual(r_out.read_address(), sender)
                self.assertEqual(r_out.read_bit(), 0)
                self.assertEqual(r_out.read_coins(), 185_000_000)
                self.assertEqual(r_out.read_bit(), 1)
                r_in = r_out.read_ref().reader()
                self.assertEqual(r_in.read_uint(32), OP_STONFI_V1_SWAP)
                self.assertEqual(r_in.read_address(), router_usdt_jw)
                self.assertEqual(r_in.read_coins(), 49_351_500)
                self.assertEqual(r_in.read_address(), sender)
                self.assertEqual(r_in.read_bit(), 0)

                # 4. STON.fi v1 USDT -> TON in-app swap tx
                r_sw2 = await cli.post("/api/app/swap/tx", headers=self._hdr(2080), json={
                    "sender": sender.friendly(bounceable=False),
                    "from": "USDT", "to": "TON", "amount": "20",
                })
                self.assertEqual(r_sw2.status, 200)
                msg_s2 = (await r_sw2.json())["tx"]["messages"][0]
                self.assertEqual(parse_address(msg_s2["address"])[0].raw, sender_usdt_jw.raw)
                self.assertEqual(int(msg_s2["amount"]), 200_000_000)
                r_out2 = boc_from_base64(msg_s2["payload"]).reader()
                self.assertEqual(r_out2.read_uint(32), OP_JETTON_TRANSFER)
                _ = r_out2.read_uint(64)
                self.assertEqual(r_out2.read_coins(), 20_000_000)
                self.assertEqual(r_out2.read_address(), parse_address(STONFI_ROUTER_V1)[0])
                self.assertEqual(r_out2.read_address(), sender)
                self.assertEqual(r_out2.read_bit(), 0)
                self.assertEqual(r_out2.read_coins(), 150_000_000)
                self.assertEqual(r_out2.read_bit(), 1)
                r_in2 = r_out2.read_ref().reader()
                self.assertEqual(r_in2.read_uint(32), OP_STONFI_V1_SWAP)
                self.assertEqual(r_in2.read_address(), parse_address(STONFI_PTON_V1_WALLET)[0])
                self.assertEqual(r_in2.read_coins(), 49_351_500)
                self.assertEqual(r_in2.read_address(), sender)
                self.assertEqual(r_in2.read_bit(), 0)

                # 5. Mini App HTML & CSP verify self-hosted TON Connect UI (no unpkg CDN) + (i) info sheets
                r_html = await cli.get("/app?lang=fa")
                self.assertEqual(r_html.status, 200)
                csp = r_html.headers.get("Content-Security-Policy", "")
                self.assertNotIn("unpkg.com", csp)
                self.assertIn("script-src 'self'", csp)
                html_txt = await r_html.text()
                self.assertIn("/static/tonconnect-ui.min.js", html_txt)
                self.assertIn('integrity="sha384-', html_txt)
                r_js = await cli.get("/static/tonconnect-ui.min.js")
                self.assertEqual(r_js.status, 200)
                self.assertIn("immutable", r_js.headers.get("Cache-Control", ""))
                self.assertIn("non_custodial_note", html_txt)
                self.assertIn("openInfoSheet", html_txt)
                self.assertIn("info_wallet_t", html_txt)
                self.assertIn("info_swap_t", html_txt)
                self.assertIn("view_tonviewer", html_txt)

    async def test_wallet_balance_max_limits_and_low_gas_guard(self) -> None:
        await self._seed_merchant(2090, name="Limit User")
        ton_nano = [1_000_000_000]  # 1.0 TON
        usdt_units = [5_500_000]    # 5.5 USDT
        owner_raw = self.recipient.raw

        def _tc_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/walletStates"):
                return httpx.Response(200, json={"wallets": [{"balance": str(ton_nano[0])}]})
            if request.url.path.endswith("/jetton/wallets"):
                return httpx.Response(200, json={"jetton_wallets": [{
                    "balance": str(usdt_units[0]), "jetton": USDT_TON_MASTER_RAW, "owner": owner_raw,
                }]})
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(_tc_handler)) as cli_http:
            bsvc = BalanceService(client=cli_http, clock=self.clock)
            app = self._make_app(balances=bsvc)
            async with TestClient(TestServer(app)) as cli:
                addr = self.recipient.friendly(bounceable=False)
                # 1. Comfortable TON balance: exact gas-adjusted MAX limits returned
                r1 = await cli.get(f"/api/app/wallet-balance?address={addr}&force=1", headers=self._hdr(2090))
                self.assertEqual(r1.status, 200)
                self.assertEqual(r1.headers.get("Cache-Control"), "no-store")
                j1 = await r1.json()
                self.assertEqual(j1["ton_nano"], 1_000_000_000)
                self.assertEqual(j1["usdt_units"], 5_500_000)
                self.assertEqual(j1["limits"]["send_ton_max_nano"], 985_000_000)
                self.assertEqual(j1["limits"]["swap_ton_max_nano"], 795_000_000)
                self.assertEqual(j1["limits"]["send_usdt_max_units"], 5_500_000)
                self.assertEqual(j1["limits"]["swap_usdt_max_units"], 5_500_000)

                # 2. Low TON (0.10 TON < 0.22 TON swap gas): swap MAX drops to 0, while USDT send still allowed
                ton_nano[0] = 100_000_000
                r2 = await cli.get(f"/api/app/wallet-balance?address={addr}&force=1", headers=self._hdr(2090))
                j2 = await r2.json()
                self.assertEqual(j2["limits"]["swap_ton_max_nano"], 0)
                self.assertEqual(j2["limits"]["swap_usdt_max_units"], 0)
                self.assertEqual(j2["limits"]["send_usdt_max_units"], 5_500_000)

                # 3. Swap quote includes transparent fee & gas metadata
                rq = await cli.get("/api/app/swap/quote?from=USDT&to=TON&amount=5", headers=self._hdr(2090))
                self.assertEqual(rq.status, 200)
                jq = await rq.json()
                self.assertEqual(jq["bot_fee"], "0%")
                self.assertEqual(jq["gas_ton"], "0.2")
                self.assertEqual(jq["slippage_pct"], "1%")

                # 4. Invalid address rejected cleanly
                r_bad = await cli.get("/api/app/wallet-balance?address=bad", headers=self._hdr(2090))
                self.assertEqual(r_bad.status, 400)

    # ------------------------------------------------------------ Accurate TON pricing, 16-coin markets & coin charts
    async def test_stale_delisted_binance_ticker_rejected_and_ton_usd_accurate(self) -> None:
        from tongrampayment.services.prices import MARKET_COINS, PriceService, usd_value

        # 1. All 17 coins (including USDT gateway asset + 14 majors) are supported
        syms = [row[0] for row in MARKET_COINS]
        self.assertEqual(len(syms), 17)
        expected_syms = (
            "TON", "TRX", "USDT", "BTC", "ETH", "SOL", "BNB", "XRP", "DOGE",
            "ADA", "AVAX", "LINK", "SUI", "LTC", "DOT", "UNI", "NEAR",
        )
        for expected in expected_syms:
            self.assertIn(expected, syms)

        # 2. Frozen/delisted Binance ticker ($1.60 with bidPrice=0 & old closeTime) is REJECTED; TonAPI ($0.752) wins
        now_s = 1_797_703_700.0
        now_ms = int(now_s * 1000)

        def _handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "data-api.binance.vision" and "symbols=" in str(request.url):
                return httpx.Response(200, json=[
                    # Delisted/halted pair: bidPrice=0 and stale closeTime -> MUST BE REJECTED!
                    {"symbol": "TONUSDT", "lastPrice": "1.6000", "bidPrice": "0.0000", "askPrice": "0.0000",
                     "priceChangePercent": "-0.18", "closeTime": now_ms - 10_000_000},
                    {"symbol": "TRXUSDT", "lastPrice": "0.2833", "bidPrice": "0.2832", "askPrice": "0.2834",
                     "priceChangePercent": "0.85", "closeTime": now_ms - 5_000},
                    {"symbol": "BTCUSDT", "lastPrice": "46725.71", "bidPrice": "46725.70", "askPrice": "46725.72",
                     "priceChangePercent": "2.18", "closeTime": now_ms - 5_000},
                    {"symbol": "ETHUSDT", "lastPrice": "1537.83", "bidPrice": "1537.82", "askPrice": "1537.84",
                     "priceChangePercent": "2.52", "closeTime": now_ms - 5_000},
                    {"symbol": "XRPUSDT", "lastPrice": "0.7860", "bidPrice": "0.7859", "askPrice": "0.7861",
                     "priceChangePercent": "2.61", "closeTime": now_ms - 5_000},
                ])
            if request.url.host == "tonapi.io":
                return httpx.Response(200, json={
                    "rates": {"TON": {"prices": {"USD": 0.7520}, "diff_24h": {"USD": "−0.22%"}}}
                })
            return httpx.Response(503)

        ps = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(_handler)), clock=lambda: now_s)
        try:
            items = await ps.market_snapshot(force=True)
            by_sym = {x["symbol"]: x for x in items}
            self.assertIn("USDT", by_sym)
            self.assertEqual(by_sym["USDT"]["price"], 1.0)
            self.assertIn("TON", by_sym)
            self.assertAlmostEqual(by_sym["TON"]["price"], 0.752, places=4)
            self.assertAlmostEqual(by_sym["TON"]["change_24h"], -0.22, places=2)
            self.assertIn("XRP", by_sym)

            # Cached TON rate is now exact live $0.7520 (not poisoned $1.60), so 1.593506903 TON == $1.20!
            rate = await ps.usd_rate("TON")
            self.assertEqual(rate, Decimal("0.752"))
            self.assertEqual(usd_value(1_593_506_903, "TON", rate), Decimal("1.20"))
            # USDT stablecoins still value at $1.00 for payments/balances
            self.assertEqual(await ps.usd_rate("USDT_TON"), Decimal(1))
            self.assertEqual(await ps.usd_rate("USDT_TRON"), Decimal(1))
        finally:
            await ps.aclose()

        # 3. STON.fi dex_price_usd fallback works when CoinGecko and TonAPI fail
        def _stonfi_only(request: httpx.Request) -> httpx.Response:
            if request.url.host == "api.ston.fi":
                return httpx.Response(200, json={"asset": {"dex_price_usd": "0.7524"}})
            return httpx.Response(503)

        ps2 = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(_stonfi_only)), clock=lambda: now_s)
        try:
            self.assertEqual(await ps2.usd_rate("TON"), Decimal("0.7524"))
        finally:
            await ps2.aclose()

    async def test_market_coin_chart_endpoint_binance_okx_and_404(self) -> None:
        from tongrampayment.services.prices import PriceService

        await self._seed_merchant(2095, name="Chart User")
        now_s = 1_797_703_700.0
        now_ms = int(now_s * 1000)
        mode = ["binance"]

        def _chart_handler(request: httpx.Request) -> httpx.Response:
            if mode[0] == "binance" and request.url.host == "data-api.binance.vision" and "/klines" in request.url.path:
                return httpx.Response(200, json=[
                    [now_ms - 7_200_000, "0.74", "0.75", "0.73", "0.745", "100", now_ms - 3_600_001],
                    [now_ms - 3_600_000, "0.745", "0.76", "0.74", "0.752", "120", now_ms - 1_000],
                ])
            if mode[0] == "okx" and request.url.host == "www.okx.com" and "/candles" in request.url.path:
                # OKX returns newest-first
                return httpx.Response(200, json={"code": "0", "data": [
                    [str(now_ms - 3_600_000), "59.0", "60.5", "58.8", "60.0"],
                    [str(now_ms - 7_200_000), "58.0", "59.2", "57.5", "59.0"],
                ]})
            if mode[0] == "cg" and request.url.host == "api.coingecko.com" and "/market_chart" in request.url.path:
                return httpx.Response(200, json={"prices": [
                    [now_ms - 86_400_000, 0.78],
                    [now_ms - 43_200_000, 0.79],
                    [now_ms - 1_000, 0.80],
                ]})
            return httpx.Response(503)

        ps = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(_chart_handler)), clock=lambda: now_s)
        self.engine.prices = ps
        app = self._make_app()
        try:
            async with TestClient(TestServer(app)) as cli:
                # 1. Binance Vision klines for TON (24H)
                r1 = await cli.get("/api/app/markets/TON/chart?days=1")
                self.assertEqual(r1.status, 200)
                j1 = await r1.json()
                self.assertEqual(j1["symbol"], "TON")
                self.assertEqual(j1["days"], 1)
                self.assertEqual(len(j1["points"]), 2)
                self.assertAlmostEqual(j1["min"], 0.745, places=4)
                self.assertAlmostEqual(j1["max"], 0.752, places=4)
                self.assertGreater(j1["change_pct"], 0)

                # 2. OKX fallback for SOL (7D)
                mode[0] = "okx"
                r2 = await cli.get("/api/app/markets/SOL/chart?days=7")
                self.assertEqual(r2.status, 200)
                j2 = await r2.json()
                self.assertEqual(j2["symbol"], "SOL")
                self.assertEqual(j2["days"], 7)
                self.assertEqual(j2["points"][0]["price"], 59.0)
                self.assertEqual(j2["points"][-1]["price"], 60.0)

                # 3. CoinGecko fallback for XRP (30D)
                mode[0] = "cg"
                r3 = await cli.get("/api/app/markets/XRP/chart?days=30")
                self.assertEqual(r3.status, 200)
                j3 = await r3.json()
                self.assertEqual(j3["symbol"], "XRP")
                self.assertEqual(j3["days"], 30)
                self.assertEqual(len(j3["points"]), 3)

                # 4. Restored USDT chart works even on fallback; unknown symbol returns 404
                mode[0] = "none"
                r_usdt = await cli.get("/api/app/markets/USDT/chart?days=1")
                self.assertEqual(r_usdt.status, 200)
                ju = await r_usdt.json()
                self.assertEqual(ju["symbol"], "USDT")
                self.assertEqual(ju["price"], 1.0)
                r_bad = await cli.get("/api/app/markets/NOPE/chart?days=1")
                self.assertEqual(r_bad.status, 404)

                # 5. Custom timeframe stats endpoint (/api/app/stats?days=14 & days=90)
                rs1 = await cli.get("/api/app/stats?days=14", headers=self._hdr(2095))
                self.assertEqual(rs1.status, 200)
                js1 = await rs1.json()
                self.assertEqual(js1["days"], 14)
                self.assertEqual(len(js1["chart"]), 14)

                rs2 = await cli.get("/api/app/stats?days=90", headers=self._hdr(2095))
                self.assertEqual(rs2.status, 200)
                js2 = await rs2.json()
                self.assertEqual(js2["days"], 90)
                self.assertLessEqual(len(js2["chart"]), 35)

                # 6. Mini App HTML includes coin icons for all 17 coins, bubble modals, liquid dock, and clock picker
                r_app = await cli.get("/app?lang=fa")
                self.assertEqual(r_app.status, 200)
                html = await r_app.text()
                self.assertIn("function coinIcon(", html)
                self.assertIn("function openCoinChart(", html)
                self.assertIn("function openBubbleModal(", html)
                self.assertIn("function openRangeBubble(", html)
                self.assertIn("pillSquish", html)
                self.assertIn("tabIconHop", html)
                self.assertIn('id="btn-range"', html)
                for sym in (
                    "TON", "TRX", "USDT", "BTC", "ETH", "SOL", "BNB", "XRP", "DOGE",
                    "ADA", "AVAX", "LINK", "SUI", "LTC", "DOT", "UNI", "NEAR",
                ):
                    self.assertIn(f"{sym}:[", html)
        finally:
            await ps.aclose()

    async def test_balance_service_tonapi_fallback_on_toncenter_429_and_deposit_tx_link(self) -> None:
        from tongrampayment.bot import texts as TT
        from tongrampayment.store.models import Intent

        addr = self.recipient.friendly(bounceable=False)

        def _handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "toncenter.com":
                return httpx.Response(429, json={"ok": False, "result": "Ratelimit exceed"})
            if request.url.host == "tonapi.io" and request.url.path.endswith("/jettons"):
                return httpx.Response(200, json={"balances": [{
                    "balance": "9237",
                    "jetton": {"address": USDT_TON_MASTER_RAW},
                }]})
            if request.url.host == "tonapi.io" and "/v2/accounts/" in request.url.path:
                return httpx.Response(200, json={"balance": 1_593_506_903})
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as cli_http:
            bs = BalanceService(client=cli_http, clock=self.clock)
            res = await bs.wallet("ton", addr, force=True)
            self.assertEqual(res["TON"], 1_593_506_903)
            self.assertEqual(res["USDT_TON"], 9237)

        # Direct deposit message includes clickable Tonviewer transaction link when matched_tx_hash is present
        txh = "ab" * 32
        it = Intent(
            id="dep1", tracking_code="TPDEP1", link_id=None, payer_user_id=None,
            recipient_user_id=1, recipient_address_raw=self.recipient.raw,
            amount_nano=49_413_062, comment="", status="anonymous",
            created_at=1_700_000_000, expires_at=1_700_001_800,
            received_nano=49_413_062, sender_address_raw=self.recipient.raw,
            matched_tx_hash=txh, chain_time=1_700_000_100, usd_rate="0.752",
        )
        msg = TT.direct_deposit_message(it)
        self.assertIn(f"https://tonviewer.com/transaction/{txh}", msg)
        self.assertIn("<blockquote>", msg)


if __name__ == "__main__":
    unittest.main()
