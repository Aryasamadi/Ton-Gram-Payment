"""Toncenter v3 USDT support with httpx.MockTransport: SIMULATED HTTP responses shaped like the documented
/api/v3/runGetMethod (stack items {"type": "slice", "value": <base64 BoC>}) and /api/v3 Transaction schemas."""
from __future__ import annotations

import json
import unittest

import httpx

from tests.fakes import rand_addr
from tongrampayment.assets import USDT_TON_MASTER_RAW
from tongrampayment.payments.jetton import OP_TRANSFER_NOTIFICATION, build_notification_body, jetton_view
from tongrampayment.ton.cell import CellBuilder, boc_from_base64, boc_to_base64
from tongrampayment.ton.providers.base import ProviderError
from tongrampayment.ton.providers.toncenter import ToncenterV3, parse_transaction

OWNER = rand_addr("owner")
JW = rand_addr("jetton-wallet")


def addr_slice(raw: str) -> str:
    wc, _, hx = raw.partition(":")
    b = CellBuilder().store_uint(2, 2).store_uint(0, 1).store_uint(int(wc) & 0xFF, 8).store_bytes(bytes.fromhex(hx))
    return boc_to_base64(b.end())


class JettonWalletLookupTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_wallet_address_request_and_decode(self):
        seen = {}

        def handler(req: httpx.Request) -> httpx.Response:
            seen["path"] = req.url.path
            seen["body"] = json.loads(req.content)
            return httpx.Response(200, json={"exit_code": 0, "stack": [{"type": "slice", "value": addr_slice(JW.raw)}]})

        tc = ToncenterV3("tc", "https://t.example", None, transport=httpx.MockTransport(handler))
        got = await tc.jetton_wallet_address(USDT_TON_MASTER_RAW, OWNER.raw)
        self.assertEqual(got, JW.raw)
        self.assertEqual(seen["path"], "/api/v3/runGetMethod")
        self.assertEqual((seen["body"]["address"], seen["body"]["method"]), (USDT_TON_MASTER_RAW, "get_wallet_address"))
        arg = seen["body"]["stack"][0]
        self.assertEqual(arg["type"], "slice")
        r = boc_from_base64(arg["value"]).reader()
        self.assertEqual(r.read_uint(2), 2)  # addr_std carrying the owner address
        await tc.aclose()

    async def test_bad_answers_fail_closed(self):
        for payload in ({"exit_code": 11, "stack": []}, {"exit_code": 0, "stack": []},
                        {"exit_code": 0, "stack": [{"type": "num", "value": "0x1"}]}):
            tc = ToncenterV3("tc", "https://t.example", None,
                             transport=httpx.MockTransport(lambda req, p=payload: httpx.Response(200, json=p)))
            with self.assertRaises(ProviderError):
                await tc.jetton_wallet_address(USDT_TON_MASTER_RAW, OWNER.raw)
            await tc.aclose()


class NotificationFromToncenterTests(unittest.TestCase):
    def test_body_is_kept_and_view_is_built(self):
        payer = rand_addr("payer").raw
        body = boc_to_base64(build_notification_body(amount=2_500_000, sender_raw=payer, comment="TPABCDEFGHJK",
                                                     payload_in_ref=True))
        t = {"account": OWNER.raw, "hash": "ab" * 32, "lt": "5", "now": 1800000000, "mc_block_seqno": 10,
             "description": {"aborted": False, "compute_ph": {"skipped": False, "success": True},
                             "action": {"success": True}, "credit_ph": {"credit": "1"}},
             "in_msg": {"hash": "cd" * 32, "source": JW.raw, "destination": OWNER.raw, "value": "1",
                        "opcode": hex(OP_TRANSFER_NOTIFICATION), "bounce": False, "bounced": False,
                        "message_content": {"body": body}},
             "out_msgs": []}
        tx = parse_transaction(t, "tc", head_seqno=12)
        self.assertEqual(tx.in_msg.opcode, OP_TRANSFER_NOTIFICATION)
        self.assertEqual(tx.in_msg.body_b64, body)
        v = jetton_view(tx, expected_jetton_wallet_raw=JW.raw)
        self.assertEqual((v.asset, v.in_msg.value_nano, v.in_msg.source_raw, v.in_msg.comment),
                         ("USDT_TON", 2_500_000, payer, "TPABCDEFGHJK"))
        self.assertIsNone(jetton_view(tx, expected_jetton_wallet_raw=rand_addr("other").raw))
