"""Exercise the real export and verify its results independently from the ledger."""

import json
from math import prod
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab.dashboard.stress import COSTS, PASSIVE, _summary, _verify
from quantlab.execution import execute


class StressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as tmp:
            archive = Path(tmp) / "archive"
            page = Path(tmp) / "stress.html"
            subprocess.run([sys.executable, "-B", "-m", "quantlab", "dashboard", "--stress",
                            "--out", str(page)], check=True, capture_output=True,
                           env=dict(os.environ, QL_HOME=str(archive)))
            cls.archive_created = archive.exists()
            cls.mode = page.stat().st_mode & 0o777
            cls.html = page.read_text()
            cls.data = json.loads(cls.html.split('id="stress-data">')[1].split("</script>")[0])

    def test_export_is_private_synthetic_and_disjoint_from_archived_runs(self):
        self.assertFalse(self.archive_created)
        self.assertTrue(self.data["synthetic"])
        self.assertEqual(self.mode, 0o600)
        self.assertIn("default-src 'none'", self.html)
        self.assertNotIn("/*DATA*/", self.html)
        conflict = subprocess.run([sys.executable, "-B", "-m", "quantlab", "dashboard", "--stress",
                                   "--run", "anything"], capture_output=True, text=True)
        self.assertNotEqual(conflict.returncode, 0)
        self.assertIn("not allowed", conflict.stderr)

    def test_reconstruct_all_episodes_schedules_and_cost_sums(self):
        paths, checks = self.data["paths"], self.data["checks"]
        self.assertEqual(checks["paths"], len(paths))
        self.assertEqual(len(paths), 456)
        self.assertEqual(checks["marks"], 121296)
        self.assertLess(checks["max_wealth_error_usd"], 1e-6)
        for key, p in paths.items():
            case, step, method, cost, extra = key.split("/")
            n = 499 if case == "walk" else 252
            self.assertEqual(len(p["wealth"]), n+1)
            self.assertEqual(p["fills"], [0]+[i+int(extra) for i in range(int(step) or n, n, int(step) or n)])
            self.assertEqual(p["unfilled"], [])
            periods = p["periods"]
            self.assertEqual([r["filled"] for r in periods], p["fills"])
            self.assertEqual([r["through"] for r in periods], p["fills"][1:]+[n])
            self.assertAlmostEqual(sum(r["fees"] for r in periods), p["paid"], places=9)
            self.assertAlmostEqual(prod(1+r["gain"] for r in periods), p["wealth"][-1]/100000, places=12)
            for r in periods:
                self.assertEqual(r["filled"], r["scheduled"] + (int(extra) if r["scheduled"] else 0))
            self.assertAlmostEqual(p["paid"], p["commission"]+p["slippage"]+p["spread"], places=9)
            free = paths[f"{case}/{step}/{method}/free/{extra}"]
            if cost == "free":
                self.assertEqual(p["paid"], 0)
            else:
                self.assertLess(p["wealth"][-1], free["wealth"][-1])
            # Peak wealth includes the opening cash before any acquisition costs.
            highs = [max(100000, max(p["wealth"][:i+1])) for i in range(n+1)]
            losses = [v/h - 1 for v,h in zip(p["wealth"], highs, strict=True)]
            trough = losses.index(min(losses))
            recovered = next((i for i in range(trough+1,n+1) if p["wealth"][i] >= highs[trough]), None)
            self.assertEqual(p["peak"], next((i for i in range(trough,-1,-1)
                                            if p["wealth"][i] == highs[trough]), None))
            self.assertAlmostEqual(p["loss"], min(losses), places=12)
            self.assertEqual((p["trough"], p["recovery"]), (trough, recovered), key)

    def test_aggregate_contributions_and_walk_estimates_on_all_paths(self):
        paths = self.data["paths"]
        for key, path in paths.items():
            attribution = path["attribution"]
            assets = attribution["assets"]
            self.assertAlmostEqual(sum(r["net"] for r in assets.values()), path["wealth"][-1]-100000)
            self.assertAlmostEqual(sum(r["fees"] for r in assets.values()), path["paid"])
            if key.startswith("walk/"):
                for period, outcome in zip(attribution["periods"], path["periods"], strict=True):
                    self.assertAlmostEqual(period["total"]["period_contribution"], outcome["gain"])
                    self.assertAlmostEqual(sum(m["period_contribution"] for m in period["assets"].values()),
                                           outcome["gain"])
                for symbol, summary in assets.items():
                    for metric in ("net", "gross", "fees", "contribution"):
                        self.assertAlmostEqual(sum(p["assets"][symbol][metric] for p in attribution["periods"]),
                                               summary[metric])
            else:
                self.assertNotIn("periods", attribution)
        self.assertEqual(len(self.data["confidence"]), 12)
        for key, report in self.data["confidence"].items():
            control, cost, delay = key.split("/")
            base = paths["walk/63/" + key]
            self.assertEqual(report["family_size"], 2)
            for method, trial in report["trials"].items():
                self.assertEqual(set(trial["sensitivity"]), {"5", "42"})
                path = paths[f"walk/63/{method}/{cost}/{delay}"]
                gaps = [a["gain"]-b["gain"] for a,b in zip(path["periods"],base["periods"],strict=True)]
                self.assertEqual(sum(g > 0 for g in gaps), trial["wins"])
                for p, gap in zip(trial["periods"],gaps,strict=True):
                    self.assertAlmostEqual(gap, p["excess"])
                def daily(record):
                    values = record["wealth"].copy()
                    for r in record["periods"]:
                        values[r["filled"]] += r["fees"]
                    return [b/a-1 for a,b in zip(values,values[1:])]
                self.assertAlmostEqual((sum(daily(path))-sum(daily(base)))/499, trial["mean_daily_excess"])

    def test_refits_use_same_histories_and_match_all_original_paths(self):
        grid = self.data["refits"]
        self.assertEqual(set(grid), {f"{cost}/{delay}" for cost in COSTS for delay in (0, 2)})
        self.assertEqual(len({v["starts_sha256"] for v in grid.values()}), 1)
        for setting, report in grid.items():
            self.assertEqual(report["snapshot_sha256"], self.data["snapshot"])
            self.assertEqual((report["draws"], report["decisions"]), (99, 8))
            self.assertEqual(setting, f"{report['cost']}/{report['delay']}")
            self.assertEqual(report["rates"], self.data["costs"][report["cost"]])
            for method, trial in report["trials"].items():
                path = self.data["paths"][f"walk/63/{method}/{setting}"]
                for control, row in trial["benchmarks"].items():
                    ref = self.data["paths"][f"walk/63/{control}/{setting}"]
                    self.assertAlmostEqual(row["observed_drawdown_cushion"], path["loss"] - ref["loss"])
                    self.assertAlmostEqual(row["observed_net_return_gap"],
                                           (path["wealth"][-1]-ref["wealth"][-1])/float(self.data["cash"]))
                    for sample in (row["refit"], row["frozen"]):
                        wins, safer = sample["positive_net_gaps"], sample["smaller_losses"]
                        both = sample["higher_return_and_smaller_loss"]
                        self.assertLessEqual(both, min(wins, safer))
                        self.assertGreaterEqual(both, max(0, wins+safer-report["draws"]))

    def test_hold_uses_final_fit_and_exact_phase_multiples(self):
        for case, spec in self.data["scenarios"].items():
            for method, targets in self.data["weights"].items():
                dollars = {s: 100000*float(w) for s,w in targets[-1].items()}
                path = self.data["paths"][f"{case}/0/{method}/free/0"]
                i = 0
                for phase in spec["phases"]:
                    for s in dollars:
                        dollars[s] *= 1+float(phase["targets"][s])
                    i += phase["sessions"]
                    fast = self.data["paths"][f"{case}_fast/0/{method}/free/0"]
                    self.assertAlmostEqual(sum(dollars.values()), path["wealth"][i], places=8)
                    self.assertAlmostEqual(sum(dollars.values()), fast["wealth"][i], places=8)

    def test_recovery_uses_actual_cash_and_last_equal_high(self):
        for cash in (D(100), D(500000)):
            rows = tuple(dict.fromkeys(PASSIVE, D(r)) for r in ("0", "-.2", ".25", "-.1"))
            result = _summary(execute(rows, {0: PASSIVE}, starting_cash=cash))
            self.assertEqual((result["peak"], result["trough"], result["recovery"]), (1, 2, 3))
            self.assertLess(result["wealth"][-1], cash)
            charged = _summary(execute(rows, {0: PASSIVE}, starting_cash=cash, commission_bps=D(1)))
            self.assertIsNone(charged["peak"])
            self.assertIsNone(charged["recovery"])

    def test_replay_rejects_corruption_and_flat_path_has_no_recovery(self):
        rows = (dict.fromkeys(PASSIVE, D(0)),)
        targets = {0: PASSIVE}
        original = execute(rows, targets)
        flat = _summary(original)
        self.assertIsNone(flat["trough"])
        self.assertIsNone(flat["recovery"])
        for edit in (dict(commission=D(1)), dict(spread=D(-1)), dict(ending_wealth=D("NaN")),
                     dict(slippage=D(1)), dict(fees=D(".10")), dict(turnover=D(2)), dict(max_drawdown=D("-.1")), dict(unfilled=(1,))):
            with self.assertRaisesRegex(ValueError, "failed independent replay"):
                _verify(rows, targets, 0, COSTS["free"], replace(original, **edit))
        for edit in (dict(wealth=D("NaN")), dict(commission=D("NaN")), dict(traded=D("NaN")),
                     dict(holdings=dict.fromkeys(PASSIVE,D(0))), dict(wealth=D(99999)), dict(fees=D(".01")), dict(drawdown=D("-.1")), dict(decision=1)):
            bad = replace(original, ledger=(original.ledger[0], replace(original.ledger[1], **edit)))
            with self.assertRaisesRegex(ValueError, "replay diverged"):
                _verify(rows, targets, 0, COSTS["free"], bad)
