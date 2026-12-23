from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from quantlab.stock_roster import import_spy_exhibit


_TABLE = """
<table>
<tr><th>Common Stocks</th><th>Shares</th><th>Value</th></tr>
<tr><td>A &amp; B Class A <sup>(a)</sup></td><td></td><td>1,000</td><td>$</td><td>4,500</td></tr>
<tr><td>A &amp; B Class C</td><td>2</td><td>$50</td></tr>
<tr><td>Total Common Stocks</td><td></td><td>$4,550</td></tr>
</table>
"""
_FIXTURE = sha256(b'[["A&BClassA(a)",1000,4500],["A&BClassC",2,50]]').hexdigest()


class StockRosterTests(TestCase):
    def test_dated_visibility(self):
        for day in ("2022-12-31", "2023-02-28", "20230301", None):
            with self.assertRaises(ValueError):
                import_spy_exhibit(_TABLE, as_of=day)

    @patch("quantlab.stock_roster._DIGEST", _FIXTURE)
    def test_proxy_has_separate_classes_and_unknown_identity(self):
        report = import_spy_exhibit(_TABLE, as_of="2023-03-01")
        self.assertEqual(report["report_date"], "2022-12-31")
        self.assertEqual(report["filed"], "2023-02-28")
        self.assertEqual(report["coverage"], dict(positions=2, shares=1002, value_usd=4550))
        self.assertEqual(report["gaps"]["unresolved_security_ids"], 2)
        self.assertEqual(report["source_html_sha256"],sha256(_TABLE.encode()).hexdigest())
        self.assertFalse(report["membership_verified"])
        self.assertEqual(report["gaps"]["index_roster"], "unknown")
        self.assertEqual(report["holdings"][0]["name"], "A & B Class A (a)")

    @patch("quantlab.stock_roster._DIGEST", _FIXTURE)
    def test_reject_duplicate_missing_wrong_value_and_same_totals_different_class(self):
        for html in (_TABLE * 2, _TABLE.replace("1,000", ""), _TABLE.replace("4,500", "4,501"),
                     _TABLE.replace("Class C", "Class B")):
            with self.assertRaisesRegex(ValueError, "schedule"):
                import_spy_exhibit(html, as_of="2023-03-01")

    def test_fixture_does_not_pass_real_filing_pin(self):
        with self.assertRaisesRegex(ValueError, "schedule"):
            import_spy_exhibit(_TABLE, as_of="2023-03-01")
