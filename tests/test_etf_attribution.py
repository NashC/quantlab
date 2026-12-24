"""Independent ledger arithmetic for ETF and portfolio contributions."""
import json
from unittest import TestCase

import numpy as np

from quantlab.etf_attribution import attribute


class AttributionTests(TestCase):
    def setUp(self):
        names = ["AAA","BBB"]
        self.plan = dict(symbols=names, settings=dict(fee_bp=10))
        self.packet = dict(days=list(range(256)),
                           instruments=[dict(code=s,asset_class="Equity") for s in names])
        self.values = np.zeros((255,2))
        self.values[253:] = [[.2,-.2],[.1,-.1]]
        # Start equally invested, then rotate BBB into AAA. Both sides incur fees.
        self.entry = 10000/1.001
        self.switch = self.entry - .8*self.entry*.001/1.001
        first = [dict(symbol=s,trade=self.entry/2,weight=.5) for s in names]
        second = [dict(symbol="AAA",trade=self.switch-.6*self.entry,weight=1.),
                  dict(symbol="BBB",trade=-.4*self.entry,weight=0.)]
        self.fees = 10000-self.switch
        self.result = dict(detail_stride=1,fills=2,days=[253,254,255],
                           rebalances=[dict(fill=253,decision=252,fee=10000-self.entry,positions=first),
                                       dict(fill=254,decision=253,fee=self.entry-self.switch,positions=second)],
                           wealth=dict(strategy=[self.entry,self.switch,1.1*self.switch]),
                           accounts=dict(strategy=dict(cost=self.fees,ending_wealth=1.1*self.switch)))

    def run_report(self):
        return attribute(self.plan,self.packet,self.values,self.result)

    def test_closed_position_keeps_loss_and_exit_fee(self):
        report = self.run_report()
        self.assertNotIn("relative",report)
        json.dumps(report,allow_nan=False)
        win, loss = report["funds"]
        self.assertAlmostEqual(win["gross"],.1*(self.entry+self.switch))
        self.assertAlmostEqual(loss["gross"],-.1*self.entry)
        self.assertAlmostEqual(loss["fees"],.0009*self.entry)
        self.assertAlmostEqual(report["assets"]["Equity"],1.1*self.switch-10000)
        self.assertAlmostEqual(report["components"]["strategy"],report["net"])
        self.assertAlmostEqual(report["fees"],self.fees)

    def set_benchmark(self, ticker):
        self.plan["settings"]["benchmark"] = ticker
        self.result["wealth"]["benchmark"] = [self.entry, 1.2*self.entry, 1.32*self.entry]
        self.result["accounts"]["benchmark"] = dict(cost=10000-self.entry,ending_wealth=1.32*self.entry)

    def test_held_benchmark_subtracted_once(self):
        self.set_benchmark("AAA")
        report = self.run_report()
        relative = report["relative"]
        self.assertEqual(len(relative["funds"]),2)
        gains = {r["symbol"]:r["net"] for r in relative["funds"]}
        self.assertAlmostEqual(gains["AAA"],report["funds"][0]["net"]-(1.32*self.entry-10000))
        self.assertAlmostEqual(relative["fee_gap"],self.entry-self.switch)
        self.assertAlmostEqual(relative["net_gap"],1.1*self.switch-1.32*self.entry)
        self.assertAlmostEqual(relative["gross_gap"]-relative["fee_gap"],sum(gains.values()))

    def test_external_benchmark_with_delayed_entry(self):
        self.set_benchmark("CCC")
        self.result["days"].insert(0,252)
        for path in self.result["wealth"].values():
            path.insert(0,10000.)
        with self.assertRaisesRegex(ValueError,"benchmark returns"):
            self.run_report()
        def run():
            return attribute(self.plan,self.packet,self.values,self.result,benchmark=self.values[:,0])
        relative = run()["relative"]
        self.assertEqual(len(relative["funds"]),3)
        self.assertAlmostEqual(relative["funds"][-1]["net"],10000-1.32*self.entry)
        self.assertAlmostEqual(sum(row["net"] for row in relative["funds"]),relative["net_gap"])
        self.result["wealth"]["benchmark"][-2] += .01
        with self.assertRaises(ValueError):
            run()

    def test_core_sale_offsets_tactical_purchase(self):
        self.plan["portfolio"] = dict(method="fixed",weights={"AAA":100},tactical_pct=50)
        report = self.run_report()
        # Core sells internally as its weight falls from 60% to 50%. The net
        # external order buys AAA so tactical bears all fees on that rebalance.
        expected = .1*self.entry + .05*self.switch - .0005*self.entry
        self.assertAlmostEqual(report["components"]["core"],expected)
        self.assertAlmostEqual(report["components"]["tactical"],1.1*self.switch-10000-expected)

    def test_duplicate_position_rejected(self):
        positions = self.result["rebalances"][0]["positions"]
        positions.append(positions[0])
        with self.assertRaises(ValueError):
            self.run_report()

    def test_incomplete_or_inconsistent_records_fail(self):
        self.result["detail_stride"] = 2
        with self.assertRaisesRegex(ValueError,"every fill"):
            self.run_report()
        self.result["detail_stride"] = 1
        self.result["wealth"]["strategy"][0] += .01
        with self.assertRaises(ValueError):
            self.run_report()
