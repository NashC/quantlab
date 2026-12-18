"""Offline P25 receipt checks using a synthetic P24 source and real account calculations."""

from argparse import Namespace
from copy import deepcopy
from decimal import localcontext
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore_allocations as study, forecast_model, strategy_walk, transfer_evidence, transfer_portfolio
from test_robust_cases import panel


class AllocationWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.folder = cls.root / "allocations"
        cls.creator = dict(dirty=False, commit="fixture")
        cls.enterClassContext(patch.object(study, "_provenance", return_value=cls.creator))
        source = cls.root / "transfers"
        data = panel()
        days = strategy_walk.sessions()
        slots = strategy_walk.schedule(days, "volatility")
        links = dict(forecast_sha256="b"*64, source_sha256="c"*64, transfers=list(study.SYMBOLS[1:]),
                     bundles={s: str(i)*64 for i, s in enumerate(study.SYMBOLS[1:])})
        policy = dict(links, fills=slots, costs_bp=[5, 15], starting_cash_usd="10000", terminal_sale=False,
                      reserve="BIL")
        parent = study._put(source, dict(policy=policy))
        originals = {}
        for symbol in study.SYMBOLS:
            data[symbol] = data["SPY"]
            pair = {symbol: data[symbol], "BIL": data["BIL"]}
            predictions = forecast_model.predict(pair, slots, symbol=symbol)
            ledgers = transfer_portfolio.evaluate(pair, symbol, predictions)
            with localcontext(prec=80):
                accounts = [transfer_evidence._account(symbol, key, slip, rows, days[days.index(slots[0]["fill_date"]):])
                            for (key, slip), rows in ledgers.items()]
            originals[symbol] = dict(accounts=accounts, predictions=predictions)
        warnings = ["Synthetic P24 source", "</li><img src='https://example.invalid'>"]
        body = dict(links, results=originals, warnings=warnings, research_authorized=False,
                    prospective_approved=False, retrospective=True)
        packet = dict(result=body, research_authorized=False, plan_sha256=parent)
        cls.pin = study._put(source, packet)
        cls.read = cls.enterClassContext(patch.object(study.explore_transfer, "replay", return_value=packet))
        cls.enterClassContext(patch.object(study.explore_transfer, "_panels", return_value=(data, warnings)))
        cls.frozen = cls.step("freeze", transfer_sha256=cls.pin)["sha256"]
        cls.read.assert_not_called()
        cls.output = cls.step("run", sha256=cls.frozen)
        cls.packet = study._get(cls.folder, cls.output["sha256"])

    @classmethod
    def step(cls, name, **kwargs):
        return study.process(cls.root, cls.folder, Namespace(step=name, **kwargs))

    def test_all_accounts_windows_and_offline_page(self):
        result = self.packet["result"]
        self.assertEqual(result["transfer_sha256"], self.pin)
        self.assertEqual(result["fixed_percent"], list(range(0, 81, 10)))
        self.assertEqual(set(result["results"]), set(study.SYMBOLS))
        for cases in result["results"].values():
            self.assertEqual([c["cost_bp"] for c in cases], [5, 15])
            for case in cases:
                self.assertEqual(len(case["accounts"]), 12)
                self.assertEqual(len(case["analysis"]["windows"]), 73)
        page = Path(self.output["results"]).read_text()
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("<img", page)
        self.assertIn(self.output["sha256"], page)
        self.assertIn(self.pin, page)

    def test_frozen_assumptions_and_linked_receipts(self):
        plan = study._get(self.folder, self.frozen)
        plan["policy"]["fixed_percent"].pop()
        with patch.object(study.explore_transfer, "replay") as read:
            with self.assertRaisesRegex(ValueError, "protocol"):
                self.step("run", sha256=study._put(self.folder, plan))
            with patch.dict(self.creator, commit="other"), self.assertRaisesRegex(ValueError, "revision"):
                self.step("run", sha256=self.frozen)
            altered = deepcopy(self.packet)
            altered["result"]["transfer_sha256"] = "a"*64
            with self.assertRaisesRegex(ValueError, "links"):
                self.step("replay", sha256=study._put(self.folder, altered))
            read.assert_not_called()

    def test_changed_signal_date_rejected_before_freeze(self):
        folder = self.root / "transfers"
        receipt = study._get(folder, self.pin)
        parent = study._get(folder, receipt["plan_sha256"])
        slot = parent["policy"]["fills"][0]
        slot["signal_date"] = slot["fill_date"]
        receipt["plan_sha256"] = study._put(folder, parent)
        with self.assertRaisesRegex(ValueError, "original four-ETF"):
            self.step("freeze", transfer_sha256=study._put(folder, receipt))

    def test_changed_control_or_window_count_fails_closed(self):
        policy = study._get(self.folder, self.frozen)["policy"]
        account = self.packet["result"]["results"]["SPY"][0]
        rows = self.read.return_value["result"]["results"]["SPY"]["accounts"]
        with patch.dict(account["accounts"]["ewma"], ledger_sha256="e"*64):
            with self.assertRaisesRegex(ValueError, "differs from P24"):
                study._replicate(rows, account["accounts"], "0")
        with patch.dict(account["analysis"], any_fixed_windows=74), localcontext(prec=75):
            with self.assertRaisesRegex(ValueError, "rolling results"):
                study._check(account["accounts"], account["analysis"], policy)

    def test_replay_cannot_publish_a_changed_result(self):
        other = deepcopy(self.packet)
        other["result"]["results"]["GLD"][1]["accounts"]["fixed_40"]["max_drawdown"] = "0.8"
        changed = study._put(self.folder, other)
        # Reuse the genuine calculations from setUpClass to isolate the publication check.
        with patch.object(study, "_evaluate", return_value=self.packet["result"]):
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                self.step("replay", sha256=changed)
            self.assertEqual(self.step("replay", sha256=self.output["sha256"]),
                             dict(self.output, state="REPLAY_VERIFIED"))
        self.assertFalse((self.folder / (changed + ".html")).exists())


if __name__ == "__main__":
    try:
        AllocationWorkflowTests.setUpClass()
        Path(sys.argv[1]).write_bytes(Path(AllocationWorkflowTests.output["results"]).read_bytes())
    finally:
        AllocationWorkflowTests.doClassCleanups()
