"""v1.7.0: history cleanup (own history only) and admin broadcast (MemoryStore, fake Telegram API)."""
from __future__ import annotations

import json

from tongrampayment.services.broadcast import broadcast_once
from tests.test_bot_flows import Base

TON = 10 ** 9


async def _nosleep(_):
    return None


class CleanupTests(Base):
    async def _paid(self):
        _, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        it.status, it.received_nano = "confirmed", TON
        return it

    async def test_delete_one_needs_confirmation_and_hides_only_for_me(self):
        it = await self._paid()
        # From active status check (not history), delete-from-history must NOT appear
        await self.cb(2, f"pay:st:{it.tracking_code}")
        self.assertNotIn(f"hc:one:{it.tracking_code}", json.dumps(self.api.sent[-1][2]))
        # From Payment History (:h), delete-from-history appears and requires confirmation
        await self.cb(2, f"pay:st:{it.tracking_code}:h")
        self.assertIn(f"hc:one:{it.tracking_code}", json.dumps(self.api.sent[-1][2]))
        await self.cb(2, f"hc:one:{it.tracking_code}")
        self.assertEqual((await self.store.page_user_payments(2, 0, 6))[1], 1, "nothing hidden before confirming")
        await self.cb(2, f"hc:oneok:{it.tracking_code}")
        self.assertEqual((await self.store.page_user_payments(2, 0, 6))[1], 0)
        self.assertEqual((await self.store.page_user_payments(1, 0, 6))[1], 1, "the other side keeps it")
        self.assertIsNotNone(await self.store.get_intent(it.id), "the payment record itself stays")
        self.assertEqual(await self.store.search_user_payments(2, it.tracking_code), [])

    async def test_stranger_cannot_hide(self):
        it = await self._paid()
        await self.cb(3, f"hc:oneok:{it.tracking_code}")
        self.assertEqual((await self.store.page_user_payments(2, 0, 6))[1], 1)

    async def test_range_cleanup_with_confirmation(self):
        await self._paid()
        await self.cb(2, "hc:menu")
        await self.text(2, "2026-01-01 2030-12-31")
        self.assertIn("hc:rangeok", json.dumps(self.api.sent[-1][2]))
        self.assertEqual((await self.store.page_user_payments(2, 0, 6))[1], 1)
        await self.cb(2, "hc:rangeok")
        self.assertEqual((await self.store.page_user_payments(2, 0, 6))[1], 0)

    async def test_empty_range_says_so(self):
        await self._paid()
        await self.cb(2, "hc:menu")
        await self.text(2, "2001-01-01 2001-01-31")
        self.assertIn("پرداختی نیست", self.api.last_text())


class BroadcastTests(Base):
    async def test_preview_confirm_and_send_to_all(self):
        await self.text(999, "/admin")
        self.assertIn("ad:bc", json.dumps(self.api.sent[-1][2]))
        await self.cb(999, "ad:bc")
        await self.text(999, "Hello <all>")
        self.assertIn("ad:bcok", json.dumps(self.api.sent[-1][2]))
        n0 = len(self.api.sent)
        await self.cb(999, "ad:bcok")
        while await broadcast_once(self.store, self.api, sleep=_nosleep):
            pass
        await broadcast_once(self.store, self.api, sleep=_nosleep)
        got = sorted(c for c, t, _ in self.api.sent[n0:] if t == "Hello <all>")
        self.assertEqual(got, [1, 3])  # users who accepted the rules (the admin has not)
        self.assertEqual((await self.store.get_broadcast(1))["status"], "done")

    async def test_non_admin_cannot_broadcast(self):
        await self.cb(1, "ad:bc")
        await self.text(1, "spam")
        await self.cb(1, "ad:bcok")
        self.assertIsNone(await self.store.get_broadcast(1))
