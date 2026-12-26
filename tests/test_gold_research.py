import unittest

from quantlab.gold_lab import allocation
from quantlab.gold_gap_replay import reconstruct


class ResearchTests(unittest.TestCase):
    def test_order_and_cap(self):
        p=dict(symbols="BBB, AAA",weights="60 40",cap=60)
        self.assertEqual(allocation(p),{"BBB":.6,"AAA":.4})
        for changes in [dict(symbols="AAA aaa"),dict(weights="40 59"),dict(weights="100"),
                        dict(weights="NaN 50"),dict(cap=59),dict(weights="-5 105")]:
            with self.assertRaises(ValueError):
                allocation(dict(p,**changes))

    def test_guarded_cash(self):
        self.assertAlmostEqual(reconstruct(98,100,1,-.0101),-.01)
        for args in [(None,100,1,0),(98,100,1,-.02),(94,100,6,0),(0,100,1,0),
                     (99,100,1,float("nan")),(99,0,1,0)]:
            self.assertIsNone(reconstruct(*args))
