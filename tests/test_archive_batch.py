from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quantlab import archive_batch as batch, archive_matrix, archive_qualification


class BatchTests(TestCase):
    def setUp(self):
        self.enterContext(patch("quantlab.archive_hygiene.audit", side_effect=lambda *_: dict(
            checkpoint=self.source.return_value["checkpoint"], codes=["AAA","BBB","CCC"], summary={"listings": 3}, findings={})))
        self.enterContext(patch("quantlab.archive_action_review.audit", return_value=dict(
            summary={"checked": 3, "gap_over_1bp": 0}, findings={}, impact_bp=dict.fromkeys(["AAA","BBB","CCC"], 0.0))))
        root = Path(self.enterContext(TemporaryDirectory()))
        version = dict(dirty=False, commit="abc")
        self.app = SimpleNamespace(root=root, startup_provenance=version, source={}, archive_keys=set())
        self.version = self.enterContext(patch.object(batch, "_provenance", return_value=version))
        self.enterContext(patch.object(archive_matrix, "_provenance", return_value=version))
        self.source = self.enterContext(patch.object(archive_matrix, "_identity",
            return_value=dict(checkpoint={"responses": 1}, pin=None)))
        self.enterContext(patch.object(archive_qualification, "qualify", side_effect=self.qualify))
        self.plans = [self.plan(2024), self.plan(2025)]

    def qualify(self, source, days, emit):
        codes = ["AAA", "BBB", "CCC"]
        for i, code in enumerate(codes):
            rate = .001 * i
            emit(code, [dict(date=d, total_index=str((1+rate)**j), dollar_volume=1000000,
                             total_return=str(rate) if j else None) for j, d in enumerate(days)])
        return dict(checkpoint=self.source.return_value["checkpoint"], research_authorized=False,
                    instruments=[dict(code=n, state="READY", reasons=[]) for n in codes])

    def plan(self, year):
        window = dict(start_year=year, end_year=year)
        key = archive_matrix.browser(self.app, dict(action="qualify", **window))["matrix"]
        settings = dict(window, top_n=1, frequency="monthly", lookback=63, fee_bp=5,
                        ranking="momentum", min_dollar_volume=0)
        return dict(matrix=key, symbols=["AAA", "BBB"], settings=settings)

    def freeze(self, plans):
        return batch.browser(self.app, dict(action="freeze", plans=plans))["batch"]

    def step(self, key, index):
        return batch.browser(self.app, dict(action="step", batch=key, index=index))

    def test_restart_replay_and_receipt_binding(self):
        key = self.freeze(self.plans)
        self.assertEqual(key, self.freeze(self.plans))
        first = self.step(key, 0)
        self.assertEqual(first["state"], "COMPLETE")
        self.assertGreater(first["accounts"]["strategy"]["ending_wealth"], 10000)
        self.app.archive_keys.clear()
        self.assertEqual(first, self.step(key, 0))
        self.assertEqual(self.step(key, 1)["state"], "COMPLETE")
        self.assertFalse(self.app.archive_keys)
        folder = self.app.root / "archive-batches"
        (folder / f"{key}-1.index").write_bytes((folder / f"{key}-0.index").read_bytes())
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            self.step(key, 1)

    def test_failures_are_private_and_retained(self):
        key = self.freeze(self.plans)
        with patch.object(archive_matrix, "browser", side_effect=ValueError("/private/path")):
            first = self.step(key, 0)
        self.assertEqual(first["state"], "FAILED")
        self.assertNotIn("/private", str(first))
        self.assertEqual(first, self.step(key, 0))
        self.assertEqual(self.step(key, 1)["state"], "COMPLETE")

    def test_freeze_rejects_unqualified_and_mixed_inputs(self):
        a, b = self.plans
        self.source.return_value = dict(checkpoint={"responses": 2}, pin=None)
        for plans in ([], [a]*37, [a, a], [a, self.plan(2023)], [a, dict(b, symbols=["AAA", "CCC"])],
                      [dict(a, symbols=["AAA", "DDD"])], [dict(a, settings=b["settings"])],
                      [dict(a, settings=dict(a["settings"], top_n=3))]):
            with self.assertRaises(ValueError):
                self.freeze(plans)
        self.app.archive_keys.clear()
        with self.assertRaises(ValueError):
            self.freeze([a])

    def test_zero_volatility_trial_remains_in_batch(self):
        a, b = self.plans
        key = self.freeze([dict(a, settings=dict(a["settings"], ranking="risk_adjusted")), b])
        failed = self.step(key, 0)
        self.assertEqual(failed["state"], "FAILED")
        self.assertIn("volatility", failed["error"])
        self.assertEqual(self.step(key, 1)["total"], 2)
        self.assertEqual(self.step(key, 0), failed)

    def test_bad_index_and_revision(self):
        key = self.freeze(self.plans)
        for index in (-1, 2, True, 1.0):
            with self.assertRaises(ValueError):
                self.step(key, index)
        self.app.startup_provenance = self.version.return_value = dict(dirty=False, commit="def")
        with self.assertRaisesRegex(ValueError, "frozen revision"):
            self.step(key, 0)
