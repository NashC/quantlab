import unittest
from quantlab.market_intervals import cohort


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
