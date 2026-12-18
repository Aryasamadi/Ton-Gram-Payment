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
        self.assertEqual(mb["text"], "💎")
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
            # 1. GET /app renders liquid-glass dashboard HTML with Telegram WebApp SDK, aurora bg & BackButton
            r = await client.get("/app?lang=fa")
            self.assertEqual(r.status, 200)
            body = await r.text()
            self.assertIn("telegram-web-app.js", body)
            self.assertIn("tgp-logo", body)
            self.assertIn("dock-pill", body)
            self.assertIn("lang-menu", body)
            self.assertIn("back-btn", body)
            self.assertIn("BackButton", body)
            self.assertIn("bg-grid", body)

            # 1b. /p/{code} and /o/{tracking} carry Back button & preserve from=app on order submit
            rp = await client.get(f"/p/{link.code}?lang=fa&from=app")
            self.assertEqual(rp.status, 200)
            p_html = await rp.text()
            self.assertIn("back-btn show", p_html)
            self.assertIn("BackButton", p_html)
            self.assertIn("goBack()", p_html)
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

            # 3. Valid bootstrap returns strictly scoped data for user 2 (no secrets)
            r_b2 = await client.get("/api/app/bootstrap", headers={"X-Telegram-Init-Data": init_u2})
            self.assertEqual(r_b2.status, 200)
            b2 = await r_b2.json()
            self.assertEqual(b2["user"]["telegram_id"], 2)
            self.assertEqual(len(b2["links"]), 1)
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

            # 7. Language preference update
            r_lg = await client.post("/api/app/language", headers={"X-Telegram-Init-Data": init_u1},
                                     json={"language": "en"})
            self.assertEqual(r_lg.status, 200)
            self.assertEqual((await self.store.get_user(1)).language, "en")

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

    async def test_bot_link_view_hides_redundant_web_url_and_api_key_eye_toggle(self):
        _, link = await self.make_receiver()
        self.bot.s = replace(self.bot.s, webhook_public_url="https://pay.example.com")

        # Link detail screen omits redundant "لینک وب" text line (button already opens it)
        await self.cb(2, f"l:v:{link.id}")
        self.assertNotIn("لینک وب", self.api.last_text())
        self.assertIn("https://pay.example.com/p/", json.dumps(self.api.sent[-1][2], ensure_ascii=False))

        # Merchant API key eye reveal & hide toggle in bot
        await self.cb(2, "api:menu")
        await self.cb(2, "api:new")
        created_txt = self.api.last_text()
        self.assertIn("tgp_live_", created_txt)
        self.assertIn("🙈", json.dumps(self.api.sent[-1][2], ensure_ascii=False))
        keys = await self.store.list_api_keys(2)
        self.assertEqual(len(keys), 1)
        self.assertIsNotNone(keys[0].key_enc)

        # Returning to api:menu hides plaintext and shows eye reveal button
        await self.cb(2, "api:menu")
        hidden_txt = self.api.last_text()
        self.assertIn("••••", hidden_txt)
        self.assertIn(f"api:show:{keys[0].id}", json.dumps(self.api.sent[-1][2], ensure_ascii=False))

        # Clicking eye button reveals exact plaintext key again
        await self.cb(2, f"api:show:{keys[0].id}")
        self.assertEqual(self.api.last_text(), created_txt)
