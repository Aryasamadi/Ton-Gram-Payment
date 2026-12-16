"""v1.7.0: Excel payment report (SIMULATED payments in MemoryStore)."""
from __future__ import annotations

import io
import json
import unittest
import zipfile

from tongrampayment.bot.handlers import parse_date_range
from tongrampayment.services.report import build_report
from tongrampayment.services.xlsx import build_xlsx
from tests.test_bot_flows import Base

TON = 10 ** 9


def sheet_text(data: bytes, n: int) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(f"xl/worksheets/sheet{n}.xml").decode()


class XlsxTests(unittest.TestCase):
    def test_valid_zip_and_no_formula(self):
        data = build_xlsx([("S", [["a", "b"], [1, "=HYPERLINK(1)"]])])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIn("xl/workbook.xml", z.namelist())
        x = sheet_text(data, 1)
        self.assertNotIn("<f>", x)
        self.assertIn("=HYPERLINK(1)", x)

    def test_date_range(self):
        a, b = parse_date_range("2026-01-01 2026-01-31")
        self.assertEqual(b - a, 31 * 86400)
        self.assertIsNotNone(parse_date_range("۲۰۲۶-۰۱-۰۱ تا ۲۰۲۶-۰۲-۰۱"))
        for bad in ("2026-02-30 2026-03-01", "2026-03-01 2026-01-01", "yesterday"):
            self.assertIsNone(parse_date_range(bad), bad)


class ReportTests(Base):
    async def _paid(self, amount=TON, rate="2"):
        addr, link = await self.make_receiver()
        await self.text(1, f"/start {link.code}")
        await self.cb(1, f"pay:go:{link.id}")
        it = [x for x in self.store.intents.values() if x.payer_user_id == 1][-1]
        it.status, it.received_nano, it.usd_rate, it.matched_tx_hash = "confirmed", amount, rate, "ab" * 32
        return it

    async def test_report_has_totals_and_payer_details(self):
        it = await self._paid()
        data, n, income = await build_report(self.store, 2, 0, self.clock() + 10)
        self.assertEqual(n, 1)
        self.assertEqual(income["TON"], 1)
        rows = sheet_text(data, 2)
        for v in (it.tracking_code, "Payer1", "<v>1</v>", "ab" * 32):
            self.assertIn(v, rows)
        summary = sheet_text(data, 1)
        self.assertIn("<v>2.00</v>", summary)  # 1 TON at $2 stored at payment time

    async def test_report_is_scoped_to_the_user(self):
        await self._paid()
        _, n, _ = await build_report(self.store, 3, 0, self.clock() + 10)
        self.assertEqual(n, 0)

    async def test_period_menu_and_file(self):
        await self._paid()
        await self.cb(2, "pm:tools")
        self.assertIn("rp:menu", json.dumps(self.api.sent[-1][2]))
        await self.cb(2, "rp:d:30")
        self.assertTrue(self.api.documents)
        name, content = self.api.documents[-1][1], self.api.documents[-1][2]
        self.assertTrue(name.endswith(".xlsx"))
        self.assertTrue(content.startswith(b"PK"))

    async def test_custom_range_and_empty_period(self):
        await self._paid()
        await self.cb(2, "rp:range")
        await self.text(2, "2001-01-01 2001-01-31")
        self.assertFalse(self.api.documents)
        await self.cb(2, "rp:range")
        await self.text(2, "nonsense")
        self.assertIn("2026-01-01", self.api.last_text())
