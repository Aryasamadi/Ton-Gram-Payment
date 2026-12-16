"""v1.7.0: daily summary and profile balances (SIMULATED: fake HTTP for balances, MemoryStore)."""
from __future__ import annotations

import unittest
from decimal import Decimal

import httpx

from tongrampayment.services.balances import BalanceService
from tongrampayment.services.daily import day_bounds, send_daily_summaries
from tests.test_bot_flows import Base

TON = 10 ** 9


class FakePrices:
    async def usd_rate(self, asset):
        return Decimal(2) if asset == "TON" else Decimal(1)


class DailySummaryTests(Base):
    async def _confirmed(self, when, amount=TON):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        it.status, it.received_nano, it.usd_rate, it.confirmed_at = "confirmed", amount, "2", when
        return it

    async def test_income_day_sends_one_summary(self):
        _, start, end = day_bounds(self.clock())
        await self._confirmed(start + 100)
        n0 = len(self.api.sent)
        self.assertEqual(await send_daily_summaries(self.store, self.api, now=self.clock()), 1)
        msgs = [t for c, t, _ in self.api.sent[n0:] if c == 2]
        self.assertEqual(len(msgs), 1)
        self.assertIn("1 TON", msgs[0])
        self.assertIn("$2.00", msgs[0])
        self.assertEqual(await send_daily_summaries(self.store, self.api, now=self.clock()), 0)  # once per day

    async def test_zero_income_sends_nothing(self):
        await self._confirmed(self.clock() - 10 * 86400)  # not yesterday
        n0 = len(self.api.sent)
        self.assertEqual(await send_daily_summaries(self.store, self.api, now=self.clock()), 0)
        self.assertEqual(self.api.sent[n0:], [])


class BalanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_ton_and_usdt_balances(self):
        def handler(request):
            if request.url.path.endswith("/walletStates"):
                return httpx.Response(200, json={"wallets": [{"balance": "1500000000"}]})
            return httpx.Response(200, json={"jetton_wallets": [{"balance": "2500000"}]})
        b = BalanceService(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        self.assertEqual(await b.wallet("ton", "UQx"), {"TON": 1_500_000_000, "USDT_TON": 2_500_000})
        await b.aclose()

    async def test_unreadable_balance_is_none_not_zero(self):
        b = BalanceService(client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))))
        self.assertEqual(await b.wallet("tron", "Tx"), {"TRX": None, "USDT_TRON": None})
        await b.aclose()


class ProfileAssetsTests(Base):
    async def test_profile_shows_balances_and_usd(self):
        class FakeBalances:
            async def wallet(self, chain, address):
                return {"TON": 3 * TON, "USDT_TON": None}
        await self.onboard(2, "Shop")
        from tests.fakes import rand_addr
        a = rand_addr("bal")
        await self.store.add_wallet(2, a.raw, a.friendly(bounceable=False), label=None, status="verified",
                                    method="sign_data", public_key_hex="00" * 32)
        self.bot.balances = FakeBalances()
        self.engine.prices = FakePrices()
        await self.cb(2, "u:me")
        body = self.api.last_text()
        self.assertIn("3 TON", body)
        self.assertIn("$6.00", body)
        self.assertIn("USDT", body)

    async def test_profile_does_not_wait_for_a_hanging_balance_source(self):
        """v2.0.0: a balance source that never answers must not hold «My profile»; it shows «—» in time."""
        import asyncio
        import time as _time

        class HangingBalances:
            async def wallet(self, chain, address):
                await asyncio.sleep(3600)

        await self.onboard(2, "Shop")
        from tests.fakes import rand_addr
        a = rand_addr("hang")
        await self.store.add_wallet(2, a.raw, a.friendly(bounceable=False), label=None, status="verified",
                                    method="sign_data", public_key_hex="00" * 32)
        self.bot.balances = HangingBalances()
        self.bot.BALANCE_BUDGET_SECONDS = 0.05
        self.engine.prices = FakePrices()
        t0 = _time.monotonic()
        await self.cb(2, "u:me")
        self.assertLess(_time.monotonic() - t0, 2)
        self.assertIn("—", self.api.last_text())
