from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import feedback_audit


class FeedbackAuditTests(unittest.TestCase):
    def setUp(self):
        self.days = ["2025-01-02", "2025-01-31", "2025-02-03", "2025-02-04", "2025-02-28", "2025-03-03", "2025-03-04"]
        self.enterContext(patch.object(feedback_audit.history_accounts,"sessions",return_value=self.days))
        self.panel = {k:[dict(date=d,total_index="1") for d in self.days] for k in ("BIL","AGG")}
        self.orders = {self.days[i]:dict(BIL=D(b),AGG=D(a)) for i,b,a in
                       [(0,"1","0"),(2,".8",".2"),(5,".61",".39")]}
        self.selected = {self.days[0],self.days[2]}
        self.rows = []
        for i,d in enumerate(self.days):
            weights = self.orders[self.days[0 if i < 3 else 2]]
            sleeves = {k:dict(after_usd=str(v),weight=str(v)) for k,v in weights.items()}
            self.rows.append(dict(date=d, action="entry" if not i else "rebalance" if i==3 else "hold",
                                  wealth_usd="1",sleeves=sleeves))

    def verify(self):
        feedback_audit.verify(self.panel,self.orders,self.selected,1,self.rows)

    def test_boundary_and_prior_holdings(self):
        self.verify()
        # A sub-precision shortfall must not round up to a trade.
        self.orders[self.days[2]] = dict(BIL=D("0.8"+"0"*41+"1"),AGG=D("0.1"+"9"*42))
        with self.assertRaisesRegex(ValueError,"decision"):
            self.verify()

    def test_wrong_fill_or_decision(self):
        self.rows[2]["action"] = "rebalance"
        with self.assertRaisesRegex(ValueError,"fill date"):
            self.verify()
        self.rows[2]["action"] = "hold"
        self.selected.add(self.days[5])
        with self.assertRaisesRegex(ValueError,"decision"):
            self.verify()

    def test_drifted_weights_checked_even_when_decision_unchanged(self):
        self.rows[4]["sleeves"] = dict(BIL=dict(after_usd="0.79",weight="0.79"),
                                       AGG=dict(after_usd="0.21",weight="0.21"))
        with self.assertRaisesRegex(ValueError, "prior holding"):
            self.verify()

    def test_wrong_weights(self):
        self.rows[3]["sleeves"] = self.rows[0]["sleeves"]
        with self.assertRaisesRegex(ValueError,"delayed target"):
            self.verify()
