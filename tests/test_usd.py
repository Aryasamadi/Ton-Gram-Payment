"""v1.7.0: USD prices. Price sources are FAKED here (no network)."""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from decimal import Decimal

import httpx

from tongrampayment.bot import texts as T
from tongrampayment.bot.handlers import parse_usd_cents
from tongrampayment.services.notifier import Notifier
from tongrampayment.services.prices import PriceService, fmt_usd, units_for_usd, usd_value
from tongrampayment.store.models import Cursor
from tests.fakes import msg, rand_addr, tx
from tests.test_bot_flows import Base

TON = 10 ** 9


class FakePrices:
    def __init__(self, rates):
        self.rates = rates

    async def usd_rate(self, asset):
        r = self.rates.get(asset)
        return Decimal(str(r)) if r is not None else None


class MathTests(unittest.TestCase):
    def test_value_and_reverse(self):
        self.assertEqual(usd_value(TON, "TON", "1"), Decimal("1.00"))
        self.assertEqual(usd_value(2_500_000, "USDT_TON", "1"), Decimal("2.50"))
        self.assertEqual(units_for_usd(1000, "TON", Decimal("2")), 5 * TON)
        self.assertEqual(units_for_usd(100, "TON", Decimal("3")), 333_333_334)  # rounded up: never underpays
        self.assertIsNone(usd_value(TON, "TON", None))
        self.assertEqual(fmt_usd(Decimal("1234.5")), "$1,234.50")

    def test_parse_usd(self):
        for s, c in (("$10", 1000), ("10$", 1000), ("$ 2.5", 250), ("7 usd", 700), ("۱۲ دلار", 1200)):
            self.assertEqual(parse_usd_cents(s), c, s)
        for s in ("10", "2.5", "$", "$1.234", "abc"):
            self.assertIsNone(parse_usd_cents(s), s)


class PriceServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_sources_fallback_and_stable(self):
        calls = []

        def handler(request):
            calls.append(request.url.host)
            if request.url.host == "api.coingecko.com":
                return httpx.Response(500)
            return httpx.Response(200, json={"rates": {"TON": {"prices": {"USD": 1.25}}}})

        p = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        self.assertEqual(await p.usd_rate("TON"), Decimal("1.25"))
        self.assertEqual(await p.usd_rate("USDT_TON"), Decimal(1))
        self.assertEqual(calls, ["api.coingecko.com", "tonapi.io"])
        await p.aclose()

    async def test_failed_sources_are_not_retried_on_every_screen(self):
        """v2.0.0: after both sources failed, the next calls within the back-off do not hit the network again."""
        calls = []

        def handler(request):
            calls.append(request.url.host)
            return httpx.Response(503)

        now = [1000.0]
        p = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), clock=lambda: now[0])
        self.assertIsNone(await p.usd_rate("TON"))
        n = len(calls)
        self.assertIsNone(await p.usd_rate("TON"))
        self.assertEqual(len(calls), n)  # inside the back-off: no new request
        now[0] += 31
        await p.usd_rate("TON")
        self.assertGreater(len(calls), n)  # after the back-off it asks again
        await p.aclose()

    async def test_no_source_gives_none(self):
        p = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))))
        self.assertIsNone(await p.usd_rate("TRX"))
        await p.aclose()


class UsdFlowTests(Base):
    async def test_receipt_shows_usd_at_payment_time(self):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        await self.store.save_cursor(Cursor(addr.raw, 0, None, min_utime=0))
        self.engine.s = replace(self.engine.s, allow_comment_only_confirmation=True)
        self.chain.add(tx(account=addr.raw, utime=int(self.clock()),
                          in_msg=msg(src=rand_addr("usd").raw, dst=addr.raw, value=TON, comment=it.comment)))
        await self.engine.scan_account(addr.raw)
        prices = FakePrices({"TON": 1})
        n0 = len(self.api.sent)
        await Notifier(self.api, self.store, self.s, clock=self.clock, prices=prices).run_once()
        msgs = [t for c, t, _ in self.api.sent[n0:] if c == 2]
        self.assertIn("(≈ $1.00)", msgs[0])
        prices.rates["TON"] = 5  # a later rate never changes the stored value
        x = await self.store.get_intent(it.id)
        self.assertEqual(Decimal(x.usd_rate), Decimal(1))
        self.assertIn("$1.00", T.receipt(x, for_recipient=True, explorer_tx_url="https://e/{hash}", payer=None))

    async def test_no_rate_no_usd_line(self):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        it.status, it.received_nano = "confirmed", TON
        self.assertNotIn("$", T.payment_message(it, for_recipient=True, payer=None))

    async def test_usd_priced_link_converts_at_current_rate(self):
        self.engine.prices = FakePrices({"TON": 2})
        await self.onboard(2, "Shop")
        a = rand_addr("usd-recv")
        await self.store.add_wallet(2, a.raw, a.friendly(bounceable=False), label=None, status="verified",
                                    method="sign_data", public_key_hex="00" * 32)
        w = (await self.store.list_wallets(2))[0]
        await self.cb(2, f"l:a:{w.id}:TON")
        await self.text(2, "$10")
        link = (await self.store.list_links(2))[0]
        self.assertEqual((link.usd_price_cents, link.fixed_amount_nano), (1000, None))
        await self.text(1, f"/start {link.code}")
        self.assertIn("$10.00", self.api.last_text())
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        self.assertEqual((it.amount_nano, it.usd_price_cents), (5 * TON, 1000))

    async def test_usd_link_without_rate_tells_payer(self):
        self.engine.prices = FakePrices({})
        await self.onboard(2, "Shop")
        a = rand_addr("usd-recv2")
        await self.store.add_wallet(2, a.raw, a.friendly(bounceable=False), label=None, status="verified",
                                    method="sign_data", public_key_hex="00" * 32)
        w = (await self.store.list_wallets(2))[0]
        await self.cb(2, f"l:a:{w.id}:TON")
        await self.text(2, "$10")
        link = (await self.store.list_links(2))[0]
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        self.assertFalse([x for x in self.store.intents.values() if x.payer_user_id == 1])
        self.assertIn("قیمت لحظه", json.dumps(self.api.alerts, ensure_ascii=False))


class UsdPreviewTests(Base):
    """v1.8.0: payer and link creator see the USD value of the amount at the current rate."""

    async def test_link_creator_and_payer_see_usd(self):
        self.engine.prices = FakePrices({"TON": 2})
        _, link = await self.make_receiver()
        self.assertIn("$2.00", [t for c, t, _ in self.api.sent if c == 2][-1])  # «link created»: 1 TON at $2
        await self.text(1, f"/start {link.code}")
        self.assertIn("$2.00", self.api.last_text())

    async def test_profile_shows_today_income_and_no_extras(self):
        _, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        it.status, it.received_nano, it.usd_rate, it.confirmed_at = "confirmed", TON, "3", self.clock()
        await self.cb(2, "u:me")
        body = self.api.last_text()
        self.assertIn("1 TON", body)
        self.assertIn("$3.00", body)
        self.assertNotIn("قوانین", body)
        self.assertNotIn("موجودی لحظه", body)
