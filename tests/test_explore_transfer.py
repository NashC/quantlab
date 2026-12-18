"""P24 protocol, replay and synthetic end-to-end transfer across four symbols."""

from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_forecast, explore_transfer as study, transfer_forecast, transfer_report
from test_explore_forecast import fixture


class TransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.folder = cls.root / "transfers"
        pin, inputs = fixture(cls.root)
        cls.creator = dict(dirty=False, commit="fixture")
        for module in (study, explore_forecast):
            cls.enterClassContext(patch.object(module, "_provenance", return_value=cls.creator))
        cls.enterClassContext(patch.object(explore_forecast.explore_robustness, "replay_panel", return_value=inputs))

        def source(step, **kwargs):
            return explore_forecast.process(cls.root, cls.root / "forecasts", Namespace(step=step, **kwargs))

        cls.pin = source("run", sha256=source("freeze", robustness_sha256=pin)["sha256"])["sha256"]
        cls.source = study._get(cls.root / "forecasts", cls.pin)
        cls.data = {**inputs[2], **{symbol: deepcopy(inputs[2]["SPY"]) for symbol in study.STUDIES}}
        ready = dict(quality_sha256="a"*64, checkpoint={"id": 21}, studies={
            name: dict(bundle_sha256=str(i)*64) for i, name in enumerate(study.STUDIES.values(), 1)})
        screen = study._put(cls.root / "studies", ready)
        packet = dict(readiness_sha256=screen, results=dict.fromkeys(study.STUDIES.values()))
        cls.source["result"]["source_sha256"] = study._put(cls.root / "studies", packet)
        cls.pin = study._put(cls.root / "forecasts", cls.source)
        cls.rebuild = cls.enterClassContext(patch.object(explore_forecast, "replay", return_value=cls.source))
        cls.frozen = cls.step("freeze", forecast_sha256=cls.pin)["sha256"]
        cls.rebuild.assert_not_called()
        cls.output = cls.step("run", sha256=cls.frozen)

    @classmethod
    def step(cls, name, **kwargs):
        data = cls.data, ["Synthetic", "</li><img src='https://example.invalid'>"]
        with patch.object(study, "_panels", return_value=data):
            return study.process(cls.root, cls.folder, Namespace(step=name, **kwargs))

    def test_exact_replay_excludes_spy_from_screen_count(self):
        summary = self.step("replay", sha256=self.output["sha256"])
        self.assertEqual(summary, dict(self.output, state="REPLAY_VERIFIED"))
        result = study._get(self.folder, summary["sha256"])["result"]
        self.assertEqual(result["transfers"], ["QQQ", "GLD", "EFA"])
        self.assertNotIn("SPY", summary["passed"])
        self.assertEqual(set(result["results"]), set(transfer_forecast.SYMBOLS))
        for symbol, item in result["results"].items():
            self.assertEqual(len(item["accounts"]), 6)
            self.assertEqual(len(item["accuracy"]["windows"]), 107)
            self.assertEqual(len(item["predictions"]), 108)
            if symbol != "SPY":
                self.assertNotEqual(item["accounts"][0]["ledger_sha256"],
                                    result["results"]["SPY"]["accounts"][0]["ledger_sha256"])
        page = Path(summary["results"]).read_text()
        self.assertIn(summary["sha256"], page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("<img", page)

    def test_shared_terms_and_checkpoint_must_match(self):
        policy = study._get(self.folder, self.frozen)["policy"]
        def bundle(symbol, marker=0):
            rows = [dict(market="US", code=k, terms=marker) for k in ("SPY", "BIL", symbol)]
            return (dict(checkpoint=policy["checkpoint"], histories=rows),
                    dict(bundle_sha256=policy["bundles"][symbol], quality_sha256=policy["quality_sha256"],
                         database_state="caught_up"))
        names = list(policy["bundles"])
        for altered in ("terms", "checkpoint", "symbol", "pin"):
            data = [bundle(s) for s in names]
            rows, meta = data[-1]
            if altered == "terms":
                rows["histories"][0]["terms"] = 1
            elif altered == "checkpoint":
                rows["checkpoint"] = {}
            elif altered == "symbol":
                rows["histories"][2]["code"] = "BIL"
            else:
                meta["bundle_sha256"] = "0"*64
            with self.subTest(altered=altered), patch.object(study.explore_inputs, "read_bundle", side_effect=data):
                with self.assertRaisesRegex(ValueError, "histories|bundle"):
                    study._panels(self.root, policy)

    def test_changed_rule_revision_and_receipt_links(self):
        plan = study._get(self.folder, self.frozen)
        plan["policy"]["transfers"].pop()
        self.rebuild.reset_mock()
        with self.assertRaisesRegex(ValueError, "protocol"):
            self.step("run", sha256=study._put(self.folder, plan))
        with patch.dict(self.creator, commit="other"), self.assertRaisesRegex(ValueError, "revision"):
            self.step("run", sha256=self.frozen)
        packet = study._get(self.folder, self.output["sha256"])
        packet["result"]["forecast_sha256"] = "b"*64
        with self.assertRaisesRegex(ValueError, "links"):
            self.step("replay", sha256=study._put(self.folder, packet))
        self.rebuild.assert_not_called()

    def test_dashboard_rechecks_individual_criteria_and_passive_control(self):
        packet = study._get(self.folder, self.output["sha256"])
        item = packet["result"]["results"]["GLD"]
        checks = item["review"]["checks"]
        with patch.dict(checks, wealth_15bp=not checks["wealth_15bp"]):
            with self.assertRaisesRegex(ValueError, "screen"):
                transfer_report.render(packet)
        for account in item["accounts"]:
            account["summary"].update(ending_wealth_usd="10000", max_drawdown="0.2")
            if account["key"] == "ewma":
                account["summary"].update(ending_wealth_usd="11000", max_drawdown="0.15")
            elif account["key"] == "passive":
                account["summary"].update(ending_wealth_usd="12000", max_drawdown="0.25")
        self.assertEqual(transfer_report._outcomes(item, "0"), ("+$1,000.00", "+5.00 pp"))
        self.assertEqual(transfer_report._outcomes(item, "0", "passive"), ("−$1,000.00", "+10.00 pp"))

    def test_changed_spy_path_stops_before_transfer(self):
        packet = study._get(self.folder, self.output["sha256"])
        actual = packet["result"]["results"]["SPY"]
        study._replication(self.source["result"], actual)
        with patch.dict(actual["accounts"][1]["summary"], mean_weight="0.999"):
            with self.assertRaisesRegex(ValueError, "replication"):
                study._replication(self.source["result"], actual)
        actual["accounts"][-1]["ledger_sha256"] = "f"*64
        with self.assertRaisesRegex(ValueError, "replication"):
            study._replication(self.source["result"], actual)


if __name__ == "__main__":
    try:
        TransferTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(TransferTests.output["results"]).read_bytes())
    finally:
        TransferTests.doClassCleanups()
