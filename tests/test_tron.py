"""v1.3.1: TRON (TRX and USDT TRC-20). Every chain object here is SIMULATED (tests/tron_fakes.py); the real
mainnet checks are listed in docs/TRON.md. The rules under test are the TON rules applied to TRON evidence."""
import json
import unittest

from tests.test_bot_flows import Base
from tests.tron_fakes import FakeTron, tron_addr
from tongrampayment.bot import texts as T
from tongrampayment.i18n import set_lang
from tongrampayment.store.models import Intent
from tongrampayment.assets import USDT_TRON_CONTRACT, USDT_TRON_CONTRACT_HEX, format_amount, get_asset, label
from tongrampayment.payments.engine import PaymentError
from tongrampayment.tron.address import TronAddressError, base58_to_hex, hex_to_base58, validate_tron_address
from tongrampayment.tron.transfers import parse_transfers

USDT = 10 ** 6
TRX = 10 ** 6


class TronAddressTests(unittest.TestCase):
    def test_official_usdt_contract_round_trips(self):
        self.assertEqual(validate_tron_address(USDT_TRON_CONTRACT), USDT_TRON_CONTRACT)
        self.assertEqual(base58_to_hex(USDT_TRON_CONTRACT), USDT_TRON_CONTRACT_HEX)
        self.assertEqual(hex_to_base58(USDT_TRON_CONTRACT_HEX), USDT_TRON_CONTRACT)
        self.assertEqual(hex_to_base58(USDT_TRON_CONTRACT_HEX[2:]), USDT_TRON_CONTRACT)  # 20-byte log form

    def test_bad_addresses_rejected(self):
        bad = USDT_TRON_CONTRACT[:-1] + ("u" if USDT_TRON_CONTRACT[-1] != "u" else "v")
        for value in (bad, "T123", "0:" + "a" * 64, "UQDOHyhCC3OCWjyEZXVn3u6Ta-14pUfZq7NtZBJgoJtGpktu", ""):
            with self.assertRaises(TronAddressError):
                validate_tron_address(value)

    def test_assets_and_labels(self):
        self.assertEqual((get_asset("TRX").decimals, get_asset("USDT_TRON").decimals), (6, 6))
        self.assertEqual(label("USDT_TRON"), "USDT (TRC-20)")
        self.assertEqual(format_amount(1_500_000, "TRX", symbol=True), "1.5 TRX")


class TronEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.t = FakeTron(lambda: 1_800_000_000)

    def _parse(self, tid):
        r = self.t.records[tid]
        return parse_transfers(r["body"], r["info"], usdt_contract_hex=USDT_TRON_CONTRACT_HEX)

    def test_fake_token_with_same_interface_is_ignored(self):
        a, b = tron_addr("a"), tron_addr("b")
        fake_contract = "41" + "ab" * 20
        transfers, status = self._parse(self.t.usdt(a, b, 5 * USDT, contract_hex=fake_contract))
        self.assertEqual((transfers, status), ([], "ok"))  # no event from the official contract

    def test_genuine_usdt_reverted_and_unsolidified(self):
        a, b = tron_addr("a"), tron_addr("b")
        transfers, _ = self._parse(self.t.usdt(a, b, 5 * USDT))
        self.assertEqual([(x.asset, x.sender, x.recipient, x.amount, x.owner) for x in transfers],
                         [("USDT_TRON", a, b, 5 * USDT, a)])
        self.assertEqual(self._parse(self.t.usdt(a, b, 5 * USDT, ok=False)), ([], "failed"))
        self.assertEqual(parse_transfers({}, {}, usdt_contract_hex=USDT_TRON_CONTRACT_HEX), (None, "not_solidified"))
        tid = self.t.trx(a, b, TRX)
        self.assertEqual(parse_transfers(self.t.records[tid]["body"], {}, usdt_contract_hex=USDT_TRON_CONTRACT_HEX)[0],
                         None)  # body without the solidified receipt: retry later, never "failed"

    def test_trx_memo_is_read(self):
        a, b = tron_addr("a"), tron_addr("b")
        transfers, status = self._parse(self.t.trx(a, b, 2 * TRX, memo="TPABCDEFGHJK"))
        self.assertEqual((status, transfers[0].memo, transfers[0].amount, transfers[0].asset),
                         ("ok", "TPABCDEFGHJK", 2 * TRX, "TRX"))


class TronBase(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.tron = FakeTron(self.clock)
        self.engine.tron = self.tron
        self.bot.micropay.tron = self.tron

    async def tron_receiver(self, uid=2, asset="TRX", amount="5"):
        await self.onboard(uid, "TronShop" if uid == 2 else f"TronShop{uid}")
        addr = tron_addr(f"tron-recv{uid}")
        await self.store.add_wallet(uid, addr, addr, label=None, status="verified", method="micro_payment")
        ws = await self.store.list_wallets(uid)
        await self.cb(uid, f"l:w:{ws[0].id}")
        await self.cb(uid, f"l:a:{ws[0].id}:{asset}")
        await self.text(uid, amount)
        link = (await self.store.list_links(uid))[0]
        return addr, link

    async def verified_payer_wallet(self, uid=1):
        w = tron_addr(f"payer{uid}-tron")
        await self.store.add_wallet(uid, w, w, label=None, status="verified", method="micro_payment")
        return w

    async def order(self, link, uid=1):
        await self.text(uid, f"/start {link.code}")
        await self.cb(uid, f"pay:go:{link.id}")
        return [i for i in self.store.intents.values() if i.payer_user_id == uid and i.link_id == link.id][-1]


class TronLinkTests(TronBase):
    async def test_tron_wallet_offers_only_tron_currencies(self):
        await self.onboard(2, "TronShop")
        addr = tron_addr("x")
        await self.store.add_wallet(2, addr, addr, label=None, status="verified", method="micro_payment")
        w = (await self.store.list_wallets(2))[0]
        await self.cb(2, f"l:w:{w.id}")
        mk = json.dumps(self.api.sent[-1][2] if self.api.sent else {}) + json.dumps(self.api.edited[-1] if self.api.edited else [])
        self.assertIn(f"l:a:{w.id}:TRX", mk)
        self.assertIn(f"l:a:{w.id}:USDT_TRON", mk)
        self.assertNotIn(f"l:a:{w.id}:TON", mk.replace("USDT_TON", "x"))
        await self.cb(2, f"l:a:{w.id}:TON")  # forged callback: a TRON address never receives TON
        await self.text(2, "5")
        self.assertEqual(await self.store.list_links(2), [])

    async def test_checkout_shows_tron_address_and_memo_without_ton_buttons(self):
        addr, link = await self.tron_receiver()
        it = await self.order(link)
        self.assertEqual((it.asset, it.amount_nano, it.network), ("TRX", 5 * TRX, "tron"))
        body, mk = self.api.sent[-1][1], json.dumps(self.api.sent[-1][2])
        self.assertIn(addr, body)
        self.assertIn(it.comment, body)
        self.assertNotIn("sendgrams", mk)
        self.assertNotIn("tonkeeper", mk)
        self.assertEqual(self.api.widgets, [])

    async def test_usdt_tron_order_requires_verified_tron_wallet(self):
        addr, link = await self.tron_receiver(asset="USDT_TRON")
        payer = await self.store.get_user(1)
        with self.assertRaises(PaymentError):
            await self.engine.create_intent(payer, link, link.fixed_amount_nano)
        await self.verified_payer_wallet()
        it, created = await self.engine.create_intent(payer, link, link.fixed_amount_nano)
        self.assertTrue(created)
        self.assertEqual(it.asset, "USDT_TRON")


class TronPaymentTests(TronBase):
    async def test_trx_with_memo_from_unverified_wallet_goes_to_review(self):
        addr, link = await self.tron_receiver()
        it = await self.order(link)
        self.tron.trx(tron_addr("stranger"), addr, 5 * TRX, memo=it.comment)
        await self.engine.scan_account(addr)
        it2 = await self.store.get_intent(it.id)
        self.assertEqual((it2.status, it2.payer_identity), ("manual_review", "unproven"))

    async def test_trx_from_verified_wallet_confirms_with_receipts(self):
        addr, link = await self.tron_receiver()
        it = await self.order(link)
        w = await self.verified_payer_wallet()
        tid = self.tron.trx(w, addr, 5 * TRX, memo=it.comment)
        await self.engine.scan_account(addr)
        it2 = await self.store.get_intent(it.id)
        self.assertEqual((it2.status, it2.payer_identity, it2.sender_address_raw, it2.matched_tx_hash),
                         ("confirmed", "wallet_verified", w, tid))
        kinds = sorted(n.kind for n in self.store.notifs.values() if n.intent_id == it.id)
        self.assertIn("payer_receipt", kinds)
        self.assertIn("recipient_receipt", kinds)
        await self.cb(1, f"pay:st:{it.tracking_code}")
        self.assertIn("tronscan.org/#/transaction/" + tid, self.api.last_text())

    async def test_trx_self_transfer_is_not_anonymous(self):
        """v1.4.3: a transfer an address signs to itself (ownership proof) is never an anonymous deposit."""
        addr, link = await self.tron_receiver()
        self.tron.trx(addr, addr, 5 * TRX)
        await self.engine.scan_account(addr)
        self.assertFalse(any(x.status == "anonymous" for x in self.store.intents.values()))

    async def test_trx_without_memo_attributed_only_by_verified_identity(self):
        addr, link = await self.tron_receiver()
        it = await self.order(link)
        w = await self.verified_payer_wallet()
        self.tron.trx(tron_addr("someone"), addr, 5 * TRX)  # same amount, same time, unknown sender
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, it.status)  # never matched by amount/time
        self.assertTrue(any(x.status == "anonymous" and x.asset == "TRX" for x in self.store.intents.values()))
        self.tron.trx(w, addr, 5 * TRX)
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, "confirmed")

    async def test_trx_direct_transfer_from_verified_bot_user_names_the_sender(self):
        """v2.0.0: no order, no memo, sender wallet verified by a bot user: the recipient is told who sent it."""
        addr, link = await self.tron_receiver()
        w = await self.verified_payer_wallet()
        self.tron.trx(w, addr, 7 * TRX)
        await self.engine.scan_account(addr)
        rec = [x for x in self.store.intents.values() if x.status == "anonymous"]
        self.assertEqual(len(rec), 1)
        self.assertEqual((rec[0].payer_user_id, rec[0].payer_name_snapshot, rec[0].asset), (1, "Payer1", "TRX"))
        body = T.payment_message(rec[0], for_recipient=True, payer=None)
        self.assertIn("Payer1", body)
        self.assertIn("از لینک پرداخت ربات انجام نشده", body)

    async def test_usdt_underpaid_then_duplicate(self):
        addr, link = await self.tron_receiver(asset="USDT_TRON", amount="10")
        w = await self.verified_payer_wallet()
        it = await self.order(link)
        self.tron.usdt(w, addr, 9 * USDT)
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, "underpaid")
        self.tron.usdt(w, addr, 10 * USDT)
        await self.engine.scan_account(addr)
        dups = [x for x in self.store.intents.values() if x.parent_id == it.id]
        self.assertEqual([(d.status, d.asset) for d in dups], [("duplicate", "USDT_TRON")])

    async def test_usdt_confirmed_then_repeat_is_duplicate_not_second_credit(self):
        addr, link = await self.tron_receiver(asset="USDT_TRON", amount="10")
        w = await self.verified_payer_wallet()
        it = await self.order(link)
        self.tron.usdt(w, addr, 10 * USDT)
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, "confirmed")
        self.tron.usdt(w, addr, 10 * USDT)
        await self.engine.scan_account(addr)
        self.assertEqual([x.status for x in self.store.intents.values() if x.parent_id == it.id], ["duplicate"])
        self.assertEqual(sum(1 for x in self.store.intents.values() if x.status == "confirmed"), 1)

    async def test_fake_usdt_contract_never_credits(self):
        addr, link = await self.tron_receiver(asset="USDT_TRON", amount="10")
        w = await self.verified_payer_wallet()
        it = await self.order(link)
        self.tron.usdt(w, addr, 10 * USDT, contract_hex="41" + "cd" * 20)
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, it.status)
        self.assertFalse(any(x.asset == "USDT_TRON" and x.status != it.status for x in self.store.intents.values()))

    async def test_transfer_from_by_other_signer_is_not_attributed(self):
        addr, link = await self.tron_receiver(asset="USDT_TRON", amount="10")
        w = await self.verified_payer_wallet()
        it = await self.order(link)
        self.tron.usdt(w, addr, 10 * USDT, signer=tron_addr("spender"))  # approved spender moved the payer's USDT
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, it.status)
        self.assertTrue(any(x.status == "anonymous" for x in self.store.intents.values()))

    async def test_unsolidified_transfer_waits_and_is_not_skipped(self):
        addr, link = await self.tron_receiver()
        w = await self.verified_payer_wallet()
        it = await self.order(link)
        tid = self.tron.trx(w, addr, 5 * TRX, memo=it.comment)
        self.tron.pending.add(tid)
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, it.status)
        cur = await self.store.get_cursor(addr)
        self.assertLess(cur.scanned_until, self.clock())  # coverage not claimed past an unreadable transfer
        self.tron.pending.clear()
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, "confirmed")

    async def test_outage_changes_nothing(self):
        addr, link = await self.tron_receiver()
        w = await self.verified_payer_wallet()
        it = await self.order(link)
        self.tron.trx(w, addr, 5 * TRX, memo=it.comment)
        self.tron.down = True
        self.assertEqual(await self.engine.scan_account(addr), 0)
        self.assertEqual((await self.store.get_intent(it.id)).status, it.status)
        self.tron.down = False
        await self.engine.scan_account(addr)
        self.assertEqual((await self.store.get_intent(it.id)).status, "confirmed")

    async def test_ton_payment_to_tron_order_is_impossible(self):
        addr, link = await self.tron_receiver()
        it = await self.order(link)
        self.assertEqual(await self.engine.prepare_widget_transaction(1, it.tracking_code), {"error": "asset"})


class TronLanguageTests(unittest.TestCase):
    def test_tron_screens_are_translated(self):
        it = Intent("i", "TPABCDEFGHJK", "TPABCDEFGHJK", 2, tron_addr("r"), 5 * TRX, "created", asset="TRX",
                    network="tron", expires_at=1_800_000_000)
        for lang in ("en", "ru"):
            set_lang(lang)
            try:
                for body in (T.tron_checkout_text(it), T.ASK_LINK_ASSET_TRON(), T.ask_address(True),
                             T.tron_micropay_instructions(tron_addr("w"), 100_123, 1_800_000_000), T.HELP()):
                    self.assertNotRegex(body, r"[\u0600-\u06FF]", body[:60])
            finally:
                set_lang(None)


class TronWalletVerifyTests(TronBase):
    async def _setup(self, uid=8):
        await self.onboard(uid, f"TronUser{uid}")
        addr = tron_addr(f"tw{uid}")
        await self.cb(uid, "w:add")
        await self.text(uid, addr)
        w = (await self.store.list_wallets(uid))[0]
        self.assertEqual((w.status, w.address_raw, w.chain), ("unverified", addr, "tron"))
        await self.cb(uid, f"w:mp:{w.id}")
        ch = next(c for c in self.store.challenges.values() if c.purpose == "micro_payment" and c.user_id == uid)
        self.assertEqual(ch.network, "tron")
        self.assertIn(format_amount(ch.amount_nano, "USDT_TRON"), self.api.last_text())
        return addr, w, ch

    async def test_usdt_self_transfer_verifies(self):
        addr, w, ch = await self._setup()
        self.assertTrue(100_001 <= ch.amount_nano <= 109_999, ch.amount_nano)  # 0.100001 .. 0.109999 USDT
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "unverified")
        tid = self.tron.usdt(addr, addr, ch.amount_nano)
        await self.cb(8, f"w:mpc:{ch.id}")
        w2 = await self.store.get_wallet(w.id)
        self.assertEqual((w2.status, w2.method), ("verified", "micro_payment"))
        self.assertIn(tid, self.api.last_text())

    async def test_wrong_proofs_never_verify(self):
        addr, w, ch = await self._setup()
        self.tron.usdt(addr, addr, ch.amount_nano + 1)  # wrong amount
        self.tron.usdt(tron_addr("other"), addr, ch.amount_nano)  # someone else sent it TO the wallet
        self.tron.usdt(addr, addr, ch.amount_nano, signer=tron_addr("spender"))  # not signed by the wallet
        self.tron.usdt(addr, addr, ch.amount_nano, contract_hex="41" + "ef" * 20)  # fake token
        self.tron.usdt(addr, addr, ch.amount_nano, ok=False)  # reverted
        self.tron.usdt(addr, addr, ch.amount_nano, ts=int(ch.created_at) - 3600)  # before the challenge
        self.tron.trx(addr, addr, ch.amount_nano)  # TRX instead of USDT
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "unverified")

    async def test_unsolidified_proof_waits(self):
        addr, w, ch = await self._setup()
        tid = self.tron.usdt(addr, addr, ch.amount_nano)
        self.tron.pending.add(tid)
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "unverified")
        self.tron.pending.clear()
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "verified")

    async def test_invalid_tron_address_rejected(self):
        await self.onboard(9, "X")
        await self.cb(9, "w:add")
        await self.text(9, "T" + "1" * 33)
        self.assertEqual(await self.store.list_wallets(9), [])
        self.assertIn("❌", self.api.last_text())


class TronGridKeyAdminTests(Base):
    """v1.3.2: the TronGrid API key (TRX and USDT on TRON) is set from the admin panel, encrypted at rest."""

    async def test_admin_sets_encrypted_key_message_deleted_and_never_shown(self):
        from tongrampayment.tron.trongrid import TRONGRID_KEY_SETTING, make_tron_from_store, stored_trongrid_key
        secret = "a1b2c3d4-0000-1111-2222-333344445555"
        await self.text(999, "/admin")
        await self.cb(999, "ad:pr")
        self.assertIn("ad:tgk", json.dumps(self.api.sent[-1][2]))
        await self.cb(999, "ad:tgk")
        await self.cb(999, "ad:tgks")
        await self.text(999, secret)
        self.assertTrue(self.api.deleted, "the message with the key must be deleted")
        raw = await self.store.get_setting(TRONGRID_KEY_SETTING)
        self.assertNotIn(secret, json.dumps(raw))
        key, hint = await stored_trongrid_key(self.store, self.box)
        self.assertEqual((key, hint), (secret, "••••5555"))
        self.assertFalse(any(secret in t for _, t, _ in self.api.sent))
        self.assertFalse(any(secret in json.dumps(a, default=str) for a in self.store.audits))
        client = await make_tron_from_store(self.s, self.store, self.box)
        try:
            self.assertTrue(client.has_key)
        finally:
            await client.aclose()

    async def test_bad_key_rejected_and_removal_needs_confirmation(self):
        from tongrampayment.tron.trongrid import save_trongrid_key, stored_trongrid_key
        await self.cb(999, "ad:tgks")
        await self.text(999, "not a key!")
        self.assertEqual(await stored_trongrid_key(self.store, self.box), (None, None))
        await save_trongrid_key(self.store, self.box, "k" * 32, 999)
        await self.cb(999, "ad:tgkd")
        self.assertIsNotNone((await stored_trongrid_key(self.store, self.box))[0], "nothing removed before confirming")
        await self.cb(999, "ad:tgkdok")
        self.assertEqual(await stored_trongrid_key(self.store, self.box), (None, None))

    async def test_non_admin_cannot_touch_the_key(self):
        from tongrampayment.tron.trongrid import stored_trongrid_key
        await self.cb(1, "ad:tgks")
        await self.text(1, "x" * 32)
        self.assertEqual(await stored_trongrid_key(self.store, self.box), (None, None))

