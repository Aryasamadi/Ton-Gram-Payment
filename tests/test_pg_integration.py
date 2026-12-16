"""PostgreSQL-only integration tests (skipped unless TEST_DATABASE_URL is set; run in GitHub Actions)."""
from __future__ import annotations

import asyncio
import os
import unittest
import uuid

PG = os.environ.get("TEST_DATABASE_URL")


@unittest.skipUnless(PG, "TEST_DATABASE_URL not set")
class PgConstraintTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from tests.pg_variant import fresh_pg_store
        self.store = await fresh_pg_store()
        self.addAsyncCleanup(self.store.close)
        await self.store.upsert_user(1, "a", "A", None)
        await self.store.upsert_user(2, "b", "B", None)

    async def _intent(self, status="created"):
        from tongrampayment.store.models import Intent
        code = "TP" + uuid.uuid4().hex[:10].upper()
        return await self.store.create_intent(Intent("", code, code, 2, "0:" + "1" * 64, 10 ** 9, status,
                                                     payer_user_id=1, expires_at=2e9), actor="test")

    async def test_upsert_user_writes_only_on_change(self):
        """v1.4.0: an unchanged Telegram profile is not rewritten on every update."""
        before = await self.store.pool.fetchval("SELECT xmin::text FROM users WHERE telegram_id=1")
        u = await self.store.upsert_user(1, "a", "A", None)  # same profile as in setUp
        self.assertEqual((u.telegram_id, u.username), (1, "a"))
        self.assertEqual(await self.store.pool.fetchval("SELECT xmin::text FROM users WHERE telegram_id=1"), before)
        u2 = await self.store.upsert_user(1, "a2", "A", None)
        self.assertEqual(u2.username, "a2")
        new = await self.store.upsert_user(7, "n", "N", None)  # brand-new user still inserted
        self.assertEqual(new.telegram_id, 7)
        res = await asyncio.gather(*(self.store.upsert_user(8, "x", "X", None) for _ in range(6)))
        self.assertTrue(all(r.telegram_id == 8 for r in res))

    async def test_paged_history_and_settled_lookup(self):
        ids = [(await self._intent()).id for _ in range(8)]
        page, total = await self.store.page_user_payments(1, 0, 6)
        self.assertEqual((len(page), total), (6, 8))
        page2, _ = await self.store.page_user_payments(1, 6, 6)
        self.assertEqual(len(page2), 2)
        self.assertEqual(len({x.id for x in page} | {x.id for x in page2}), 8)
        self.assertEqual(set(ids), {x.id for x in page} | {x.id for x in page2})
        page_r, total_r = await self.store.page_user_payments(2, 0, 6)  # recipient side
        self.assertEqual(total_r, 8)
        self.assertEqual(await self.store.settled_orders_to(1, "0:" + "1" * 64, "TON", frozenset({"confirmed"})), [])

    async def test_notifications_are_claimed_once_across_workers(self):
        it = await self._intent()
        await self.store.add_notifications(it.id, [("payer_receipt", 1), ("recipient_receipt", 2)])
        import time as _t
        a, b = await asyncio.gather(self.store.due_notifications(_t.time() + 5, 10),
                                    self.store.due_notifications(_t.time() + 5, 10))
        self.assertEqual(len(a) + len(b), 2)
        self.assertEqual({n.id for n in a} & {n.id for n in b}, set())

    async def test_retention_purges_only_operational_rows(self):
        """v1.3.2: the daily purge removes old update-dedup rows and expired states, never payments."""
        it = await self._intent()
        await self.store.pool.execute(
            "INSERT INTO webhook_events(update_id, kind, status, received_at) VALUES (1, 'message', 'done', now() - interval '30 days')")
        await self.store.pool.execute(
            "INSERT INTO webhook_events(update_id, kind, status, received_at) VALUES (2, 'message', 'done', now())")
        await self.store.set_user_state(1, "await_amount", {}, ttl=-10)
        await asyncio.gather(self.store.purge_operational(90), self.store.purge_operational(90))  # concurrent: safe
        ids = [r["update_id"] for r in await self.store.pool.fetch("SELECT update_id FROM webhook_events")]
        self.assertEqual(ids, [2])
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM user_states"), 0)
        self.assertIsNotNone(await self.store.get_intent(it.id))

    async def test_one_open_ticket_per_user_under_race(self):
        """v1.3.2: the partial unique index keeps one open /man ticket per user, even for parallel inserts."""
        res = await asyncio.gather(*(self.store.open_ticket(1, f"question {i}") for i in range(8)))
        self.assertEqual(sum(1 for r in res if r is not None), 1)
        t = next(r for r in res if r is not None)
        self.assertIsNotNone(await self.store.answer_ticket(t.id, 2, "answer"))
        self.assertIsNone(await self.store.answer_ticket(t.id, 2, "again"))  # answered exactly once
        self.assertIsNotNone(await self.store.open_ticket(1, "a new question"))

    async def test_payment_search_is_scoped_and_escaped(self):
        it = await self._intent()
        await self.store.register_user(2, "Shop_100%")
        self.assertEqual([x.id for x in await self.store.search_user_payments(1, it.tracking_code)], [it.id])
        self.assertEqual([x.id for x in await self.store.search_user_payments(1, "2")], [it.id])
        self.assertEqual([x.id for x in await self.store.search_user_payments(1, "p_100%")], [it.id])
        await self.store.register_user(2, "Shop_one")
        self.assertEqual(await self.store.search_user_payments(1, "%"), [])  # "%" is a literal, not a wildcard
        self.assertEqual([x.id for x in await self.store.search_user_payments(1, "p_o")], [it.id])
        self.assertEqual(await self.store.search_user_payments(1, "pXo"), [])  # "_" is a literal, not any character
        await self.store.upsert_user(3, "c", "C", None)
        self.assertEqual(await self.store.search_user_payments(3, it.tracking_code), [])
        self.assertEqual(await self.store.search_user_payments(1, "9" * 40), [])

    async def test_confirmed_without_tx_violates_check(self):
        import asyncpg
        it = await self._intent()
        with self.assertRaises(asyncpg.CheckViolationError):
            await self.store.pool.execute("UPDATE payment_intents SET status='confirmed' WHERE id=$1", uuid.UUID(it.id))

    async def test_audit_log_is_append_only(self):
        import asyncpg
        await self.store.audit(1, "x", "t", None)
        with self.assertRaises(asyncpg.RaiseError):
            await self.store.pool.execute("DELETE FROM audit_logs")
        with self.assertRaises(asyncpg.RaiseError):
            await self.store.pool.execute("UPDATE audit_logs SET action='y'")

    async def test_msg_hash_unique_and_idempotent(self):
        it = await self._intent()
        r1, c1 = await self.store.record_sent_report(it.id, 1, "a" * 64, "0:" + "2" * 64, "q", 1.0)
        r2, c2 = await self.store.record_sent_report(it.id, 1, "a" * 64, "0:" + "2" * 64, "q", 2.0)
        self.assertTrue(c1)
        self.assertFalse(c2)
        self.assertEqual(r1.id, r2.id)

    async def test_concurrent_job_claims_are_exclusive(self):
        for i in range(40):
            await self.store.enqueue_job("verify_report", str(i), 0)
        claims = await asyncio.gather(*(self.store.claim_jobs(10.0, 10, 60) for _ in range(8)))
        ids = [j.id for batch in claims for j in batch]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 40)

    async def test_enqueue_dedup(self):
        a = await self.store.enqueue_job("verify_report", "7", 100)
        b = await self.store.enqueue_job("verify_report", "7", 50)
        self.assertEqual(a.id, b.id)

    async def test_job_created_at_uses_caller_clock(self):
        j = await self.store.enqueue_job("verify_report", "clock-1", 100, created_at=1_800_000_000.0)
        self.assertEqual(j.created_at, 1_800_000_000.0)

    async def test_one_open_intent_per_link_under_race(self):
        from tongrampayment.store.models import Intent, PaymentLink
        w = await self.store.add_wallet(2, "0:" + "3" * 64, "x", label=None, status="unverified", method="manual")
        link = await self.store.create_link(PaymentLink(0, "PAY_" + uuid.uuid4().hex[:16].upper(), 2, w.id, w.address_raw))

        async def mk():
            code = "TP" + uuid.uuid4().hex[:10].upper()
            return await self.store.create_intent(Intent("", code, code, 2, w.address_raw, 10 ** 9, "created",
                                                         link_id=link.id, payer_user_id=1, expires_at=2e9), "t")
        res = await asyncio.wait_for(asyncio.gather(*(mk() for _ in range(10))), timeout=30)
        self.assertEqual(len({r.id for r in res}), 1)

    async def test_micropay_challenge_one_open_per_address_and_verify(self):
        from tongrampayment.store.models import Challenge
        addr = "0:" + "4" * 64
        now = 1_800_000_000.0
        mk = lambda cid, uid: Challenge(cid, uid, "micro_payment", "p", "-239", now, now + 1800,  # noqa: E731
                                        address_raw=addr, amount_nano=10_004_000)
        ch, st = await self.store.create_micropay_challenge(mk("A" * 16, 1), now)
        self.assertEqual(st, "created")
        again, st2 = await self.store.create_micropay_challenge(mk("B" * 16, 1), now)
        self.assertEqual((again.id, st2), (ch.id, "existing"))
        self.assertEqual(again.amount_nano, 10_004_000)
        _, st3 = await self.store.create_micropay_challenge(mk("C" * 16, 2), now)
        self.assertEqual(st3, "busy")
        w = await self.store.consume_challenge_verify_wallet(ch.id, 1, now + 10, addr, "UQx", None,
                                                             method="micro_payment")
        self.assertEqual((w.status, w.method), ("verified", "micro_payment"))
        self.assertIsNone(await self.store.consume_challenge_verify_wallet(ch.id, 1, now + 11, addr, "UQx", None,
                                                                           method="micro_payment"))

    async def test_migrations_idempotent(self):
        from tongrampayment.db.migrate import migrate
        self.assertEqual(await migrate(PG), [])
        self.assertEqual(await migrate(PG, check_only=True), [])
