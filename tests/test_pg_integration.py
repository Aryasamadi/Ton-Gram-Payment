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

    async def test_p0_tonconnect_wallet_method_allowed(self):
        """C-01: adding an unverified wallet via TON Connect must pass wallets_method_valid CHECK."""
        w = await self.store.add_wallet(1, "0:" + "5" * 64, "UQtest", label="TC", status="unverified", method="tonconnect")
        self.assertEqual((w.status, w.method), ("unverified", "tonconnect"))

    async def test_p0_admin_all_filters_and_renewed_vip(self):
        """C-05 & C-02 on real PostgreSQL."""
        await self.store.set_user_status(2, "blocked")
        users_all = await self.store.admin_list_users("all", 0, 20)
        self.assertGreaterEqual(len(users_all), 2)
        t1 = await self.store.open_ticket(1, "help")
        t2 = await self.store.open_ticket(2, "help2")
        assert t1 is not None and t2 is not None
        await self.store.close_ticket(t2.id)
        tks_all = await self.store.list_tickets("all", 0, 20)
        self.assertEqual({t.id for t in tks_all}, {t1.id, t2.id})

        now = 1_800_000_000.0
        w = await self.store.add_wallet(2, "0:" + "6" * 64, "UQv", label=None, status="verified", method="micro_payment")
        from tongrampayment.store.models import PaymentLink
        lk = await self.store.create_link(PaymentLink(0, "PAYVIPPG1234", 2, w.id, w.address_raw))
        it1 = await self._intent()
        it2 = await self._intent()
        await self.store.add_vip_membership(it1.id, lk.id, -100999, 1, now - 60)
        await self.store.add_vip_membership(it2.id, lk.id, -100999, 1, now + 86400)
        self.assertEqual(await self.store.due_vip_removals(now), [])

    async def test_p0_max_uses_atomic_under_race_pg(self):
        """B-04: concurrent guest intents cannot oversell a limited max_uses link on PostgreSQL."""
        from tongrampayment.store.base import CapacityError
        from tongrampayment.store.models import Intent, PaymentLink
        w = await self.store.add_wallet(2, "0:" + "7" * 64, "UQm", label=None, status="verified", method="micro_payment")
        lk = await self.store.create_link(PaymentLink(0, "PAYCAPG12345", 2, w.id, w.address_raw, max_uses=2))

        async def _try() -> bool:
            code = "TP" + uuid.uuid4().hex[:10].upper()
            try:
                await self.store.create_intent(Intent("", code, code, 2, w.address_raw, 10 ** 9, "created",
                                                      link_id=lk.id, payer_user_id=None, expires_at=2e9), "web")
                return True
            except CapacityError:
                return False

        res = await asyncio.gather(*(_try() for _ in range(10)))
        self.assertEqual(sum(res), 2)

    async def test_p0_rotate_store_reencrypts_all_secret_tables(self):
        """A-03: rotate_store re-encrypts providers, webhook secrets, API keys, and TronGrid key."""
        import base64
        import secrets as _sec
        from tongrampayment.security.crypto import SecretBox
        from tongrampayment.services.webhooks import webhook_secret_context
        from tongrampayment.store.models import PaymentLink, ProviderRow
        from tongrampayment.ton.providers.registry import key_context
        from tongrampayment.tools.rotate import rotate_store
        from tongrampayment.tron.trongrid import TRONGRID_KEY_CONTEXT, TRONGRID_KEY_SETTING, save_trongrid_key

        k1 = base64.b64encode(_sec.token_bytes(32)).decode("ascii")
        k2 = base64.b64encode(_sec.token_bytes(32)).decode("ascii")
        box1 = SecretBox(k1, "k1")
        box2 = SecretBox(k2, "k2", {"k1": k1})

        await self.store.add_provider(ProviderRow(
            0, "tc1", "toncenter_v3", "https://toncenter.com",
            box1.encrypt("tc-secret", key_context("tc1")), "tc…et", "primary", 1, True, 5.0,
        ))
        w = await self.store.add_wallet(2, "0:" + "8" * 64, "UQr", label=None, status="verified", method="micro_payment")
        lk = await self.store.create_link(PaymentLink(
            0, "PAYROT123456", 2, w.id, w.address_raw,
            webhook_url="https://shop.example.com/hook",
            webhook_secret_enc=box1.encrypt("whsec_rot", webhook_secret_context("PAYROT123456")),
        ))
        ak = await self.store.create_api_key(2, "main", "a" * 64, "tgp_live_…1234",
                                             key_enc=box1.encrypt("tgp_live_raw", "merchant-api-key:2"))
        await save_trongrid_key(self.store, box1, "tg-pro-key", actor=1)

        counts = await rotate_store(self.store, box2, "k2")
        self.assertEqual(counts, {"providers": 1, "webhooks": 1, "api_keys": 1, "trongrid": 1})

        # Verify decryption works with ONLY k2 (k1 removed!)
        box2_only = SecretBox(k2, "k2")
        prov = (await self.store.list_providers())[0]
        assert prov.api_key_enc is not None
        self.assertEqual(box2_only.decrypt(prov.api_key_enc, key_context("tc1")), "tc-secret")
        lk2 = await self.store.get_link(lk.id)
        assert lk2 is not None and lk2.webhook_secret_enc is not None
        self.assertEqual(box2_only.decrypt(lk2.webhook_secret_enc, webhook_secret_context("PAYROT123456")), "whsec_rot")
        ak2 = await self.store.get_api_key(2, ak.id)
        assert ak2 is not None and ak2.key_enc is not None
        self.assertEqual(box2_only.decrypt(ak2.key_enc, "merchant-api-key:2"), "tgp_live_raw")
        cfg = await self.store.get_setting(TRONGRID_KEY_SETTING)
        assert isinstance(cfg, dict)
        self.assertEqual(box2_only.decrypt(base64.b64decode(cfg["enc"]), TRONGRID_KEY_CONTEXT), "tg-pro-key")

    async def test_p0_tron_batch_composite_tx_and_promo_refund_pg(self):
        """B-05 & B-03 on real PostgreSQL 16: composite (tx_hash, account_raw) PK + promo refund."""
        import asyncpg
        from tests.fakes import msg, tx
        from tests.tron_fakes import tron_addr
        from tongrampayment.payments.verifier import Outcome, Verdict
        from tongrampayment.store.models import Intent
        rec_a = tron_addr("pg_batch_a")
        rec_b = tron_addr("pg_batch_b")
        sender = tron_addr("pg_batch_sender")
        batch_hash = "f" * 64
        it_a = await self.store.create_intent(Intent(
            "", "TP" + uuid.uuid4().hex[:10].upper(), "TP" + uuid.uuid4().hex[:10].upper(),
            2, rec_a, 5_000_000, "created", payer_user_id=1, expires_at=2e9, asset="USDT_TRON", network="tron",
        ), "t")
        it_b = await self.store.create_intent(Intent(
            "", "TP" + uuid.uuid4().hex[:10].upper(), "TP" + uuid.uuid4().hex[:10].upper(),
            2, rec_b, 7_000_000, "created", payer_user_id=1, expires_at=2e9, asset="USDT_TRON", network="tron",
        ), "t")
        it_dup = await self.store.create_intent(Intent(
            "", "TP" + uuid.uuid4().hex[:10].upper(), "TP" + uuid.uuid4().hex[:10].upper(),
            2, rec_a, 5_000_000, "created", payer_user_id=None, expires_at=2e9, asset="USDT_TRON", network="tron",
        ), "t")
        tx_a = tx(account=rec_a, hash_hex=batch_hash, provider="trongrid",
                  in_msg=msg(src=sender, dst=rec_a, value=5_000_000))
        tx_b = tx(account=rec_b, hash_hex=batch_hash, provider="trongrid",
                  in_msg=msg(src=sender, dst=rec_b, value=7_000_000))

        # Same batch tx_hash credits BOTH rec_a and rec_b without PK or UNIQUE collision
        r_a = await self.store.apply_verdict(
            it_a.id, tx_a, Verdict(Outcome.CONFIRMED, "ok", 5_000_000, sender),
            attested=True, allow_comment_only=False, actor="worker", admin_ids=frozenset(), now=1_800_000_010.0,
        )
        r_b = await self.store.apply_verdict(
            it_b.id, tx_b, Verdict(Outcome.CONFIRMED, "ok", 7_000_000, sender),
            attested=True, allow_comment_only=False, actor="worker", admin_ids=frozenset(), now=1_800_000_010.0,
        )
        self.assertEqual((r_a.status, r_b.status), ("confirmed", "confirmed"))
        self.assertIsNotNone(await self.store.get_tx(batch_hash, rec_a))
        self.assertIsNotNone(await self.store.get_tx(batch_hash, rec_b))

        # Re-using the same (batch_hash, rec_a) on a second intent for rec_a MUST still violate the partial unique index
        with self.assertRaises(asyncpg.UniqueViolationError):
            await self.store.pool.execute(
                "UPDATE payment_intents SET matched_tx_hash=$1 WHERE id=$2", batch_hash, it_dup.id
            )

        # B-03: promo code slot is refunded when an open unpaid intent transitions to expired
        await self.store.create_promo_code(2, "PGONCE", 15, max_uses=1)
        self.assertIsNotNone(await self.store.consume_promo_code(2, "PGONCE", 1_800_000_000.0))
        it_p = await self.store.create_intent(Intent(
            "", "TP" + uuid.uuid4().hex[:10].upper(), "TP" + uuid.uuid4().hex[:10].upper(),
            2, rec_a, 8_500_000, "created", payer_user_id=None, expires_at=2e9,
            asset="USDT_TRON", network="tron", promo_code="PGONCE",
        ), "web")
        p1 = await self.store.get_promo_code(2, "PGONCE")
        assert p1 is not None and p1.used_count == 1
        await self.store.transition(it_p.id, "expired", "expired", "worker")
        p2 = await self.store.get_promo_code(2, "PGONCE")
        assert p2 is not None
        self.assertEqual(p2.used_count, 0)

    async def test_p1_micropay_no_pool_deadlock_and_batched_purge_pg(self):
        """C-03 & C-06 on real PostgreSQL 16: single-connection pool deadlock fix + batched purge."""
        from tongrampayment.store.models import Challenge, PaymentLink
        from tongrampayment.store.pg import PgStore

        # C-03: With max_size=1, repeated create_micropay_challenge MUST NOT deadlock on nested pool.acquire()
        tiny_store = await PgStore.connect(PG, min_size=1, max_size=1)
        try:
            addr = "0:" + "9" * 64
            now = 1_800_000_000.0
            c1 = Challenge("P1A" + "0" * 13, 1, "micro_payment", "p", "-239", now, now + 1800,
                           address_raw=addr, amount_nano=10_007_000)
            c2 = Challenge("P1B" + "0" * 13, 1, "micro_payment", "p", "-239", now, now + 1800,
                           address_raw=addr, amount_nano=10_008_000)
            got1, st1 = await asyncio.wait_for(tiny_store.create_micropay_challenge(c1, now), timeout=5)
            got2, st2 = await asyncio.wait_for(tiny_store.create_micropay_challenge(c2, now), timeout=5)
            self.assertEqual((st1, st2, got2.id), ("created", "existing", got1.id))
            # admin_counts also works on max_size=1 without acquiring two connections
            cnt = await asyncio.wait_for(tiny_store.admin_counts(), timeout=5)
            self.assertIn("users", cnt)
        finally:
            await tiny_store.close()

        # C-06: batched operational purge cleans old webhook_deliveries & webhook_events in chunks
        w = await self.store.add_wallet(2, "0:" + "d" * 64, "UQd", label=None, status="verified", method="micro_payment")
        lk = await self.store.create_link(PaymentLink(0, "PAYPURGE1234", 2, w.id, w.address_raw))
        it = await self._intent()
        await self.store.pool.execute(
            """INSERT INTO webhook_deliveries(intent_id, link_id, event, url, payload, status, created_at)
               VALUES ($1,$2,'payment.confirmed','https://shop.example.com/h','{}'::jsonb,'sent',now() - interval '120 days'),
                      ($1,$2,'payment.underpaid','https://shop.example.com/h','{}'::jsonb,'pending',now() - interval '120 days')""",
            uuid.UUID(it.id), lk.id,
        )
        deleted = int(await self.store.pool.fetchval("SELECT tongrampayment_purge_operational_batch(90, 50)"))
        self.assertGreaterEqual(deleted, 1)
        left = [r["status"] for r in await self.store.pool.fetch("SELECT status FROM webhook_deliveries")]
        self.assertEqual(left, ["pending"])



