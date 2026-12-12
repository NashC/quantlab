"""Independent hand cases and black-box tests for the exploratory CLI."""

import csv
import json
import os
import subprocess
import sys
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from quantlab.calendar import weekly_schedule, xnys
from quantlab.codec import digest, json_bytes

ROOT = Path(__file__).resolve().parents[2]


def read_json(path: Path):
    return json.loads(path.read_bytes())


class SprintOneAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.archive = Path(directory.name) / "archive"
        self.env = dict(os.environ, QL_HOME=str(self.archive))

    def cli(self, *args: str, error: str | None = None):
        completed = subprocess.run(
            [sys.executable, "-m", "quantlab", *args], cwd=ROOT, capture_output=True, text=True, env=self.env,
        )
        if error is None:
            self.assertEqual(completed.returncode, 0, completed.stderr)
        else:
            self.assertEqual(completed.returncode, 1, completed.stdout)
            self.assertIn(error, completed.stderr)
        return completed.stdout

    def entries(self, operation: str) -> list[dict]:
        return [
            entry for line in self.cli("records").splitlines() if (entry := json.loads(line))["operation"] == operation
        ]

    def path(self, entry: dict) -> Path:
        return self.archive / "runs" / entry["run_id"] / "artifacts"

    def test_hand_accounting_trace_and_replay(self) -> None:
        self.cli("fixture", "--clock", "2026-12-12T00:00:00Z")
        receipt, = self.entries("fixture")
        self.assertEqual(receipt["recorded_at_utc"], "2026-12-12T00:00:00+00:00")
        report_path = self.path(receipt)
        metrics = read_json(report_path / "metrics.json")
        self.assertEqual(metrics["data_kind"], "synthetic")
        self.assertEqual(metrics["stage"], "exploratory")
        self.assertEqual(metrics["trend_exit_cycles"], {
            "completed_count": 0, "completed": [], "open_exit_session": "2026-12-21",
        })
        self.assertEqual(read_json(report_path / "decisions.json")["availability_basis"], "synthetic_fixture")
        expected = {"trend": "101.898051", "buy_hold_spy": "96.938776", "buy_hold_80_20": "99.991020"}
        for summary in metrics["portfolios"]:
            self.assertAlmostEqual(
                Decimal(summary["ending_wealth_usd"]), Decimal(expected[summary["portfolio"]]),
                delta=Decimal("0.000001"),
            )
        with (report_path / "ledger.csv").open(newline="") as source:
            rows = {(row["portfolio"], row["session"]): row for row in csv.DictReader(source)}
        for day in ("2026-12-15", "2026-12-16"):
            self.assertEqual(Decimal(rows["trend", day]["wealth_after_fees_usd"]), 100)
        switch = rows["trend", "2026-12-21"]
        self.assertEqual(Decimal(switch["wealth_before_fees_usd"]), 100)
        self.assertEqual(Decimal(switch["spy_weight_for_interval"]), 1)
        self.assertEqual(Decimal(switch["bil_weight_after_close"]), 1)
        self.assertEqual(Decimal(switch["bil_raw_fill"]), 110)
        self.assertAlmostEqual(Decimal(switch["fees_usd"]), Decimal("0.099950025"), places=8)
        mix = rows["buy_hold_80_20", "2026-12-22"]
        self.assertNotEqual(Decimal(mix["spy_weight_after_close"]), Decimal("0.8"))

        self.cli("decide", "--run", receipt["run_id"], "--disposition", "finish", "--note", "test",
                 error="completed market development run")
        replay = ("replay", "--run", receipt["run_id"], "--snapshot", receipt["snapshot_sha256"])
        self.assertIn("matched all archived artifacts", self.cli(*replay))
        completed_path = report_path.parent / "02-completed.json"
        completed = completed_path.read_bytes()
        report = report_path / "report.md"
        original_report = report.read_bytes()
        report.write_bytes(original_report + b"\nEdited comparison.\n")
        # An edited report can match its receipt hash and still differ from the computed result.
        edited = json.loads(completed)
        edited["artifacts"]["report.md"] = digest(report.read_bytes())
        completed_path.write_bytes(json_bytes(edited))
        self.cli(*replay, error="Replay differs from the original report.md")
        completed_path.write_bytes(completed)
        report.write_bytes(original_report)
        raw = report_path / "inputs" / "accounting-bars.csv"
        raw.write_bytes(raw.read_bytes() + b"\n")
        self.cli(*replay, error="Archived artifact hash mismatch")
        self.assertEqual(
            [entry["status"] for entry in self.entries("replay")], ["completed", "failed", "failed"],
        )

    def register(self) -> str:
        spec = ROOT / "specs" / "trend-v1.toml"
        prior = self.archive.parent / "prior.toml"
        prior.write_text(
            'experiment = "trend-v1"\nstatus = "owner_recorded"\nrecorded_at_utc = 2000-01-01T00:00:00Z\n'
            'owner_prior = "Invented test prior"\ndecision_this_could_change = "Test workflow"\n'
            'prior_knowledge_and_trials = "Synthetic test only"\npersonal_data_access_basis = "Invented inputs"\n'
        )
        self.cli("register", str(spec), "--prior", str(prior))
        registration, = [entry for entry in self.entries("register") if entry["status"] == "completed"]
        return registration["run_id"]

    def test_registration_gate_development_bounds_and_owner_decision(self) -> None:
        spec = ROOT / "specs" / "trend-v1.toml"
        bundle = self.archive.parent / "generated-prices"
        missing = "846b657a-d4ed-4c64-b125-c6d8121e62e9"
        self.cli("develop", "--registration", missing, "--bundle", str(bundle),
                 error="Complete a valid registration")
        self.cli("prepare-development", "--registration", missing, "--source", str(bundle),
                 error="Complete a valid registration")
        self.cli("register", str(spec), "--prior", str(ROOT / "specs" / "owner-prior.example.toml"),
                 error="Complete the dated owner prior")
        registration_id = self.register()
        bundle.mkdir()
        raw, adjusted = self.synthetic_exports(bundle)
        develop = ("develop", "--registration", registration_id, "--bundle", str(bundle))
        raw_path = bundle / "raw.csv"
        for corruption, message in (
            ("SPY,2016-01-04,100,100,100,100,1000000\n", "outside registered span"),
            ("SPY,2015-12-31,100,100,100,100,1000000\n", "Duplicate export session"),
            ("BIL,2007-01-04,100,100,100,100,1000000\n", "outside registered span"),
            ("", "different symbol/session keys"),
        ):
            raw_path.write_text(raw + corruption if corruption else raw[:raw.rfind("\n", 0, -1) + 1])
            self.cli(*develop, error=message)
        # If both variants miss the same session, paired keys still match.
        raw_path.write_text("\n".join(line for line in raw.splitlines() if ",2015-12-31," not in line) + "\n")
        self.write_adjusted(bundle, adjusted, remove_end=True)
        self.cli(*develop, error="does not cover every regular session")
        raw_path.write_text(raw.replace("SPY,2008-01-04,98,98,98,98,", "SPY,2008-01-04,0,0,0,0,"))
        self.write_adjusted(bundle, adjusted)
        self.cli(*develop, error="finite positive export fields")
        raw_path.write_text(raw)
        bundle_manifest = bundle / "bundle.toml"
        original_manifest = bundle_manifest.read_text()
        bundle_manifest.write_text("retrieved_at_utc = 2000-01-01T00:00:00Z\n" + original_manifest)
        self.cli(*develop, error="Development exports must be obtained after registration")
        bundle_manifest.write_text(original_manifest.replace('value = "2"', 'value = "3"', 1))
        self.cli(*develop, error="Adjustment factor does not match the action")
        bundle_manifest.write_text(original_manifest)
        swapped = {
            **adjusted, "SPY": "".join(
                "symbol," + line if index == 0 else "BIL," + line
                for index, line in enumerate(adjusted["SPY"].splitlines(keepends=True))
            ),
        }
        self.write_adjusted(bundle, swapped)
        self.cli(*develop, error="Ticker column disagrees with the ZIP member name")
        self.write_adjusted(bundle, adjusted)
        self.cli(*develop)
        entries = self.entries("develop")
        successful, = [entry for entry in entries if entry["status"] == "completed"]
        self.assertTrue(all(not self.path(entry).exists() for entry in entries if entry["status"] == "failed"))
        decisions = read_json(self.path(successful) / "decisions.json")["decisions"]
        first, second, third = decisions[:3]
        self.assertEqual(first["schedule"]["signal_session"], "2008-01-04")
        self.assertEqual(first["schedule"]["fill_session"], "2008-01-07")
        self.assertEqual(first["target_symbol"], "BIL")
        self.assertEqual(Decimal(first["signal_adjusted_close"]), Decimal(first["trailing_mean"]))
        self.assertEqual(len(first["signal_sources"]), 200)
        self.assertEqual(second["target_symbol"], "SPY")
        self.assertEqual(third["schedule"]["fill_session"], "2008-01-22")
        snapshot = read_json(self.path(successful) / "snapshot.json")
        self.assertEqual(snapshot["retrieval_time_basis"], "import_receipt_upper_bound")
        self.assertEqual({check["symbol"] for check in snapshot["action_checks"]}, {"SPY", "BIL"})
        for check in snapshot["action_checks"]:
            self.assertEqual(Decimal(check["observed_prior_to_current_factor"]), Decimal("0.98"))
            self.assertEqual(Decimal(check["expected_prior_to_current_factor"]), Decimal("0.98"))
        metrics = read_json(self.path(successful) / "metrics.json")
        self.assertEqual(metrics["trend_exit_cycles"]["completed_count"], 0)
        self.assertEqual(metrics["trend_exit_cycles"]["open_exit_session"], "2008-01-22")
        decide = ("decide", "--run", successful["run_id"], "--disposition", "finish", "--note", "Test decision")
        self.cli(*decide, error="Complete a matching replay")
        self.cli("replay", "--run", successful["run_id"], "--snapshot", successful["snapshot_sha256"])
        report = self.path(successful) / "report.md"
        preserved = report.read_bytes()
        report.write_bytes(preserved + b"\nChanged since replay\n")
        self.cli(*decide, error="Archived artifact hash mismatch: report.md")
        report.write_bytes(preserved)
        self.cli(*decide)
        recorded, = [entry for entry in self.entries("develop") if entry["run_id"] == successful["run_id"]]
        self.assertEqual(recorded["owner_decision"]["owner_disposition"], "finish")
        replay, = self.entries("replay")
        self.assertEqual(recorded["owner_decision"]["replay_run_id"], replay["run_id"])
        self.assertEqual(recorded["owner_decision"]["report_sha256"], digest(preserved))

    def test_prepares_existing_full_exports_and_replays_without_them(self) -> None:
        registration = self.register()
        source = self.archive.parent / "full-exports"
        source.mkdir()
        raw, adjusted = self.synthetic_exports(source)
        raw_zip = "SPY_BIL_day_raw.zip"
        raw_members = {}
        for symbol, initial_day in (("SPY", "2006-12-29"), ("BIL", "2007-06-08")):
            body = "\n".join(line.split(",", 1)[1] for line in raw.splitlines() if line.startswith(f"{symbol},"))
            raw_members[symbol] = (
                "time,open,high,low,close,volume\n"
                f"{initial_day},old,old,old,old,old\n{body}\n"
                "2016-01-04,reserved,reserved,reserved,reserved,reserved\n"
            )
        self.write_zip(source / raw_zip, raw_members)
        adjusted["SPY"] += "2016-01-04,reserved,reserved,reserved,reserved,reserved,reserved,reserved\n"
        header, body = adjusted["BIL"].split("\n", 1)
        adjusted["BIL"] = f"{header}\n2007-06-08,old,old,old,old,old,old,old\n{body}"
        self.write_adjusted(source, adjusted)
        manifest = source / "bundle.toml"
        manifest.write_text(
            "retrieved_at_utc = 2020-06-01T00:00:00Z\n" + manifest.read_text().replace('"raw.csv"', f'"{raw_zip}"')
        )
        original_hashes = {name: digest((source / name).read_bytes()) for name in (raw_zip, "adjusted.zip")}
        self.cli("prepare-development", "--registration", registration, "--source", str(source))
        prepared, = self.entries("prepare-development")
        artifacts = self.path(prepared)
        selection = read_json(artifacts / "selection.json")
        self.assertEqual(selection["retrieved_at_utc"], "2020-06-01T00:00:00+00:00")
        self.assertEqual({name: info["original_sha256"] for name, info in selection["files"].items()}, original_hashes)
        self.assertEqual({name: digest((source / name).read_bytes()) for name in original_hashes}, original_hashes)
        for name, originals in ((raw_zip, raw_members), ("adjusted.zip", adjusted)):
            bounded_zip = artifacts / "export" / name
            lineage = selection["files"][name]
            self.assertEqual(lineage["selected_sha256"], digest(bounded_zip.read_bytes()))
            with ZipFile(bounded_zip) as archive:
                self.assertEqual(archive.namelist(), [member["name"] for member in lineage["members"]])
                for member in lineage["members"]:
                    original = originals[member["name"].split("_")[0]].encode()
                    selected = archive.read(member["name"])
                    self.assertEqual(member["original_sha256"], digest(original))
                    self.assertEqual(member["selected_sha256"], digest(selected))
                    original_lines = original.splitlines()
                    self.assertEqual(selected.splitlines()[1:], [
                        original_lines[number] for number in member["original_row_numbers"]
                    ])
                    self.assertNotIn(b"reserved", selected)
                    self.assertNotIn(b",old,", selected)
        source.rename(source.with_name("archived-originals"))
        develop = ("develop", "--registration", registration, "--prepared", prepared["run_id"])
        receipt_path = artifacts.parent / "02-completed.json"
        original_receipt = receipt_path.read_bytes()
        receipt = json.loads(original_receipt)
        receipt["snapshot_sha256"] = "0" * 64
        receipt_path.write_bytes(json_bytes(receipt))
        self.cli(*develop, error="Development snapshot differs from the preparation receipt")
        receipt = json.loads(original_receipt)
        extra = b"outside development archive\n"
        extra_path = artifacts / "export" / "full-history.csv"
        extra_path.write_bytes(extra)
        receipt["artifacts"]["export/full-history.csv"] = digest(extra)
        receipt_path.write_bytes(json_bytes(receipt))
        self.cli(*develop, error="only bundle.toml and its two named exports")
        extra_path.unlink()
        receipt_path.write_bytes(original_receipt)
        self.cli(*develop)
        attempts = self.entries("develop")
        self.assertEqual([entry["status"] for entry in attempts], ["failed", "failed", "completed"])
        self.assertTrue(all(not self.path(entry).exists() for entry in attempts[:2]))
        run = attempts[-1]
        self.assertEqual(run["snapshot_sha256"], prepared["snapshot_sha256"])
        snapshot = read_json(self.path(run) / "snapshot.json")
        self.assertEqual(snapshot["preparation"], selection)
        for check in snapshot["action_checks"]:
            source_row = check["action_raw_source"]
            member, = [
                item for item in selection["files"][raw_zip]["members"]
                if item["selected_sha256"] == source_row["sha256"]
            ]
            original_row = member["original_row_numbers"][source_row["row_number"] - 1]
            original_day = raw_members[check["symbol"]].splitlines()[original_row].split(",")[0]
            self.assertEqual(original_day, check["session"])
        self.cli("replay", "--run", run["run_id"], "--snapshot", run["snapshot_sha256"])

    @classmethod
    def synthetic_exports(cls, bundle: Path) -> tuple[str, dict[str, str]]:
        """Build flat invented returns with one above-mean close and two sampled payouts."""
        (bundle / "bundle.toml").write_text(
            'raw_file = "raw.csv"\nadjusted_file = "adjusted.zip"\nsource_url = "https://marilux.dev/en/data"\n'
            'terms_reference = "Synthetic test"\n[settings]\nprovider = "Marilux"\nfrequency = "daily"\n'
            'session = "regular"\ntimezone = "America/New_York"\ncurrency = "USD"\nvolume_basis = "as_traded_shares"\n'
            'raw_adjustment = "unadjusted"\nadjusted_adjustment = "splits_and_dividends"\n'
            '[[actions]]\nsymbol = "SPY"\nsession = 2007-12-05\nkind = "distribution"\n'
            'value = "2"\nsource = "Invented action"\n'
            '[[actions]]\nsymbol = "BIL"\nsession = 2007-12-05\nkind = "distribution"\n'
            'value = "2"\nsource = "Invented action"\n'
        )
        cal = xnys(date(2007, 1, 3), date(2015, 12, 31))
        raw = StringIO()
        raw.write("symbol,date,open,high,low,close,volume\n")
        adjusted = {}
        for symbol, start in (("BIL", "2007-07-02"), ("SPY", "2007-01-03")):
            buffer = StringIO()
            buffer.write("time,open,high,low,close,volume,vwap,trades\n")
            for session in cal.sessions_in_range(start, "2015-12-31"):
                day = session.date().isoformat()
                price = 100 if day < "2007-12-05" else 98
                adjustment = 98
                if day == "2008-01-11" and symbol == "SPY":
                    price = 125
                    adjustment = 125
                raw.write(f"{symbol},{day},{price},{price},{price},{price},1000000\n")
                timestamp = day if symbol == "SPY" else f"{day} 00:00:00"
                buffer.write(f"{timestamp},{adjustment},{adjustment},{adjustment},{adjustment},1000000,{adjustment},100\n")
            adjusted[symbol] = buffer.getvalue()
        cls.write_adjusted(bundle, adjusted)
        return raw.getvalue(), adjusted

    @staticmethod
    def write_adjusted(bundle: Path, adjusted: dict[str, str], remove_end: bool = False) -> None:
        if remove_end:
            adjusted = {
                symbol: "\n".join(line for line in rows.splitlines() if not line.startswith("2015-12-31")) + "\n"
                for symbol, rows in adjusted.items()
            }
        SprintOneAcceptance.write_zip(bundle / "adjusted.zip", adjusted)

    @staticmethod
    def write_zip(path: Path, members: dict[str, str]) -> None:
        with ZipFile(path, "w") as archive:
            for symbol, rows in members.items():
                archive.writestr(f"{symbol}_daily.csv", rows)

    def test_holiday_early_close_and_dst(self) -> None:
        calendar = xnys(date(2026, 12, 24), date(2026, 12, 28))
        decision, = weekly_schedule(calendar, date(2026, 12, 24), date(2026, 12, 28))
        self.assertEqual(decision.cutoff_utc, datetime(2026, 12, 27, 23, tzinfo=UTC))
        self.assertEqual(decision.fill_session, date(2026, 12, 28))
        self.assertEqual(calendar.session_close("2026-12-24"), datetime(2026, 12, 24, 18, tzinfo=UTC))
        spring = xnys(date(2026, 3, 6), date(2026, 3, 9))
        decision, = weekly_schedule(spring, date(2026, 3, 6), date(2026, 3, 9))
        self.assertEqual(decision.cutoff_utc, datetime(2026, 3, 8, 22, tzinfo=UTC))
