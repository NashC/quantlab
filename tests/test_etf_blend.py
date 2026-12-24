"""Sleeve aggregation and net execution checks."""
import json
from unittest import TestCase

import numpy as np

from quantlab.archive_strategy import _fill
from quantlab.etf_blend import combine, diagnostics


class BlendTests(TestCase):
    def test_overlapping_targets_retain_cash(self):
        core = np.array([.50,.25,0.])
        tactical = np.array([0.,.25,.15])
        result = combine(core,tactical,40)
        np.testing.assert_allclose(result,[.30,.25,.06])
        self.assertAlmostEqual(1-result.sum(), .6*.25+.4*.60)
        info = diagnostics(core,tactical,40)
        json.dumps(info,allow_nan=False)
        self.assertAlmostEqual(info["overlap"], .25)
        self.assertAlmostEqual(info["invested"], .61)
        self.assertAlmostEqual(info["largest_weight"], .30)
        self.assertAlmostEqual(info["effective_count"], .61**2/(.30**2+.25**2+.06**2))

    def test_no_trade_when_sleeves_exchange_holdings(self):
        a, b = np.eye(2)
        old = combine(a,b,50)
        new = combine(b,a,50)
        _, _, orders, fee, turnover = _fill(old*10000., 0., new, .0005)
        np.testing.assert_array_equal(orders,np.zeros(2))
        self.assertEqual((fee,turnover),(0.,0.))
        # Separate $5k accounts would each sell one fund and buy its replacement.
        gross_fees = sum(_fill(x*5000.,0.,y,.0005)[3] for x,y in ((a,b),(b,a)))
        self.assertAlmostEqual(gross_fees, 2*10000*.0005/1.0005)

    def test_endpoints_and_idle_cash(self):
        core, cash = np.array([.25,.75]), np.zeros(2)
        target = combine(core,cash,0)
        np.testing.assert_array_equal(target,core)
        self.assertFalse(np.shares_memory(target,core))
        np.testing.assert_array_equal(combine(core,cash,100),cash)
        self.assertEqual(diagnostics(core,cash,100),
                         dict(overlap=0., invested=0., effective_count=0., largest_weight=0.))
        self.assertAlmostEqual(diagnostics(core,core,75)["overlap"],1.)

    def test_reject_invalid_targets(self):
        for pct in (-1,101,True,50.5,50.,None):
            with self.assertRaises(ValueError):
                combine([1.],[1.],pct)
        for bad in ([],[.5,.5],[[1.]],[-.1],[1.01],[np.nan],[np.inf],["cash"]):
            with self.assertRaises(ValueError):
                combine([1.],bad,0)
