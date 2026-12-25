from datetime import date
from decimal import Decimal
from unittest import TestCase

from quantlab.gold_dividend_verify import compare


class DividendReconciliation(TestCase):
    day = date(2015, 5, 14)
    amount = Decimal("0.34")

    def check(self, *records):
        return compare(records, 1, self.day, self.amount)[0]

    def record(self, day=14, amount=".34", status="declared", listing=1):
        return date(2015, 5, day), Decimal(amount), status, "source", listing

    def test_no_nearest_date_substitution(self):
        self.assertEqual(self.check(self.record(day=15)), "date review")
        self.assertEqual(self.check(self.record(day=21)), "needs evidence")
        self.assertEqual(self.check(self.record(listing=2)), "needs evidence")

    def test_dispersion_and_withdrawals(self):
        self.assertEqual(self.check(self.record(status="withdrawn")), "withdrawn")
        self.assertEqual(self.check(self.record(), self.record(status="withdrawn")), "conflicting evidence")
        self.assertEqual(self.check(self.record(), self.record(amount=".32")), "conflicting evidence")

    def test_rounding_is_absolute(self):
        self.assertEqual(self.check(self.record(amount=".340005")), "matched")
        self.assertEqual(self.check(self.record(amount=".340006")), "amount review")

    def test_sources_bound_to_listing_unit_and_issuer(self):
        from quantlab.gold_dividend_verify import validate_source
        key = ("TO", "FTS", "CA3495531079", "CAD")
        link = "https://www.fortisinc.com/dividends.pdf"
        validate_source(key, link)
        for invalid in ("https://", link+" http://other.test/a", "https://www.fortisinc.com@other.test/a"):
            with self.assertRaises(ValueError):
                validate_source(key, invalid)
        with self.assertRaises(ValueError):
            validate_source((*key[:3], "USD"), link)
