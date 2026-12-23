from decimal import Decimal
from unittest import TestCase
from quantlab import independent_june as june


class CashTests(TestCase):
    def setUp(self):
        self.listing=dict(Code="DWX",Isin="US78463X7729",Type="ETF",Currency="USD")
        self.day="2023-06-20"
        self.rows=[dict(date=self.day,unadjustedValue="5",currency="USD",paymentDate="2023-06-23")]
        self.bars=[dict(date="2023-06-16",close="100",adjusted_close="85"),
                   dict(date=self.day,close="90",adjusted_close="81")]

    def compare(self):
        return june.compare("DWX",self.day,self.listing,self.rows,self.bars,Decimal("5.0004"),"2023-06-23")

    def test_precision_not_an_approval(self):
        r=self.compare()
        self.assertTrue(r["within_half_mill"] and r["payment_agrees"])
        self.assertFalse(r["issuer_cash_resolves"] or r["exact"])
        self.assertLess(r["current_close_bp"],1)
        self.rows[0]["paymentDate"]=None
        self.assertFalse(self.compare()["payment_agrees"])

    def test_require_identity_and_unique_event(self):
        self.listing["Isin"]="US78463X7562"
        with self.assertRaisesRegex(ValueError,"identity"):
            self.compare()
        self.listing["Isin"]="US78463X7729"
        self.rows*=2
        with self.assertRaisesRegex(ValueError,"Ambiguous"):
            self.compare()

    def test_invalid_adjusted_price(self):
        self.bars[1]["adjusted_close"]="0"
        with self.assertRaisesRegex(ValueError,"adjusted prices"):
            self.compare()

    def test_reproduce_original_gap(self):
        self.bars[0]["adjusted_close"]="95"
        self.bars[1]["adjusted_close"]="90"
        with self.assertRaisesRegex(ValueError,"did not reproduce"):
            self.compare()
