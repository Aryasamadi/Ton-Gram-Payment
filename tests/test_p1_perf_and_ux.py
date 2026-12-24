"""Regression tests for Phase P1 performance, scalability, security hardening, and UX polish.

Covers:
- D-02: SwapService bounded LRU caches & PriceService / StockService single-flight deduplication
- A-05: ?force=1 cache-busting protection on /api/app/markets and /api/app/stocks
- C-04: Adaptive prioritized Worker.scan_once (hot first + round-robin idle chunks + error isolation)
- C-07: Concurrent WebhookDispatcher.run_once (slow endpoint does not head-of-line block fast ones)
- D-03 & D-04: Mini App Marquee observer re-binding, Liquid Glass skeleton, Admin confirmSheet + withBusy
- A-08 & D-05: checkout.js ?embed=1 HTTPS framing, CORP header, GPU blur removal & visibility-aware polling
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
import unittest
from decimal import Decimal
from urllib.parse import urlencode

import httpx
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from tests.fakes import FakeChain, rand_addr, settings
from tongrampayment.miniapp_ui_ext import EXTRA_CSS, EXTRA_JS
from tongrampayment.payments.engine import PaymentEngine
from tongrampayment.security.crypto import SecretBox
from tongrampayment.services.prices import PriceService
from tongrampayment.services.stocks import StockService
from tongrampayment.services.swap import SwapService
from tongrampayment.services.webhooks import WebhookDispatcher
from tongrampayment.store.memory import MemoryStore
from tongrampayment.store.models import PaymentLink
from tongrampayment.ton.providers.base import ProviderHandle, ProviderPool
from tongrampayment.web_gateway import attach_web_gateway
from tongrampayment.worker import Worker


def _box() -> SecretBox:
    return SecretBox(base64.b64encode(secrets.token_bytes(32)).decode("ascii"), "k1")


def _pool() -> ProviderPool:
    return ProviderPool([ProviderHandle(FakeChain())])


def _make_init_data(bot_token: str, user_id: int) -> str:
    params = {
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": user_id, "first_name": f"U{user_id}"}, separators=(",", ":")),
    }
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return urlencode(params)


class P1PerfAndUxTests(unittest.IsolatedAsyncioTestCase):
    async def test_d02_swap_service_lru_cache_is_bounded(self) -> None:
        calls = 0

        def _handler(req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={
                "ask_units": "3500000", "min_ask_units": "3465000",
                "router_address": "EQB3ncyBUTjZUA5EnFKR5_EnOMI9V1tTEAAPaiU71gc4TiUt",
            })

        svc = SwapService(client=httpx.AsyncClient(transport=httpx.MockTransport(_handler)))
        svc._MAX_QUOTE_CACHE = 8  # shrink limit for fast deterministic test
        try:
            for i in range(1, 20):
                await svc.quote("TON", "USDT", Decimal(i))
            self.assertLessEqual(len(svc._cache), 8)
            self.assertEqual(calls, 19)
        finally:
            await svc.aclose()

    async def test_d02_price_and_stock_singleflight_coalesces_concurrent_requests(self) -> None:
        price_hits = 0

        async def _price_handler(req: httpx.Request) -> httpx.Response:
            nonlocal price_hits
            if "coingecko.com" in str(req.url):
                price_hits += 1
                await asyncio.sleep(0.05)
                return httpx.Response(200, json={"the-open-network": {"usd": 4.2}})
            return httpx.Response(404)

        ps = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(_price_handler)))
        try:
            rates = await asyncio.gather(*(ps.usd_rate("TON") for _ in range(10)))
            self.assertTrue(all(r == Decimal("4.2") for r in rates))
            self.assertEqual(price_hits, 1)
        finally:
            await ps.aclose()

        stock_hits = 0

        async def _stock_handler(req: httpx.Request) -> httpx.Response:
            nonlocal stock_hits
            if "spark" in str(req.url):
                stock_hits += 1
                await asyncio.sleep(0.05)
                return httpx.Response(200, json={
                    "AAPL": {"close": [208.0, 210.5], "chartPreviousClose": 208.0},
                })
            return httpx.Response(404)

        ss = StockService(client=httpx.AsyncClient(transport=httpx.MockTransport(_stock_handler)))
        try:
            snaps = await asyncio.gather(*(ss.stock_snapshot() for _ in range(6)))
            self.assertEqual(stock_hits, 1)
            self.assertTrue(all(len(s) >= 1 for s in snaps))
        finally:
            await ss.aclose()

    async def test_a05_unauthenticated_force_cannot_bust_market_cache(self) -> None:
        s = settings(webhook_public_url="https://pay.example.com")
        store = MemoryStore()
        await store.upsert_user(5, "u5", "U5", None)

        class _CountingPrices:
            def __init__(self) -> None:
                self.force_flags: list[bool] = []

            async def market_snapshot(self, *, force: bool = False) -> list[dict[str, object]]:
                self.force_flags.append(force)
                return [{"symbol": "TON", "name": "Toncoin", "price": 5.0, "change_24h": 1.0}]

            async def aclose(self) -> None:
                return None

        eng = PaymentEngine(store, _pool(), s)
        prices = _CountingPrices()
        eng.prices = prices  # type: ignore[assignment]

        app = web.Application()
        attach_web_gateway(app, store=store, engine=eng, settings=s, box=_box())
        async with TestClient(TestServer(app)) as client:
            # Unauthenticated ?force=1 MUST be downgraded to force=False
            r1 = await client.get("/api/app/markets?force=1")
            self.assertEqual(r1.status, 200)
            self.assertEqual(prices.force_flags, [False])

            # Authenticated ?force=1 succeeds once, then immediately hits 15s cooldown -> False
            init = _make_init_data(s.bot_token, 5)
            r2 = await client.get("/api/app/markets?force=1", headers={"X-Telegram-Init-Data": init})
            self.assertEqual(r2.status, 200)
            r3 = await client.get("/api/app/markets?force=1", headers={"X-Telegram-Init-Data": init})
            self.assertEqual(r3.status, 200)
            self.assertEqual(prices.force_flags, [False, True, False])

    async def test_c04_worker_scan_once_prioritizes_hot_and_chunks_idle_and_isolates_errors(self) -> None:
        store = MemoryStore()
        s = settings(scan_interval_seconds=10)

        class _FakeStore(MemoryStore):
            async def list_scan_accounts(self) -> list[tuple[str, bool]]:
                return [("hot-1", True), ("hot-bad", True)] + [(f"idle-{i}", False) for i in range(40)]

        fstore = _FakeStore()
        scanned: list[str] = []

        class _FakeEngine:
            async def scan_account(self, acct: str) -> None:
                scanned.append(acct)
                if acct == "hot-bad":
                    raise RuntimeError("transient rpc crash")

        w = Worker(fstore, s, object(), _box())  # type: ignore[arg-type]
        w.engine = _FakeEngine()  # type: ignore[assignment]
        try:
            # First tick triggers full scan: both hot + 25 idle chunk (isolated from hot-bad crash)
            await w.scan_once()
            self.assertIn("hot-1", scanned)
            self.assertIn("hot-bad", scanned)
            idle_scanned = [a for a in scanned if a.startswith("idle-")]
            self.assertEqual(len(idle_scanned), 25)

            # Immediate second tick: ONLY hot accounts scanned (idle skipped until full_interval)
            scanned.clear()
            await w.scan_once()
            self.assertEqual(set(scanned), {"hot-1", "hot-bad"})

            # Advance _last_full_scan past interval -> next 25 idle accounts wrap around round-robin
            scanned.clear()
            w._last_full_scan = 0.0
            await w.scan_once()
            idle_2 = [a for a in scanned if a.startswith("idle-")]
            self.assertEqual(len(idle_2), 25)
            self.assertIn("idle-39", idle_2)
            self.assertIn("idle-0", idle_2)
        finally:
            await w.prices.aclose()
            await w.webhooks.aclose()
            _ = store

    async def test_c07_webhooks_run_concurrently_without_head_of_line_blocking(self) -> None:
        store = MemoryStore()
        box = _box()
        await store.upsert_user(1, "m", "M", None)
        addr = rand_addr("wh_conc")
        w = await store.add_wallet(1, addr.raw, addr.friendly(bounceable=False),
                                   label=None, status="verified", method="micro_payment")
        lk = await store.create_link(PaymentLink(0, "PAYCONC12345", 1, w.id, w.address_raw,
                                                 webhook_url="https://hook.example.com/cb"))
        for i in range(4):
            await store.enqueue_webhook(f"intent-{i}", lk.id, "payment.confirmed",
                                        f"https://hook.example.com/{i}", {"i": i}, 0.0)

        async def _slow_handler(req: httpx.Request) -> httpx.Response:
            await asyncio.sleep(0.12)
            return httpx.Response(200)

        disp = WebhookDispatcher(
            store, box,
            client=httpx.AsyncClient(transport=httpx.MockTransport(_slow_handler)),
            check_dns=False,
        )
        try:
            t0 = time.monotonic()
            sent = await disp.run_once()
            dt = time.monotonic() - t0
            self.assertEqual(sent, 4)
            # 4 x 0.12s sequential would be >= 0.48s; concurrent completes in ~0.12-0.25s.
            self.assertLess(dt, 0.35)
        finally:
            await disp.aclose()

    async def test_a08_and_d05_checkout_embed_csp_corp_and_gpu_optimization(self) -> None:
        s = settings(webhook_public_url="https://pay.example.com", bot_username="tgpbot")
        store = MemoryStore()
        await store.upsert_user(2, "shop", "Shop", None)
        addr = rand_addr("embed_shop")
        w = await store.add_wallet(2, addr.raw, addr.friendly(bounceable=False),
                                   label=None, status="verified", method="micro_payment")
        from tongrampayment.payments.codes import new_link_code
        lk = await store.create_link(PaymentLink(0, new_link_code(), 2, w.id, w.address_raw,
                                                 "Widget", 1_000_000_000, asset="TON"))
        eng = PaymentEngine(store, _pool(), s)
        app = web.Application()
        attach_web_gateway(app, store=store, engine=eng, settings=s, box=_box())

        async with TestClient(TestServer(app)) as client:
            # 1. Normal /p/{code} keeps strict Telegram-only frame-ancestors + no heavy 105px GPU blur
            r_norm = await client.get(f"/p/{lk.code}")
            self.assertEqual(r_norm.status, 200)
            self.assertIn("frame-ancestors 'self' https://web.telegram.org", r_norm.headers["Content-Security-Policy"])
            body = await r_norm.text()
            self.assertNotIn("blur(105px)", body)
            self.assertIn("prefers-reduced-motion", body)

            # 2. /checkout.js loads ?embed=1, adds clipboard-write & Cross-Origin-Resource-Policy: cross-origin
            r_js = await client.get("/checkout.js")
            self.assertEqual(r_js.status, 200)
            self.assertEqual(r_js.headers.get("Cross-Origin-Resource-Policy"), "cross-origin")
            js_text = await r_js.text()
            self.assertIn("?embed=1", js_text)
            self.assertIn("clipboard-write", js_text)

            # 3. /p/{code}?embed=1 allows HTTPS framing and preserves embed=1 through POST -> /o/{tracking}?embed=1
            r_emb = await client.get(f"/p/{lk.code}?embed=1")
            self.assertEqual(r_emb.status, 200)
            self.assertIn("frame-ancestors 'self' https:;", r_emb.headers["Content-Security-Policy"])

            r_post = await client.post(f"/p/{lk.code}/order?lang=en&embed=1",
                                       data={"payer": "Buyer"}, allow_redirects=False)
            self.assertEqual(r_post.status, 302)
            loc = r_post.headers["Location"]
            self.assertIn("embed=1", loc)
            r_ord = await client.get(loc)
            self.assertEqual(r_ord.status, 200)
            self.assertIn("frame-ancestors 'self' https:;", r_ord.headers["Content-Security-Policy"])
            ord_html = await r_ord.text()
            self.assertIn("visibilitychange", ord_html)

    def test_d03_and_d04_miniapp_marquee_observer_and_admin_ux_guards(self) -> None:
        self.assertIn("st.vp !== vp", EXTRA_JS)
        self.assertIn("st.io.disconnect()", EXTRA_JS)
        self.assertIn("function withBusy(", EXTRA_JS)
        self.assertIn('confirmSheet(t("adm_cfm_app")', EXTRA_JS)
        self.assertIn('confirmSheet(t("adm_cfm_bc")', EXTRA_JS)
        self.assertIn('if (!r.ok) throw new Error', EXTRA_JS)
        self.assertIn(".tgp-skel", EXTRA_CSS)
