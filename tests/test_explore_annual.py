"""P26 study and publication boundary with synthetic prices and a stand-in P25 receipt."""

from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import allocation_grid, allocation_tradeoffs, explore_annual as study, forecast_model, strategy_walk
from quantlab.codec import digest, json_bytes
from test_robust_cases import panel


class AnnualWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.folder = cls.root / "annual"
        cls.creator = dict(dirty=False, commit="fixture")
        cls.enterClassContext(patch.object(study, "_provenance", return_value=cls.creator))
        data = panel()
        slots = strategy_walk.schedule(strategy_walk.sessions(), "volatility")
        forecasts, results = {}, {}
        for symbol in study.SYMBOLS:
            data[symbol] = data["SPY"]
            pair = {symbol: data[symbol], "BIL": data["BIL"]}
            predictions = forecast_model.predict(pair, slots, symbol=symbol)
            forecasts[symbol] = dict(predictions=predictions)
            rows = allocation_grid.evaluate(pair, symbol, predictions, "0")
            accounts = {k: dict(ledger_sha256=digest(json_bytes(v))) for k, v in rows.items()}
            training = dict(cost_bp=5, analysis=allocation_tradeoffs.evaluate(rows), accounts=accounts)
            results[symbol] = [training, dict(cost_bp=15)]
            del rows
        transfers = cls.root / "transfers"
        prior = study._put(transfers, dict(policy={}))
        link = study._put(transfers, dict(plan_sha256=prior, result=dict(results=forecasts)))
        allocations = cls.root / "allocations"
        common = dict(source_sha256="a"*64, transfer_sha256=link, fixed_percent=list(range(0, 81, 10)))
        policy = dict(common, reset_dates=[s["fill_date"] for s in slots], fee_bp="5",
                      extra_slippage_bp=["0", "10"], starting_cash_usd="10000", terminal_sale=False,
                      symbols=list(study.SYMBOLS), rolling_months=36, tie_tolerance="1e-40",
                      comparison="ewma", reserve="BIL")
        plan = study._put(allocations, dict(policy=policy))
        warnings = ["Synthetic source", "</li><img src='https://example.invalid'>"]
        body = dict(common, results=results, warnings=warnings, research_authorized=False,
                    retrospective=True, prospective_approved=False)
        packet = dict(result=body, research_authorized=False, plan_sha256=plan)
        cls.pin = study._put(allocations, packet)
        cls.read = cls.enterClassContext(patch.object(study.explore_allocations, "replay", return_value=packet))
        cls.enterClassContext(patch.object(study.explore_transfer, "_panels", return_value=(data, warnings)))
        cls.plan = cls.step("freeze", allocation_sha256=cls.pin)["sha256"]
        cls.read.assert_not_called()
        cls.output = cls.step("run", sha256=cls.plan)
        cls.saved = study._get(cls.folder, cls.output["sha256"])

    @classmethod
    def step(cls, step, **params):
        return study.process(cls.root, cls.folder, Namespace(step=step, **params))

    def test_study_and_offline_report(self):
        for result in self.saved["result"]["results"].values():
            self.assertEqual(len(result["choices"]), 6)
            self.assertTrue(all(r["through"] < r["fill_date"] for r in result["choices"]))
            self.assertEqual([r["cost_bp"] for r in result["cases"]], [5, 15])
            for case in result["cases"]:
                self.assertEqual(len(case["accounts"]), 4)
                self.assertEqual(case["years"][0]["pairs"]["initial"]["outcome"], "tie")
        html = Path(self.output["results"]).read_text()
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("<img", html)
        self.assertIn(self.output["sha256"], html)
        self.assertIn(self.pin, html)

    def test_reject_changed_cost_or_revision_before_score(self):
        frozen = study._get(self.folder, self.plan)
        frozen["policy"]["training_cost_bp"] = 15
        with patch.object(study.explore_allocations, "replay") as read:
            with self.assertRaisesRegex(ValueError, "protocol"):
                self.step("run", sha256=study._put(self.folder, frozen))
            with patch.dict(self.creator, commit="other"), self.assertRaisesRegex(ValueError, "revision"):
                self.step("run", sha256=self.plan)
            read.assert_not_called()

    def test_reject_shifted_source_calendar_before_freeze(self):
        folder = self.root / "allocations"
        packet = study._get(folder, self.pin)
        plan = study._get(folder, packet["plan_sha256"])
        plan["policy"]["reset_dates"][0] = "2017-01-04"
        packet["plan_sha256"] = study._put(folder, plan)
        with self.assertRaisesRegex(ValueError, "training calendar"):
            self.step("freeze", allocation_sha256=study._put(folder, packet))

    def test_changed_training_receipt_and_ledger_fail(self):
        with patch.dict(self.read.return_value, research_authorized=True):
            with self.assertRaisesRegex(ValueError, "Changed P25"):
                self.step("run", sha256=self.plan)
        training = self.read.return_value["result"]["results"]["SPY"][0]
        with patch.object(allocation_grid, "evaluate", return_value={"ewma": []}):
            with self.assertRaisesRegex(ValueError, "Training accounts"):
                study._choices({}, "SPY", [], training)

    def test_replay_before_publication(self):
        changed = deepcopy(self.saved)
        changed["result"]["results"]["SPY"]["choices"][1]["weight_percent"] = 99
        key = study._put(self.folder, changed)
        with patch.object(study, "_evaluate", return_value=self.saved["result"]):
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                self.step("replay", sha256=key)
            self.assertEqual(self.step("replay", sha256=self.output["sha256"]),
                             dict(self.output, state="REPLAY_VERIFIED"))
        self.assertFalse((self.folder / (key + ".html")).exists())


if __name__ == "__main__":
    try:
        AnnualWorkflowTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(AnnualWorkflowTests.output["results"]).read_bytes())
    finally:
        AnnualWorkflowTests.doClassCleanups()
