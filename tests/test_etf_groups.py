from unittest import TestCase
from unittest.mock import patch

import numpy as np

from quantlab.etf_groups import diversify


class AssetGroupsTests(TestCase):
    def setUp(self):
        assets = ["Unknown", "Equity", "Equity", "Fixed income", "Unknown", "Commodity", "Equity"]
        self.labels = [dict(asset=a, flagged=False) for a in assets]
        self.history = np.tile(np.arange(len(assets)) / 100, (252, 1))
        self.controls = dict(asset_cap=100, flagged_cap=100, correlation=0)

    def test_passes_aligned_columns_and_labels_and_restores_order(self):
        order = [1, 3, 5, 0, 2, 4, 6]
        result = np.arange(7, dtype=float) / 100
        with patch("quantlab.etf_groups.etf_replace.select", return_value=result) as select:
            out = diversify(self.history, self.labels, 4, self.controls)
        history, labels, top, controls = select.call_args.args
        np.testing.assert_array_equal(history, self.history[:, order])
        self.assertEqual(labels, [self.labels[i] for i in order])
        self.assertEqual((top, controls), (4, self.controls))
        np.testing.assert_array_equal(out[order], result)

    def test_unknowns_share_one_slot_per_round(self):
        out = diversify(self.history, self.labels, 5, self.controls)
        np.testing.assert_allclose(out, [.2, .2, .2, .2, 0, .2, 0])

    def test_flagged_skipped_and_replaced_in_group_order(self):
        self.labels[1]["flagged"] = True
        out = diversify(self.history, self.labels, 3, dict(self.controls, flagged_cap=0))
        np.testing.assert_allclose(out, [1/3, 0, 0, 1/3, 0, 1/3, 0])

    def test_refuses_label_truncation(self):
        with self.assertRaises(ValueError):
            diversify(self.history, self.labels[:-1], 3, self.controls)

    def test_asset_cap_counts_unknown_as_one_group_and_retains_cash(self):
        out = diversify(self.history, self.labels, 5, dict(self.controls, asset_cap=20))
        np.testing.assert_allclose(out, [.2, .2, 0, .2, 0, .2, 0])
        self.assertAlmostEqual(out.sum(), .8)

    def test_correlation_uses_returns_in_group_order(self):
        history = np.random.default_rng(58).normal(0., .01, self.history.shape)
        history[:, 3] = history[:, 1]
        out = diversify(history, self.labels, 2, dict(self.controls, correlation=90))
        np.testing.assert_allclose(out, [0, .5, 0, 0, 0, .5, 0])
