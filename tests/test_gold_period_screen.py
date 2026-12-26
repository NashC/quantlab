import unittest
from unittest.mock import patch

from quantlab.gold_long_screen import screen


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
