from decimal import Decimal
from unittest import TestCase

from quantlab.stock_portfolio import simulate_fixture


class LedgerTests(TestCase):
    def setUp(self):
        d = self.days = ["2025-01-02","2025-01-03","2025-01-06","2025-01-07"]
        self.master = [dict(security_id=s,listing_id="L"+s,ticker=t,start=start,end=end,
                            known_on=start,source="fixture") for s,t,start,end in
                       [("A","AAA",d[0],d[2]),("A","NEW",d[2],None),("B","BBB",d[0],None)]]
        self.members = [dict(security_id=s,member=m,effective=day,known=day)
                        for s,m,day in [("A",True,d[0]),("B",False,d[0]),("B",True,d[2])]]
        self.bars = [dict(session=day,known=day,ticker=t,close=c,volume=100)
                     for i,day in enumerate(d) for t,c in
                     [("AAA" if i<2 else "NEW",[20,100,55,60][i]),("BBB",50)]]
        self.actions = {day:[] for day in d}
        self.actions[d[2]] = [self.event(2,"split",ratio="2"),
                              self.event(2,"dividend",cash_per_share="1",settlement=d[2])]

    def event(self,i,kind,**terms):
        return dict(security_id="A",kind=kind,session=self.days[i],known_on=self.days[i],
                    evidence="synthetic",**terms)

    def run_case(self,fee=0):
        return simulate_fixture(self.days,[self.days[0],self.days[2]],self.master,self.members,
                                self.bars,self.actions,fee_bp=fee,lookback=1)

    def test_rename_and_split_then_member_entry(self):
        result = self.run_case()
        self.assertFalse(result["research_authorized"])
        first,fill,split,reset = result["ledger"]
        self.assertFalse(first["positions"])
        self.assertEqual(fill["positions"],{"A":100})
        self.assertEqual(split["positions"],{"A":200})
        self.assertEqual(split["cash"],100)
        self.assertEqual(split["wealth"],11100)
        self.assertEqual(reset["wealth"],12100)
        self.assertEqual(reset["orders"],{"A":-5950,"B":6050})
        self.assertEqual(reset["positions"]["B"],121)

    def test_fees_conserve_capital_on_both_sides(self):
        _,fill,_,reset = self.run_case(10)["ledger"]
        self.assertAlmostEqual(float(fill["fee"]),10000/1001)
        shares = Decimal(100)/Decimal("1.001")
        self.assertAlmostEqual(reset["fee"],shares*120*Decimal("0.001"))
        self.assertAlmostEqual(reset["wealth"]+reset["fee"],shares*121)
        self.assertAlmostEqual(reset["turnover"],Decimal(120)/121)

    def test_exit_cancels_pending_buy_and_uses_known_cash_only(self):
        self.actions[self.days[-1]]=[self.event(3,"delisting",cash_per_share="3",
                                                settlement=self.days[-1])]
        self.bars=self.bars[:-2]+[self.bars[-1]]
        last=self.run_case()["ledger"][-1]
        self.assertEqual(last["positions"],{"B":14})
        self.assertEqual(last["wealth"],700)
        self.actions[self.days[-1]]=[]
        with self.assertRaisesRegex(ValueError,"Missing execution"):
            self.run_case()

    def test_merger_converts_opening_shares_before_pending_reset(self):
        day = self.days[-1]
        self.actions[day]=[self.event(3,"merger",successor_id="B",ratio="0.5",
                                     cash_per_share="2",settlement=day)]
        self.bars=self.bars[:-2]+[self.bars[-1]]
        last=self.run_case()["ledger"][-1]
        # 100 successor shares at $50, $400 proceeds and $100 prior dividend.
        self.assertEqual(last["wealth"],5500)
        self.assertEqual(last["orders"],{"B":500})
        self.assertEqual(last["positions"],{"B":110})

    def test_empty_target_sells_with_fee_and_no_retroactive_correction(self):
        self.members[-1]["member"]=False
        self.members.append(dict(self.members[-1],security_id="A"))
        self.bars.append(dict(self.bars[2],close=999,known=self.days[3]))
        _,fill,split,last=self.run_case(10)["ledger"]
        self.assertAlmostEqual(float(fill["positions"]["A"]),100/1.001)
        self.assertEqual(split["signal"]["eligible"],[])
        self.assertEqual(last["positions"],{})
        self.assertAlmostEqual(float(last["cash"]),100*(1+120*.999)/1.001)

    def test_coverage_and_stale_fills(self):
        del self.actions[self.days[-1]]
        with self.assertRaisesRegex(ValueError,"coverage"):
            self.run_case()
        self.actions[self.days[-1]]=[]
        self.bars[2]["known"]=self.days[2]
        with self.assertRaisesRegex(ValueError,"Missing execution"):
            self.run_case()
