from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np

from quantlab import archive_engine, catalog_priority as queue, rotation_dates, instrument_rules


class SelectionTests(TestCase):
    def setUp(self):
        self.spec = dict(start_year=2025, end_year=2025, frequency="quarterly",
                         lookback=63, top_n=1, fee_bp=5)
        self.days = rotation_dates.sessions(self.spec)
        self.entry = self.days.index(rotation_dates.entry(self.spec))
        self.symbols = ["AAA","BBB","CCC"]
        self.values = np.zeros((len(self.days)-1, 3))
        self.volume = np.full_like(self.values, 1e6)

    def test_prior_close_and_liquidity(self):
        self.values[self.entry-1, 2] = .75
        self.values[self.entry-2, 1] = .01
        self.volume[:, 1] = 0
        self.volume[self.entry-1, 1] = 1e9
        counts = queue.selections(self.days, self.symbols, self.values, self.volume,
                                  dict(self.spec, min_dollar_volume=1_000_000))
        self.assertEqual(counts.total(), 4)
        self.assertEqual(counts["BBB"], 0)
        self.assertEqual(counts["AAA"], 3)
        self.assertEqual(counts["CCC"], 1)

    def test_low_volatility_and_risk_adjusted(self):
        for j in range(3):
            self.values[:,j] = np.where(np.arange(len(self.values))%2,1,-1)*.001*(j+1) + .001*j
        for ranking, winner in [("low_volatility","AAA"),("risk_adjusted","CCC")]:
            result = queue.selections(self.days, self.symbols, self.values, None,
                                      dict(self.spec, ranking=ranking))
            self.assertEqual(result, {winner:4})

    def test_replays_deduplicates_and_rejects_a_changed_result(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        folder = root/"archive-runs"
        folder.mkdir(mode=0o700)
        (root/"archive-matrices").mkdir(mode=0o700)
        for key in ["one","two","pin"]:
            (folder/(key+".json")).touch()
        result = archive_engine.run(self.days,self.symbols,self.values,self.spec)
        creator = dict(dirty=False)
        plan = dict(settings=self.spec, symbols=self.symbols, matrix="same")
        saved = dict(creator=creator, research_authorized=False, plan=plan, result=result)
        packet = dict(creator=creator, source=dict(checkpoint={}, pin=None), window=dict(start_year=2025),
                      research_authorized=False, days=self.days, blob="identical")
        def get(folder, key):
            if key == "pin":
                return dict(saved, plan=dict(plan, matrix="pinned"))
            if key == "pinned":
                return dict(source=dict(pin="other"))
            return saved if key in ("one","two") else packet
        rows = [dict(code=s, review="issuer_review") for s in self.symbols]
        with patch.object(queue.archive_catalog,"_read",return_value=(dict(checkpoint={}), rows)), \
             patch.object(queue.archive_matrix, "_get",side_effect=get), \
             patch.object(queue.archive_matrix, "_load",return_value=(packet,self.values,None)), \
             patch.object(queue,"digest",side_effect=["one","identity","two","identity"]):
            report = queue.priority(root,"key",root)
            self.assertEqual(report["reviewed"],4)
            self.assertEqual(report["duplicates"],["two"])
            self.assertEqual(report["other_sources"],["pin"])
        with patch.object(queue.archive_catalog,"_read",return_value=(dict(checkpoint={}), rows)), \
             patch.object(queue.archive_matrix, "_get",side_effect=get), \
             patch.object(queue.archive_matrix, "_load",return_value=(packet,self.values,None)):
            with self.assertRaisesRegex(ValueError, "Replay mismatch"):
                queue.priority(root,"key",root)

    def test_product_types_and_reset_periods(self):
        for symbol, product, mode, target in [
            ("DGP","etn","monthly_target",2), ("ERX","etf","daily_target",2),
            ("MINT","etf","active",None), ("IAU","trust","physical",None),
            ("USO","commodity_pool","futures",None), ("BIL","etf","index_tracking",1)]:
            isin, name = instrument_rules.REVIEW[symbol][:2]
            info = instrument_rules.classify(dict(code=symbol, name=name, isin=isin,
                currency="USD", population="active", identities=1))
            self.assertEqual((info["product"],info["strategy"],info["objective"]), (product,mode,target))
