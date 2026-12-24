"""Comprehensive tests for the Mini App upgrade:
- Admin Command Center API (RBAC, overview, users, payments, tickets synced to BotApi, broadcast, channel, providers, logs, CSV export)
- Announcements & Ads (CRUD, URL/XSS validation, placement/lang/schedule filtering, rendering on Mini App & Web Checkout)
- Multi-wallet linking & on-chain micro-payment verification in Mini App
- Crypto daily sparklines, extended chart timeframes, and Top 15 Stocks service + API
- Security hardening (CSP frame-ancestors, HSTS, Permissions-Policy, CSRF Origin defense)
"""
from __future__ import annotations

import dataclasses
import time
import unittest
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import httpx

from tongrampayment.payments.codes import new_link_code
from tongrampayment.services.announcements import is_safe_https_url
from tongrampayment.services.prices import PriceService
from tongrampayment.services.stocks import TOP_STOCKS, StockService
from tongrampayment.store.models import PaymentLink
from tongrampayment.ton.address import Address
from tongrampayment.ton.models import ChainMsg, ChainTx
from tongrampayment.web_gateway import attach_web_gateway
from tests.test_bot_flows import Base
from tests.test_miniapp import _sign_init_data


class _FakeStocks(StockService):
    def __init__(self) -> None:
        super().__init__(client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))))

    async def stock_snapshot(self, *, force: bool = False) -> list[dict[str, Any]]:
        return [
            {
                "symbol": sym,
                "name": name,
                "sector": sector,
                "price": 150.0 + idx,
                "change_24h": 1.5 if idx % 2 == 0 else -0.8,
                "high_24h": 155.0 + idx,
                "low_24h": 148.0 + idx,
                "prev_close": 149.0 + idx,
                "sparkline": [148.0, 149.5, 150.0 + idx],
            }
            for idx, (sym, name, _, sector) in enumerate(TOP_STOCKS)
        ]

    async def stock_chart(self, symbol: str, range_key: str = "1d") -> dict[str, Any] | None:
        return {
            "symbol": symbol,
            "name": symbol,
            "sector": "Tech",
            "range": range_key,
            "points": [
                {"ts": 1700000000, "label": "10:00", "price": 190.0},
                {"ts": 1700003600, "label": "11:00", "price": 195.0},
            ],
            "price": 195.0,
            "open": 190.0,
            "min": 190.0,
            "max": 195.0,
            "avg": 192.5,
            "change_pct": 2.63,
            "volatility_pct": 2.63,
        }


class MiniAppUpgradeTests(Base):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.s = dataclasses.replace(
            self.s,
            admin_ids=frozenset({9999}),
            webhook_public_url="https://pay.example.com",
        )
        self.bot.s = self.s
        self.bot.micropay.s = self.s

    def _hdr(self, uid: int, username: str = "u") -> dict[str, str]:
        return {"X-Telegram-Init-Data": _sign_init_data(self.s.bot_token, {"id": uid, "username": username, "first_name": username})}

    def _make_app(self, *, stocks: StockService | None = None) -> web.Application:
        app = web.Application()
        attach_web_gateway(
            app,
            store=self.store,
            engine=self.engine,
            settings=self.s,
            box=self.box,
            api=self.api,
            micropay=lambda: self.bot.micropay,
            stocks=stocks or _FakeStocks(),
        )
        return app

    # ---- Admin RBAC & Full Management ----
    async def test_admin_rbac_and_overview_users_tickets_broadcast_channel_export(self) -> None:
        await self.store.upsert_user(1001, "alice", "Alice", None)
        await self.store.upsert_user(9999, "boss", "Boss", None)
        tk = await self.store.open_ticket(1001, "Help with order")
        assert tk is not None

        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            # Non-admin sees is_admin=False and gets 403 on admin routes
            r_boot_u = await cli.get("/api/app/bootstrap", headers=self._hdr(1001, "alice"))
            self.assertEqual(r_boot_u.status, 200)
            self.assertFalse((await r_boot_u.json())["user"]["is_admin"])

            r_deny = await cli.get("/api/app/admin/overview", headers=self._hdr(1001, "alice"))
            self.assertEqual(r_deny.status, 403)

            # Admin sees is_admin=True and full overview
            r_boot_a = await cli.get("/api/app/bootstrap", headers=self._hdr(9999, "boss"))
            self.assertTrue((await r_boot_a.json())["user"]["is_admin"])

            r_ov = await cli.get("/api/app/admin/overview", headers=self._hdr(9999, "boss"))
            self.assertEqual(r_ov.status, 200)
            ov = await r_ov.json()
            self.assertGreaterEqual(ov["users"], 2)
            self.assertEqual(ov["open_tickets"], 1)

            # User inspect & block/unblock (cannot block self!)
            r_self_blk = await cli.post(
                "/api/app/admin/users/9999/status",
                json={"status": "blocked"},
                headers=self._hdr(9999),
            )
            self.assertEqual(r_self_blk.status, 400)

            r_blk = await cli.post(
                "/api/app/admin/users/1001/status",
                json={"status": "blocked"},
                headers=self._hdr(9999),
            )
            self.assertEqual(r_blk.status, 200)
            self.assertEqual((await self.store.get_user(1001)).status, "blocked")  # type: ignore[union-attr]

            # Blocked user is rejected from Mini App
            r_b = await cli.get("/api/app/bootstrap", headers=self._hdr(1001))
            self.assertEqual(r_b.status, 403)

            await cli.post("/api/app/admin/users/1001/status", json={"status": "active"}, headers=self._hdr(9999))

            # Ticket reply delivers message to user via BotApi (synced with Telegram bot!)
            r_ans = await cli.post(
                f"/api/app/admin/tickets/{tk.id}/answer",
                json={"answer": "Resolved for you!"},
                headers=self._hdr(9999),
            )
            self.assertEqual(r_ans.status, 200)
            ans_j = await r_ans.json()
            self.assertTrue(ans_j["delivered"])
            self.assertTrue(any(cid == 1001 and "Resolved for you!" in txt for cid, txt, _ in self.api.sent))

            # Broadcast queue
            r_bc = await cli.post(
                "/api/app/admin/broadcast",
                json={"text": "Hello everyone!"},
                headers=self._hdr(9999),
            )
            self.assertEqual(r_bc.status, 201)
            bid = (await r_bc.json())["id"]
            r_bc_get = await cli.get(f"/api/app/admin/broadcast/{bid}", headers=self._hdr(9999))
            self.assertEqual(r_bc_get.status, 200)

            # Required channel setting synced to store
            r_ch = await cli.post(
                "/api/app/admin/channel",
                json={"chat": "@MyOfficialChan", "enabled": True},
                headers=self._hdr(9999),
            )
            self.assertEqual(r_ch.status, 200)
            stored_ch = await self.store.get_setting("required_channel")
            self.assertEqual(stored_ch["chat"], "@MyOfficialChan")
            self.assertTrue(stored_ch["enabled"])

            # Logs & CSV export
            r_logs = await cli.get("/api/app/admin/logs", headers=self._hdr(9999))
            self.assertEqual(r_logs.status, 200)
            self.assertTrue(len((await r_logs.json())["audit"]) >= 3)

            r_csv = await cli.get("/api/app/admin/export?days=30", headers=self._hdr(9999))
            self.assertEqual(r_csv.status, 200)
            self.assertIn("tracking_code,status,asset", await r_csv.text())

    # ---- Announcements CRUD, Validation & Web/App Rendering ----
    async def test_announcements_crud_validation_and_web_rendering(self) -> None:
        self.assertFalse(is_safe_https_url("javascript:alert(1)"))
        self.assertFalse(is_safe_https_url("http://example.com"))
        self.assertFalse(is_safe_https_url("https://127.0.0.1/admin"))
        self.assertTrue(is_safe_https_url("https://t.me/TonGramPaymentBot"))

        await self.store.upsert_user(2001, "merch", "Merch", None)
        addr = Address(0, bytes([0x22] * 32))
        w = await self.store.add_wallet(2001, addr.raw, addr.friendly(bounceable=False), label=None,
                                        status="verified", method="micro_payment")
        lk = await self.store.create_link(PaymentLink(
            id=0, code=new_link_code(), owner_user_id=2001, wallet_id=w.id,
            recipient_address_raw=w.address_raw, title="VIP Pass",
            fixed_amount_nano=1_000_000_000, asset="TON",
        ))

        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            # Reject unsafe CTA URL
            r_bad = await cli.post(
                "/api/app/admin/announcements",
                json={"title": "Bad", "body": "x", "cta_text": "Click", "cta_url": "javascript:alert(1)"},
                headers=self._hdr(9999),
            )
            self.assertEqual(r_bad.status, 400)

            # Publish valid announcement with XSS chars to verify escaping
            r_ok = await cli.post(
                "/api/app/admin/announcements",
                json={
                    "title": "Spring <Promo>",
                    "body": "Zero fees this week!",
                    "kind": "banner",
                    "placement": "both",
                    "style": "promo",
                    "lang": "all",
                    "cta_text": "Open Bot",
                    "cta_url": "https://t.me/TonGramPaymentBot",
                },
                headers=self._hdr(9999),
            )
            self.assertEqual(r_ok.status, 201)
            aid = (await r_ok.json())["announcement"]["id"]

            # Public endpoint & bootstrap include it
            r_pub = await cli.get("/api/app/announcements?placement=app&lang=fa")
            self.assertEqual(r_pub.status, 200)
            self.assertEqual(len((await r_pub.json())["items"]), 1)

            # Web checkout page renders it safely escaped
            r_web = await cli.get(f"/p/{lk.code}?lang=en")
            self.assertEqual(r_web.status, 200)
            html_out = await r_web.text()
            self.assertIn("Spring &lt;Promo&gt;", html_out)
            self.assertNotIn("Spring <Promo>", html_out)
            self.assertIn("https://t.me/TonGramPaymentBot", html_out)

            # Toggle off & delete
            r_tog = await cli.post(f"/api/app/admin/announcements/{aid}/toggle", headers=self._hdr(9999))
            self.assertFalse((await r_tog.json())["announcement"]["active"])
            r_pub2 = await cli.get("/api/app/announcements?placement=app&lang=fa")
            self.assertEqual(len((await r_pub2.json())["items"]), 0)

            r_del = await cli.delete(f"/api/app/admin/announcements/{aid}", headers=self._hdr(9999))
            self.assertEqual(r_del.status, 200)

    # ---- Multi-Wallet Linking & Micro-Payment Verification ----
    async def test_multi_wallet_add_verify_default_delete(self) -> None:
        w1_addr = Address(0, bytes([0x33] * 32))
        w2_addr = Address(0, bytes([0x44] * 32))
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            # Add two TON wallets
            r1 = await cli.post(
                "/api/app/wallets",
                json={"address": w1_addr.friendly(bounceable=False), "label": "Primary"},
                headers=self._hdr(3001, "wuser"),
            )
            self.assertEqual(r1.status, 201)
            w1 = (await r1.json())["wallet"]
            self.assertEqual(w1["status"], "unverified")

            r2 = await cli.post(
                "/api/app/wallets",
                json={"address": w2_addr.friendly(bounceable=False), "label": "Backup", "source": "tonconnect"},
                headers=self._hdr(3001, "wuser"),
            )
            self.assertEqual(r2.status, 201)
            w2 = (await r2.json())["wallet"]
            self.assertEqual(w2["method"], "tonconnect")

            # Start verification on w1
            rs = await cli.post(f"/api/app/wallets/{w1['id']}/verify/start", headers=self._hdr(3001))
            self.assertEqual(rs.status, 200)
            ch = await rs.json()
            self.assertTrue(ch["ton_url"].startswith("ton://transfer/"))
            self.assertTrue(ch["money_url"].startswith("https://t.me/sendgrams"))

            # First check -> pending (no tx yet)
            rc1 = await cli.post(
                f"/api/app/wallets/{w1['id']}/verify/check",
                json={"challenge_id": ch["challenge_id"]},
                headers=self._hdr(3001),
            )
            self.assertEqual(rc1.status, 200)
            self.assertEqual((await rc1.json())["status"], "pending")

            # Inject matching on-chain self-transfer proof on provider
            self.chain.txs.append(
                ChainTx(
                    provider="fake",
                    hash_hex="proof_tx_hash_1",
                    account_raw=w1_addr.raw,
                    lt=100,
                    utime=int(self.clock()),
                    mc_block_seqno=500,
                    emulated=False,
                    finality="finalized",
                    aborted=False,
                    compute_success=True,
                    compute_skipped=False,
                    action_success=True,
                    has_bounce_phase=False,
                    credit_nano=0,
                    in_msg=ChainMsg(None, None, None, w1_addr.raw, 0, False, False, None, None, True),
                    out_msgs=(
                        ChainMsg(None, None, w1_addr.raw, w1_addr.raw, ch["amount_units"], False, False, None, None, False),
                    ),
                    indexer_head_seqno=510,
                )
            )
            rc2 = await cli.post(
                f"/api/app/wallets/{w1['id']}/verify/check",
                json={"challenge_id": ch["challenge_id"]},
                headers=self._hdr(3001),
            )
            self.assertEqual(rc2.status, 200)
            j2 = await rc2.json()
            self.assertEqual(j2["status"], "verified")
            self.assertEqual(j2["tx_hash"], "proof_tx_hash_1")

            # Set default & delete second wallet
            rd = await cli.post(f"/api/app/wallets/{w1['id']}/default", headers=self._hdr(3001))
            self.assertEqual(rd.status, 200)

            rdel = await cli.delete(f"/api/app/wallets/{w2['id']}", headers=self._hdr(3001))
            self.assertEqual(rdel.status, 200)

            rlist = await cli.get("/api/app/wallets", headers=self._hdr(3001))
            ws = (await rlist.json())["wallets"]
            self.assertEqual(len(ws), 1)
            self.assertEqual(ws[0]["status"], "verified")

    # ---- Stocks, Sparklines, Extended Charts & Security Hardening ----
    async def test_stocks_sparklines_and_security_hardening(self) -> None:
        # 1. Test StockService with mocked Yahoo Finance JSON & Stooq fallback
        def _mock_stock_handler(req: httpx.Request) -> httpx.Response:
            if "finance.yahoo.com" in str(req.url):
                return httpx.Response(200, json={
                    "chart": {
                        "result": [{
                            "meta": {
                                "regularMarketPrice": 212.5,
                                "chartPreviousClose": 210.0,
                                "regularMarketDayHigh": 214.0,
                                "regularMarketDayLow": 209.0,
                            },
                            "timestamp": [1700000000, 1700000900, 1700001800],
                            "indicators": {"quote": [{"close": [210.0, 211.2, 212.5]}]},
                        }]
                    }
                })
            return httpx.Response(404)

        svc = StockService(client=httpx.AsyncClient(transport=httpx.MockTransport(_mock_stock_handler)))
        snap = await svc.stock_snapshot()
        self.assertEqual(len(snap), 15)
        self.assertEqual(snap[0]["symbol"], "AAPL")
        self.assertEqual(len(snap[0]["sparkline"]), 3)
        ch = await svc.stock_chart("AAPL", "1mo")
        self.assertIsNotNone(ch)
        assert ch is not None
        self.assertIn("volatility_pct", ch)
        await svc.aclose()

        # 2. Test PriceService sparklines & extended timeframes (0=1H, 90D, 365D)
        now_ms = int(time.time() * 1000)

        def _mock_price_handler(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "/ticker/24hr" in u:
                return httpx.Response(200, json=[
                    {"symbol": "TONUSDT", "lastPrice": "5.2", "priceChangePercent": "3.5",
                     "highPrice": "5.4", "lowPrice": "4.9", "bidPrice": "5.19", "askPrice": "5.21", "closeTime": now_ms},
                    {"symbol": "TRXUSDT", "lastPrice": "0.21", "priceChangePercent": "-1.2",
                     "highPrice": "0.22", "lowPrice": "0.20", "bidPrice": "0.209", "askPrice": "0.211", "closeTime": now_ms},
                    {"symbol": "BTCUSDT", "lastPrice": "95000", "priceChangePercent": "2.1",
                     "highPrice": "96000", "lowPrice": "93000", "bidPrice": "94990", "askPrice": "95010", "closeTime": now_ms},
                ])
            if "/klines" in u:
                return httpx.Response(200, json=[
                    [now_ms - 7200000, "5.0", "5.1", "4.95", "5.05", "100", now_ms - 3600000],
                    [now_ms - 3600000, "5.05", "5.25", "5.0", "5.20", "120", now_ms],
                ])
            return httpx.Response(404)

        ps = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(_mock_price_handler)))
        msnap = await ps.market_snapshot()
        ton = next(x for x in msnap if x["symbol"] == "TON")
        self.assertGreaterEqual(len(ton["sparkline"]), 2)
        c1h = await ps.coin_chart("TON", 0)
        self.assertIsNotNone(c1h)
        assert c1h is not None
        self.assertIn("open", c1h)
        self.assertIn("volatility_pct", c1h)
        await ps.aclose()

        # 3. Test HTTP stock routes, security headers, and CSRF Origin blocking
        app = self._make_app()
        async with TestClient(TestServer(app)) as cli:
            r_stk = await cli.get("/api/app/stocks")
            self.assertEqual(r_stk.status, 200)
            self.assertEqual(len((await r_stk.json())["items"]), 15)

            r_sch = await cli.get("/api/app/stocks/AAPL/chart?range=1mo")
            self.assertEqual(r_sch.status, 200)
            self.assertEqual((await r_sch.json())["symbol"], "AAPL")

            r_s404 = await cli.get("/api/app/stocks/INVALID/chart")
            self.assertEqual(r_s404.status, 404)

            # Security headers on /app (including HSTS under X-Forwarded-Proto: https)
            r_app = await cli.get("/app?lang=fa", headers={"X-Forwarded-Proto": "https"})
            self.assertEqual(r_app.status, 200)
            self.assertIn("frame-ancestors", r_app.headers["Content-Security-Policy"])
            self.assertIn("object-src 'none'", r_app.headers["Content-Security-Policy"])
            self.assertIn("Strict-Transport-Security", r_app.headers)
            self.assertIn("Permissions-Policy", r_app.headers)
            body = await r_app.text()
            self.assertIn("admin-top-btn", body)
            self.assertIn("stk-strip", body)
            self.assertIn("btn-add-wallet", body)

            # CSRF cross-origin POST form protection
            r_csrf = await cli.post(
                "/p/ANYCODE/order",
                headers={"Origin": "https://evil-attacker.example"},
                data={"payer": "Mallory"},
            )
            self.assertEqual(r_csrf.status, 403)


if __name__ == "__main__":
    unittest.main()
