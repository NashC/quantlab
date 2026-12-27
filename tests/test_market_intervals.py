import unittest
from quantlab.market_intervals import cohort,check_intervals


class MarketIntervals(unittest.TestCase):
    def test_cohort_uses_both_accounts_and_exact_causes(self):
        rows=[dict(index=i,status="blocked",legs=[[("absent",501,7)],[("volume sequence",502,8)]])
              for i in range(42)]
        rows.extend([dict(index=42,status="blocked",legs=[[("absent",501,7)],[]]),
                     dict(index=43,status="blocked",legs=[[("absent",501,7)],
                          [("volume sequence",502,8),("boundary",502,9)]])])
        self.assertEqual(cohort(rows,"XETRA"),list(range(42)))
        with self.assertRaises(ValueError):
            cohort(rows+[rows[0]],"XETRA")

    def test_exact_recovery_and_no_overlap(self):
        record={"legs":[[("absent",7,1),("absent",7,2)],[]]}
        result={"intervals":[[7,"a","c","missing",1.02]]}
        check_intervals(result,record,list("abcd"))
        for bad in ({"intervals":[]},{"intervals":result["intervals"]*2},
                    {"intervals":[[8,"a","c","missing",1.02]]}):
            with self.assertRaises(ValueError):
                check_intervals(bad,record,list("abcd"))

    def test_anchor_cash_and_interior_cash_have_different_returns(self):
        from quantlab.interval_evidence import distribution_factor
        self.assertAlmostEqual(distribution_factor([100,99],[99,99],1),1)
        self.assertAlmostEqual(distribution_factor([99,99],[100,100],0),100/99)
        with self.assertRaises(ValueError):
            distribution_factor([99,99],[100,100],1)
        with self.assertRaises(ValueError):
            distribution_factor([100,99],[99,99],0)

    def test_expanded_screen_excludes_boundaries_and_unrelated_holes(self):
        from quantlab.market_intervals import eligible
        cases=[dict(index=i,status="blocked",legs=[[("absent",1,5)],[(why,2,6)]])
               for i,why in enumerate(["volume sequence","entry","ended","cash","underfilled"])]
        self.assertEqual(eligible(cases),[0])
