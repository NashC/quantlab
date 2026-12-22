import unittest
import math
import numpy as np

from quantlab import listing_evidence as evidence
from quantlab import universe_attribution as audit
from quantlab import rolling_universe as roll


class AttributionTest(unittest.TestCase):
    def test_linking(self):
        a = {"1":{"A":.2,"fees":-.01},"2":{"B":-.1}}
        b = {"1":{"B":.19},"2":{"C":.4}}
        rows = audit.attribute(a,b,2)
        self.assertAlmostEqual(sum(r[-1] for r in rows),100*(math.sqrt(1.19*.9)-math.sqrt(1.19*1.4)))
        self.assertAlmostEqual(sum(r[-1] for r in audit.attribute(a,a,2)),0)
        self.assertEqual(audit.log_slope(2,2),.5)
        with self.assertRaises(ValueError):
            audit.attribute(a,{},2)

    def test_cash_and_fee_ledger(self):
        rows = [("a","fees",-10),("a","test",1010),("b","fees",-11)]
        self.assertAlmostEqual(audit.normalise(rows,10989)["b"]["fees"],-.001)
        with self.assertRaises(ValueError):
            audit.normalise(rows,11000)

    def test_prior_prices(self):
        data = dict(dollars=np.full((255,21),1e6))
        data["dollars"][252:] = 0
        data["dollars"][250,0] = 0
        codes = [str(j) for j in range(21)]
        days = ["2021-01-01"]*254
        result = audit.select(days,codes,data,{253:np.arange(21)}, {},2021,1e6,"original")
        self.assertEqual(list(result[253][1]),list(range(1,21)))

    def test_reset(self):
        self.assertFalse(evidence.permitted("GBTC","2024-01-10","2023-01-10",False))
        self.assertTrue(evidence.permitted("GBTC","2024-01-11","2023-01-10",False))
        self.assertFalse(evidence.permitted("GBTC","2024-01-11","2023-01-10"))
        self.assertFalse(evidence.permitted("TIER","2019-02-01","2018-02-01",False))
        self.assertTrue(evidence.permitted("TVIX","2020-06-19","2019-06-19"))
        self.assertFalse(evidence.permitted("TVIX","2020-06-22","2019-06-22"))

    def test_unconfirmed(self):
        records = [dict(code="CHIR",stage="ends_early",last_usable="2024-02-16")]
        directory = dict(CHIR=dict(isin="US37954Y5252",identities=1))
        self.assertEqual(evidence.followup(records,directory)["CHIR"]["status"],"check_identity")
        directory["CHIR"]["isin"] = "US37960A6850"
        records[0]["last_usable"] = "2024-02-15"
        self.assertEqual(evidence.followup(records,directory)["CHIR"]["status"],"check_final_bar")

    def test_gap_policy(self):
        close = np.array([[10.],[np.nan],[np.nan],[12.]])
        data = dict(close=close,adj=close,ret=np.full((3,1),np.nan),event=np.zeros((3,1),bool))
        with self.assertRaises(ValueError):
            roll.growth(data,0,0,3)
        self.assertAlmostEqual(roll.growth(data,0,0,3,max_gap=2)[0],1.2)
        data["event"][1] = True
        with self.assertRaises(ValueError):
            roll.growth(data,0,0,3,max_gap=2)
