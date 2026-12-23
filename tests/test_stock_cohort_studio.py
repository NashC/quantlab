from decimal import Decimal
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_studio, stock_cohort_studio as service, stock_notices


def example():
    return dict(effective="2023-03-20", state="COMPLETE", symbols=["A","B"], reasons=[],
                days=service.sessions_for(date(2023,3,20),date(2023,5,1))[:22],
                prices={"A":["3","10","12"]+["15"]*19, "B":["1","20","12"]+["18"]*19, "SPY":["4","10","10"]+["11"]*19})


class StockStudioTests(unittest.TestCase):
    def test_closed_form_including_both_fees_and_entry_lag(self):
        for bp in (0,5,100):
            r = service.calculate(example(),2,bp)
            f = Decimal(bp)/10000
            for name, multiple in (("additions","1.2"),("benchmark","1.1")):
                expected = 10000 * Decimal(multiple) * (1-f)/(1+f)
                self.assertLess(abs(r[name]["ending_cash"]-expected), Decimal("1e-20"))
            self.assertLess(abs(r["additions"]["drawdown"]-(Decimal(".9")/(1+f)-1)),Decimal("1e-24"))
            self.assertTrue(r["sensitivity"])
        self.assertEqual(service.calculate(example(),1,0)["additions"]["ending_cash"],9000)

    def test_limit_unverified_inputs(self):
        for holding,cost in [(True,0),(0,1),(21,1),(1,-1),(1,101),(1,False)]:
            with self.assertRaises(ValueError):
                service.calculate(example(),holding,cost)
        self.assertFalse(service.calculate(example(),20,5)["sensitivity"])
        altered = example()
        altered["days"][-1] = "2023-06-20"
        with self.assertRaises(ValueError):
            service.calculate(altered,1,5)
        for change in (dict(state="BLOCKED"),dict(symbols=["A"]),dict(symbols=["A","SPY"])):
            with self.assertRaises(ValueError):
                service.calculate(example() | change,1,5)

    def test_private_replay_and_request_boundary(self):
        app = explore_studio.Studio(Path(self.enterContext(TemporaryDirectory()))/"runs")
        app.startup_provenance = {"dirty":False}
        self.enterContext(patch.object(service,"_provenance",return_value=app.startup_provenance))
        rows = [example()] + [dict(effective=k,state="BLOCKED",symbols=[],reasons=["Gap"])
                              for k in list(stock_notices.NOTICES)[1:]]
        self.enterContext(patch.object(service,"inventory",return_value=rows))
        def call(**kwargs):
            return app.call("/api/stock-cohorts",kwargs)
        args = dict(action="run",holding=1,cost=5,effective=rows[0]["effective"])
        with self.assertRaises(ValueError):
            call(**args)
        rows.reverse()
        with self.assertRaises(ValueError):
            call(action="inventory")
        rows.reverse()
        self.assertNotIn("prices",call(action="inventory")["rows"][0])
        for extra in ({"prices":{}},{"effective":rows[1]["effective"]}):
            with self.assertRaises(ValueError):
                call(**(args|extra))
        key = call(**args)["receipt"]
        self.assertEqual(call(**args)["receipt"],key)
        (app.root/"stock-cohorts"/(key+".json")).write_bytes(b"{}")
        with self.assertRaises(ValueError):
            call(**args)
        app.source = {"bundle":Path("other")}
        with self.assertRaises(ValueError):
            call(action="inventory")
