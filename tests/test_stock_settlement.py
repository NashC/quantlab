"""Independent share ledger using exact fractions and closed-form trading costs."""
from fractions import Fraction as F
from unittest import TestCase

from quantlab import stock_actions, stock_portfolio


def scenario(fee_bp=10):
    days = ["2025-01-07","2025-01-08","2025-01-10","2025-01-13","2025-01-14","2025-01-15"]
    # The NYSE was closed on Jan 9 for the Carter national day of mourning.
    master = [dict(security_id=s,listing_id="L"+s,ticker=s,start=days[0],end=None,
                   known_on=days[0],source="synthetic") for s in "AB"]
    membership = [dict(security_id=s,member=m,effective=days[i],known=days[i])
                  for s,m,i in [("A",True,0),("B",False,0),("A",False,2),("B",True,2)]]
    bars = [dict(session=d,known=d,ticker=s,volume=100,close=price)
            for i,d in enumerate(days)
            for s,price in zip("AB",[(98,30),(100,35),(55,40),(56,50),(63,60),(65,70)][i])]
    actions = {d:[] for d in days}
    def event(i,s,kind,**terms):
        return dict(kind=kind,security_id=s,session=days[i],known_on=days[i],evidence="demo",**terms)
    actions[days[2]] = [event(2,"A","split",ratio="2"),
                        event(2,"A","dividend",cash_per_share="3",settlement=days[4])]
    actions[days[4]] = [event(4,"B","delisting",cash_per_share="62",settlement=days[5])]
    return dict(days=days,decisions=[days[0],days[2]],master=master,membership=membership,
                bars=bars,actions=actions,lookback=1,fee_bp=fee_bp)


class Settlement(TestCase):
    def test_reference(self):
        for bp in (0,1,5,10,100):
            f = F(bp,10000)
            a = 100 / (1+f)
            sale = 112*a
            buy = sale*(1-f)/(1+f)
            b = buy/50
            dividend = 3*a
            terminal = 62*b
            expected = [
                (10000,0,0,0,0,0,10000),
                (0,0,a,0,100*a*f,100*a/10000,100*a),
                (0,dividend,2*a,0,0,0,113*a),
                (0,dividend,0,b,(sale+buy)*f,(sale+buy)/(sale+dividend),buy+dividend),
                (dividend,terminal,0,0,0,0,terminal+dividend),
                (dividend+terminal,0,0,0,0,0,terminal+dividend)]
            ledger = stock_portfolio.simulate_fixture(**scenario(bp))["ledger"]
            for row, reference in zip(ledger,expected,strict=True):
                actual = (row["cash"],row["unpaid"],row["positions"].get("A",0),
                          row["positions"].get("B",0),row["fee"],row["turnover"],row["wealth"])
                for x,y in zip(actual,reference,strict=True):
                    self.assertLess(abs(F(x)-y),F(1,10**30))
            self.assertEqual([len(r["payments"]) for r in ledger],[0,0,0,0,1,1])

    def test_non_session_due_and_end_of_window(self):
        data=scenario(0)
        a=data["actions"]
        a[data["days"][2]][1]["settlement"]="2025-01-11"
        a[data["days"][4]][0]["settlement"]="2025-01-20"
        rows=stock_portfolio.simulate_fixture(**data)["ledger"]
        self.assertEqual(rows[3]["orders"]["B"],11500)
        self.assertEqual(rows[-1]["cash"],0)
        self.assertEqual(rows[-1]["unpaid"],230*62)
        self.assertEqual(rows[-1]["wealth"],230*62)

    def test_claim_corruption(self):
        row=stock_portfolio.simulate_fixture(**scenario())["ledger"][2]
        claim,=row["receivables"]
        for claims in ([claim,claim],[dict(claim,amount=1)]):
            with self.assertRaises(ValueError):
                stock_actions.apply_actions({},0,[],"2025-01-14",receivables=claims)
