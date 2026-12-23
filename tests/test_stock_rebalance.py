from datetime import date
from decimal import Decimal
from fractions import Fraction as F
import unittest

from quantlab.explore import sessions_for
from quantlab.stock_rebalance import simulate
from quantlab.stock_cohort_studio import calculate


class RebalancingTests(unittest.TestCase):
    def setUp(self):
        self.days = sessions_for(date(2024,1,2),date(2024,5,15))
        self.prices = {"A":[10]*len(self.days),"B":[10]*len(self.days)}
        self.prices["A"][6] = 20

    def test_reset_at_close_then_liquidate_once(self):
        r = simulate(self.days,self.prices,{"A":1,"B":1},5,0,events=[])
        self.assertEqual(r["ending_cash"],11250)
        self.assertEqual(r["fills"][1]["trades"],{"A":-2500,"B":2500})
        self.assertEqual(r["fills"][1]["decision"],self.days[5])
        self.assertEqual(r["fills"][1]["execution"],self.days[6])
        self.assertEqual(len(set(f["execution"] for f in r["fills"])),len(r["fills"]))
        self.assertEqual(r["drawdown"],Decimal("-.25"))

    def test_fees_on_both_sides_and_no_duplicate_final_reset(self):
        days = self.days[:12]
        prices = {k:v[:12] for k,v in self.prices.items()}
        r = simulate(days,prices,{"A":1,"B":1},5,10,events=[])
        self.assertEqual(len(r["fills"]),3)
        invested = F(10000)*1000/1001
        # After A doubles, half the initial capital changes hands in total.
        fee = invested/2000
        expected = (invested*F(3,2)-fee)*F(3,4)*F(999,1000)
        self.assertLess(abs(F(r["ending_cash"])-expected),F(1,10**40))
        self.assertLess(abs(F(r["reset_fees"])-fee),F(1,10**40))

    def test_pending_claim_is_not_reinvested(self):
        from quantlab.stock_cash_events import _event
        event=_event("EME","2025-10-15","1"*64)
        days=sessions_for(date(2025,10,13),date(2025,10,31))
        def check(path):
            return simulate(path,{"EME":[100]*len(path)},{"EME":1},1,0,events=[event])
        pending=check(days[:5])
        self.assertEqual(pending["ending_cash"],10000)
        self.assertEqual(pending["ending_nav"],10025)
        self.assertEqual(pending["fills"][1]["trades"]["EME"],0)
        paid=check(days)
        self.assertEqual(paid["ending_cash"],10025)
        self.assertFalse(paid["receivables"])
        self.assertEqual(next(f["trades"]["EME"] for f in paid["fills"]
                              if f["execution"]=="2025-10-30"),25)

    def test_flat_resets_and_missing_dividend(self):
        r=simulate(self.days,{"X":self.prices["B"]},{"X":1},5,5,events=[])
        self.assertEqual(r["reset_fees"],0)
        days=sessions_for(date(2025,10,13),date(2025,10,31))
        with self.assertRaisesRegex(ValueError,"Incomplete dividend"):
            simulate(days,{"EME":[10]*len(days)},{"EME":1},5,0,events=[])

    def test_reordered_receipt_has_identical_decimal_totals(self):
        from quantlab.codec import json_bytes
        days=self.days[:22]
        paths={k:[10+(i*n)%13 for i in range(22)] for k,n in zip("CBA",(7,3,2))}
        weights={"C":29,"B":40,"A":31}
        result=simulate(days,paths,weights,5,5,events=[])
        other=simulate(days,dict(sorted(paths.items())),dict(sorted(weights.items())),5,5,events=[])
        self.assertEqual(json_bytes(result),json_bytes(other))

    def test_studio_and_comparison(self):
        row = dict(state="COMPLETE",effective=self.days[0],days=self.days[:22],symbols=["A","B"],
                   prices={k:v[:22] for k,v in self.prices.items()}|{"SPY":[10]*22})
        r=calculate(row,20,0,{"interval":5,"weights":{"A":75,"B":25}})
        self.assertEqual(r["buy_hold"]["ending_cash"],10000)
        self.assertEqual(r["additions"]["ending_cash"],Decimal("10937.5"))
        self.assertTrue(r["sensitivity"])
        for bad in ({"interval":5,"leader":5},{"interval":10},{"interval":False},{"interval":3}):
            with self.assertRaises(ValueError):
                calculate(row,10,0,bad)
