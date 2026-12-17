"""Frozen calendar, leakage, annual accounting and offline P19 replay."""

from argparse import Namespace
from copy import deepcopy
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import explore, explore_strategy as trials, explore_studies, strategy_walk as walk
from quantlab.codec import digest, json_bytes


def fixture(days):
    # SPY gains during warm-up, loses half on the entry close and halves
    # again at the first February fill. Only the latter is earned.
    panel = {}
    for symbol in ("SPY", "BIL"):
        rows = []
        for day in days:
            price = 100
            if symbol == "SPY":
                if "2016-12-30" <= day < "2017-01-03":
                    price = 200
                if "2017-02-01" <= day < "2018-01-02":
                    price = 50
            rows.append(dict(date=day, close=str(price), total_index=str(D(price) / 100),
                             cash="0" if rows else None, split="1" if rows else None,
                             total_return=str(D(price) / previous - 1) if rows else None))
            previous = price
        panel[symbol] = rows
    return panel


class StrategyWalkTests(unittest.TestCase):
    def test_real_calendar_synthetic_signal_timing(self):
        days = walk.sessions()
        panel = fixture(days)
        for rule in ("momentum", "volatility"):
            plan = walk.policy(rule, "a" * 64)
            self.assertEqual(len(plan["folds"]), 9)
            self.assertEqual(len(plan["fills"]), 108)
            self.assertEqual(plan["fills"][0]["signal_date"], "2016-12-30")
            self.assertEqual(plan["fills"][0]["fill_date"], "2017-01-03")
            self.assertEqual(plan["fills"][-1]["fill_date"], "2025-12-01")
            rows = deepcopy(panel["SPY"])
            expected = walk.decisions(rows, plan)
            for row in rows:
                if row["date"] >= "2021-02-01":
                    row["total_index"] = "999"
            revised = walk.decisions(rows, plan)
            until = [x for x in expected if x["fill_date"] <= "2021-02-01"]
            self.assertEqual(revised[:len(until)], until)
            self.assertNotEqual(expected, revised)

    def set_short_window(self):
        days = explore.sessions_for(date(2015, 12, 31), date(2018, 1, 3))
        self.enterContext(patch.object(walk, "sessions", return_value=days))
        return fixture(days)

    def test_reconcile_fills_and_annual_boundaries(self):
        panel = self.set_short_window()
        result = walk.evaluate(panel, walk.policy("momentum", "a" * 64))
        entry, switch = result["decisions"][:2]
        self.assertEqual(D(entry["spy_weight"]), D(".8"))
        self.assertEqual(D(switch["spy_weight"]), 0)
        ledger = {r["date"]: r for r in result["ledgers"]["strategy"]}
        self.assertEqual(D(ledger["2017-01-03"]["gross_return"]), 0)
        self.assertAlmostEqual(D(ledger["2017-02-01"]["gross_return"]), D("-.4"), delta=D("1e-45"))
        self.assertEqual(D(ledger["2018-01-02"]["gross_return"]), 0)
        first, second = result["folds"]
        self.assertLess(D(first["strategy"]["total_return"]), D("-.4"))
        self.assertEqual(D(second["strategy"]["total_return"]), 0)
        self.assertEqual(D(second["strategy"]["max_drawdown"]), 0)
        self.assertAlmostEqual(D(second["benchmark"]["total_return"]), D(2) / 3)
        self.assertEqual(D(second["benchmark"]["cost_usd"]), 0)
        self.assertEqual(D(second["strategy"]["mean_spy_weight"]), 0)

    def test_calendar_and_parameter_tampering(self):
        panel = self.set_short_window()
        plan = walk.policy("volatility", "b" * 64)
        with self.assertRaisesRegex(ValueError, "settings"):
            walk.evaluate(panel, dict(plan, fee_bp="0"))
        panel["SPY"].pop(7)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            walk.evaluate(panel, plan)

    def test_private_freeze_run_and_replay(self):
        panel = self.set_short_window()
        root = Path(self.enterContext(TemporaryDirectory()))
        folder = root / "strategies"
        for loc in (folder, root / "studies"):
            loc.mkdir(mode=0o700)
        source = explore_studies._put(root / "studies", dict(results={"nasdaq": {}}, research_authorized=False))
        origin = self.enterContext(patch.object(trials, "_provenance", return_value=dict(dirty=False, commit="a")))
        load = self.enterContext(patch.object(trials, "_panel", return_value=(panel, ["historical"])))

        def invoke(step, **fields):
            return trials._process(root, folder, Namespace(step=step, **fields))

        freeze = invoke("freeze", source_sha256=source, rule="volatility")
        load.assert_not_called()
        origin.return_value["commit"] = "b"
        with self.assertRaisesRegex(ValueError, "revision"):
            invoke("run", sha256=freeze["sha256"])
        origin.return_value["commit"] = "a"
        result = invoke("run", sha256=freeze["sha256"])
        self.assertTrue(Path(result["results"]).read_text().startswith("<!doctype html>"))
        receipt = explore_studies._get(folder, result["sha256"])
        self.assertFalse(receipt["research_authorized"])
        self.assertEqual(invoke("replay", sha256=result["sha256"])["state"], "REPLAY_VERIFIED")
        receipt["result"]["summary"]["strategy"]["turnover"] = "0"
        changed = explore_studies._put(folder, receipt)
        with self.assertRaisesRegex(ValueError, "differs"):
            invoke("replay", sha256=changed)
        with self.assertRaisesRegex(ValueError, "checksum"):
            (folder / (changed + ".json")).write_bytes(json_bytes(receipt) + b" ")
            invoke("replay", sha256=changed)

    def test_missing_control_cannot_score(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        (root / "studies").mkdir(mode=0o700)
        with patch.object(explore_studies, "replay", return_value=dict(results={})), \
                self.assertRaisesRegex(ValueError, "control"):
            trials._panel(root, digest(b"x"))
