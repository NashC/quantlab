"""Read-only dashboard behavior using invented inputs only."""

import csv
import json
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab.cli import FIXTURES, _calculate
from quantlab.codec import digest
from quantlab.contracts import DataKind, Stage
from quantlab.dashboard import (
    _calendar_coverage, _drawdown_source, _validate_episodes, archived, dashboard, payload, render, stress_results,
)
from quantlab.dashboard.demo import demo_files
from quantlab.lineage import ROOT
from quantlab.records import attempt, complete, list_runs, publish


class DashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = demo_files()

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.home = self.directory / "archive"

    def fixture_run(self):
        inputs = {name: (ROOT / "tests" / "fixtures" / name).read_bytes() for name in FIXTURES}
        with attempt(self.home, "fixture", DataKind.SYNTHETIC, Stage.EXPLORATORY) as (run, started):
            result, _, files = _calculate("fixture", inputs, started["recorded_at_utc"], run.name)
            files["inputs/private"] = b"exclude this private input"
            complete(run, started, artifacts=publish(run, files), provenance={"commit": "abc"},
                     snapshot_sha256=result.snapshot_sha256)
        return run

    def test_archived_view_keeps_weights_and_does_not_write_events_or_embed_inputs(self):
        run = self.fixture_run()
        view = archived(self.home, run.name)
        self.assertEqual(view["provider"], "invented")
        self.assertIsNone(view["diagnostics"])
        self.assertIsNone(view["replay"])
        self.assertEqual(view["decisions"][1]["previous"], "SPY")
        self.assertEqual(view["decisions"][1]["target"], "BIL")
        self.assertAlmostEqual(view["wealth"][0][-1], 101.898051, places=6)
        args = Namespace(run=run.name, out=self.directory / "fixture.html")
        with redirect_stdout(StringIO()):
            dashboard(args, self.home)
        self.assertNotIn("exclude this private input", args.out.read_text())
        self.assertEqual(len(list(list_runs(self.home))), 1)
        self.assertEqual(args.out.stat().st_mode & 0o077, 0)
        with self.assertRaises(FileExistsError):
            dashboard(args, self.home)
        args.out = self.home / "fixture.html"
        with self.assertRaisesRegex(ValueError, "outside"):
            dashboard(args, self.home)

    def test_provider_requires_a_matching_archived_snapshot(self):
        run = self.fixture_run()
        record = run / "02-completed.json"
        receipt = json.loads(record.read_bytes())
        path = run / "artifacts/snapshot.json"
        snapshot = json.loads(path.read_bytes())
        snapshot["manifest"]["snapshot_sha256"] = "0" * 64
        path.write_text(json.dumps(snapshot))
        receipt["artifacts"]["snapshot.json"] = digest(path.read_bytes())
        record.write_text(json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "Snapshot does not match"):
            archived(self.home, run.name)
        del receipt["artifacts"]["snapshot.json"]
        record.write_text(json.dumps(receipt))
        self.assertNotIn("provider", archived(self.home, run.name))

    def test_rejects_modified_and_inconsistent_artifacts(self):
        run = self.fixture_run()
        path = run / "artifacts" / "ledger.csv"
        path.write_bytes(path.read_bytes().replace(b"synthetic", b"market", 1))
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            archived(self.home, run.name)
        with self.assertRaisesRegex(ValueError, "identities"):
            payload({name: (path.parent / name).read_bytes() for name in ("ledger.csv", "metrics.json")})

    def test_demo_is_bounded_and_preserves_reported_metrics(self):
        files = self.demo
        view = payload(files)
        self.assertEqual(view["metrics"]["data_kind"], "synthetic")
        self.assertEqual(view["dates"][0], "2008-01-07")
        self.assertEqual(view["dates"][-1], "2015-12-31")
        self.assertEqual(view["diagnostics"], json.loads(files["diagnostics.json"]))
        for i, p in enumerate(view["metrics"]["portfolios"]):
            self.assertEqual(view["wealth"][i][-1], float(p["ending_wealth_usd"]))
            self.assertEqual(min(view["losses"][i]), -float(p["max_drawdown"]))
        page = render({**view, "report": "</script><script>unsafe()"})
        self.assertNotIn("</script><script>unsafe()", page)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("/*DATA*/", page)

    def test_exact_drawdown_rows_preserve_ties_and_sub_float_recoveries(self):
        days = ["initial_cash", *(date(2026, 12, d) for d in range(14, 19))]
        path = list(map(Decimal, ("100", "100", "80", "80", "99.999999999999999999", "100")))
        self.assertEqual(_drawdown_source(path, days), dict(
            peak=0, trough=1, recovery=4, peakUSD="100", troughUSD="80", recoveryUSD="100"))
        self.assertIsNone(_drawdown_source(path[:2], days[:2]))
        # The final value rounds to 100.0 in the chart but does not recover.
        self.assertIsNone(_drawdown_source(path[:-1], days[:-1])["recovery"])
        self.assertEqual(_drawdown_source(path[1:], days[:-1])["peak"], -1)

    def test_drilldowns_reject_contradictory_saved_results(self):
        metrics = json.loads(self.demo["metrics.json"])
        metrics["portfolios"][0]["cagr"] = "0.5"
        with self.assertRaisesRegex(ValueError, "Saved CAGR"):
            payload({**self.demo, "metrics.json": json.dumps(metrics).encode()})
        info = json.loads(self.demo["diagnostics.json"])
        info["drawdowns"]["trend"]["trough"] = "1900-01-01"
        with self.assertRaisesRegex(ValueError, "Saved drawdown"):
            payload({**self.demo, "diagnostics.json": json.dumps(info).encode()})

    def test_partial_months_use_exchange_sessions_and_detect_interior_gaps(self):
        def _partial_months(sessions):
            return _calendar_coverage(sessions)["partialMonths"]

        # Good Friday closed the exchange on March 29. The 30th and 31st were a weekend.
        march = [f"2024-03-{d:02d}" for d in range(1, 29) if date(2024, 3, d).weekday() < 5]
        self.assertEqual(_partial_months(["2024-02-29", *march, "2024-04-01"]), ["2024-02", "2024-04"])
        self.assertEqual(_partial_months(march[:5] + march[6:]), ["2024-03"])
        self.assertEqual(_calendar_coverage(march[:5] + march[6:])["sessionBreaks"], [5])
        self.assertNotIn("sessionBreaks", _calendar_coverage(march))
        self.assertEqual(_partial_months(march[:-1]), ["2024-03"])
        self.assertEqual(_partial_months(march[1:]), ["2024-03"])

    def test_attribution_checks_use_archived_precision_and_individual_years(self):
        for change in ("timing", "net", "years", "removed"):
            info = json.loads(self.demo["diagnostics.json"])
            terms = info["attribution"]
            if change == "years":
                years = info["annual_log_excess_vs_mix"]
                a, b = list(years)[:2]
                years[a], years[b] = years[b], years[a]
            elif change == "removed":
                info["remaining_log_excess"] = "0"
            else:
                # Below binary64 resolution. Alter both sides in the second
                # case to make a sum-only check pass despite wrong balances.
                for key in (["timing"] if change == "timing" else ["timing", "relative_log_growth"]):
                    terms[key] = str(Decimal(terms[key]) + Decimal("1e-22"))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "reconcile"):
                payload({**self.demo, "diagnostics.json": json.dumps(info).encode()})

    def test_episode_boundaries_include_entry_and_open_losses(self):
        days = ["2026-12-14", "2026-12-15", "2026-12-16"]
        first = dict(peak="initial_cash", trough=days[0], recovery=days[1])
        final = dict(peak=days[1], trough=days[2], recovery=None)
        _validate_episodes([first, final], days)
        for events in ([dict(first, peak="missing")], [dict(first, recovery=days[0])],
                       [dict(final, trough="missing")], [final, first], [first, first]):
            with self.subTest(events=events), self.assertRaisesRegex(ValueError, "ledger sessions"):
                _validate_episodes(events, days)

    def test_stress_screen_uses_unrounded_cost_only_for_execution_variants(self):
        info = json.loads(self.demo["diagnostics.json"])
        for variant in info["stresses"].values():
            variant["comparison"]["buy_hold_spy"].update(relief="0.00001", cost="0.020000000000000001")
        info["stresses"]["delay"]["comparison"]["buy_hold_spy"]["cost"] = "0.02"
        self.assertEqual(stress_results(info), {"180": True, "220": True, "fee": False, "delay": True})
        info["stresses"]["180"]["comparison"]["buy_hold_spy"]["relief"] = "0"
        del info["stresses"]["delay"]
        info["stresses"]["220"]["warnings"] = ["test warning"]
        view = payload({**self.demo, "diagnostics.json": json.dumps(info).encode()})
        results = {label: (passed, value) for label, _, passed, value in view["checks"]}
        self.assertIsNone(view["stresses"]["delay"])
        self.assertEqual(results["Stress tests"], (False, "1 of 4"))
        self.assertEqual(results["Liquidity warnings"], (False, 1))
        self.assertEqual(view["diagnostics"]["screen"], info["screen"])

    def test_dashboard_rejects_inconsistent_accounting_and_episode_figures(self):
        for field, bad_value, message in (("drawdown", "0", "drawdown"), ("target", "BIL", "holdings")):
            rows = list(csv.DictReader(StringIO(self.demo["ledger.csv"].decode())))
            first = next(row for row in rows if row["portfolio"] == "trend")
            self.assertEqual(first["target"], "SPY")
            first[field] = bad_value
            ledger = StringIO()
            writer = csv.DictWriter(ledger, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                payload({**self.demo, "ledger.csv": ledger.getvalue().encode()})

        metrics = json.loads(self.demo["metrics.json"])
        metrics["portfolios"][1]["ending_wealth_usd"] = "10000"
        with self.assertRaisesRegex(ValueError, "Portfolio metrics"):
            payload({**self.demo, "metrics.json": json.dumps(metrics).encode()})
        diagnostics = json.loads(self.demo["diagnostics.json"])
        diagnostics["episodes"][0]["relief"] = "0.1"
        with self.assertRaisesRegex(ValueError, "Saved SPY declines"):
            payload({**self.demo, "diagnostics.json": json.dumps(diagnostics).encode()})
