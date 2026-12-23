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
