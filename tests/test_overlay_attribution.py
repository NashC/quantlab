from decimal import Decimal as D, localcontext
import unittest
from unittest.mock import patch

from quantlab import overlay_attribution as attr


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(attr.history_accounts, "sessions",
                                      return_value=["2010-12-31", "2011-01-03", "2011-01-04"]))

        def sleeve(before, trade):
            return dict(marked_usd=str(before), trade_usd=str(trade), after_usd=str(before+trade))

        self.rows = [
            dict(date="2010-12-31", wealth_usd="100", sleeves=dict(A=sleeve(80,0), B=sleeve(20,0))),
            dict(date="2011-01-03", wealth_usd="107", action="rebalance", cost_usd="1",
                 sleeves=dict(A=sleeve(88,-88), B=sleeve(20,87))),
            dict(date="2011-01-04", wealth_usd="104", action="hold", cost_usd="0",
                 sleeves=dict(A=sleeve(0,0), B=sleeve(104,0))),
        ]

    def test_transfer_is_not_gain_and_fee_counted_once(self):
        with localcontext(prec=2):
            result = attr.evaluate(self.rows)
        self.assertEqual(result["assets"], dict(A="0.08", B="-0.03"))
        self.assertEqual(D(result["costs"]), D("-.01"))
        self.assertEqual((result["total"],result["reset"],result["hold"]), ("0.04","0.07","-0.03"))

    def test_reject_fee_and_transfer_tamper(self):
        self.rows[1]["cost_usd"] = "0"
        with self.assertRaises(ValueError):
            attr.evaluate(self.rows)
        self.rows[1]["cost_usd"] = "1"
        self.rows[1]["sleeves"]["A"]["trade_usd"] = "0"
        with self.assertRaises(ValueError):
            attr.evaluate(self.rows)

    def test_reject_calendar_and_membership_changes(self):
        with self.assertRaises(ValueError):
            attr.evaluate(self.rows[1:])
        del self.rows[-1]["sleeves"]["B"]
        with self.assertRaises(ValueError):
            attr.evaluate(self.rows)
