import unittest
from unittest.mock import patch

from quantlab.gold_long_screen import screen, complete_basket


class FixedPeriods(unittest.TestCase):
    def test_member_loss_blocks_fixed_basket_only(self):
        def dispatch(_, request):
            if request["action"]=="gold_catalog":
                return {"snapshot":"pinned"}
            orders={"first":{"eligible":2},"next":{"eligible":1}}
            return {"legs":[{},{"orders":orders}]}

        with patch("quantlab.gold_long_screen.dispatch",dispatch):
            for fixed in (False,True):
                rows=screen(None,stocks=("AAA BBB",),etfs=(),rules=("momentum_63",),
                            count=1,fixed=fixed)["rows"]
                self.assertEqual(len(rows),3)
                for row in rows:
                    self.assertEqual(row["reason"],"Incomplete fixed basket" if fixed else "")
                    self.assertLessEqual(row["plan"]["end"],2020)
                    self.assertFalse(row["plan"]["estimate"])
                    self.assertTrue(row["plan"]["members"])

    def test_same_size_substitution_and_missing_date(self):
        a=dict(ids={"1":"AAA","2":"BBB"},eligible=2)
        b=dict(ids={"1":"AAA","3":"BBB"},eligible=2)
        self.assertTrue(complete_basket({1:a,2:a},"AAA BBB",2))
        self.assertFalse(complete_basket({1:a,2:b},"AAA BBB",2))
        self.assertFalse(complete_basket({1:a},"AAA BBB",2))

    def test_reject_invalid_basis(self):
        from quantlab.gold_holding_audit import check_bars
        for x in [None,0,float("nan"),float("inf")]:
            with self.assertRaises(ValueError):
                check_bars([(0,x,9,100,False),(1,10,10,200,False)],1)
