"""Phase 1 functional, privacy, concurrency, chaos, Gzip, and load-resilience tests."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import time
import unittest
from dataclasses import replace
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from tongrampayment.bot import texts as T
from tongrampayment.payments.states import S
from tongrampayment.services.balances import BalanceService
from tongrampayment.services.prices import PriceService
from tongrampayment.services.report import build_report
from tongrampayment.store.models import Cursor, Intent
from tongrampayment.web_gateway import attach_web_gateway
from tongrampayment.webhook import gzip_middleware

from .fakes import msg, tx
from .test_bot_flows import TON, Base, rand_addr


def _sign_init_data(bot_token: str, user_obj: dict[str, Any], *, auth_date: int | None = None) -> str:
    params = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps(user_obj, separators=(",", ":")),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret, check.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(params)


class PrivacyAndBotUxPhase1Tests(Base):
    async def test_counterparty_privacy_default_alias_only_and_opt_in_username(self):
        addr, link = await self.make_receiver()
        # Give both users usernames and real Telegram names distinct from their aliases
        await self.store.upsert_user(1, "secret_payer_handle", "RealPayer", "SecretLast")
        await self.store.upsert_user(2, "secret_merch_handle", "RealMerch", "SecretLast")

        # 1. Payer opens link: recipient_card must NOT expose recipient's numeric Telegram ID or un-opted-in @username
        await self.text(1, f"/start {link.code}")
        card_msg = self.api.last_text()
        self.assertIn("Shop", card_msg)
        self.assertNotIn("Telegram ID", card_msg)
        self.assertNotIn("secret_merch_handle", card_msg)

        # 2. Payer starts payment; verify payment_message & receipt hide Telegram ID and un-opted-in @username
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        payer_u = await self.store.get_user(1)
        assert payer_u is not None
        short_msg = T.payment_message(it, for_recipient=True, payer=payer_u)
        full_msg = T.receipt(it, for_recipient=True, explorer_tx_url="https://ex/{hash}", payer=payer_u)
        for txt in (short_msg, full_msg):
            self.assertIn("Payer1", txt)
            self.assertNotIn("Telegram ID", txt)
            self.assertNotIn("secret_payer_handle", txt)
            self.assertNotIn("RealPayer", txt)

        # 3. Excel report must NOT contain counterparty's numeric Telegram ID or un-opted-in @username
        xlsx_bytes, count, _ = await build_report(self.store, 2, 0, self.clock() + 100)
        self.assertGreaterEqual(count, 1)
        self.assertNotIn(b"secret_payer_handle", xlsx_bytes)
        self.assertNotIn(b"Telegram ID", xlsx_bytes)

        # 4. User 1 opts in via 1-tap profile privacy button (u:priv) -> @username now appears next to alias
        await self.bot.handle_update(self.upd("callback_query", {
            "id": "cb_priv_on",
            "from": {"id": 1, "first_name": "RealPayer", "username": "secret_payer_handle"},
            "message": {"message_id": 10, "chat": {"id": 1, "type": "private"}},
            "data": "u:priv",
        }))
        payer_opt = await self.store.get_user(1)
        assert payer_opt is not None
        self.assertTrue(payer_opt.show_username)
        opted_msg = T.payment_message(it, for_recipient=True, payer=payer_opt)
        self.assertIn("Payer1 (@secret_payer_handle)", opted_msg)
        self.assertNotIn("Telegram ID", opted_msg)

        # Toggle off again -> hidden again
        await self.bot.handle_update(self.upd("callback_query", {
            "id": "cb_priv_off",
            "from": {"id": 1, "first_name": "RealPayer", "username": "secret_payer_handle"},
            "message": {"message_id": 10, "chat": {"id": 1, "type": "private"}},
            "data": "u:priv",
        }))
        self.assertFalse((await self.store.get_user(1)).show_username)

    async def test_vip_detection_via_forwarded_message_and_private_link(self):
        _, link = await self.make_receiver()
        # Mock get_chat / get_chat_member on fake API
        async def _get_chat(chat: Any) -> dict[str, Any]:
            return {"id": int(chat) if isinstance(chat, int) else -100999888777, "title": "Private VIP Club"}

        async def _get_chat_member(chat: Any, uid: int) -> dict[str, Any]:
            return {"status": "administrator", "can_invite_users": True}

        self.api.get_chat = _get_chat  # type: ignore[method-assign]
        self.api.get_chat_member = _get_chat_member  # type: ignore[method-assign]

        # 1. Forwarded photo-only message (empty text!) with forward_origin (Telegram Bot API 7+)
        await self.cb(2, f"l:vips:{link.id}")
        await self.bot.handle_update({
            "update_id": 9901,
            "message": {
                "message_id": 501,
                "chat": {"id": 2, "type": "private"},
                "from": {"id": 2, "first_name": "Shop"},
                "photo": [{"file_id": "abc"}],
                "forward_origin": {"type": "channel", "chat": {"id": -1001234567890, "title": "Private VIP Club"}},
            },
        })
        lk = await self.store.get_link(link.id)
        assert lk is not None
        self.assertEqual(lk.vip_chat_id, -1001234567890)
        self.assertEqual(lk.vip_chat_title, "Private VIP Club")

        # 2. Private post link https://t.me/c/2233445566/99 -> -1002233445566
        await self.cb(2, f"l:vips:{link.id}")
        await self.text(2, "https://t.me/c/2233445566/99")
        lk2 = await self.store.get_link(link.id)
        assert lk2 is not None
        self.assertEqual(lk2.vip_chat_id, -1002233445566)

        # 3. Invite link https://t.me/+secret -> friendly guidance to forward a message
        await self.cb(2, f"l:vips:{link.id}")
        await self.text(2, "https://t.me/+abc123XYZ")
        self.assertIn("فوروارد", self.api.last_text())

    async def test_one_tap_history_cleanup_presets(self):
        addr, link = await self.make_receiver()
        now = self.clock()
        old_it = Intent(
            id="old-1", tracking_code="TPOLD1111111", comment="TPOLD1111111",
            recipient_user_id=2, recipient_address_raw=addr.raw, amount_nano=TON,
            status=S.EXPIRED.value, link_id=link.id, payer_user_id=1,
            created_at=now, updated_at=now, expires_at=now + 60,
        )
        await self.store.create_intent(old_it, actor="test")
        # Advance 45 days so old_it is older than 30 days and new_it is today
        self.clock.advance(45 * 86400)
        now2 = self.clock()
        new_it = Intent(
            id="new-1", tracking_code="TPNEW2222222", comment="TPNEW2222222",
            recipient_user_id=2, recipient_address_raw=addr.raw, amount_nano=TON,
            status=S.EXPIRED.value, link_id=link.id, payer_user_id=1,
            created_at=now2, updated_at=now2, expires_at=now2 + 3600,
        )
        await self.store.create_intent(new_it, actor="test")

        await self.cb(2, "hc:menu")
        markup = json.dumps(self.api.sent[-1][2])
        for cb_data in ("hc:d:1", "hc:d:7", "hc:d:30", "hc:old:30", "hc:all", "hc:range"):
            self.assertIn(cb_data, markup)

        # 1-tap: hide older than 30 days -> hides only old_it for user 2, keeps new_it and keeps user 1 intact
        await self.cb(2, "hc:old:30")
        self.assertIn("hc:rangeok", json.dumps(self.api.sent[-1][2]))
        await self.cb(2, "hc:rangeok")
        u2_items, _ = await self.store.page_user_payments(2, 0, 10)
        u1_items, _ = await self.store.page_user_payments(1, 0, 10)
        self.assertEqual([x.id for x in u2_items], ["new-1"])
        self.assertEqual(len(u1_items), 2)

    async def test_link_advanced_menu_and_bot_link_priority(self):
        _, link = await self.make_receiver()
        self.bot.s = replace(self.s, webhook_public_url="https://pay.example.com")
        await self.cb(2, f"l:v:{link.id}")
        markup_str = json.dumps(self.api.sent[-1][2], ensure_ascii=False)
        # Share button uses the Telegram Bot link, NOT the web /p/ link
        self.assertIn("t.me%2FTonGramPaymentTestBot%3Fstart%3D", markup_str)
        self.assertNotIn("pay.example.com%2Fp%2F", markup_str)
        # Webhook and options are grouped inside unified Advanced button
        self.assertIn(f"l:adv:{link.id}", markup_str)
        self.assertNotIn(f"l:wh:{link.id}", markup_str)
        self.assertNotIn(f"l:opt:{link.id}", markup_str)

        # Opening Advanced shows short dev/site note + Webhook + Return/Capacity + API keys
        await self.cb(2, f"l:adv:{link.id}")
        adv_txt = self.api.last_text()
        adv_mk = json.dumps(self.api.sent[-1][2], ensure_ascii=False)
        self.assertIn("برنامه‌نویسان", adv_txt)
        self.assertIn(f"l:wh:{link.id}", adv_mk)
        self.assertIn(f"l:opt:{link.id}", adv_mk)
        self.assertIn("api:menu", adv_mk)


class ResilienceChaosAndLoadTests(Base):
    async def test_balance_service_cache_and_failure_backoff(self):
        calls = 0

        def _handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls <= 2:
                return httpx.Response(500, json={"error": "down"})
            if "walletStates" in str(request.url):
                return httpx.Response(200, json={"wallets": [{"balance": str(2 * TON)}]})
            return httpx.Response(200, json={"jetton_wallets": [{"balance": "5000000"}]})

        now = [1000.0]
        client = httpx.AsyncClient(transport=httpx.MockTransport(_handler))
        svc = BalanceService(client=client, clock=lambda: now[0])
        try:
            # First call fails -> enters 15s fail-backoff
            r1 = await svc.wallet("ton", "UQTestAddr")
            self.assertEqual(r1, {"TON": None, "USDT_TON": None})
            c_after_fail = calls
            # Immediate retry within 15s does NOT hit upstream again
            now[0] += 5.0
            r2 = await svc.wallet("ton", "UQTestAddr")
            self.assertEqual(r2, {"TON": None, "USDT_TON": None})
            self.assertEqual(calls, c_after_fail)
            # After 15s backoff expires, retries and succeeds + caches 60s
            now[0] += 15.0
            r3 = await svc.wallet("ton", "UQTestAddr")
            self.assertEqual(r3, {"TON": 2 * TON, "USDT_TON": 5_000_000})
            c_after_ok = calls
            now[0] += 20.0
            r4 = await svc.wallet("ton", "UQTestAddr")
            self.assertEqual(r4, r3)
            self.assertEqual(calls, c_after_ok)
        finally:
            await svc.aclose()

    async def test_checkout_wallet_links_safe_for_telegram_webview_and_balances_api(self):
        addr, link = await self.make_receiver()
        s = replace(self.s, bot_username="TonGramPayBot", webhook_public_url="https://pay.example.com")

        class _FakeBal:
            async def wallet(self, chain: str, address: str) -> dict[str, int | None]:
                return {"TON": 3 * TON, "USDT_TON": 12_500_000}

        class _FakePrices:
            async def usd_rate(self, asset: str) -> Decimal | None:
                return Decimal("5.00") if asset == "TON" else Decimal("1.00")

            async def market_snapshot(self, force: bool = False) -> list[dict[str, Any]]:
                return [{"symbol": "TON", "name": "Toncoin", "price": 5.0, "change_24h": 2.5, "supported": True}]

        self.engine.prices = _FakePrices()  # type: ignore[assignment]
        app = web.Application(middlewares=[gzip_middleware])
        attach_web_gateway(app, store=self.store, engine=self.engine, settings=s, box=self.box, balances=_FakeBal())
        init_u2 = _sign_init_data(s.bot_token, {"id": 2, "first_name": "Merchant"})

        async with TestClient(TestServer(app)) as client:
            # 1. Create guest order and verify /o/{tracking} has NO raw ton:// in href="..."
            r_ord = await client.post(f"/p/{link.code}/order?lang=fa", data={"payer": "WebGuest"}, allow_redirects=False)
            self.assertEqual(r_ord.status, 302)
            ro = await client.get(r_ord.headers["Location"])
            self.assertEqual(ro.status, 200)
            o_html = await ro.text()
            self.assertIn("openWallet(this)", o_html)
            self.assertIsNone(re.search(r'href="ton://', o_html))
            self.assertIn('data-ton="ton://transfer/', o_html)

            # 2. Mini App QR prioritizes Bot link
            r_qr = await client.get(f"/api/app/links/{link.code}/qr", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_qr.status, 200)
            qr_j = await r_qr.json()
            self.assertTrue(qr_j["url"].startswith(f"https://t.me/TonGramPayBot?start={link.code}"))

            # 3. Live wallet balances API requires initData and computes USD portfolio accurately
            r_unauth = await client.get("/api/app/balances")
            self.assertEqual(r_unauth.status, 401)
            r_bal = await client.get("/api/app/balances", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_bal.status, 200)
            bal_j = await r_bal.json()
            # 3 TON * $5 + 12.5 USDT * $1 = $27.50
            self.assertAlmostEqual(bal_j["total_usd"], 27.5, places=2)
            self.assertEqual(len(bal_j["wallets"]), 1)

            # 4. Mini App privacy toggle API works and reflects in bootstrap
            r_priv = await client.post("/api/app/privacy", json={"show_username": True},
                                       headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_priv.status, 200)
            self.assertTrue((await r_priv.json())["show_username"])
            r_boot = await client.get("/api/app/bootstrap", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_boot.status, 200)
            boot_j = await r_boot.json()
            self.assertTrue(boot_j["user"]["show_username"])

            # 5. Gzip middleware compresses /app HTML when Accept-Encoding: gzip is sent
            r_gz = await client.get("/app?lang=fa", headers={"Accept-Encoding": "gzip"})
            self.assertEqual(r_gz.status, 200)
            self.assertEqual(r_gz.headers.get("Content-Encoding"), "gzip")

    async def test_chaos_total_external_outage_and_concurrent_load(self):
        addr, link = await self.make_receiver()
        # Inject completely broken external price + balance services (raising timeouts & HTTP errors)
        def _always_fail(_req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("simulated total external outage")

        bad_client = httpx.AsyncClient(transport=httpx.MockTransport(_always_fail))
        self.engine.prices = PriceService(client=bad_client)
        bad_bal = BalanceService(client=bad_client)

        app = web.Application(middlewares=[gzip_middleware])
        attach_web_gateway(app, store=self.store, engine=self.engine, settings=self.s, box=self.box, balances=bad_bal)
        init_u2 = _sign_init_data(self.s.bot_token, {"id": 2, "first_name": "Merchant"})

        try:
            async with TestClient(TestServer(app)) as client:
                # 1. Under total external outage, /api/app/balances & /api/app/markets still succeed gracefully (HTTP 200)
                rb, rm = await asyncio.gather(
                    client.get("/api/app/balances", headers={"X-Telegram-Init-Data": init_u2}),
                    client.get("/api/app/markets"),
                )
                self.assertEqual(rb.status, 200)
                self.assertEqual(rm.status, 200)
                self.assertIsNone((await rb.json())["total_usd"])
                self.assertEqual((await rm.json())["items"], [])

                # 2. Concurrent burst load on /app and /api/app/bootstrap (20 concurrent requests)
                latencies: list[float] = []

                async def _hit_bootstrap() -> int:
                    t0 = time.perf_counter()
                    r = await client.get("/api/app/bootstrap",
                                         headers={"X-Telegram-Init-Data": init_u2, "Accept-Encoding": "gzip"})
                    await r.read()
                    latencies.append((time.perf_counter() - t0) * 1000)
                    return r.status

                statuses = await asyncio.gather(*(_hit_bootstrap() for _ in range(20)))
                self.assertTrue(all(st == 200 for st in statuses), f"unexpected statuses: {statuses}")
                latencies.sort()
                p95 = latencies[int(len(latencies) * 0.95) - 1]
                self.assertLess(p95, 500.0, f"p95 latency too high: {p95:.1f}ms")

            # 3. Concurrency race: simultaneous cancel vs on-chain scan never crashes or duplicates settlement
            await self.text(1, f"/start {link.code}")
            await self.cb(1, f"pay:go:{link.id}")
            it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
            await self.store.save_cursor(Cursor(addr.raw, 0, None, min_utime=0))
            self.chain.txs.append(tx(account=addr.raw, hash_hex="a" * 64, lt=100, utime=int(self.clock()) + 1,
                                     in_msg=msg(src=rand_addr("race").raw, dst=addr.raw, value=TON, comment=it.comment)))
            res_race = await asyncio.gather(
                self.engine.cancel_intent(1, it.tracking_code),
                self.engine.scan_account(addr.raw),
                return_exceptions=True,
            )
            # Neither task causes an unhandled internal crash (PaymentError is acceptable if scan settled first)
            for r in res_race:
                if isinstance(r, BaseException):
                    self.assertEqual(type(r).__name__, "PaymentError")
            final = await self.store.get_intent(it.id)
            assert final is not None
            self.assertIn(final.status, (S.CONFIRMED.value, S.EXPIRED.value, S.MANUAL_REVIEW.value))
        finally:
            await bad_client.aclose()


if __name__ == "__main__":
    unittest.main()
