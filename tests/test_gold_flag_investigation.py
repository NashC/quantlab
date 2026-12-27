import unittest

from quantlab.gold_flag_investigation import dividend_ratio, route, split_check


class FlagTests(unittest.TestCase):
    def test_split_scale(self):
        self.assertEqual(split_check((100,50),(52,52),2),"ratio reflected")
        self.assertEqual(split_check((100,50),(52,52),.5),"inverse ratio")
        self.assertEqual(split_check((100,50),(52,52),3),"unexplained")
        self.assertEqual(split_check(None,(52,52),2),"insufficient")

    def test_dividend_conventions(self):
        self.assertAlmostEqual(dividend_ratio(100,95,10,.05),95/90/1.05)
        with self.assertRaises(ValueError):
            dividend_ratio(100,95,10,.15)

    def test_mixed_flags(self):
        flags=["adjusted return mismatch","split review","extreme daily return"]
        self.assertEqual(route(flags),"basis discrepancy")
        self.assertEqual(route(flags+["action inventory unavailable"]),"missing inventory")

    def test_duplicate_case_rejected(self):
        from quantlab.gold_flag_investigation import cases
        row=dict(plan=dict(market="SW",asset="ETF",currency="EUR",start=2012),
                 scenarios=dict(endpoint=[dict(review=["split review"]),dict(review=[])]))
        with self.assertRaisesRegex(ValueError,"Ambiguous comparison"):
            cases(dict(comparisons=[row,row]))

    def test_no_assumed_split_basis(self):
        self.assertEqual(split_check((5,5),(5,5),1),"ambiguous")
        self.assertEqual(split_check((5,0),(5,5),2),"insufficient")
