"""Bot-level flows with a fake Telegram API (records calls; no network). Widget queries are SIMULATED
payloads shaped exactly like the documented Bot API 10.5 WidgetQuery objects."""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import replace
import unittest

from tongrampayment.webhook import make_webhook_app
from tongrampayment.bot.admin import AdminPanel
from tongrampayment.assets import get_asset
from tongrampayment.bot.handlers import MAX_UPDATE_ATTEMPTS, BotHandlers
from tongrampayment.payments.engine import PaymentEngine
from tongrampayment.payments.states import PaymentStatus as S
from tongrampayment.security.crypto import SecretBox, generate_master_key
from tongrampayment.services.notifier import Notifier
from tongrampayment.services.wallet_verify import WalletVerifier
from tongrampayment.store.memory import MemoryStore
from tongrampayment.store.models import Cursor, Notification
from tongrampayment.telegram.client import TelegramError
from tongrampayment.ton.models import AccountState
from tongrampayment.ton.units import format_ton
from tongrampayment.ton.providers.base import ProviderHandle, ProviderPool
from tongrampayment.ton.signdata import SignDataResult, build_signed_message
from tests.fakes import Clock, FakeChain, h64, msg, rand_addr, settings, tx, widget_payment
from tests.test_ton_core import make_wallet

TON = 10 ** 9


class FakeApi:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str, object]] = []
        self.widgets: list[dict] = []
        self.answers: dict[str, str | None] = {}
        self.edits: list[tuple[int, int, str]] = []
        self.deleted: list[tuple[int, int]] = []
        self.documents: list[tuple[int, str, bytes]] = []
        self.photos: list[tuple[int, str, bytes, str | None]] = []
        self.invite_links: list[tuple[int | str, int, str | None]] = []
        self.blocked: set[int] = set()
        self.widget_error: TelegramError | None = None
        self.edited: list[tuple[int, int, str, object]] = []
        self.chats: dict[object, dict] = {}  # getChat results (e.g. ton_wallet_card on a user's private chat)
        self.members: dict[tuple[object, int], str] = {}  # getChatMember statuses
        self.mid = 100
        self.alerts: list[tuple[str, bool]] = []  # answerCallbackQuery notices (toast / popup)

    async def send_message(self, chat_id, text, reply_markup=None, parse_mode="HTML"):
        if chat_id in self.blocked:
            raise TelegramError("sendMessage", 403, "Forbidden: bot was blocked by the user")
        self.sent.append((chat_id, text, reply_markup))
        self.mid += 1
        return {"message_id": self.mid}

    async def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        self.edited.append((chat_id, message_id, text, reply_markup))
        self.sent.append((chat_id, text, reply_markup))  # a screen shown to the user either way
        return True

    async def send_widget(self, chat_id, html, caption, chat_data, reply_markup=None, height=None):
        if self.widget_error is not None:
            raise self.widget_error
        self.mid += 1
        self.widgets.append({"chat_id": chat_id, "html": html, "caption": caption, "chat_data": chat_data,
                             "message_id": self.mid, "markup": reply_markup})
        return {"message_id": self.mid}

    async def answer_widget_query(self, qid, data):
        self.answers[qid] = data

    async def edit_widget_data(self, chat_id, message_id, chat_data):
        self.edits.append((chat_id, message_id, chat_data))

    async def answer_callback(self, callback_id, text=None, alert=False):
        if text:
            self.alerts.append((text, alert))

    async def answer_inline_query(self, inline_query_id, results, *, cache_time=10, is_personal=True, button=None):
        if not hasattr(self, "inline_answers"):
            self.inline_answers = []
        self.inline_answers.append({
            "inline_query_id": inline_query_id,
            "results": results,
            "cache_time": cache_time,
            "is_personal": is_personal,
            "button": button,
        })

    async def delete_message(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))

    async def send_document(self, chat_id, filename, content, caption=None):
        self.documents.append((chat_id, filename, content))

    async def send_photo(self, chat_id, filename, content, caption=None, reply_markup=None):
        self.photos.append((chat_id, filename, content, caption))
        self.mid += 1
        return {"message_id": self.mid}

    async def create_chat_invite_link(self, chat_id, *, member_limit=1, name=None):
        self.invite_links.append((chat_id, member_limit, name))
        return {"invite_link": f"https://t.me/+vip_{abs(hash((chat_id, name))) % 100000}"}

    async def call(self, *a, **k):
        return True

    async def get_chat(self, chat_id):
        if chat_id not in self.chats:
            raise TelegramError("getChat", 400, "Bad Request: chat not found here")
        return self.chats[chat_id]

    async def get_chat_member(self, chat_id, user_id):
        return {"status": self.members.get((chat_id, user_id), "left"), "user": {"id": user_id}}

    async def get_me(self):
        return {"id": 123456789, "username": "TonGramPaymentTestBot"}

    def last_text(self) -> str:
        return self.sent[-1][1] if self.sent else ""


async def _nosleep(_):
    return None


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = Clock()
        self.chain = FakeChain()
        self.pool = ProviderPool([ProviderHandle(self.chain, rps=1000)], sleep=_nosleep, retries_per_provider=0)
        self.s = settings(bot_username="TonGramPaymentTestBot", admin_ids=frozenset({999}))
        self.store = MemoryStore(self.clock)
        self.api = FakeApi()
        self.engine = PaymentEngine(self.store, self.pool, self.s, clock=self.clock)
        self.verifier = WalletVerifier(self.store, self.pool, self.s, clock=self.clock, bot_username="TonGramPaymentTestBot")
        self.box = SecretBox(generate_master_key())
        self.admin = AdminPanel(self.api, self.store, self.engine, self.s, self.box, clock=self.clock)
        self.bot = BotHandlers(self.api, self.store, self.engine, self.verifier, self.s, self.admin,
                               clock=self.clock, box=self.box)
        self.uid = 1000
        for payer in (1, 3):  # payers in these scenarios are already onboarded (name + accepted rules)
            await self.store.upsert_user(payer, f"p{payer}", f"Payer{payer}", None)
            await self.store.register_user(payer, f"Payer{payer}")
            await self.store.accept_terms(payer, self.clock())
            await self.store.set_language(payer, "fa")
        await self.store.upsert_user(999, "admin", "Admin", None)  # the admin has picked a language too
        await self.store.set_language(999, "fa")

    async def onboard(self, uid, name, lang="fa"):
        """New user: /start, pick the language, accept the rules; the display name (v1.3.2: asked only when
        paying or creating a link) is set from the profile page so later steps run without the name prompt."""
        await self.text(uid, "/start")
        await self.cb(uid, f"lg:set:{lang}")
        await self.cb(uid, "t:ok")
        await self.cb(uid, "u:name")
        await self.text(uid, name)

    def upd(self, kind, body):
        self.uid += 1
        return {"update_id": self.uid, kind: body}

    async def text(self, user_id, text, username=None):
        await self.bot.handle_update(self.upd("message", {
            "message_id": self.uid, "from": {"id": user_id, "is_bot": False, "first_name": f"U{user_id}",
                                             "username": username},
            "chat": {"id": user_id, "type": "private"}, "text": text}))

    async def cb(self, user_id, data):
        await self.bot.handle_update(self.upd("callback_query", {
            "id": f"cb{self.uid}", "from": {"id": user_id, "first_name": "x"}, "data": data,
            "message": {"message_id": 1, "chat": {"id": user_id, "type": "private"}}}))

    async def wq(self, user_id, data, typ, qid=None):
        qid = qid or f"q{self.uid}"
        await self.bot.handle_update(self.upd("widget_query", {
            "id": qid, "from": {"id": user_id, "is_bot": False, "first_name": "x"},
            "chat": {"id": user_id, "type": "private"}, "message_id": 5, "chat_instance": "1", "data": data,
            "type": typ}))
        for t in list(self.bot._bg):
            await t
        return self.api.answers.get(qid)

    async def make_receiver(self, uid=2, asset="TON", amount="1"):
        """Receiver with a verified wallet (inserted directly; the signData path is tested separately)."""
        await self.onboard(uid, "Shop" if uid == 2 else f"Shop{uid}")
        addr = rand_addr(f"recv{uid}")
        await self.store.add_wallet(uid, addr.raw, addr.friendly(bounceable=False), label=None, status="verified",
                                    method="sign_data", public_key_hex="00" * 32)
        ws = await self.store.list_wallets(uid)
        await self.cb(uid, f"l:w:{ws[0].id}")
        await self.cb(uid, f"l:a:{ws[0].id}:{asset}")  # step 2 (v1.3.0): choose the link's currency
        await self.text(uid, amount)
        link = (await self.store.list_links(uid))[0]
        return addr, link


class PaymentFlowTests(Base):
    async def test_full_widget_payment_with_receipts(self):
        addr, link = await self.make_receiver()
        self.assertIn(f"https://t.me/TonGramPaymentTestBot?start={link.code}", self.api.last_text())
        await self.text(1, f"/start {link.code}", username="payer")
        await self.cb(1, f"pay:go:{link.id}")
        w = self.api.widgets[-1]
        it = await self.store.get_intent_by_tracking(json.loads(w["chat_data"])["r"])
        self.assertEqual(it.amount_nano, TON)
        ans = json.loads(await self.wq(1, f"p:{it.tracking_code}", {"type": "data"}))
        msg0 = ans["transaction"]["messages"][0]
        self.assertEqual(msg0["address"], addr.friendly(bounceable=True))
        self.assertEqual(msg0["amount"], str(TON))
        self.assertEqual(ans["transaction"]["network"], "-239")
        payer_wallet = rand_addr("payer-w")
        mh, _, rtx = widget_payment(self.chain, sender=payer_wallet.raw, recipient=addr.raw, value=TON,
                                    comment=it.comment)
        st = {"type": "sent_transaction", "wallet": {"address": payer_wallet.friendly(bounceable=False),
                                                       "amount": "5000000000"}, "msg_hash": mh}
        self.assertEqual(await self.wq(1, f"s:{it.tracking_code}", st), "pending")
        self.assertEqual((await self.store.get_intent(it.id)).status, S.SUBMITTED.value)
        for j in await self.store.claim_jobs(self.clock() + 10, 10, 60):
            res = await self.engine.run_job(j)
            await self.store.finish_job(j.id, res.done, None, None)
        it2 = await self.store.get_intent(it.id)
        self.assertEqual(it2.status, S.CONFIRMED.value)
        await Notifier(self.api, self.store, self.s, clock=self.clock).run_once()
        payer_msgs = [t for c, t, _ in self.api.sent if c == 1 and "پرداخت تأیید شد" in t]
        recv_msgs = [t for c, t, _ in self.api.sent if c == 2 and "پرداخت تأیید شد" in t]
        # v1.5.0: exactly one message per side for this payment, result on the first line
        self.assertTrue(payer_msgs[0].startswith("✅"))
        self.assertTrue(recv_msgs[0].startswith("✅"))
        buttons = json.dumps([m for c, _, m in self.api.sent if c in (1, 2)])
        self.assertEqual(len(payer_msgs), 1)
        self.assertEqual(len(recv_msgs), 1)
        for body in (payer_msgs[0], recv_msgs[0]):
            self.assertIn(it.tracking_code, body)
            self.assertIn("Payer1", body)                            # v1.6.0: short message: who, code, amount
            self.assertNotIn(mh, body, "msg_hash must not be shown as tx_hash")
        self.assertIn("pay:dt:" + it.tracking_code, buttons)            # «Details» glass button
        await self.cb(2, "pay:dt:" + it.tracking_code)                    # full details on demand
        det, det_mk = self.api.sent[-1][1], json.dumps(self.api.sent[-1][2])
        self.assertIn(payer_wallet.friendly(bounceable=False), det)
        self.assertIn("پرداخت از داخل تلگرام", det)
        self.assertIn("tonviewer.com/transaction/" + rtx.hash_hex, det_mk)
        self.assertTrue(any(e[2].find('"s":"confirmed"') >= 0 for e in self.api.edits))

    async def test_recipient_blocked_bot_is_recorded(self):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = await self.store.get_intent_by_tracking(json.loads(self.api.widgets[-1]["chat_data"])["r"])
        await self.wq(1, f"p:{it.tracking_code}", {"type": "data"})
        pw = rand_addr("pw")
        mh, _, _ = widget_payment(self.chain, sender=pw.raw, recipient=addr.raw, value=TON, comment=it.comment)
        await self.wq(1, f"s:{it.tracking_code}", {"type": "sent_transaction", "wallet": {"address": pw.raw,
                                                                                          "amount": "1"},
                                                   "msg_hash": mh})
        for j in await self.store.claim_jobs(self.clock() + 10, 10, 60):
            await self.engine.run_job(j)
        self.api.blocked.add(2)
        await Notifier(self.api, self.store, self.s, clock=self.clock).run_once()
        failed = await self.store.admin_failed_notifications()
        self.assertTrue(any(n.user_id == 2 and n.status == "failed_blocked" for n in failed))
        self.assertTrue((await self.store.get_user(2)).bot_blocked)

    async def test_widget_query_from_other_user_rejected(self):
        _, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = await self.store.get_intent_by_tracking(json.loads(self.api.widgets[-1]["chat_data"])["r"])
        ans = json.loads(await self.wq(3, f"p:{it.tracking_code}", {"type": "data"}))
        self.assertEqual(ans["error"], "not_found")

    async def test_redelivered_update_processed_once(self):
        _, link = await self.make_receiver()
        u = {"update_id": 5555, "message": {"message_id": 1, "from": {"id": 1, "first_name": "a"},
                                            "chat": {"id": 1, "type": "private"}, "text": f"/start {link.code}"}}
        await self.bot.handle_update(u)
        n = len(self.api.sent)
        await self.bot.handle_update(u)
        self.assertEqual(len(self.api.sent), n)

    async def test_manual_wallet_is_unverified_and_never_proven(self):
        await self.onboard(5, "Ali")
        await self.cb(5, "w:add")
        await self.text(5, rand_addr("m").friendly())
        ws = await self.store.list_wallets(5)
        self.assertEqual(ws[0].status, "unverified")
        await self.cb(5, "l:new")
        self.assertIn("تأییدشده", self.api.last_text())  # cannot create a link with an unverified wallet

    async def test_invalid_amount_and_address(self):
        _, link = await self.make_receiver()
        s2 = settings(bot_username="TonGramPaymentTestBot")
        self.assertTrue(s2.require_verified_recipient)
        await self.store.set_link_status(link.id, None, "active")
        await self.text(1, "/wallets")
        await self.cb(1, "w:add")
        await self.text(1, "not-an-address")
        self.assertIn("آدرس نامعتبر", self.api.last_text())


class SignVerifyTests(Base):
    async def _sign_flow(self, *, tamper=None):
        priv, pub, addr, si, code_boc, code_hash = make_wallet()
        self.chain.states[addr.raw] = AccountState("active", code_boc, code_hash)
        self.chain.public_keys[addr.raw] = pub
        await self.onboard(7, "Signer")
        await self.cb(7, "w:sig")
        cd = json.loads(self.api.widgets[-1]["chat_data"])
        text = cd["t"]
        res = SignDataResult(b"\0" * 64, addr, int(self.clock()), self.s.sign_domain, "text", text, text.encode())
        sig = priv.sign(hashlib.sha256(build_signed_message(res)).digest())
        sd = {"signature": base64.b64encode(sig).decode(), "address": addr.raw, "timestamp": int(self.clock()),
              "domain": self.s.sign_domain, "payload": {"type": "text", "text": text}}
        wallet = {"address": addr.friendly(bounceable=False), "amount": "0", "public_key": pub.hex(), "state_init": si}
        if tamper:
            tamper(sd, wallet)
        ans = await self.wq(7, f"v:{cd['c']}", {"type": "sign_data", "wallet": wallet, "sign_data": json.dumps(sd)})
        return ans, addr, cd

    async def test_valid_signature_verifies_wallet(self):
        ans, addr, cd = await self._sign_flow()
        self.assertEqual(ans, "checking")
        ws = await self.store.list_wallets(7)
        self.assertEqual([(w.address_raw, w.status) for w in ws], [(addr.raw, "verified")])
        self.assertTrue(any('"s":"verified"' in e[2] for e in self.api.edits))

    async def test_replay_rejected(self):
        ans, addr, cd = await self._sign_flow()
        ch = await self.store.get_challenge(cd["c"])
        self.assertIsNotNone(ch.used_at)
        res = await self.verifier.verify(from_id=7, data=f"v:{cd['c']}", sign_data_json="{}", wallet_address=addr.raw,
                                         state_init=None, public_key_hex=None)
        self.assertFalse(res.ok)

    async def test_wrong_domain_rejected(self):
        await self._sign_flow(tamper=lambda sd, w: sd.update(domain="bot1"))
        self.assertEqual(await self.store.list_wallets(7), [])

    async def test_wrong_key_in_query_rejected(self):
        await self._sign_flow(tamper=lambda sd, w: w.update(public_key="11" * 32))
        self.assertEqual(await self.store.list_wallets(7), [])

    async def test_missing_state_init_rejected(self):
        await self._sign_flow(tamper=lambda sd, w: w.pop("state_init"))
        self.assertEqual(await self.store.list_wallets(7), [])

    async def test_other_users_challenge_rejected(self):
        priv, pub, addr, si, code_boc, code_hash = make_wallet()
        await self.onboard(7, "Signer")
        await self.cb(7, "w:sig")
        cd = json.loads(self.api.widgets[-1]["chat_data"])
        res = await self.verifier.verify(from_id=8, data=f"v:{cd['c']}", sign_data_json="{}", wallet_address=addr.raw,
                                         state_init=si, public_key_hex=None)
        self.assertFalse(res.ok)


class SupportTicketTests(Base):
    """v1.3.2: /man — one open message per user, admins answer in the bot, the answer reaches the user."""

    async def test_user_sends_admin_answers_user_receives(self):
        await self.onboard(80, "Leyla")
        await self.text(80, "/man")
        self.assertEqual((await self.store.get_user_state(80))[0], "await_ticket")
        await self.text(80, "hi")  # too short
        self.assertEqual(list(self.store.tickets.values()), [])
        await self.text(80, "My payment TPABCDEFGHJK is not confirmed yet")
        t = next(iter(self.store.tickets.values()))
        self.assertEqual((t.user_id, t.status), (80, "open"))
        self.assertIn(f"#{t.id}", self.api.last_text())
        self.assertTrue(any(c == 999 and f"ad:tkr:{t.id}" in json.dumps(m) for c, _, m in self.api.sent), "admins notified")
        await self.cb(999, f"ad:tkr:{t.id}")
        await self.text(999, "Checked: it is confirmed now.")
        self.assertEqual((await self.store.get_ticket(t.id)).status, "open", "nothing sent before confirming")
        await self.cb(999, f"ad:tkok:{t.id}")
        t2 = await self.store.get_ticket(t.id)
        self.assertEqual((t2.status, t2.answered_by), ("answered", 999))
        self.assertTrue(any(c == 80 and "Checked: it is confirmed now." in x for c, x, _ in self.api.sent))
        await self.cb(999, f"ad:tkok:{t.id}")  # double tap: answered exactly once
        self.assertEqual(sum(1 for c, x, _ in self.api.sent if c == 80 and "Checked:" in x), 1)

    async def test_one_open_message_per_user_and_rate_limit(self):
        await self.onboard(81, "Omid")
        await self.text(81, "/man")
        await self.text(81, "first question about my link")
        await self.text(81, "/man")
        self.assertIn("در انتظار پاسخ", self.api.last_text())
        self.assertEqual(len(self.store.tickets), 1)
        self.assertIsNone(await self.store.open_ticket(81, "second one"))

    async def test_close_needs_confirmation_and_non_admin_cannot_answer(self):
        await self.onboard(82, "Sara")
        await self.text(82, "/man")
        await self.text(82, "please help me with my wallet")
        t = next(iter(self.store.tickets.values()))
        await self.cb(82, f"ad:tkr:{t.id}")  # a user forging the admin callback
        await self.text(82, "fake answer")
        self.assertEqual((await self.store.get_ticket(t.id)).status, "open")
        await self.cb(999, f"ad:tkc:{t.id}")
        self.assertEqual((await self.store.get_ticket(t.id)).status, "open")
        await self.cb(999, f"ad:tkcok:{t.id}")
        self.assertEqual((await self.store.get_ticket(t.id)).status, "closed")
        await self.text(82, "/man")
        self.assertEqual((await self.store.get_user_state(82))[0], "await_ticket")  # a closed ticket frees the user

    async def test_man_is_a_menu_command(self):
        from tongrampayment.app import COMMANDS
        self.assertIn("man", [c for c, _ in COMMANDS])


class AdminTests(Base):
    async def test_admin_screens_edit_in_place_and_have_a_way_back(self):
        """v1.3.2: admin buttons edit the same message; every screen leads back to the panel."""
        await self.text(999, "/admin")
        n = len(self.api.edited)
        for data in ("ad:u", "ad:p", "ad:p:1", "ad:pfind", "ad:pr", "ad:sys", "ad:ch", "ad:au", "ad:sl", "ad:sq", "ad:sn", "ad:pf:all:0",
                     "ad:ul:blocked:0", "ad:pra"):
            await self.cb(999, data)
            mk = json.dumps(self.api.sent[-1][2])
            self.assertIn('"ad:home"', mk, data)
        self.assertGreaterEqual(len(self.api.edited) - n, 12)

    async def test_admin_block_and_provider_delete_need_confirmation(self):
        await self.onboard(71, "Target")
        await self.text(999, "/admin")
        await self.cb(999, "ad:ub:71")
        self.assertEqual((await self.store.get_user(71)).status, "active", "nothing happens before confirming")
        self.assertIn("ad:ubok:71", json.dumps(self.api.sent[-1][2]))
        await self.cb(999, "ad:ubok:71")
        self.assertEqual((await self.store.get_user(71)).status, "blocked")
        self.assertTrue(self.api.alerts, "the result is a popup, not a new message")
        await self.cb(999, "ad:ua:71")
        self.assertEqual((await self.store.get_user(71)).status, "active")
        await self.cb(999, "ad:ubok:999")  # an admin can never be blocked, even with a forged callback
        self.assertNotEqual((await self.store.get_user(999)).status, "blocked")

    async def test_payments_menu_is_two_pages_of_four_in_a_2x2_grid(self):
        """v1.4.0: short titles, two pages, four buttons per page laid out 2x2, plus one navigation row."""
        for page in ("ad:p:0", "ad:p:1"):
            await self.cb(999, page)
            rows = self.api.sent[-1][2]["inline_keyboard"]
            self.assertEqual([len(r) for r in rows[:2]], [2, 2], page)
            for r in rows[:2]:
                for b in r:
                    self.assertLessEqual(len(b["text"]), 22, b["text"])
        await self.cb(999, "ad:p:0")
        self.assertIn("ad:p:1", json.dumps(self.api.sent[-1][2]))

    async def test_payment_list_is_four_per_page_2x2(self):
        _, link = await self.make_receiver()
        for _ in range(6):
            it, _c = await self.engine.create_intent(await self.store.get_user(1), link, 10 ** 9)
            await self.store.transition(it.id, S.EXPIRED.value, "test", "test")
        await self.cb(999, "ad:pf:end:0")
        rows = self.api.sent[-1][2]["inline_keyboard"]
        self.assertEqual(json.dumps(rows).count('"ad:pv:'), 4)
        self.assertEqual([len(r) for r in rows[:2]], [2, 2])
        self.assertIn("ad:pf:end:4", json.dumps(rows))
        self.assertIn("6 مورد", self.api.last_text())
        await self.cb(999, "ad:pf:end:4")
        self.assertEqual(json.dumps(self.api.sent[-1][2]).count('"ad:pv:'), 2)

    async def test_admin_lists_are_six_per_page(self):
        for u in range(300, 314):
            await self.store.upsert_user(u, None, f"U{u}", None)
            await self.store.set_user_status(u, "suspicious")
        await self.cb(999, "ad:ul:suspicious:0")
        mk = json.dumps(self.api.sent[-1][2])
        self.assertEqual(mk.count('"ad:uv:'), 6)
        self.assertIn("ad:ul:suspicious:6", mk)

    async def test_non_admin_denied_and_audited(self):
        await self.text(1, "/admin")
        self.assertIn("دسترسی مجاز نیست", self.api.last_text())
        await self.cb(1, "ad:sys")
        self.assertTrue(any(a["action"] == "admin.denied" for a in self.store.audits))

    async def test_admin_provider_token_encrypted_and_message_deleted(self):
        await self.text(999, "/admin")
        await self.cb(999, "ad:pra")
        await self.cb(999, "ad:prak:toncenter_v3")
        await self.text(999, "main-tc")
        await self.text(999, "-")
        await self.text(999, "SUPERSECRETTOKEN1234567890")
        rows = await self.store.list_providers()
        self.assertEqual(len(rows), 1)
        self.assertNotIn(b"SUPERSECRETTOKEN", rows[0].api_key_enc)
        self.assertEqual(rows[0].api_key_hint, "••••7890")
        self.assertTrue(self.api.deleted, "token message must be deleted")
        self.assertFalse(any("SUPERSECRETTOKEN" in t for _, t, _ in self.api.sent))
        self.assertFalse(any("SUPERSECRETTOKEN" in json.dumps(a, default=str) for a in self.store.audits))

    async def test_admin_approve_requires_matched_tx(self):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = await self.store.get_intent_by_tracking(json.loads(self.api.widgets[-1]["chat_data"])["r"])
        await self.store.transition(it.id, S.MANUAL_REVIEW.value, "test", "test")
        await self.cb(999, f"ad:papok:{it.id}")
        self.assertIn("فقط پرداخت", self.api.last_text())
        self.assertEqual((await self.store.get_intent(it.id)).status, S.MANUAL_REVIEW.value)

    async def test_admin_search_and_export(self):
        _, link = await self.make_receiver()
        await self.cb(999, "ad:us")
        await self.text(999, "2")
        self.assertTrue(any("ad:uv:2" in json.dumps(m) for _, _, m in self.api.sent if m))
        await self.cb(999, "ad:se")
        self.assertEqual(len(self.api.documents), 1)
        await self.cb(999, "ad:sys")
        self.assertIn("وضعیت سیستم", self.api.last_text())


class WidgetRefusedAndRetryTests(Base):
    """Regression for INPUT_MEDIA_WIDGET_NOT_ALLOWED and the endless re-processing of a failing update."""

    REFUSED = TelegramError("sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED")

    async def test_sign_falls_back_when_widget_refused(self):
        await self.onboard(7, "Signer")
        self.api.widget_error = self.REFUSED
        await self.cb(7, "w:sig")  # must not raise: the update completes
        self.assertIn("Widget", self.api.last_text())
        self.assertIn("w:mp", json.dumps(self.api.sent[-1][2]))  # offers the working widget-free path
        self.assertEqual(await self.store.list_wallets(7), [], "nothing may be marked verified")

    async def test_other_widget_errors_still_raise(self):
        await self.onboard(7, "Signer")
        self.api.widget_error = TelegramError("sendWidget", 400, "Bad Request: HTML too long")
        with self.assertRaises(TelegramError):
            await self.cb(7, "w:sig")

    async def test_failing_update_is_dropped_after_max_attempts(self):
        await self.onboard(7, "Signer")
        self.api.widget_error = TelegramError("sendWidget", 500, "Internal Server Error")
        upd = self.upd("callback_query", {"id": "cbX", "from": {"id": 7, "first_name": "x"}, "data": "w:sig",
                                          "message": {"message_id": 1, "chat": {"id": 7, "type": "private"}}})
        for _ in range(MAX_UPDATE_ATTEMPTS - 1):
            with self.assertRaises(TelegramError):
                await self.bot.handle_update(upd)
        before = len(self.api.sent)
        await self.bot.handle_update(upd)  # last attempt: swallowed, user told, marked done
        self.assertEqual(len(self.api.sent), before + 1)
        self.assertIn("ممکن نشد", self.api.last_text())
        self.api.widget_error = None
        await self.bot.handle_update(upd)  # redelivery after giving up is ignored
        self.assertEqual(len(self.api.widgets), 0)

    async def test_retry_count_survives_a_restart(self):
        """v1.4.0: the attempt count is stored, so a new bot process does not restart it (no endless poison loop)."""
        await self.onboard(7, "Signer")
        self.api.widget_error = TelegramError("sendWidget", 500, "Internal Server Error")
        upd = self.upd("callback_query", {"id": "cbY", "from": {"id": 7, "first_name": "x"}, "data": "w:sig",
                                          "message": {"message_id": 1, "chat": {"id": 7, "type": "private"}}})
        for _ in range(MAX_UPDATE_ATTEMPTS - 1):
            with self.assertRaises(TelegramError):
                await self.bot.handle_update(upd)
            # a "restarted" process: same store, fresh handler objects
            self.bot = BotHandlers(self.api, self.store, self.engine, self.verifier, self.s, self.admin, clock=self.clock)
        await self.bot.handle_update(upd)  # the last allowed attempt is swallowed even in the new process
        self.assertIn("ممکن نشد", self.api.last_text())

    async def test_forged_oversized_callback_ids_are_ignored(self):
        await self.onboard(53, "Forger")
        for data in ("w:v:99999999999999999999999", "l:v:" + "9" * 40, "ad:uv:" + "9" * 30, "x" * 80):
            await self.cb(53, data)  # must not raise (no retry loop) and must not reach the database
        await self.cb(999, "ad:uv:" + "9" * 30)
        await self.cb(999, "ad:pv:not-a-uuid")  # malformed admin argument: ignored, not a crash


class MicroPayVerifyTests(Base):
    """Widget-free wallet verification by a unique micro-payment (SIMULATED chain)."""

    async def _setup(self, uid=8):
        await self.onboard(uid, f"Gram{uid}")
        addr = rand_addr(f"gram{uid}")
        await self.cb(uid, "w:add")
        await self.text(uid, addr.friendly(bounceable=False))
        w = (await self.store.list_wallets(uid))[0]
        self.assertEqual(w.status, "unverified")
        await self.cb(uid, f"w:mp:{w.id}")
        ch = next(c for c in self.store.challenges.values() if c.purpose == "micro_payment" and c.user_id == uid)
        self.assertIn(format_ton(ch.amount_nano), self.api.last_text())
        return addr, w, ch

    def _send(self, addr, amount, *, to=None, comment=None, utime=None, external=True, final=True, ok=True):
        dst = to or addr.raw
        t = tx(account=addr.raw, utime=int(utime if utime is not None else self.clock()), final=final,
               in_msg=msg(src=None if external else rand_addr("someone").raw, dst=addr.raw,
                          value=None if external else amount, external=external, hash_hex=h64()),
               out_msgs=(msg(src=addr.raw, dst=dst, value=amount, comment=comment),), aborted=not ok,
               compute_success=ok)
        self.chain.add(t)
        return t

    async def test_plain_self_send_verifies_and_unlocks_links(self):
        addr, w, ch = await self._setup()
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertIn("هنوز", self.api.last_text())  # nothing sent yet
        t = self._send(addr, ch.amount_nano)  # plain send to own address, no comment
        await self.cb(8, f"w:mpc:{ch.id}")
        w2 = await self.store.get_wallet(w.id)
        self.assertEqual((w2.status, w2.method), ("verified", "micro_payment"))
        self.assertIsNotNone(w2.verified_at)
        self.assertIn(t.hash_hex, self.api.last_text())
        self.assertTrue(any(a["action"] == "wallet.verified" for a in self.store.audits))
        await self.cb(8, "l:new")
        self.assertIn("ارز لینک", self.api.last_text())  # link creation now allowed (single verified wallet)

    async def test_wrong_amount_incoming_or_failed_tx_never_verify(self):
        addr, w, ch = await self._setup()
        self._send(addr, ch.amount_nano + 1000)  # off by one unit
        self._send(addr, ch.amount_nano, external=False)  # someone else sent it TO the wallet
        self._send(addr, ch.amount_nano, ok=False)  # failed execution
        self._send(addr, ch.amount_nano, final=False)  # not final yet
        self._send(addr, ch.amount_nano, utime=ch.created_at - 3600)  # before the challenge
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "unverified")

    async def test_challenge_is_single_use_and_expires(self):
        addr, w, ch = await self._setup()
        self._send(addr, ch.amount_nano, comment=ch.id)
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "verified")
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertIn("قبلاً", self.api.last_text())
        addr2, w2, ch2 = await self._setup(uid=9)
        self.clock.advance(self.s.micropay_ttl_seconds + 120)
        self._send(addr2, ch2.amount_nano)
        await self.cb(9, f"w:mpc:{ch2.id}")
        self.assertEqual((await self.store.get_wallet(w2.id)).status, "unverified")
        self.assertIn("مهلت", self.api.last_text())

    async def test_amount_is_above_gram_minimum_and_round_amount_is_rejected(self):
        addr, w, ch = await self._setup()
        self.assertTrue(100_000_001 <= ch.amount_nano <= 109_999_000, ch.amount_nano)  # 0.100001 .. 0.109999 TON
        self.assertEqual(ch.amount_nano % 1_000, 0)  # at most 6 decimals
        self.assertNotEqual(ch.amount_nano, 100_000_000)
        self._send(addr, 100_000_000)  # what the user did in the field test: a round 0.1 TON self-send
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "unverified")
        self.assertIn("هنوز", self.api.last_text())
        self._send(addr, ch.amount_nano)
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "verified")

    async def test_one_open_challenge_per_address_and_owner_only(self):
        addr, w, ch = await self._setup()
        await self.cb(8, f"w:mp:{w.id}")  # same user again: same challenge, same amount
        self.assertEqual(sum(1 for c in self.store.challenges.values() if c.purpose == "micro_payment"), 1)
        await self.onboard(10, "Other")
        await self.cb(10, "w:add")
        await self.text(10, addr.friendly(bounceable=False))
        w10 = (await self.store.list_wallets(10))[0]
        await self.cb(10, f"w:mp:{w10.id}")
        self.assertIn("حساب دیگری", self.api.last_text())
        self._send(addr, ch.amount_nano)
        await self.cb(10, f"w:mpc:{ch.id}")  # another user cannot redeem user 8's challenge
        self.assertEqual((await self.store.get_wallet(w10.id)).status, "unverified")

    async def test_fallback_provider_completes_verification_when_primary_is_down(self):
        """v1.3.3 field bug: Toncenter fails; the second (no-finality) provider must be used and the wallet
        verified, but only once the transaction is old enough to be final by time."""
        from tongrampayment.services.micropay import FALLBACK_FINAL_AGE
        addr, w, ch = await self._setup()
        t = self._send(addr, ch.amount_nano, final=False)  # TonAPI-style record: no masterchain seqno
        self.chain.down = True  # primary (finality-capable) provider is down
        backup = FakeChain("tonapi")
        backup.reports_finality = False
        backup.txs = list(self.chain.txs)
        self.bot.micropay.pool = ProviderPool([ProviderHandle(self.chain, role="primary", rps=1000),
                                               ProviderHandle(backup, role="fallback", rps=1000)],
                                              sleep=_nosleep, retries_per_provider=0)
        await self.cb(8, f"w:mpc:{ch.id}")  # too fresh: not proven yet, but no "connection" error either
        self.assertEqual((await self.store.get_wallet(w.id)).status, "unverified")
        self.assertIn("account_txs", backup.calls, "the second provider must actually be called")
        self.assertNotIn("اتصال به بلاکچین", self.api.last_text())
        self.clock.advance(FALLBACK_FINAL_AGE + 1)
        await self.cb(8, f"w:mpc:{ch.id}")
        w2 = await self.store.get_wallet(w.id)
        self.assertEqual((w2.status, w2.method), ("verified", "micro_payment"))
        self.assertIn(t.hash_hex, self.api.last_text())

    async def test_payment_in_time_verifies_even_if_checked_after_the_window(self):
        """An outage must not cost the user their proof: a payment made inside the window still counts later."""
        addr, w, ch = await self._setup()
        self.clock.advance(60)
        self._send(addr, ch.amount_nano)  # paid well inside the window
        self.clock.advance(self.s.micropay_ttl_seconds)  # the user could only check after the window
        await self.cb(8, f"w:mpc:{ch.id}")
        self.assertEqual((await self.store.get_wallet(w.id)).status, "verified")

    async def test_bot_reload_switches_micropay_to_the_new_pool(self):
        """Regression: after a provider reload the verifier kept the old, closed pool forever."""
        import inspect
        from tongrampayment import app
        src = inspect.getsource(app)
        self.assertIn("handlers.micropay.pool = new_pool", src)


class UxRedesignTests(Base):
    """v1.0.8 UX: onboarding gate, editable screens, pagination, confirmations, identity in history."""

    async def test_link_visitor_accepts_rules_then_names_at_payment_and_resumes(self):
        """v1.3.2: language, then rules; the name is asked only when the payment link is opened."""
        _, link = await self.make_receiver()
        await self.text(40, f"/start {link.code}")
        self.assertIn("Choose your language", self.api.last_text())  # step 0: language, link remembered
        await self.cb(40, "lg:set:fa")
        self.assertIn("قوانین و شرایط استفاده", self.api.last_text())
        self.assertNotIn("نام شما در ربات", self.api.last_text())
        await self.cb(40, "t:no")
        self.assertIn("پذیرفته نشد", self.api.last_text())
        await self.cb(40, "w:list")  # nothing works before accepting
        self.assertIn("قوانین و شرایط استفاده", self.api.last_text())
        await self.cb(40, "t:ok")
        self.assertIn("نام شما در ربات", self.api.last_text())  # the link needs a name: asked now
        await self.text(40, "Reza")
        self.assertIn("Shop", self.api.last_text())  # the recipient card of the link opened at the start
        self.assertIn("pay:go:", json.dumps(self.api.sent[-1][2]))
        u = await self.store.get_user(40)
        self.assertEqual((u.display_name, bool(u.terms_accepted_at)), ("Reza", True))

    async def test_no_name_needed_to_browse(self):
        await self.text(51, "/start")
        await self.cb(51, "lg:set:fa")
        self.assertIn("مدیریت درآمد، دارایی", " ".join(x[1] for x in self.api.sent[-3:]))
        await self.cb(51, "t:ok")
        await self.cb(51, "w:list")
        self.assertIn("کیف پول", self.api.last_text())
        self.assertIsNone((await self.store.get_user(51)).display_name)
        await self.cb(51, "l:new")
        self.assertIn("نام شما در ربات", self.api.last_text())

    async def test_buttons_edit_the_same_message(self):
        await self.onboard(41, "Mina")
        n_sent = len(self.api.sent)
        await self.bot.handle_update(self.upd("callback_query", {
            "id": "e1", "from": {"id": 41, "first_name": "x"}, "data": "w:list",
            "message": {"message_id": 77, "chat": {"id": 41, "type": "private"}}}))
        self.assertEqual(self.api.edited[-1][:2], (41, 77))
        self.assertEqual(len(self.api.sent), n_sent + 1)  # one screen, shown by editing message 77

    async def test_links_paginate_six_per_page(self):
        _, link = await self.make_receiver()
        w = (await self.store.list_wallets(2))[0]
        for _ in range(8):
            await self.cb(2, f"l:free:{w.id}")
        await self.cb(2, "l:list")
        mk = json.dumps(self.api.sent[-1][2])
        self.assertEqual(mk.count('"l:v:'), 6)
        self.assertIn('"l:list:1"', mk)
        await self.cb(2, "l:list:1")
        self.assertEqual(json.dumps(self.api.sent[-1][2]).count('"l:v:'), 3)

    async def test_link_disable_enable_and_confirmed_delete(self):
        _, link = await self.make_receiver()
        await self.cb(2, f"l:v:{link.id}")
        self.assertIn("1 TON", self.api.last_text())  # the link's amount is shown
        await self.cb(2, f"l:off:{link.id}")
        self.assertEqual((await self.store.get_link(link.id)).status, "disabled")
        await self.text(1, f"/start {link.code}")
        self.assertIn("فعال نیست", self.api.last_text())
        await self.cb(2, f"l:on:{link.id}")
        self.assertEqual((await self.store.get_link(link.id)).status, "active")
        await self.cb(2, f"l:del:{link.id}")
        self.assertIn("حذف لینک؟", self.api.last_text())
        self.assertEqual((await self.store.get_link(link.id)).status, "active", "nothing deleted before confirming")
        await self.cb(2, f"l:delok:{link.id}")
        self.assertEqual((await self.store.get_link(link.id)).status, "deleted")
        self.assertNotIn(link.id, [x.id for x in await self.store.list_links(2)])
        await self.cb(2, f"l:on:{link.id}")  # a deleted link cannot be re-enabled
        self.assertEqual((await self.store.get_link(link.id)).status, "deleted")

    async def test_wallet_delete_needs_confirmation(self):
        await self.onboard(42, "Sara")
        await self.cb(42, "w:add")
        await self.text(42, rand_addr("w42").friendly(bounceable=False))
        w = (await self.store.list_wallets(42))[0]
        await self.cb(42, f"w:del:{w.id}")
        self.assertEqual(len(await self.store.list_wallets(42)), 1)
        await self.cb(42, f"w:delok:{w.id}")
        self.assertEqual(await self.store.list_wallets(42), [])

    async def test_help_is_command_only_and_within_limit(self):
        await self.text(43, "/help")
        body = self.api.last_text()
        self.assertIn("مدیریت درآمد", body)
        self.assertIn("<blockquote expandable>", body)
        self.assertIn("Ton Gram Payment", body)
        self.assertLess(len(body.encode("utf-16-le")) // 2, 4096)
        self.assertNotIn("m:help", json.dumps([m for _, _, m in self.api.sent]))

    async def test_required_channel_blocks_until_member(self):
        _, link = await self.make_receiver()
        await self.store.set_setting("required_channel", {"chat": "@chan", "title": "News", "enabled": True,
                                                           "url": "https://t.me/chan"})
        self.bot.invalidate_settings()  # the setting was written directly, not through the panel
        await self.onboard(44, "کاربر44")
        # Payers and general bot navigation (wallets, opening a payment link) are never blocked.
        await self.text(44, "/wallets")
        self.assertNotIn("عضویت در کانال لازم است", self.api.last_text())
        await self.text(44, f"/start {link.code}")
        self.assertNotIn("عضویت در کانال لازم است", self.api.last_text())
        # Creating or managing payment links requires channel membership.
        await self.text(44, "/links")
        self.assertIn("عضویت در کانال لازم است", self.api.last_text())
        await self.cb(44, "l:new")
        self.assertIn("عضویت در کانال لازم است", self.api.last_text())
        self.api.members[("@chan", 44)] = "member"
        await self.cb(44, "c:chk")
        self.assertNotIn("عضویت در کانال لازم است", self.api.last_text())

    async def test_required_channel_setting_is_cached_and_cleared_by_the_panel(self):
        """v1.4.0: the setting is not read on every update; a change made in the panel applies at once."""
        await self.onboard(52, "Cache")
        reads = []
        real = self.store.get_setting

        async def counting(key):
            if key == "required_channel":
                reads.append(key)
            return await real(key)
        self.store.get_setting = counting
        for _ in range(5):
            await self.cb(52, "l:list")
        self.assertLessEqual(len(reads), 1)
        await self.store.set_setting("required_channel", {"chat": "@chan", "enabled": True})
        self.bot.invalidate_settings()
        await self.text(52, "/wallets")
        self.assertNotIn("عضویت در کانال لازم است", self.api.last_text())
        await self.text(52, "/links")
        self.assertIn("عضویت در کانال لازم است", self.api.last_text())

    async def test_required_channel_admin_exempt_and_disabled(self):
        await self.store.set_setting("required_channel", {"chat": "@chan", "enabled": False})
        self.bot.invalidate_settings()
        await self.onboard(45, "کاربر45")
        await self.text(45, "/links")
        self.assertNotIn("عضویت در کانال لازم است", self.api.last_text())
        # Admin remains exempt even when required_channel is enabled.
        await self.store.set_setting("required_channel", {"chat": "@chan", "enabled": True})
        self.bot.invalidate_settings()
        await self.onboard(999, "Admin")
        await self.text(999, "/links")
        self.assertNotIn("عضویت در کانال لازم است", self.api.last_text())

    async def test_profile_wallet_detected_then_self_pay(self):
        await self.onboard(46, "کاربر46")
        addr = "UQBSzBN6cnxDwDjn_IQXqgU8OJXUMcol9pxyL-yLkpKzYpKR"  # docs.ton.org example address
        self.api.chats[46] = {"id": 46, "type": "private", "ton_wallet_card": {"address": addr}}
        await self.cb(46, "w:add")
        self.assertIn("کیف پول پروفایل شما پیدا شد", self.api.last_text())
        await self.cb(46, "w:pf")
        mk = json.dumps(self.api.sent[-1][2] if not self.api.edited else self.api.edited[-1][3])
        self.assertIn("https://t.me/sendgrams?to=", mk)
        ws = await self.store.list_wallets(46)
        self.assertEqual(len(ws), 1)
        self.assertEqual(ws[0].status, "unverified")  # the profile card alone never verifies

    async def test_profile_wallet_missing_falls_back_to_manual(self):
        await self.onboard(47, "کاربر47")
        await self.cb(47, "w:add")
        st, _ = await self.store.get_user_state(47)
        self.assertEqual(st, "await_wallet_address")

    async def test_signin_and_status_commands_are_gone(self):
        """v1.3.2: /signin and /status were removed; the name changes from the profile page."""
        from tongrampayment.app import COMMANDS
        self.assertNotIn("signin", [c for c, _ in COMMANDS])
        self.assertNotIn("status", [c for c, _ in COMMANDS])
        await self.onboard(48, "Nima")
        await self.text(48, "/signin")
        self.assertIn("دستور ناشناخته", self.api.last_text())
        st, _ = await self.store.get_user_state(48)
        self.assertIsNone(st)
        await self.text(48, "/status TPABCDEFGHJK")
        self.assertIn("دستور ناشناخته", self.api.last_text())
        await self.cb(48, "u:name")
        self.assertEqual((await self.store.get_user_state(48))[0], "await_display_name")

    async def test_button_errors_are_popups_not_messages(self):
        """v1.3.2: a short error from a button press is answered as a popup; no new chat message."""
        await self.onboard(49, "Mina")
        n = len(self.api.sent)
        await self.cb(49, "w:v:987654")  # someone else's / unknown wallet
        self.assertTrue(self.api.alerts and "یافت نشد" in self.api.alerts[-1][0])
        self.assertEqual([x for x in self.api.sent[n:] if "یافت نشد" in x[1]], [])
        self.assertEqual(self.api.edited[-1][:2], (49, 1))  # the list is shown in the same message

    async def test_cancel_returns_to_main_menu_in_one_message(self):
        await self.onboard(50, "Sami")
        await self.cb(50, "w:add")
        n = len(self.api.sent)
        await self.text(50, "/cancel")
        self.assertEqual(len(self.api.sent), n + 1)
        self.assertIn("لغو شد", self.api.last_text())
        self.assertIn("w:list", json.dumps(self.api.sent[-1][2]))
        self.assertIsNone((await self.store.get_user_state(50))[0])

    async def _paid_payment(self, payer=1, recipient=2):
        _, link = await self.make_receiver(uid=recipient)
        await self.text(payer, f"/start {link.code}")
        await self.cb(payer, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == payer][-1]
        it.status, it.matched_tx_hash = "confirmed", "ab" * 32
        return it

    async def test_history_search_by_code_name_username_and_id(self):
        """v1.3.2: history search covers tracking code, the other side's name, @username and numeric ID."""
        it = await self._paid_payment()
        for q in (it.tracking_code, it.tracking_code.lower(), "Shop", "sho", "Payer1", "@payerone", "1"):
            who = 1 if q in ("Shop", "sho") else 2
            await self.store.upsert_user(1, "payerone", "Payer1", None)  # each update refreshes the username
            await self.cb(who, "pm:find")
            self.assertEqual((await self.store.get_user_state(who))[0], "await_pm_search")
            await self.text(who, q, username="payerone" if who == 1 else None)
            self.assertIn(f"pay:st:{it.tracking_code}", json.dumps(self.api.sent[-1][2]), q)
        await self.cb(2, "pm:find")
        await self.text(2, "nobody-like-this")
        self.assertIn("پیدا نشد", self.api.last_text())
        self.assertNotIn("pay:st:", json.dumps(self.api.sent[-1][2]))

    async def test_history_search_never_shows_other_peoples_payments(self):
        it = await self._paid_payment()
        await self.onboard(70, "Stranger")
        for q in (it.tracking_code, "Shop", "Payer1", "2", "1"):
            await self.cb(70, "pm:find")
            await self.text(70, q)
            # the query itself is echoed in the header; no result button and no "found" line may appear
            self.assertNotIn("pay:st:", json.dumps(self.api.sent[-1][2]), q)
            self.assertIn("پیدا نشد", self.api.last_text(), q)
        self.assertEqual(await self.store.search_user_payments(70, "%"), [])

    async def test_paid_receipt_has_explorer_button(self):
        it = await self._paid_payment()
        await self.cb(1, f"pay:st:{it.tracking_code}")
        mk = json.dumps(self.api.sent[-1][2])
        self.assertIn("tonviewer.com/transaction/" + "ab" * 32, mk)
        self.assertIn('"url"', mk)
        notifier = Notifier(self.api, self.store, self.s, clock=self.clock)
        n0 = len(self.api.sent)
        await notifier.deliver(Notification(1, it.id, 1, "payer_receipt"))
        self.assertIn("pay:dt:" + it.tracking_code, json.dumps(self.api.sent[n0][2]))  # v1.6.0: «Details»
        await self.cb(1, "pay:dt:" + it.tracking_code)
        mk2 = json.dumps(self.api.sent[-1][2])
        self.assertIn("tonviewer.com/transaction/" + "ab" * 32, mk2)
        self.assertIn("app.tonkeeper.com/dapp/https%3A%2F%2Ftonviewer.com%2Ftransaction%2F" + "ab" * 32, mk2)

    async def test_amounts_below_point_one_are_refused(self):
        """v1.3.2: no link or payment below 0.1 of its currency (0.01 and smaller are not possible)."""
        await self.onboard(2, "Shop")
        addr = rand_addr("recv-min")
        await self.store.add_wallet(2, addr.raw, addr.friendly(bounceable=False), label=None, status="verified",
                                    method="sign_data", public_key_hex="00" * 32)
        w = (await self.store.list_wallets(2))[0]
        for code in ("TON", "USDT_TON"):
            await self.cb(2, f"l:a:{w.id}:{code}")
            await self.text(2, "0.01")
            self.assertEqual(await self.store.list_links(2), [], code)
            await self.text(2, "0.09")
            self.assertEqual(await self.store.list_links(2), [], code)
        await self.cb(2, f"l:a:{w.id}:TON")
        await self.text(2, "0.1")
        links = await self.store.list_links(2)
        self.assertEqual([x.fixed_amount_nano for x in links], [10 ** 8])
        for code in ("TON", "USDT_TON", "TRX", "USDT_TRON"):
            self.assertEqual(self.engine.amount_limits(code)[0], get_asset(code).unit // 10, code)

    async def test_factory_reset_is_removed(self):
        """v1.3.2: the panel has no "wipe all data" action; a forged callback deletes nothing."""
        _, link = await self.make_receiver()
        await self.text(999, "/admin")
        self.assertNotIn("ad:rst", json.dumps(self.api.sent[-1][2]))
        await self.cb(999, "ad:rst")
        await self.cb(999, "ad:rst2")
        self.assertIsNotNone(await self.store.get_link_by_code(link.code))
        self.assertFalse(hasattr(self.store, "reset_all_data"))

    async def test_checkout_has_money_link_with_exact_amount(self):
        _, link = await self.make_receiver()
        self.api.widget_error = TelegramError("sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED")
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        mk = json.dumps(self.api.sent[-1][2])
        self.assertIn("https://t.me/sendgrams?to=", mk)
        self.assertIn("amount=1", mk)
        self.assertIn("آمادهٔ پرداخت", self.api.last_text())

    async def test_no_comment_payment_from_verified_wallet_is_attributed_to_payer(self):
        addr, link = await self.make_receiver()
        pw = rand_addr("verified-payer")
        await self.store.add_wallet(1, pw.raw, pw.friendly(bounceable=False), label=None, status="verified",
                                    method="micro_payment")
        await self.text(1, f"/start {link.code}")
        self.api.widget_error = TelegramError("sendWidget", 400, "Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][0]
        await self.store.save_cursor(Cursor(addr.raw, 0, None, min_utime=0))
        t = tx(account=addr.raw, utime=int(self.clock()), in_msg=msg(src=pw.raw, dst=addr.raw, value=TON, comment=None))
        self.chain.add(t)
        await self.engine.scan_account(addr.raw)
        it2 = await self.store.get_intent(it.id)
        self.assertEqual((it2.status, it2.payer_identity), (S.CONFIRMED.value, "wallet_verified"))
        self.assertEqual(it2.matched_tx_hash, t.hash_hex)
        await self.cb(2, "pm:list")
        self.assertIn("Payer1", self.api.last_text())  # recipient sees the payer's chosen name

    async def test_no_comment_exact_amount_from_unknown_wallet_goes_to_manual_review(self):
        addr, link = await self.make_receiver()
        self.engine.s = replace(self.engine.s, allow_comment_only_confirmation=True)
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        await self.store.save_cursor(Cursor(addr.raw, 0, None, min_utime=0))
        self.chain.add(tx(account=addr.raw, utime=int(self.clock()),
                          in_msg=msg(src=rand_addr("stranger").raw, dst=addr.raw, value=TON, comment=None)))
        await self.engine.scan_account(addr.raw)
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][0]
        # P0 security (B-01): a transfer without the tracking code from an unverified wallet NEVER auto-confirms.
        x = await self.store.get_intent(it.id)
        self.assertEqual(x.status, S.MANUAL_REVIEW.value)
        self.assertIsNotNone(x.matched_tx_hash)
        self.assertFalse(any(y.status == S.ANONYMOUS.value for y in self.store.intents.values()))

    async def test_recipient_sees_known_payer_when_comment_is_a_name(self):
        """v1.4.1/P0: Comment held the payer's name; goes to manual review (never auto-confirmed) while keeping payer identity."""
        addr, link = await self.make_receiver()
        self.engine.s = replace(self.engine.s, allow_comment_only_confirmation=True)
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        await self.store.save_cursor(Cursor(addr.raw, 0, None, min_utime=0))
        self.chain.add(tx(account=addr.raw, utime=int(self.clock()),
                          in_msg=msg(src=rand_addr("tgw").raw, dst=addr.raw, value=TON, comment="AriaSamadi")))
        await self.engine.scan_account(addr.raw)
        n0 = len(self.api.sent)
        await Notifier(self.api, self.store, self.s, clock=self.clock).run_once()
        to_recv = [t for c, t, _ in self.api.sent[n0:] if c == 2]
        self.assertEqual(len(to_recv), 1)
        msg2 = to_recv[0]
        self.assertNotIn("ناشناس", msg2)
        self.assertFalse(msg2.startswith("✅"))               # P0 (B-01): held for manual review, not auto-confirmed
        self.assertNotIn("Telegram ID", msg2)            # privacy-first: never leak numeric Telegram ID to counterparty
        self.assertIn("Payer1", msg2)                    # name in the bot
        self.assertTrue(any(c == 1 for c, _, _ in self.api.sent[n0:]))  # payer is told too

    async def test_details_button_sends_full_payment_with_explorer_and_tonkeeper(self):
        """v1.6.0: «Details» under the short message opens a NEW message with everything and both links."""
        addr, link = await self.make_receiver()
        self.engine.s = replace(self.engine.s, allow_comment_only_confirmation=True)  # v1.6.0 default
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        await self.store.save_cursor(Cursor(addr.raw, 0, None, min_utime=0))
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        t = tx(account=addr.raw, utime=int(self.clock()), in_msg=msg(src=rand_addr("dt").raw, dst=addr.raw, value=TON,
                                                                        comment=it.comment))
        self.chain.add(t)
        await self.engine.scan_account(addr.raw)
        n0 = len(self.api.sent)
        await self.cb(2, f"pay:dt:{it.tracking_code}")
        self.assertEqual(len(self.api.sent), n0 + 1)                 # a new message, not an edit
        body, mk = self.api.sent[-1][1], json.dumps(self.api.sent[-1][2])
        self.assertIn(t.hash_hex, body)
        self.assertIn("tonviewer.com/transaction/" + t.hash_hex, mk)
        self.assertIn("app.tonkeeper.com/dapp/https%3A%2F%2Ftonviewer.com%2Ftransaction%2F" + t.hash_hex, mk)
        await self.cb(3, f"pay:dt:{it.tracking_code}")               # a stranger cannot read it
        self.assertEqual(len(self.api.sent), n0 + 1)


class WebhookTests(unittest.IsolatedAsyncioTestCase):
    async def test_secret_and_failure_codes(self):
        class H:
            def __init__(self):
                self.n = 0
                self.fail = False

            async def handle_update(self, u):
                self.n += 1
                if self.fail:
                    raise RuntimeError("db down")

        h = H()
        app = make_webhook_app(h, "S" * 32, "/hook")
        route = [r for r in app.router.routes() if r.method == "POST"][0]
        handler = route.handler

        class Req:  # minimal stand-in for aiohttp.web.Request (headers + read)
            def __init__(self, headers, body):
                self.headers = headers
                self._body = body

            async def read(self):
                return self._body

        async def call(headers, body: bytes):
            return await handler(Req(headers, body))

        self.assertEqual((await call({}, b"{}")).status, 401)
        self.assertEqual((await call({"X-Telegram-Bot-Api-Secret-Token": "wrong"}, b"{}")).status, 401)
        ok = {"X-Telegram-Bot-Api-Secret-Token": "S" * 32}
        self.assertEqual((await call(ok, b"not json")).status, 400)
        self.assertEqual((await call(ok, b'{"update_id": 1}')).status, 200)
        h.fail = True
        self.assertEqual((await call(ok, b'{"update_id": 2}')).status, 500)


class OneMessagePerPaymentTests(Base):
    """v1.5.0: each side gets exactly one clear message per payment outcome."""

    async def _order(self):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        return [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]

    async def test_several_queued_notifications_give_one_message_per_side(self):
        it = await self._order()
        it.status = "confirmed"
        await self.store.add_notifications(it.id, [("payer_receipt", 1), ("recipient_receipt", 2),
                                                   ("payer_notice", 1), ("recipient_notice", 2)])
        n0 = len(self.api.sent)
        with self.assertLogs("tongrampayment.services.notifier", level="INFO") as logs:
            await Notifier(self.api, self.store, self.s, clock=self.clock).run_once()
        sent = [(c, x) for c, x, _ in self.api.sent[n0:]]
        self.assertEqual(sorted(c for c, _ in sent), [1, 2])
        self.assertTrue(all(x.startswith("✅") for _, x in sent))
        self.assertTrue(any("notification sent" in r for r in logs.output))
        self.assertTrue(any("notification skipped" in r for r in logs.output))

    async def test_intermediate_state_sends_no_chat_message(self):
        it = await self._order()
        it.status = "pending_verification"
        await self.store.add_notifications(it.id, [("payer_notice", 1)])
        n0 = len(self.api.sent)
        await Notifier(self.api, self.store, self.s, clock=self.clock).run_once()
        self.assertEqual(self.api.sent[n0:], [])

    async def test_anonymous_message_is_short_and_says_not_a_receipt(self):
        from tongrampayment.bot import texts as TT
        it = await self._order()
        x = replace(it, status="anonymous", received_nano=TON, sender_address_raw=rand_addr("third").raw,
                    payer_user_id=None, payer_name_snapshot=None, payer_identity="anonymous")
        body = TT.payment_message(x, for_recipient=True, payer=None)
        self.assertTrue(body.startswith("📥"))
        self.assertIn("به هیچ سفارشی وصل نیست", body)
        self.assertIn("رسید پرداخت نیست", body)
        self.assertIn("فرستنده معلوم نیست", body)
        self.assertIn("از لینک پرداخت ربات انجام نشده", body)
        self.assertNotIn("Telegram ID", body)

    async def test_direct_transfer_message_names_known_sender_in_every_language(self):
        """v2.0.0: both sides are bot users and the sender's wallet is verified: say who sent it and that it was not
        made through a payment link, in all four languages; unknown senders keep the anonymous wording."""
        from tongrampayment.bot import texts as TT
        from tongrampayment.i18n import LANGS, set_lang
        it = await self._order()
        sender = rand_addr("known-sender").raw
        known = replace(it, status="anonymous", received_nano=3 * TON, sender_address_raw=sender, payer_user_id=1,
                        payer_name_snapshot="Aria", payer_identity="wallet_verified")
        unknown = replace(known, payer_user_id=None, payer_name_snapshot=None, payer_identity="anonymous")
        expect = {"fa": ("کاربر <b>Aria</b>", "فرستنده معلوم نیست"), "en": ("User <b>Aria</b>", "the sender is unknown"),
                  "ru": ("Пользователь <b>Aria</b>", "отправитель неизвестен"),
                  "ar": ("المستخدم <b>Aria</b>", "المرسل غير معروف")}
        friendly_sender = TT.friendly(sender, bounceable=False)
        for lang in LANGS:
            set_lang(lang)
            try:
                k_body = TT.payment_message(known, for_recipient=True, payer=None)
                u_body = TT.payment_message(unknown, for_recipient=True, payer=None)
            finally:
                set_lang(None)
            self.assertIn(expect[lang][0], k_body, lang)
            self.assertIn(friendly_sender, k_body, lang)
            self.assertIn("3", k_body, lang)
            self.assertNotIn(expect[lang][1], k_body, lang)
            self.assertIn(expect[lang][1], u_body, lang)
            self.assertIn(friendly_sender, u_body, lang)


class PaymentLinkEntryTests(Base):
    """v1.5.1: a payer who opens a payment link always reaches that payment, also as a brand-new user."""

    def _reached_payment(self):
        return any("pay:go:" in json.dumps(m) for _, _, m in self.api.sent[-3:])

    async def test_brand_new_payer_reaches_the_payment(self):
        _, link = await self.make_receiver()
        await self.text(71, f"/start {link.code}")
        await self.cb(71, "lg:set:fa")
        await self.cb(71, "t:ok")
        await self.text(71, "Aria")
        self.assertTrue(self._reached_payment(), self.api.sent[-1][1])

    async def test_plain_start_after_link_still_reaches_the_payment(self):
        _, link = await self.make_receiver()
        await self.text(72, f"/start {link.code}")
        await self.cb(72, "lg:set:en")
        await self.cb(72, "t:ok")
        await self.text(72, "/start")  # e.g. the menu button instead of answering the name prompt
        await self.text(72, "Bob")
        self.assertTrue(self._reached_payment(), self.api.sent[-1][1])

    async def test_onboarded_payer_with_name_goes_straight_to_payment(self):
        _, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")  # user 1 is onboarded and named in Base
        self.assertTrue(self._reached_payment(), self.api.sent[-1][1])

    async def test_pending_link_is_cleared_after_reaching_payment(self):
        _, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.text(1, "/start")
        self.assertNotIn("pay:go:", json.dumps(self.api.sent[-1][2]))

    async def test_inactive_link_tells_the_payer(self):
        _, link = await self.make_receiver()
        await self.store.set_link_status(link.id, None, "disabled")
        await self.text(73, f"/start {link.code}")
        await self.cb(73, "lg:set:fa")
        await self.cb(73, "t:ok")
        self.assertIn("معتبر یا فعال نیست", self.api.sent[-1][1])


class StaleLinkTests(Base):
    """v1.5.2: a payment link that does not exist (e.g. from before a database reset) never lands on a bare menu."""

    OLD = "PAY_Ab3dEfGhIjKlMnOpQrStUvWx"  # well-formed, but not in this database

    def _last(self):
        return self.api.sent[-1][1]

    async def test_old_link_for_new_user_says_invalid(self):
        await self.text(81, f"/start {self.OLD}")
        self.assertIn("معتبر یا فعال نیست", self._last())
        self.assertNotIn("منوی اصلی</b>", self._last())

    async def test_old_link_for_onboarded_user_says_invalid(self):
        await self.text(1, f"/start {self.OLD}")
        self.assertIn("معتبر یا فعال نیست", self._last())

    async def test_cut_link_says_invalid(self):
        await self.text(1, "/start PAY_Ab3d")
        self.assertIn("معتبر یا فعال نیست", self._last())

    async def test_old_remembered_link_then_plain_start_says_invalid_not_menu(self):
        _, link = await self.make_receiver()
        await self.store.set_pending_link(1, link.code)
        await self.store.set_link_status(link.id, None, "disabled")
        await self.text(1, "/start")
        self.assertIn("معتبر یا فعال نیست", self._last())

    async def test_plain_start_without_link_shows_menu(self):
        await self.text(1, "/start")
        self.assertIn("گزارش امروز", self._last())  # v1.8.0: the main menu with its small report

    async def test_start_is_logged_with_what_arrived(self):
        with self.assertLogs("tongrampayment.bot.handlers", level="INFO") as logs:
            await self.text(1, f"/start {self.OLD}")
        self.assertTrue(any("start received" in r for r in logs.output))
        self.assertTrue(any("payment link not found" in r for r in logs.output))


class TonkeeperLinkTests(Base):
    """v1.7.0: Tonkeeper links are well formed (non-bounceable address, URL-encoded values)."""

    async def test_transfer_link_is_encoded_and_non_bounceable(self):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        links = self.engine.external_links(it)
        self.assertTrue(links["tonkeeper"].startswith("https://app.tonkeeper.com/transfer/UQ"), links["tonkeeper"])
        self.assertIn(f"amount={it.amount_nano}", links["tonkeeper"])
        self.assertIn(f"text={it.comment}", links["tonkeeper"])
        self.assertNotIn(" ", links["tonkeeper"])


class ClearStatusMessageTests(Base):
    """v1.8.0: every status reads plainly: no internal reason codes, no "identity unknown" next to a known name."""

    async def test_expired_order_is_plain_and_has_no_internal_text(self):
        from tongrampayment.bot import texts as TT
        _, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        it.status, it.status_reason = "expired", "expired: no matching transfer found on-chain after deadline"
        for body in (TT.receipt(it, for_recipient=True, explorer_tx_url="https://e/{hash}", payer=None),
                     TT.payment_message(it, for_recipient=True, payer=None)):
            self.assertIn("لغو شد", body)
            self.assertNotIn("no matching transfer", body)
            self.assertNotIn("هنوز مشخص نیست", body)
            self.assertNotIn("رسید پرداخت موفق نیست", body)
        await self.cb(2, f"pay:st:{it.tracking_code}")
        self.assertTrue(self.api.last_text().startswith("⌛"))


class NameRulesTests(Base):
    """One unique name per user, changeable once every 3 days."""

    async def test_duplicate_name_is_refused(self):
        await self.onboard(90, "Aria")
        await self.onboard(91, "aria ")  # same name, other case / spaces
        self.assertIsNone((await self.store.get_user(91)).display_name)
        self.assertIn("کاربر دیگری", self.api.last_text())
        await self.text(91, "Aria2")
        self.assertEqual((await self.store.get_user(91)).display_name, "Aria2")

    async def test_change_once_every_3_days(self):
        await self.onboard(92, "Nika")
        await self.cb(92, "u:name")
        await self.text(92, "Nika2")  # first change after the first name: allowed
        self.assertEqual((await self.store.get_user(92)).display_name, "Nika2")
        await self.cb(92, "u:name")
        self.assertIn("۳ روز", self.api.last_text())
        await self.text(92, "Nika3")
        self.assertEqual((await self.store.get_user(92)).display_name, "Nika2")
        self.clock.advance(3 * 86400 + 1)
        await self.cb(92, "u:name")
        await self.text(92, "Nika3")
        self.assertEqual((await self.store.get_user(92)).display_name, "Nika3")


class MenuHistoryLinkEditTests(Base):
    """v1.8.0: main menu report, three history records per page with a tools submenu, link amount editing."""

    async def test_main_menu_has_a_small_report(self):
        _, link = await self.make_receiver()
        await self.text(2, "/start")
        body = self.api.last_text()
        self.assertIn("گزارش امروز", body)
        self.assertIn("فعال: 1", body)

    async def test_history_three_per_page_and_tools_submenu(self):
        _, link = await self.make_receiver()
        for _ in range(4):
            it, _c = await self.engine.create_intent(await self.store.get_user(1), link, TON)
            await self.store.transition(it.id, S.EXPIRED.value, "test", "test")
        await self.cb(2, "pm:list")
        mk = json.dumps(self.api.sent[-1][2])
        self.assertEqual(mk.count('"pay:st:'), 3)
        self.assertIn("pm:list:1", mk)
        self.assertIn("pm:tools", mk)
        self.assertNotIn("pm:find", mk)  # tools live in one submenu, the list stays uncluttered
        await self.cb(2, "pm:tools")
        mk2 = json.dumps(self.api.sent[-1][2])
        for d in ("pm:find", "rp:menu", "hc:menu"):
            self.assertIn(d, mk2)

    async def test_edit_link_amount(self):
        _, link = await self.make_receiver()
        await self.cb(2, f"l:v:{link.id}")
        self.assertIn(f"l:ed:{link.id}", json.dumps(self.api.sent[-1][2]))
        await self.cb(2, f"l:ed:{link.id}")
        await self.text(2, "2.5")
        self.assertEqual((await self.store.get_link(link.id)).fixed_amount_nano, 2_500_000_000)
        await self.cb(2, f"l:ed:{link.id}")
        await self.text(2, "$7")
        x = await self.store.get_link(link.id)
        self.assertEqual((x.fixed_amount_nano, x.usd_price_cents), (None, 700))
        await self.cb(3, f"l:ed:{link.id}")  # someone else's link
        self.assertEqual((await self.store.get_user_state(3))[0], None)


class PerfAndLocalizationTests(Base):
    async def test_required_channel_member_is_cached(self):
        await self.store.set_setting("required_channel", {"chat": "@chan", "title": "News", "enabled": True})
        self.bot.invalidate_settings()
        self.api.members[("@chan", 44)] = "member"
        calls = 0
        orig = self.api.get_chat_member

        async def counting(chat_id, user_id):
            nonlocal calls
            calls += 1
            return await orig(chat_id, user_id)

        self.api.get_chat_member = counting
        await self.onboard(44, "Member44")
        for _ in range(4):
            await self.cb(44, "l:list")
        self.assertEqual(calls, 1)
        self.bot.invalidate_settings()
        await self.cb(44, "l:list")
        self.assertEqual(calls, 2)

    async def test_checkout_widget_matches_user_language(self):
        _, link = await self.make_receiver()
        await self.store.set_language(1, "en")
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        self.assertIn("Pay with Telegram Wallet", self.api.widgets[-1]["html"])
        self.assertIn('dir="ltr"', self.api.widgets[-1]["html"])

    async def test_balance_service_uses_admin_stored_keys(self):
        from tongrampayment.services.balances import make_balance_service_from_store
        from tongrampayment.ton.providers import registry
        from tongrampayment.tron import trongrid

        await registry.add_provider(self.store, self.box, name="tc", kind="toncenter_v3",
                                    base_url="https://tc.example", api_key="secret_tc_token_1234",
                                    role="primary", priority=1, rps=5.0)
        await trongrid.save_trongrid_key(self.store, self.box, "secret_tg_token_5678", actor=999)
        bs = await make_balance_service_from_store(self.s, self.store, self.box)
        try:
            self.assertEqual(bs._tc, "https://tc.example")
            self.assertEqual(bs._tc_h.get("X-API-Key"), "secret_tc_token_1234")
            self.assertEqual(bs._tg_h.get("TRON-PRO-API-KEY"), "secret_tg_token_5678")
        finally:
            await bs.aclose()

