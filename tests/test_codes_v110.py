import unittest

from tongrampayment.payments.codes import LINK_RE, new_link_code


class LinkCodeTests(unittest.TestCase):
    def test_new_codes_are_mixed_case_and_unique(self):
        codes = {new_link_code() for _ in range(500)}
        self.assertEqual(len(codes), 500)
        for c in codes:
            body = c[4:]
            self.assertTrue(c.startswith("PAY_") and len(body) == 24)
            self.assertTrue(any(x.islower() for x in body) and any(x.isupper() for x in body))
            self.assertTrue(any(x.isdigit() for x in body))
            self.assertRegex(c, LINK_RE)
            self.assertLessEqual(len(c), 64)  # /start payload limit

    def test_old_codes_still_accepted(self):
        self.assertRegex("PAY_0123456789ABCDEFGHJK"[:20], LINK_RE)
        self.assertNotRegex("PAY_abc", LINK_RE)
        self.assertNotRegex("PAY_" + "a" * 23 + "!", LINK_RE)
