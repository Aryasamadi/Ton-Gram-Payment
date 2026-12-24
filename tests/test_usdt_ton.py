"""v1.3.0: USDT on TON. Every chain object here is SIMULATED (FakeChain); real mainnet checks are listed in
docs/TEST_REPORT.md. The rules under test are the TON rules applied to the jetton amount, plus authenticity."""
import json
import unittest
from dataclasses import replace

from tests.fakes import FakeChain, msg, rand_addr, tx, usdt_payment
from tests.test_bot_flows import Base
from tongrampayment.assets import USDT_TON, USDT_TON_MASTER_RAW, AmountError, format_amount, get_asset, parse_amount
from tongrampayment.payments.jetton import build_notification_body, jetton_view, parse_notification
from tongrampayment.payments.verifier import Expected, Outcome, evaluate_incoming
from tongrampayment.ton.cell import boc_to_base64

USDT = 10 ** 6


class AssetMathTests(unittest.TestCase):
    def test_usdt_has_six_decimals_and_no_floats(self):
        a = get_asset("USDT_TON")
        self.assertEqual(parse_amount("12.5", a), 12_500_000)
        self.assertEqual(parse_amount("۱۲٫۵", a), 12_500_000)  # Persian digits
        self.assertEqual(format_amount(12_500_000, a, symbol=True), "12.5 USDT")
        with self.assertRaises(AmountError):
            parse_amount("0.0000001", a)  # 7 decimals: more than USDT has
        self.assertEqual(parse_amount("1.000000001", get_asset("TON")), 1_000_000_001)

    def test_official_master_is_pinned(self):
        self.assertEqual(USDT_TON.master_raw, USDT_TON_MASTER_RAW)
        self.assertEqual(USDT_TON_MASTER_RAW, "0:b113a994b5024a16719f69139328eb759596c38a25f59028b146fecdc3621dfe")


class NotificationParsingTests(unittest.TestCase):
    def test_round_trip_inline_and_ref_payload(self):
        payer = rand_addr("payer").raw
        for in_ref in (False, True):
            b64 = boc_to_base64(build_notification_body(amount=7 * USDT, sender_raw=payer, comment="TPABCDEFGHJK",
                                                        payload_in_ref=in_ref))
            n = parse_notification(b64)
            self.assertEqual((n.amount, n.sender_raw, n.comment), (7 * USDT, payer, "TPABCDEFGHJK"))

    def test_garbage_and_other_opcodes_are_not_notifications(self):
        self.assertIsNone(parse_notification(None))
        self.assertIsNone(parse_notification("not base64!"))
        self.assertIsNone(parse_notification(boc_to_base64(build_notification_body(
            amount=1, sender_raw=None, comment=None)).replace("A", "B", 1)))


class JettonAuthenticityTests(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.recv = rand_addr("usdt-recv").raw
        self.genuine = rand_addr("genuine-jw").raw
        self.chain.jetton_wallets[(USDT_TON_MASTER_RAW, self.recv)] = self.genuine

    def test_view_rules(self):
        payer = rand_addr("p").raw
        ch = FakeChain()
        good = usdt_payment(ch, recipient=self.recv, recipient_jetton_wallet=self.genuine, payer=payer,
                            amount=5 * USDT, comment="TPABCDEFGHJK")
        fake = usdt_payment(ch, recipient=self.recv, recipient_jetton_wallet=self.genuine, payer=payer,
                            amount=5 * USDT, comment="TPABCDEFGHJK", from_wallet=rand_addr("scam").raw)
        v = jetton_view(good, expected_jetton_wallet_raw=self.genuine)
        self.assertEqual((v.asset, v.in_msg.value_nano, v.in_msg.source_raw), ("USDT_TON", 5 * USDT, payer))
        self.assertIsNone(jetton_view(fake, expected_jetton_wallet_raw=self.genuine))

    def test_ton_never_pays_usdt_order_and_vice_versa(self):
        payer = rand_addr("p2").raw
        ch = FakeChain()
        t = usdt_payment(ch, recipient=self.recv, recipient_jetton_wallet=self.genuine, payer=payer,
                         amount=5 * USDT, comment="TPABCDEFGHJK")
        v = jetton_view(t, expected_jetton_wallet_raw=self.genuine)
        self.assertEqual(evaluate_incoming(v, Expected(self.recv, 5 * USDT, "TPABCDEFGHJK", asset="TON")).outcome,
                         Outcome.WRONG_ASSET)
        self.assertEqual(evaluate_incoming(v, Expected(self.recv, 5 * USDT, "TPABCDEFGHJK", asset="USDT_TON")).outcome,
                         Outcome.CONFIRMED)


class UsdtFlowTests(Base):
    async def _usdt_order(self, amount="5"):
        addr, link = await self.make_receiver(asset="USDT_TON", amount=amount)
        self.genuine = rand_addr("jw-" + addr.raw).raw
        self.chain.jetton_wallets[(USDT_TON_MASTER_RAW, addr.raw)] = self.genuine
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [i for i in self.store.intents.values() if i.payer_user_id == 1 and i.link_id == link.id][-1]
        return addr, link, it

    async def test_link_and_checkout_are_in_usdt_without_ton_widget(self):
        addr, link, it = await self._usdt_order()
        self.assertEqual((link.asset, link.fixed_amount_nano, it.asset, it.amount_nano), ("USDT_TON", 5 * USDT,
                                                                                        "USDT_TON", 5 * USDT))
        self.assertEqual(self.api.widgets, [])  # the TON-only widget is never offered for USDT
        body, mk = self.api.sent[-1][1], json.dumps(self.api.sent[-1][2])
        self.assertIn("USDT", body)
        self.assertIn("jetton=EQCxE6mUtQJKFnGfaROTKOt1lZbDiiX1kCixRv7Nw2Id_sDs", mk)
        self.assertIn(f"amount={5 * USDT}", mk)
        self.assertNotIn("sendgrams", mk)  # Telegram Money cannot send USDT

    async def _verified_payer_wallet(self) -> str:
        w = rand_addr("payer1-verified")
        await self.store.add_wallet(1, w.raw, w.friendly(bounceable=False), label=None, status="verified",
                                    method="micro_payment")
        return w.raw

    async def test_comment_only_usdt_goes_to_review_like_ton(self):
        """Same rule as TON (review mode): a tracking code from an unverified wallet goes to review."""
        addr, link, it = await self._usdt_order()
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine,
                     payer=rand_addr("unverified-payer").raw, amount=5 * USDT, comment=it.comment)
        await self.engine.scan_account(addr.raw)
        it2 = await self.store.get_intent(it.id)
        self.assertEqual((it2.status, it2.payer_identity), ("manual_review", "unproven"))

    async def test_genuine_usdt_confirms_with_receipts(self):
        addr, link, it = await self._usdt_order()
        payer_wallet = await self._verified_payer_wallet()
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine, payer=payer_wallet,
                     amount=5 * USDT, comment=it.comment)
        await self.engine.scan_account(addr.raw)
        it2 = await self.store.get_intent(it.id)
        self.assertEqual((it2.status, it2.received_nano, it2.sender_address_raw, it2.payer_identity),
                         ("confirmed", 5 * USDT, payer_wallet, "wallet_verified"))
        stored = await self.store.get_tx(it2.matched_tx_hash)
        self.assertEqual(stored.asset, "USDT_TON")
        kinds = sorted(n.kind for n in self.store.notifs.values() if n.intent_id == it.id)
        self.assertIn("payer_receipt", kinds)
        self.assertIn("recipient_receipt", kinds)

    async def test_fake_usdt_from_unknown_jetton_wallet_never_credits(self):
        addr, link, it = await self._usdt_order()
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine,
                     payer=rand_addr("payer1").raw, amount=5 * USDT, comment=it.comment,
                     from_wallet=rand_addr("scam-jetton").raw)
        await self.engine.scan_account(addr.raw)
        self.assertEqual((await self.store.get_intent(it.id)).status, it.status)
        self.assertTrue(any(x.get("result") == "foreign_jetton_ignored" for x in self.store.recon))

    async def test_underpaid_and_duplicate_usdt(self):
        addr, link, it = await self._usdt_order()
        payer_wallet = await self._verified_payer_wallet()
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine, payer=payer_wallet,
                     amount=4 * USDT, comment=it.comment)
        await self.engine.scan_account(addr.raw)
        self.assertEqual((await self.store.get_intent(it.id)).status, "underpaid")
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine, payer=payer_wallet,
                     amount=5 * USDT, comment=it.comment)
        await self.engine.scan_account(addr.raw)
        dups = [x for x in self.store.intents.values() if x.parent_id == it.id]
        self.assertEqual([(d.status, d.asset) for d in dups], [("duplicate", "USDT_TON")])

    async def test_ton_sent_to_usdt_order_is_not_counted(self):
        addr, link, it = await self._usdt_order()
        t = tx(account=addr.raw, in_msg=msg(src=rand_addr("payer1").raw, dst=addr.raw, value=5 * USDT,
                                            comment=it.comment))
        self.chain.add(t)
        await self.engine.scan_account(addr.raw)
        it2 = await self.store.get_intent(it.id)
        self.assertNotIn(it2.status, ("confirmed", "overpaid", "underpaid"))

    async def test_no_comment_usdt_from_verified_wallet_is_attributed_by_identity(self):
        addr, link, it = await self._usdt_order()
        payer_wallet = rand_addr("payer1-verified")
        await self.store.add_wallet(1, payer_wallet.raw, payer_wallet.friendly(bounceable=False), label=None,
                                    status="verified", method="micro_payment")
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine, payer=payer_wallet.raw,
                     amount=5 * USDT, comment=None)
        await self.engine.scan_account(addr.raw)
        it2 = await self.store.get_intent(it.id)
        self.assertEqual((it2.status, it2.payer_identity), ("confirmed", "wallet_verified"))

    async def test_no_comment_usdt_exact_amount_single_order_goes_to_manual_review(self):
        """P0 (B-01): unverified wallet without tracking code goes to manual_review, never auto-confirmed."""
        self.engine.s = replace(self.engine.s, allow_comment_only_confirmation=True)
        addr, link, it = await self._usdt_order()
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine,
                     payer=rand_addr("stranger").raw, amount=5 * USDT, comment=None)
        await self.engine.scan_account(addr.raw)
        x = await self.store.get_intent(it.id)
        self.assertEqual((x.status, x.payer_user_id, x.received_nano), ("manual_review", 1, 5 * USDT))
        self.assertFalse([a for a in self.store.intents.values() if a.status == "anonymous"])

    async def test_no_comment_usdt_other_amount_stays_anonymous(self):
        addr, link, it = await self._usdt_order()
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine,
                     payer=rand_addr("stranger").raw, amount=4 * USDT, comment=None)
        await self.engine.scan_account(addr.raw)
        self.assertNotEqual((await self.store.get_intent(it.id)).status, "confirmed")
        anon = [x for x in self.store.intents.values() if x.status == "anonymous"]
        self.assertEqual([(a.asset, a.received_nano) for a in anon], [("USDT_TON", 4 * USDT)])

    async def test_master_unreachable_defers_instead_of_guessing(self):
        addr, link, it = await self._usdt_order()
        self.chain.jetton_wallets.clear()
        await self.store.save_jetton_wallet(USDT_TON_MASTER_RAW, addr.raw, "")  # nothing cached
        self.store.jetton_wallets.clear()
        usdt_payment(self.chain, recipient=addr.raw, recipient_jetton_wallet=self.genuine,
                     payer=rand_addr("payer1").raw, amount=5 * USDT, comment=it.comment)
        await self.engine.scan_account(addr.raw)
        self.assertEqual((await self.store.get_intent(it.id)).status, it.status)
        self.assertTrue(any(j.kind == "match_tx" for j in self.store.jobs.values()))

    async def test_widget_refuses_usdt_order(self):
        addr, link, it = await self._usdt_order()
        self.assertEqual(await self.engine.prepare_widget_transaction(1, it.tracking_code), {"error": "asset"})
