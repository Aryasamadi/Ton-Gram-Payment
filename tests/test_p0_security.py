"""Regression tests for Phase P0 critical security, financial integrity, and operational fixes.

Covers:
- D-01: TONUSDT / TON-USDT tickers and price oracle sanity bounds
- B-01: No auto-confirmation without tracking code (COMMENT_MISMATCH -> MANUAL_REVIEW)
- B-02: Strict self-transfer (destination == address) in TON & TRON micro-payment proofs
- B-03: Promo code slot refund on unpaid intent expiry/cancel
- B-04: Atomic max_uses link capacity enforcement under concurrency
- B-05: TRON batch TRC-20 transaction crediting two distinct monitored recipients
- A-01: HMAC-signed /q/ quick-pay payloads rejecting unsigned sequential wallet_id probes
- A-02: Webhook SSRF IPv4-mapped IPv6, non-443 port rejection, and DNS-pinned URL rewrite
- A-03: Fail-closed webhook delivery when webhook_secret_enc decryption fails
- C-02: Renewed VIP memberships protected from old expired row removal & transient Telegram error retry
- C-05: Admin list_users("all") and list_tickets("all") returning all statuses
"""
from __future__ import annotations

import asyncio
import base64
import secrets
import unittest
from decimal import Decimal

import httpx

from tests.fakes import FakeChain, msg, rand_addr, settings, tx
from tests.tron_fakes import FakeTron, tron_addr, txid as make_txid
from tongrampayment.assets import USDT_TRON_CONTRACT, USDT_TRON_CONTRACT_HEX
from tongrampayment.payments.decisions import decide
from tongrampayment.payments.engine import PaymentEngine, PaymentError
from tongrampayment.payments.states import PaymentStatus as S
from tongrampayment.payments.verifier import Outcome, Verdict
from tongrampayment.security.crypto import SecretBox
from tongrampayment.security.quickpay import sign_quick_payload, verify_quick_payload
from tongrampayment.services.micropay import find_proof, find_tron_proof
from tongrampayment.services.prices import MARKET_COINS, PriceService, _BINANCE_SYMBOLS, _OKX_INSTS
from tongrampayment.services.webhooks import (
    WebhookDispatcher,
    WebhookUrlError,
    _is_forbidden_ip,
    _pin_url_to_ip,
    validate_webhook_url,
    webhook_secret_context,
)
from tongrampayment.store.memory import MemoryStore
from tongrampayment.store.models import PaymentLink
from tongrampayment.telegram.client import TelegramError
from tongrampayment.ton.providers.base import ProviderHandle, ProviderPool
from tongrampayment.tron.address import base58_to_hex
from tongrampayment.tron.transfers import TRANSFER_TOPIC, TronTransfer
from tongrampayment.worker import Worker


def _box(key_id: str = "k1") -> SecretBox:
    key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    return SecretBox(key, key_id)


def _pool(chain: FakeChain | None = None) -> ProviderPool:
    return ProviderPool([ProviderHandle(chain or FakeChain())])


class _BatchFakeTron(FakeTron):
    """FakeTron extension that supports a single batch TRC-20 tx paying multiple recipients."""

    def add_batch_usdt(self, frm: str, transfers: list[tuple[str, int]], ts: int) -> str:
        tid = make_txid("batch")
        body = {
            "txID": tid,
            "ret": [{"contractRet": "SUCCESS"}],
            "raw_data": {"contract": [{
                "type": "TriggerSmartContract",
                "parameter": {"value": {
                    "owner_address": base58_to_hex(frm),
                    "contract_address": USDT_TRON_CONTRACT_HEX,
                    "data": "a9059cbb" + "00" * 64,
                }},
            }]},
        }
        logs = [
            {
                "address": USDT_TRON_CONTRACT_HEX[2:],
                "topics": [TRANSFER_TOPIC, "0" * 24 + base58_to_hex(frm)[2:], "0" * 24 + base58_to_hex(to)[2:]],
                "data": format(amt, "064x"),
            }
            for to, amt in transfers
        ]
        info = {"receipt": {"result": "SUCCESS"}, "log": logs}
        self.block += 1
        info.update({"id": tid, "blockNumber": self.block, "blockTimeStamp": ts * 1000})
        self.records[tid] = {
            "body": body, "info": info, "ts": ts, "kind": "usdt",
            "from": frm, "to_set": {to for to, _ in transfers}, "contract": USDT_TRON_CONTRACT,
        }
        return tid

    async def list_usdt(self, address: str, since_ms: int, direction: str = "to", max_pages: int = 5):
        self._chk("list_usdt")
        out = []
        for t, r in self.records.items():
            if r["kind"] != "usdt" or r["contract"] != USDT_TRON_CONTRACT or r["ts"] * 1000 < since_ms:
                continue
            if direction == "to":
                if "to_set" in r and address in r["to_set"]:
                    out.append((t, r["ts"]))
                elif r.get("to") == address:
                    out.append((t, r["ts"]))
            elif r.get("from") == address:
                out.append((t, r["ts"]))
        return out, True


class P0SecurityRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_d01_ton_tickers_and_oracle_sanity_bounds(self) -> None:
        self.assertEqual(_BINANCE_SYMBOLS["TON"], "TONUSDT")
        self.assertEqual(_OKX_INSTS["TON"], "TON-USDT")
        ton_meta = next(r for r in MARKET_COINS if r[0] == "TON")
        self.assertEqual((ton_meta[2], ton_meta[3]), ("TONUSDT", "TON-USDT"))

        # Even if a rogue/renamed exchange returns $0.002 for TON, sanity bounds reject it
        # and fall back to a valid source instead of poisoning self._cache["TON"].
        def _handler(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "coingecko.com" in u:
                return httpx.Response(200, json={"the-open-network": {"usd": 0.002}})
            if "tonapi.io" in u:
                return httpx.Response(200, json={"rates": {"TON": {"prices": {"USD": 3.45}}}})
            return httpx.Response(404)

        ps = PriceService(client=httpx.AsyncClient(transport=httpx.MockTransport(_handler)))
        try:
            rate = await ps.usd_rate("TON")
            self.assertEqual(rate, Decimal("3.45"))
        finally:
            await ps.aclose()

    def test_b01_comment_mismatch_never_auto_confirms(self) -> None:
        d = decide(
            "created", False,
            Verdict(Outcome.COMMENT_MISMATCH, "no comment", 10**9, "0:" + "a" * 64),
            attested=False, allow_comment_only=True, tx_present=True, bind_review_tx=True,
        )
        self.assertEqual(d.new_status, S.MANUAL_REVIEW)
        self.assertEqual(d.match_status, "mismatch")

    def test_b02_micropay_rejects_exchange_withdrawal_to_other_destination(self) -> None:
        hot_wallet = rand_addr("exchange_hot").raw
        attacker_wallet = rand_addr("attacker").raw
        amt = 100_005_000
        now = 1_700_000_000.0

        # TON: external-in tx from exchange hot wallet sending to attacker_wallet (NOT self-transfer) -> MUST BE REJECTED
        withdrawal_tx = tx(
            account=hot_wallet, lt=10, utime=int(now) + 5,
            in_msg=msg(src=None, dst=hot_wallet, value=0, external=True),
            out_msgs=(msg(src=hot_wallet, dst=attacker_wallet, value=amt),),
        )
        self.assertIsNone(find_proof([withdrawal_tx], address_raw=hot_wallet, amount_nano=amt, not_before=now))

        # TON: genuine self-transfer hot_wallet -> hot_wallet -> ACCEPTED
        self_tx = tx(
            account=hot_wallet, lt=11, utime=int(now) + 6,
            in_msg=msg(src=None, dst=hot_wallet, value=0, external=True),
            out_msgs=(msg(src=hot_wallet, dst=hot_wallet, value=amt),),
        )
        self.assertIsNotNone(find_proof([self_tx], address_raw=hot_wallet, amount_nano=amt, not_before=now))

        # TRON: withdrawal from hot wallet to attacker -> MUST BE REJECTED; self-transfer -> ACCEPTED
        t_hot = tron_addr("tron_hot")
        t_att = tron_addr("tron_att")
        tron_w = TronTransfer("a" * 64, "USDT_TRON", t_hot, t_att, 100_005, t_hot, True, 100, int(now) + 5)
        self.assertIsNone(find_tron_proof([tron_w], address=t_hot, amount=100_005, not_before=now))
        tron_self = TronTransfer("b" * 64, "USDT_TRON", t_hot, t_hot, 100_005, t_hot, True, 101, int(now) + 6)
        self.assertIsNotNone(find_tron_proof([tron_self], address=t_hot, amount=100_005, not_before=now))

    async def test_b03_promo_slot_refunded_on_expiry_and_cancel(self) -> None:
        now = [1_700_000_000.0]
        store = MemoryStore(clock=lambda: now[0])
        await store.upsert_user(10, "merch", "Merch", None)
        addr = rand_addr("promo_r")
        w = await store.add_wallet(10, addr.raw, addr.friendly(bounceable=False),
                                   label=None, status="verified", method="micro_payment")
        lk = await store.create_link(PaymentLink(0, "PAYPROMO1234", 10, w.id, w.address_raw,
                                                 "Item", 10_000_000_000, asset="TON"))
        await store.create_promo_code(10, "ONCE", 20, max_uses=1)
        eng = PaymentEngine(store, _pool(), settings(), clock=lambda: now[0])

        it = await eng.create_guest_intent(lk, 10_000_000_000, promo_code="ONCE")
        p1 = await store.get_promo_code(10, "ONCE")
        assert p1 is not None
        self.assertEqual(p1.used_count, 1)

        # Unpaid intent expires -> promo slot is automatically released back to 0!
        await store.transition(it.id, S.EXPIRED.value, "expired", "worker")
        p2 = await store.get_promo_code(10, "ONCE")
        assert p2 is not None
        self.assertEqual(p2.used_count, 0)

        # A legitimate buyer can now use the promo code!
        it2 = await eng.create_guest_intent(lk, 10_000_000_000, promo_code="ONCE")
        self.assertEqual(it2.amount_nano, 8_000_000_000)

    async def test_b04_link_max_uses_atomic_under_concurrency(self) -> None:
        now = [1_700_000_000.0]
        store = MemoryStore(clock=lambda: now[0])
        await store.upsert_user(20, "vip_owner", "Owner", None)
        addr = rand_addr("vip_r")
        w = await store.add_wallet(20, addr.raw, addr.friendly(bounceable=False),
                                   label=None, status="verified", method="micro_payment")
        lk = await store.create_link(PaymentLink(0, "PAYVIPCAP123", 20, w.id, w.address_raw,
                                                 "2 Seats", 1_000_000_000, asset="TON", max_uses=2))
        eng = PaymentEngine(store, _pool(), settings(), clock=lambda: now[0])

        async def _try_guest(i: int) -> bool:
            try:
                await eng.create_guest_intent(lk, 1_000_000_000, payer_label=f"Guest{i}")
                return True
            except PaymentError:
                return False

        res = await asyncio.gather(*(_try_guest(i) for i in range(10)))
        self.assertEqual(sum(res), 2)

    async def test_b05_tron_batch_credits_both_monitored_recipients(self) -> None:
        now = [1_700_000_000.0]
        store = MemoryStore(clock=lambda: now[0])
        await store.upsert_user(1, "payer1", "Payer1", None)
        await store.upsert_user(2, "merchA", "MerchA", None)
        await store.upsert_user(3, "merchB", "MerchB", None)

        sender = tron_addr("batch_sender")
        rec_a = tron_addr("batch_rec_a")
        rec_b = tron_addr("batch_rec_b")
        await store.add_wallet(1, sender, sender, label=None, status="verified", method="micro_payment")
        wa = await store.add_wallet(2, rec_a, rec_a, label=None, status="verified", method="micro_payment")
        wb = await store.add_wallet(3, rec_b, rec_b, label=None, status="verified", method="micro_payment")

        la = await store.create_link(PaymentLink(0, "PAYTRONA1234", 2, wa.id, rec_a, "A", 5_000_000, asset="USDT_TRON"))
        lb = await store.create_link(PaymentLink(0, "PAYTRONB1234", 3, wb.id, rec_b, "B", 7_000_000, asset="USDT_TRON"))

        tron = _BatchFakeTron(clock=lambda: now[0])
        s = settings(allow_comment_only_confirmation=True)
        eng = PaymentEngine(store, _pool(), s, clock=lambda: now[0], tron=tron)

        u1 = await store.get_user(1)
        assert u1 is not None
        it_a, _ = await eng.create_intent(u1, la, 5_000_000)
        it_b, _ = await eng.create_intent(u1, lb, 7_000_000)

        tx_id = tron.add_batch_usdt(sender, [(rec_a, 5_000_000), (rec_b, 7_000_000)], ts=int(now[0]) + 10)
        now[0] += 30

        await eng.scan_account(rec_a)
        await eng.scan_account(rec_b)

        ra = await store.get_intent(it_a.id)
        rb = await store.get_intent(it_b.id)
        assert ra is not None and rb is not None
        self.assertEqual(ra.status, S.CONFIRMED.value)
        self.assertEqual(rb.status, S.CONFIRMED.value)
        self.assertEqual(ra.matched_tx_hash, tx_id)
        self.assertEqual(rb.matched_tx_hash, tx_id)

    def test_a01_quickpay_hmac_sign_and_verify(self) -> None:
        sec1 = "master-secret-1"
        sec2 = "master-secret-2"
        signed = sign_quick_payload("qi", 42, "TON", 5_000_000_000, sec1)
        self.assertLessEqual(len(signed), 64)
        self.assertEqual(verify_quick_payload(signed, sec1), ("qi", 42, "TON", 5_000_000_000))
        self.assertEqual(verify_quick_payload(signed, sec2, old_secrets=[sec1]), ("qi", 42, "TON", 5_000_000_000))
        self.assertIsNone(verify_quick_payload("qi_42_TON_5000000000", sec1))
        self.assertIsNone(verify_quick_payload(signed.replace("_42_", "_43_"), sec1))
        self.assertIsNone(verify_quick_payload(signed[:-1] + ("0" if signed[-1] != "0" else "1"), sec1))

    async def test_a02_a03_webhook_ssrf_and_fail_closed_decryption(self) -> None:
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "100.64.0.1", "::1", "::ffff:127.0.0.1", "::ffff:10.0.0.5"):
            self.assertTrue(_is_forbidden_ip(ip), ip)
        self.assertFalse(_is_forbidden_ip("93.184.216.34"))

        with self.assertRaises(WebhookUrlError):
            validate_webhook_url("https://shop.example.com:8443/hook")
        self.assertEqual(validate_webhook_url("https://shop.example.com/hook"), "https://shop.example.com/hook")
        self.assertEqual(
            _pin_url_to_ip("https://shop.example.com/hook?a=1", "93.184.216.34"),
            "https://93.184.216.34:443/hook?a=1",
        )

        store = MemoryStore()
        box1 = _box("k1")
        box2 = _box("k2")
        enc = box1.encrypt("whsec_supersecret", webhook_secret_context("PAYHOOK12345"))
        link = PaymentLink(
            1, "PAYHOOK12345", 10, 1, rand_addr("wh").raw, "Shop",
            webhook_url="https://shop.example.com/hook", webhook_secret_enc=enc,
        )
        sent_requests: list[httpx.Request] = []

        def _capture(req: httpx.Request) -> httpx.Response:
            sent_requests.append(req)
            return httpx.Response(200)

        disp = WebhookDispatcher(
            store, box2,
            client=httpx.AsyncClient(transport=httpx.MockTransport(_capture)),
            check_dns=False,
        )
        try:
            ok, msg_err = await disp.send_test(link)
            self.assertFalse(ok)
            self.assertIn("decryption", msg_err.lower())
            self.assertEqual(sent_requests, [])
        finally:
            await disp.aclose()

    async def test_c02_renewed_vip_not_kicked_and_transient_error_retried(self) -> None:
        import time
        now = time.time()
        store = MemoryStore(clock=lambda: now)
        await store.add_vip_membership("intent-old", 1, -1001234, 50, now - 10)
        await store.add_vip_membership("intent-new", 1, -1001234, 50, now + 86400)
        m51 = await store.add_vip_membership("intent-51", 1, -1001234, 51, now - 10)
        assert m51 is not None

        due = await store.due_vip_removals(now)
        self.assertEqual([m.user_id for m in due], [51])

        class _FlakyApi:
            def __init__(self) -> None:
                self.calls = 0

            async def ban_chat_member(self, chat_id: int, user_id: int) -> None:
                self.calls += 1
                if self.calls == 1:
                    raise TelegramError("banChatMember", 502, "Bad Gateway")

            async def unban_chat_member(self, chat_id: int, user_id: int, *, only_if_banned: bool = True) -> None:
                return None

            async def send_message(self, chat_id: int, text: str, **kwargs: object) -> dict[str, object]:
                return {}

        flaky = _FlakyApi()
        w = Worker(store, settings(), flaky, _box())  # type: ignore[arg-type]
        try:
            await w.vip_once()
            self.assertEqual([m.user_id for m in await store.due_vip_removals(time.time())], [51])
            await w.vip_once()
            self.assertEqual(await store.due_vip_removals(time.time()), [])
        finally:
            await w.prices.aclose()
            await w.webhooks.aclose()

    async def test_c05_admin_all_filters_return_rows(self) -> None:
        store = MemoryStore()
        await store.upsert_user(101, "a", "A", None)
        await store.upsert_user(102, "b", "B", None)
        await store.set_user_status(102, "blocked")
        users_all = await store.admin_list_users("all", 0, 10)
        self.assertEqual({u.telegram_id for u in users_all}, {101, 102})

        t1 = await store.open_ticket(101, "q1")
        t2 = await store.open_ticket(102, "q2")
        assert t1 is not None and t2 is not None
        await store.close_ticket(t2.id)
        tks_all = await store.list_tickets("all", 0, 10)
        self.assertEqual({t.id for t in tks_all}, {t1.id, t2.id})
