import json
from decimal import Decimal as D, localcontext
from unittest import TestCase

import numpy as np

from quantlab import archive_engine as engine, rotation_dates, rotation_report


class ArchiveEngineTests(TestCase):
    def setUp(self):
        self.settings = dict(start_year=2021,end_year=2021,lookback=63,
                             top_n=1,fee_bp=25,frequency="monthly")
        self.days = rotation_dates.sessions(self.settings)
        self.first = self.days.index(rotation_dates.entry(self.settings))
        self.names = ["AAA","BBB","CCC"]
        self.matrix = np.zeros((len(self.days)-1,3))

    def test_reference_accounts(self):
        spec = dict(self.settings,schema=1,symbols=self.names,equities=[],equity_cap_pct=100)
        panel = {}
        for j,s in enumerate(self.names+["BIL"]):
            panel[s] = []
            prev = 100
            with localcontext() as ctx:
                ctx.prec = 50
                for i,day in enumerate(self.days):
                    price = 100 if s=="BIL" else 100+(i//(12+j*4))%7*(j+1)
                    r = D(price)/prev-1
                    panel[s].append(dict(date=day,close=str(price),total_index=str(D(price)/100),
                        cash="0" if i else None,split="1" if i else None,total_return=str(r) if i else None))
                    if i and s!="BIL":
                        self.matrix[i-1,j] = float(r)
                    prev = price
        result = engine.run(self.days,self.names,self.matrix,self.settings)
        policy = dict(spec=spec,entry=self.days[self.first],through=self.days[-1])
        ref = rotation_report.evaluate(policy,panel,[])
        self.assertEqual(result["days"],ref["days"])
        for name, other in (("strategy","strategy"),("reset","monthly"),("hold","benchmark")):
            account = ref["accounts"][other]
            np.testing.assert_allclose(result["wealth"][name],np.array(account["wealth"],float),rtol=1e-11)
            for k,key in (("ending_wealth","ending_wealth_usd"),("cost","cost_usd"),
                          ("turnover","turnover"),("cagr","cagr"),("max_drawdown","max_drawdown")):
                self.assertAlmostEqual(result["accounts"][name][k],float(account["summary"][key]),places=8)

    def test_ties_and_fill_close_excluded(self):
        # A wins a tie through the prior close even though B triples at entry.
        self.matrix[self.first-1,1] = 2
        self.matrix[self.first,0] = .5
        result = engine.run(self.days,self.names,self.matrix,self.settings)
        self.assertAlmostEqual(result["wealth"]["strategy"][1],15000/1.0025)
        # A change one day earlier should change the pick to B.
        self.matrix[self.first-2,1] = .1
        result = engine.run(self.days,self.names,self.matrix,self.settings)
        self.assertAlmostEqual(result["wealth"]["strategy"][1],10000/1.0025)

    def test_thousand_funds(self):
        names = [f"F{i:04}" for i in range(1000)]
        matrix = np.random.default_rng(7).normal(0,.01,(len(self.days)-1,len(names)))
        matrix.flags.writeable = False
        settings = dict(self.settings,frequency="quarterly",lookback=252,top_n=20)
        result = engine.run(self.days,names,matrix,settings)
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["fills"],4)
        self.assertNotEqual(result["wealth"]["strategy"], result["wealth"]["reset"])
        json.dumps(result,allow_nan=False)
        result = engine.run(self.days,names,matrix,dict(settings,top_n=0))
        self.assertEqual(result["wealth"]["strategy"],result["wealth"]["reset"])

    def test_reject_invalid(self):
        for s in [dict(top_n=True),dict(top_n=4),dict(lookback=0),dict(fee_bp=101),
                  dict(frequency="weekly"),dict(unknown=True)]:
            with self.assertRaises(ValueError):
                engine.run(self.days,self.names,self.matrix,dict(self.settings,**s))
        for names in [["AAA","AAA","AAA"],self.names[::-1],["AAA","BBB"]]:
            with self.assertRaises(ValueError):
                engine.run(self.days,names,self.matrix,self.settings)
        for v in [-1,np.nan,np.inf]:
            self.matrix[0,0]=v
            with self.assertRaises(ValueError):
                engine.run(self.days,self.names,self.matrix,self.settings)
