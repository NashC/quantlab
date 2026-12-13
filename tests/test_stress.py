"""Exercise the real export and verify its results independently from the ledger."""

import json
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
        self.assertEqual(len(paths), 240)
        self.assertEqual(checks["marks"], 66648)
        self.assertLess(checks["max_wealth_error_usd"], 1e-6)
        for key, p in paths.items():
            case, step, method, cost, extra = key.split("/")
            n = 499 if case == "walk" else 252
            self.assertEqual(len(p["wealth"]), n+1)
            self.assertEqual(p["fills"], [0]+[i+int(extra) for i in range(int(step) or n, n, int(step) or n)])
            self.assertEqual(p["unfilled"], [])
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
            self.assertAlmostEqual(p["loss"], min(losses), places=12)
            self.assertEqual((p["trough"], p["recovery"]), (trough, recovered), key)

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
                    self.assertAlmostEqual(sum(dollars.values()), path["wealth"][i], places=8)

    def test_replay_rejects_corruption_and_flat_path_has_no_recovery(self):
        rows = (dict.fromkeys(PASSIVE, D(0)),)
        targets = {0: PASSIVE}
        original = execute(rows, targets)
        flat = _summary(original)
        self.assertIsNone(flat["trough"])
        self.assertIsNone(flat["recovery"])
        for edit in (dict(fees=D(".10")), dict(turnover=D(2)), dict(max_drawdown=D("-.1")), dict(unfilled=(1,))):
            with self.assertRaisesRegex(ValueError, "failed independent replay"):
                _verify(rows, targets, 0, COSTS["free"], replace(original, **edit))
        for edit in (dict(wealth=D(99999)), dict(fees=D(".01")), dict(drawdown=D("-.1")), dict(decision=1)):
            bad = replace(original, ledger=(original.ledger[0], replace(original.ledger[1], **edit)))
            with self.assertRaisesRegex(ValueError, "replay diverged"):
                _verify(rows, targets, 0, COSTS["free"], bad)
