from decimal import Decimal as D, localcontext
import unittest
from unittest.mock import patch

from quantlab import mix_diversification as study


class DiversificationTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(study.history_accounts, "sessions",
                                      return_value=["2010", "2011", "2012", "2013"]))
        self.data = {k: [D(0)] * 3 for k in (*study.COMPONENTS, "mix",
                                            *("omit_"+k for k in study.COMPONENTS))}

    def test_signed_shares_and_actual_mix_ratio(self):
        for k, scale in zip((*study.COMPONENTS, "mix"), (2, 3, -1, 0, 2)):
            self.data[k] = [D(".01")*scale*x for x in (-1, 0, 1)]
        with localcontext(prec=5):
            result = study.evaluate(self.data)
        self.assertAlmostEqual(D(result["ratio"]), D(".75"), places=80)
        self.assertEqual(D(result["correlation"]["equal"]["absolute"]), -1)
        self.assertIsNone(result["correlation"]["equal"]["volatility"])
        self.assertEqual([D(result["risk_shares"][k]) for k in study.COMPONENTS],
                         [D(".5"), D(".75"), D("-.25"), D(0)])
        self.assertAlmostEqual(float(result["volatility"]["mix"]), .02 * 252**.5)

    def test_zero_variance_and_hedges(self):
        self.data["equal"] = [D(".1"), D(0), D("-.1")]
        self.data["absolute"] = [-v for v in self.data["equal"]]
        self.data["mix"] = [D(".01")] * 3
        result = study.evaluate(self.data)
        self.assertIsNone(result["ratio"])
        self.assertTrue(all(s is None for s in result["risk_shares"].values()))

    def test_invalid_paths(self):
        for bad in ([D(0)], [D(0), D(0), D("NaN")], [D(0), D(0), D(-1)], [0, 0, 0]):
            with self.assertRaises(ValueError):
                study.evaluate(dict(self.data, omit_equal=bad))
        del self.data["mix"]
        with self.assertRaises(ValueError):
            study.evaluate(self.data)
