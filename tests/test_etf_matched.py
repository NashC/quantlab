"""End-to-end synthetic checks of signal timing and matched ETF portfolios."""
from unittest import TestCase

import numpy as np

from quantlab import etf_matched, rotation_dates


class MatchedTests(TestCase):
    def test_same_signal_new_fill_and_flat_cash(self):
        window = dict(start_year=2025, end_year=2025)
        days = rotation_dates.sessions(window)
        start = rotation_dates.entry(window)
        names = [f"A{n:02d}" for n in range(40)]
        items = [dict(code=s, asset_class="Equity", leverage="amplified",
                      direction="long", classification_review="issuer_review") for s in names]
        packet = dict(days=days, symbols=names, instruments=items, window=window,
                      publication=dict(warnings=0))
        data = np.random.default_rng(816).normal(.0002,.01,(len(days)-1,len(names)))

        def study():
            return etf_matched.study(packet,data,np.ones_like(data),data[:,0],start)

        result = study()
        self.assertEqual(len(result["decisions"]),12)
        for kind in ("replacement","diversified","limited","flag_only"):
            a = result["accounts"][kind]
            self.assertAlmostEqual(a["mean_cash"],.9)
            for row in result["decisions"]:
                self.assertAlmostEqual(sum(row[kind].values()),.1)
            for key in ("matched_spy","matched_momentum"):
                for metric, value in a[key].items():
                    self.assertAlmostEqual(value, result["accounts"]["limited"][key][metric], places=8)
        # With exactly 20 candidates the Lab skips sorting all eligible funds.
        packet.update(symbols=names[:20], instruments=items[:20])
        exact = etf_matched.study(packet, data[:,:20], np.ones_like(data[:,:20]), data[:,0], start)
        self.assertEqual(exact["accounts"]["replacement"]["mean_replacements"],0)
        self.assertEqual(exact["accounts"]["diversified"]["full_fills"],0)
        packet.update(symbols=names, instruments=items)
        data[days.index(start)-1] = np.linspace(-.9,1.,len(names))
        changed = study()
        self.assertEqual(result["decisions"][0], changed["decisions"][0])
        self.assertNotEqual(result["decisions"][1], changed["decisions"][1])

    def test_trial_matches_fixed_design_and_rejects_hidden_settings(self):
        from quantlab import archive_strategy, etf_trials
        window = dict(start_year=2025,end_year=2025)
        days = rotation_dates.sessions(window)
        names = [f"B{i:02d}" for i in range(30)]
        items = [dict(code=s,asset_class=("Equity","Commodity","Currency")[i%3])
                 for i,s in enumerate(names)]
        packet = dict(days=days,symbols=names,instruments=items,window=window,publication=dict(warnings=0))
        data = np.random.default_rng(84).normal(.0003,.01,(len(days)-1,30))
        start = rotation_dates.entry(window)
        volume = np.ones_like(data)
        spy = data[:,0]
        ref = etf_matched.study(packet,data,volume,spy,start)
        plan = dict(settings=ref["settings"],symbols=names,start=start,end=days[-1],
                    trial=dict(rule="none",period=200,limits=etf_matched.LIMITS))
        def simulate(settings,adjust=None):
            return archive_strategy.simulate(days,names,data,settings,volume,spy,
                                              window=(start,days[-1]),adjust=adjust)
        output = etf_trials.run(plan,packet,data,spy,simulate)["trial"]
        self.assertEqual(output["walk"]["folds"],[])
        for label,row in output["rows"].items():
            expected = ref["accounts"]["original" if label=="screened" else label]
            for key,value in row["account"].items():
                self.assertAlmostEqual(value,expected[key],places=8)
        for bad in (dict(risk={}),dict(settings=dict(ref["settings"],delay=2))):
            with self.assertRaises(ValueError):
                etf_trials.run(dict(plan,**bad),packet,data,spy,simulate)
