"""Frozen calendar, leakage, annual accounting and offline P19 replay."""

from argparse import Namespace
from copy import deepcopy
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quantlab import strategy_audit, explore, explore_strategy as trials, explore_studies, strategy_walk as walk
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

    def test_raw_audit_rejects_consistent_but_wrong_orders_and_fold_results(self):
        panel = self.set_short_window()
        for rule in ("momentum", "volatility"):
            plan = walk.policy(rule, "a" * 64)
            choices = walk.decisions(panel["SPY"], plan)
            choices[0]["spy_weight"] = "0.1"
            # Accounting could execute the wrong target perfectly. Reconstruct
            # from raw prices, without consulting the signal function.
            with patch.object(walk, "decisions", return_value=choices), self.assertRaisesRegex(
                    ValueError, "Incorrect strategy target"):
                walk.evaluate(panel, plan)
        body = walk.evaluate(panel, plan)
        for field in ("max_drawdown", "mean_spy_weight", "turnover", "cost_usd", "total_return"):
            damaged = deepcopy(body)
            damaged["folds"][1]["benchmark"][field] = "99"
            with self.assertRaisesRegex(ValueError, field):
                strategy_audit.verify(panel, damaged)
        body["decisions"][0]["signal_date"] = body["decisions"][0]["fill_date"]
        with self.assertRaisesRegex(ValueError, "signal window"):
            strategy_audit.verify(panel, body)

    def test_signals_use_economic_returns_across_splits_and_cash(self):
        panel = self.set_short_window()
        # Last two warm-up sessions. The split has zero economic impact.
        # A $1 payment on a $50 close contributes exactly a 2% return.
        rows = panel["SPY"]
        rows[251].update(close="50", split="2")
        rows[252].update(close="50", cash="1", total_index="1.02", total_return="0.02")
        for r in rows[253:]:
            r.update(close="50", cash="0", total_index="1.02", total_return="0")
        for rule, statistic, weight in (("momentum", ".02", ".8"), ("volatility", ".04", ".8")):
            body = walk.evaluate(panel, walk.policy(rule, "b" * 64))
            self.assertAlmostEqual(D(body["decisions"][0]["statistic"]), D(statistic), delta=D("1e-45"))
            self.assertEqual(D(body["decisions"][0]["spy_weight"]), D(weight))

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
        # Refuse a re-hashed result pointing at an altered freeze record.
        plan = explore_studies._get(folder, freeze["sha256"])
        plan["creator"]["dirty"] = True
        bad = dict(receipt, plan_sha256=explore_studies._put(folder, plan))
        with self.assertRaisesRegex(ValueError, "freeze record"):
            invoke("replay", sha256=explore_studies._put(folder, bad))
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
