"""Focused tests for Telegram Mini App (/app, /api/app/*), initData HMAC verification,
setChatMenuButton startup wiring, and bot checkout/cancel/history UX."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import unittest
from dataclasses import replace
from typing import Any
from urllib.parse import urlencode

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from tongrampayment.app import configure_menu_button
from tongrampayment.miniapp import InitDataError, verify_init_data
from tongrampayment.telegram.client import TelegramError
from tongrampayment.web_gateway import attach_web_gateway
from tests.test_bot_flows import Base


def _sign_init_data(bot_token: str, user_obj: dict[str, Any], *, auth_date: int | None = None,
                    extra: dict[str, str] | None = None) -> str:
    fields: dict[str, str] = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps(user_obj, separators=(",", ":")),
    }
    if extra:
        fields.update(extra)
    check_str = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret, check_str.encode("utf-8"), hashlib.sha256).hexdigest()
    fields["hash"] = sig
    return urlencode(fields)


class InitDataVerificationTests(unittest.TestCase):
    TOKEN = "123456789:AABBCCDDEEFFGGHHIIJJKKLLMMNNOOPPQQR"

    def test_valid_init_data(self):
        raw = _sign_init_data(self.TOKEN, {"id": 42, "first_name": "Arya", "username": "arya"}, auth_date=1_800_000_000)
        user = verify_init_data(raw, self.TOKEN, now=1_800_000_060)
        self.assertEqual(user["id"], 42)
        self.assertEqual(user["username"], "arya")

    def test_tampered_user_rejected(self):
        raw = _sign_init_data(self.TOKEN, {"id": 42, "first_name": "Arya"}, auth_date=1_800_000_000)
        tampered = raw.replace("42", "99")
        with self.assertRaises(InitDataError):
            verify_init_data(tampered, self.TOKEN, now=1_800_000_060)

    def test_wrong_bot_token_rejected(self):
        raw = _sign_init_data(self.TOKEN, {"id": 42}, auth_date=1_800_000_000)
        with self.assertRaises(InitDataError):
            verify_init_data(raw, "999999:OTHER_TOKEN", now=1_800_000_060)

    def test_expired_auth_date_rejected(self):
        raw = _sign_init_data(self.TOKEN, {"id": 42}, auth_date=1_700_000_000)
        with self.assertRaises(InitDataError):
            verify_init_data(raw, self.TOKEN, now=1_700_100_000, max_age=86400)

    def test_future_auth_date_rejected(self):
        raw = _sign_init_data(self.TOKEN, {"id": 42}, auth_date=1_800_001_000)
        with self.assertRaises(InitDataError):
            verify_init_data(raw, self.TOKEN, now=1_800_000_000)


class MenuButtonStartupTests(Base):
    async def test_configure_menu_button_calls_telegram_with_https_url(self):
        calls: list[tuple[str, dict[str, Any]]] = []

        class _Api:
            async def call(self, method: str, **params: Any) -> Any:
                calls.append((method, params))
                return True

        https_s = replace(self.s, webhook_public_url="https://pay.example.com")
        ok = await configure_menu_button(_Api(), https_s)  # type: ignore[arg-type]
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "setChatMenuButton")
        mb = calls[0][1]["menu_button"]
        self.assertEqual(mb["type"], "web_app")
        self.assertEqual(mb["web_app"]["url"], "https://pay.example.com/app")
        self.assertEqual(mb["text"], "TonGram")
        self.assertNotIn("مینی", mb["text"])
        self.assertNotIn("داشبورد", mb["text"])

    async def test_configure_menu_button_skips_when_no_https_url(self):
        called = False

        class _Api:
            async def call(self, method: str, **params: Any) -> Any:
                nonlocal called
                called = True

        no_https = replace(self.s, webhook_public_url=None)
        ok = await configure_menu_button(_Api(), no_https)  # type: ignore[arg-type]
        self.assertFalse(ok)
        self.assertFalse(called)

    async def test_configure_menu_button_is_non_fatal_on_telegram_error(self):
        class _FailApi:
            async def call(self, method: str, **params: Any) -> Any:
                raise TelegramError("setChatMenuButton", 400, "Bad Request")

        https_s = replace(self.s, webhook_public_url="https://pay.example.com")
        ok = await configure_menu_button(_FailApi(), https_s)  # type: ignore[arg-type]
        self.assertFalse(ok)


class MiniAppRoutesAndBotUxTests(Base):
    async def test_app_route_and_authenticated_miniapp_api_isolation(self):
        _, link = await self.make_receiver()
        # User 1 opens an order on User 2's link
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        order = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]

        app = web.Application()
        attach_web_gateway(app, store=self.store, engine=self.engine, settings=self.s, box=self.box)
        init_u2 = _sign_init_data(self.s.bot_token, {"id": 2, "first_name": "Merchant"})
        init_u1 = _sign_init_data(self.s.bot_token, {"id": 1, "first_name": "Payer1"})

        async with TestClient(TestServer(app)) as client:
            # 1. GET /app renders liquid-glass dashboard HTML with edgeless aurora (no hard waves/grid), BackButton & EN-RU-AR-FA order
            r = await client.get("/app?lang=fa")
            self.assertEqual(r.status, 200)
            body = await r.text()
            self.assertIn("telegram-web-app.js", body)
            self.assertIn("tgp-logo", body)
            self.assertIn("dock-pill", body)
            self.assertIn("lang-menu", body)
            self.assertIn("back-btn", body)
            self.assertIn("BackButton", body)
            self.assertIn("aur a1", body)
            self.assertNotIn("bg-waves", body)
            self.assertNotIn("bg-grid", body)
            self.assertLess(body.index('data-lang="en"'), body.index('data-lang="ru"'))
            self.assertLess(body.index('data-lang="ru"'), body.index('data-lang="ar"'))
            self.assertLess(body.index('data-lang="ar"'), body.index('data-lang="fa"'))

            # 1b. /p/{code} and /o/{tracking} carry Back button, edgeless aurora (no hard waves/grid), & preserve from=app
            rp = await client.get(f"/p/{link.code}?lang=fa&from=app")
            self.assertEqual(rp.status, 200)
            p_html = await rp.text()
            self.assertIn("back-btn show", p_html)
            self.assertIn("BackButton", p_html)
            self.assertIn("goBack()", p_html)
            self.assertIn("aur a1", p_html)
            self.assertNotIn("bg-waves", p_html)
            self.assertNotIn("bg-grid", p_html)
            r_sub = await client.post(f"/p/{link.code}/order?lang=fa&from=app",
                                      data={"payer": "MiniAppUser"}, allow_redirects=False)
            self.assertEqual(r_sub.status, 302)
            self.assertIn("from=app", r_sub.headers["Location"])
            ro = await client.get(r_sub.headers["Location"])
            self.assertEqual(ro.status, 200)
            o_html = await ro.text()
            self.assertIn("back-btn show", o_html)
            self.assertIn("BackButton", o_html)

            # 2. Unauthenticated or tampered /api/app/bootstrap rejected with 401
            r_unauth = await client.get("/api/app/bootstrap")
            self.assertEqual(r_unauth.status, 401)
            r_bad = await client.get("/api/app/bootstrap", headers={"X-Telegram-Init-Data": init_u2 + "x"})
            self.assertEqual(r_bad.status, 401)

            # 3. Valid bootstrap returns strictly scoped data + 7d/30d revenue chart buckets (no secrets)
            r_b2 = await client.get("/api/app/bootstrap", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_b2.status, 200)
            b2 = await r_b2.json()
            self.assertEqual(b2["user"]["telegram_id"], 2)
            self.assertEqual(len(b2["links"]), 1)
            self.assertEqual(len(b2["chart_7d"]), 7)
            self.assertEqual(len(b2["chart_30d"]), 30)
            self.assertNotIn("key_hash", json.dumps(b2))
            self.assertNotIn("key_enc", json.dumps(b2))
            self.assertNotIn("webhook_secret", json.dumps(b2))

            # 4. User 1 cannot see, toggle, QR, or delete User 2's link
            r_b1 = await client.get("/api/app/bootstrap", headers={"X-Telegram-Init-Data": init_u1})
            self.assertEqual((await r_b1.json())["links"], [])
            r_tog_x = await client.post(f"/api/app/links/{link.id}/toggle",
                                        headers={"X-Telegram-Init-Data": init_u1})
            self.assertEqual(r_tog_x.status, 404)
            r_del_x = await client.delete(f"/api/app/links/{link.id}",
                                          headers={"X-Telegram-Init-Data": init_u1})
            self.assertEqual(r_del_x.status, 404)
            r_qr_x = await client.get(f"/api/app/links/{link.code}/qr",
                                      headers={"X-Telegram-Init-Data": init_u1})
            self.assertEqual(r_qr_x.status, 404)

            # 5. User 2 creates a new link, fetches QR, toggles, creates, eye-reveals & revokes API key
            r_new = await client.post("/api/app/links", headers={"X-Telegram-Init-Data": init_u2},
                                      json={"asset": "TON", "amount": "2.5", "title": "VIP Pass"})
            self.assertEqual(r_new.status, 201)
            new_lk = await r_new.json()
            r_qr = await client.get(f"/api/app/links/{new_lk['code']}/qr",
                                    headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_qr.status, 200)
            self.assertIn("<svg", (await r_qr.json())["svg"])

            r_tog = await client.post(f"/api/app/links/{new_lk['id']}/toggle",
                                      headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual((await r_tog.json())["status"], "disabled")

            r_key = await client.post("/api/app/api-keys", headers={"X-Telegram-Init-Data": init_u2},
                                      json={"label": "store"})
            self.assertEqual(r_key.status, 201)
            kdata = await r_key.json()
            self.assertTrue(kdata["api_key"].startswith("tgp_live_"))

            # Bootstrap lists key as masked with can_reveal=True (plaintext never leaked in bootstrap)
            b2_after = await (await client.get("/api/app/bootstrap",
                                               headers={"X-Telegram-Init-Data": init_u2})).json()
            self.assertEqual(len(b2_after["api_keys"]), 1)
            self.assertTrue(b2_after["api_keys"][0]["can_reveal"])
            self.assertNotIn(kdata["api_key"], json.dumps(b2_after))

            # Owner can reveal plaintext via eye endpoint; other user gets 404; unauth gets 401
            r_rev_unauth = await client.get(f"/api/app/api-keys/{kdata['id']}/reveal")
            self.assertEqual(r_rev_unauth.status, 401)
            r_rev_other = await client.get(f"/api/app/api-keys/{kdata['id']}/reveal",
                                           headers={"X-Telegram-Init-Data": init_u1})
            self.assertEqual(r_rev_other.status, 404)
            r_rev_own = await client.get(f"/api/app/api-keys/{kdata['id']}/reveal",
                                         headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_rev_own.status, 200)
            self.assertEqual((await r_rev_own.json())["api_key"], kdata["api_key"])

            r_rev = await client.delete(f"/api/app/api-keys/{kdata['id']}",
                                        headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_rev.status, 200)

            # 6. User 1 cancels own open order from Mini App; User 2 cannot cancel User 1's order
            r_can_x = await client.post(f"/api/app/orders/{order.tracking_code}/cancel",
                                        headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_can_x.status, 400)
            r_can = await client.post(f"/api/app/orders/{order.tracking_code}/cancel",
                                      headers={"X-Telegram-Init-Data": init_u1})
            self.assertEqual(r_can.status, 200)
            self.assertEqual((await r_can.json())["status"], "expired")

            # 7. Language preference update & markets endpoint
            r_lg = await client.post("/api/app/language", headers={"X-Telegram-Init-Data": init_u1},
                                     json={"language": "en"})
            self.assertEqual(r_lg.status, 200)
            self.assertEqual((await self.store.get_user(1)).language, "en")

            r_mk = await client.get("/api/app/markets")
            self.assertEqual(r_mk.status, 200)
            self.assertIn("items", await r_mk.json())

    async def test_bot_checkout_status_keeps_pay_options_and_manual_cancel_without_history_delete(self):
        _, link = await self.make_receiver()
        self.api.widget_error = TelegramError("sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED")
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]

        # Checkout buttons have clean labels: no "مینی‌اپ" and no "(هر کیف پول)"
        ck_mk = json.dumps(self.api.sent[-1][2], ensure_ascii=False)
        self.assertNotIn("مینی‌اپ", ck_mk)
        self.assertNotIn("هر کیف پول", ck_mk)
        self.assertIn("پرداخت دستی", ck_mk)
        self.assertIn(f"pay:can:{it.tracking_code}", ck_mk)

        # Pressing "بررسی وضعیت پرداخت" keeps payment options + cancel button, and omits delete-from-history!
        await self.cb(1, f"pay:st:{it.tracking_code}")
        st_mk = json.dumps(self.api.sent[-1][2], ensure_ascii=False)
        self.assertIn(f"pay:ext:{it.tracking_code}", st_mk)
        self.assertIn(f"pay:can:{it.tracking_code}", st_mk)
        self.assertNotIn(f"hc:one:{it.tracking_code}", st_mk)

        # Opening the same order from Payment History (:h) shows delete-from-history
        await self.cb(1, f"pay:st:{it.tracking_code}:h")
        hist_mk = json.dumps(self.api.sent[-1][2], ensure_ascii=False)
        self.assertIn(f"hc:one:{it.tracking_code}", hist_mk)

        # Manual cancel flow requires confirmation and cancels cleanly
        await self.cb(1, f"pay:can:{it.tracking_code}")
        self.assertEqual((await self.store.get_intent(it.id)).status, "created")
        await self.cb(1, f"pay:canok:{it.tracking_code}")
        self.assertEqual((await self.store.get_intent(it.id)).status, "expired")

    async def test_bot_link_view_direct_api_tokens_optional_name_language_picker_and_live_rates(self):
        import httpx
        from tongrampayment.services.prices import PriceService

        _, link = await self.make_receiver()
        self.bot.s = replace(self.bot.s, webhook_public_url="https://pay.example.com")

        # 1. Link detail screen omits redundant "لینک وب" text line (button already opens it)
        await self.cb(2, f"l:v:{link.id}")
        self.assertNotIn("لینک وب", self.api.last_text())
        self.assertIn("https://pay.example.com/p/", json.dumps(self.api.sent[-1][2], ensure_ascii=False))

        # 2. Bot API keys: optional name prompt -> skip or custom name -> plaintext visible directly (no show/hide buttons)
        await self.cb(2, "api:menu")
        await self.cb(2, "api:new")
        self.assertIn("api:newskip", json.dumps(self.api.sent[-1][2], ensure_ascii=False))
        await self.text(2, "My Shop")
        created_txt = self.api.last_text()
        self.assertIn("tgp_live_", created_txt)
        self.assertIn("My Shop", created_txt)
        mk_str = json.dumps(self.api.sent[-1][2], ensure_ascii=False)
        self.assertNotIn("👁", mk_str)
        self.assertNotIn("🙈", mk_str)
        self.assertNotIn("api:show:", mk_str)

        # Returning to api:menu shows ONLY the masked hint (never reprints plaintext secret into chat history)
        import re
        m_key = re.search(r"tgp_live_[A-Za-z0-9_-]+", created_txt)
        assert m_key is not None
        raw_secret = m_key.group(0)
        await self.cb(2, "api:menu")
        menu_txt = self.api.last_text()
        self.assertIn("tgp_live_••••", menu_txt)
        self.assertNotIn(raw_secret, menu_txt)
        self.assertIn("My Shop", menu_txt)

        # Skip button creates a second key with default label
        await self.cb(2, "api:new")
        await self.cb(2, "api:newskip")
        self.assertEqual(len(await self.store.list_api_keys(2)), 2)

        # 3. Initial language picker has English-only title and EN, RU, AR, FA button order
        await self.text(77, "/start")
        picker_txt = self.api.last_text()
        self.assertIn("Choose your language", picker_txt)
        self.assertNotIn("زبان را انتخاب کنید", picker_txt)
        self.assertNotIn("Выберите язык", picker_txt)
        self.assertNotIn("اختر اللغة", picker_txt)
        rows = self.api.sent[-1][2]["inline_keyboard"]
        cb_order = [b["callback_data"] for r in rows for b in r]
        self.assertEqual(cb_order, ["lg:set:en", "lg:set:ru", "lg:set:ar", "lg:set:fa"])

        # 4. Live crypto rates screen in bot & /api/app/markets with mocked Binance ticker
        def _mkt_handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[
                {"symbol": "TONUSDT", "lastPrice": "5.42", "bidPrice": "5.41", "askPrice": "5.43",
                 "priceChangePercent": "3.15", "highPrice": "5.6", "lowPrice": "5.1"},
                {"symbol": "TRXUSDT", "lastPrice": "0.241", "bidPrice": "0.240", "askPrice": "0.242",
                 "priceChangePercent": "-1.20", "highPrice": "0.25", "lowPrice": "0.23"},
                {"symbol": "BTCUSDT", "lastPrice": "94200.5", "bidPrice": "94200", "askPrice": "94201",
                 "priceChangePercent": "2.40", "highPrice": "95000", "lowPrice": "91000"},
                {"symbol": "ETHUSDT", "lastPrice": "3450.0", "bidPrice": "3449", "askPrice": "3451",
                 "priceChangePercent": "1.10", "highPrice": "3500", "lowPrice": "3380"},
                {"symbol": "SOLUSDT", "lastPrice": "185.2", "bidPrice": "185.1", "askPrice": "185.3",
                 "priceChangePercent": "4.55", "highPrice": "190", "lowPrice": "175"},
                {"symbol": "BNBUSDT", "lastPrice": "640.0", "bidPrice": "639.9", "askPrice": "640.1",
                 "priceChangePercent": "0.50", "highPrice": "650", "lowPrice": "630"},
            ])

        ps = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(_mkt_handler)))
        self.engine.prices = ps
        try:
            await self.cb(2, "m:rates")
            rates_txt = self.api.last_text()
            self.assertIn("TON", rates_txt)
            self.assertIn("BTC", rates_txt)
            self.assertIn("$5.42", rates_txt)
            self.assertIn("+3.15%", rates_txt)
            self.assertIn("-1.20%", rates_txt)
        finally:
            await ps.aclose()

    async def test_miniapp_required_channel_enforced_only_for_links(self):
        _, link = await self.make_receiver()
        await self.store.set_setting("required_channel", {"chat": "@chan", "title": "News", "enabled": True,
                                                          "url": "https://t.me/chan"})
        app = web.Application()
        attach_web_gateway(app, store=self.store, engine=self.engine, settings=self.s, box=self.box, api=self.api)
        init_u2 = _sign_init_data(self.s.bot_token, {"id": 2, "first_name": "Merchant"})

        async with TestClient(TestServer(app)) as client:
            # Bootstrap & browsing are never blocked for non-members.
            rb = await client.get("/api/app/bootstrap", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(rb.status, 200)

            # Creating a payment link is blocked until the user joins the required channel.
            r_new = await client.post("/api/app/links", headers={"X-Telegram-Init-Data": init_u2},
                                      json={"asset": "TON", "amount": "1.5"})
            self.assertEqual(r_new.status, 403)
            self.assertEqual((await r_new.json())["error"], "channel_required")

            # Disabling an existing link is still allowed; re-enabling requires membership.
            r_off = await client.post(f"/api/app/links/{link.id}/toggle", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_off.status, 200)
            self.assertEqual((await r_off.json())["status"], "disabled")
            r_on_blocked = await client.post(f"/api/app/links/{link.id}/toggle", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_on_blocked.status, 403)
            self.assertEqual((await r_on_blocked.json())["error"], "channel_required")

            # Once the user joins the channel, creating and activating links succeed.
            self.api.members[("@chan", 2)] = "member"
            r_new_ok = await client.post("/api/app/links", headers={"X-Telegram-Init-Data": init_u2},
                                         json={"asset": "TON", "amount": "1.5"})
            self.assertEqual(r_new_ok.status, 201)
            r_on_ok = await client.post(f"/api/app/links/{link.id}/toggle", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_on_ok.status, 200)
            self.assertEqual((await r_on_ok.json())["status"], "active")

