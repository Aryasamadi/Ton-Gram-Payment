"""High-concurrency web gateway, pre-compressed RAM cache, /health, backpressure & multi-worker tests."""

from __future__ import annotations

import asyncio
import unittest
from pathlib import Path
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from tongrampayment.config import Settings
from tongrampayment.payments.engine import PaymentEngine
from tongrampayment.security.crypto import SecretBox
from tongrampayment.services.announcements import active_announcements, clear_announcements_cache, save_announcements
from tongrampayment.services.prices import PriceService
from tongrampayment.services.stocks import StockService
from tongrampayment.store.memory import MemoryStore
from tongrampayment.web_gateway import attach_web_gateway
from tongrampayment.webhook import gzip_middleware

ROOT = Path(__file__).resolve().parent.parent


def _test_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "bot_token": "123456:ABCDEF_TEST_TOKEN_0123456789012345678901",
        "bot_id": 123456,
        "database_url": "postgresql://unused",
        "master_key": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        "master_key_id": "v1",
        "admin_ids": frozenset({1}),
        "bot_username": "tgp_test_bot",
    }
    base.update(overrides)
    return Settings(**base)


class HighConcurrencyWebTests(unittest.IsolatedAsyncioTestCase):
    async def test_precompressed_shell_static_etag_and_health(self) -> None:
        settings = _test_settings()
        store = MemoryStore()
        engine = PaymentEngine(store=store, pool=None, settings=settings)  # type: ignore[arg-type]
        box = SecretBox(settings.master_key, settings.master_key_id)
        app = web.Application(middlewares=[gzip_middleware])
        attach_web_gateway(app, store=store, engine=engine, settings=settings, box=box)

        async with TestClient(TestServer(app)) as cli:
            rh = await cli.get("/health")
            self.assertEqual(rh.status, 200)
            hdata = await rh.json()
            self.assertTrue(hdata["ok"])
            self.assertTrue(hdata["db_ok"])
            self.assertEqual(hdata["max_inflight"], settings.web_max_inflight)
            self.assertEqual((await cli.get("/healthz")).status, 200)

            r1 = await cli.get("/app?lang=en", headers={"Accept-Encoding": "gzip"})
            self.assertEqual(r1.status, 200)
            self.assertEqual(r1.headers.get("Content-Encoding"), "gzip")
            etag = r1.headers.get("ETag")
            self.assertTrue(etag)
            self.assertIn("max-age=", r1.headers.get("Cache-Control", ""))
            r304 = await cli.get("/app?lang=en", headers={"If-None-Match": etag or ""})
            self.assertEqual(r304.status, 304)

            for path in (
                "/static/tonconnect-ui.min.js",
                "/checkout.js",
                "/icon.svg",
                "/inline-icon.png",
                "/tonconnect-manifest.json",
            ):
                rs = await cli.get(path, headers={"Accept-Encoding": "gzip"})
                self.assertEqual(rs.status, 200, path)
                se = rs.headers.get("ETag")
                self.assertTrue(se, path)
                self.assertIn("max-age=", rs.headers.get("Cache-Control", ""), path)
                rs304 = await cli.get(path, headers={"If-None-Match": se or ""})
                self.assertEqual(rs304.status, 304, path)

    async def test_backpressure_protects_fast_paths_and_webhook(self) -> None:
        """When dynamic routes saturate WEB_MAX_INFLIGHT, /health, /app, and /telegram/webhook stay instant."""
        settings = _test_settings(web_max_inflight=16, web_queue_timeout_seconds=0.15)
        store = MemoryStore()
        engine = PaymentEngine(store=store, pool=None, settings=settings)  # type: ignore[arg-type]
        box = SecretBox(settings.master_key, settings.master_key_id)
        app = web.Application(middlewares=[gzip_middleware])

        gate = asyncio.Event()

        async def slow_dynamic(_req: web.Request) -> web.Response:
            await gate.wait()
            return web.json_response({"ok": True})

        async def fast_webhook(_req: web.Request) -> web.Response:
            return web.Response(text="ok")

        app.router.add_get("/api/test-slow", slow_dynamic)
        app.router.add_post(settings.webhook_path, fast_webhook)
        attach_web_gateway(app, store=store, engine=engine, settings=settings, box=box)

        async with TestClient(TestServer(app)) as cli:
            holders = [asyncio.create_task(cli.get("/api/test-slow")) for _ in range(16)]
            await asyncio.sleep(0.05)

            r_busy = await cli.get("/api/test-slow")
            self.assertEqual(r_busy.status, 503)
            self.assertEqual(r_busy.headers.get("Retry-After"), "2")

            self.assertEqual((await cli.get("/health")).status, 200)
            self.assertEqual((await cli.get("/app?lang=en")).status, 200)
            self.assertEqual((await cli.post(settings.webhook_path)).status, 200)

            gate.set()
            resps = await asyncio.gather(*holders)
            self.assertTrue(all(r.status == 200 for r in resps))

    async def test_announcements_ttl_cache_and_invalidation(self) -> None:
        store = MemoryStore()
        clear_announcements_cache(store)
        calls = 0
        orig_get = store.get_setting

        async def counting_get(key: str) -> Any:
            nonlocal calls
            calls += 1
            return await orig_get(key)

        store.get_setting = counting_get  # type: ignore[method-assign]
        await active_announcements(store, placement="web", lang="en")
        await active_announcements(store, placement="web", lang="en")
        self.assertEqual(calls, 1)

        await save_announcements(
            store,
            [{"id": "a1", "title": "Hi", "body": "B", "active": True, "placement": "both", "lang": "all"}],
            1,
        )
        items = await active_announcements(store, placement="web", lang="en")
        self.assertEqual(len(items), 1)
        self.assertEqual(calls, 2)
        clear_announcements_cache(store)

    async def test_provider_stale_while_revalidate_non_blocking(self) -> None:
        now = [1000.0]
        ps = PriceService(clock=lambda: now[0])
        ps._market_cache = (900.0, [{"symbol": "TON", "price": 5.0}])
        started = asyncio.Event()
        finish = asyncio.Event()

        async def slow_binance() -> list[dict[str, Any]]:
            started.set()
            await finish.wait()
            return [{"symbol": "TON", "price": 5.5}]

        ps._market_binance = slow_binance  # type: ignore[method-assign]
        ps._attach_sparklines = lambda _items, _t: asyncio.sleep(0)  # type: ignore[method-assign]
        res = await asyncio.wait_for(ps.market_snapshot(stale_while_revalidate=True), 0.2)
        self.assertEqual(res, [{"symbol": "TON", "price": 5.0}])
        await asyncio.wait_for(started.wait(), 0.5)
        finish.set()
        await ps.aclose()

        ss = StockService(clock=lambda: now[0])
        ss._snap_cache = (500.0, [{"symbol": "AAPL", "price": 200.0}])
        s_started = asyncio.Event()
        s_finish = asyncio.Event()

        async def slow_spark() -> dict[str, dict[str, Any]]:
            s_started.set()
            await s_finish.wait()
            return {"AAPL": {"symbol": "AAPL", "price": 205.0}}

        ss._yahoo_spark_batch = slow_spark  # type: ignore[method-assign]
        sres = await asyncio.wait_for(ss.stock_snapshot(stale_while_revalidate=True), 0.2)
        self.assertEqual(sres, [{"symbol": "AAPL", "price": 200.0}])
        await asyncio.wait_for(s_started.wait(), 0.5)
        s_finish.set()
        await ss.aclose()

    def test_caddy_and_compose_high_concurrency_config(self) -> None:
        caddy = (ROOT / "deploy/Caddyfile").read_text(encoding="utf-8")
        self.assertIn("/health", caddy)
        self.assertIn("encode zstd gzip", caddy)
        self.assertIn("WEB_UPSTREAM", caddy)
        self.assertIn("reverse_proxy bot:8080", caddy)

        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("nofile:", compose)
        self.assertIn("max_connections=80", compose)
        self.assertIn('profiles: ["scale"]', compose)
        self.assertIn('command: ["web"]', compose)
