"""Hand-calculated discrepancies and offline snapshot comparisons."""

import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal, localcontext
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.cli import main
from quantlab.codec import json_bytes
from quantlab.data_verification import verify_series
from quantlab.history import capture
from quantlab.history_compare import compare_snapshots
from test_history import DAYS, END, eodhd, marilux
from test_history_qualification import paired


class SeriesTests(unittest.TestCase):
    def test_next_session_volume_and_same_day_negative_settlements(self):
        days = ["2024-01-12", "2024-01-16", "2024-01-17", "2024-01-18"]
        rows = [dict(date=d, settlement="-0.25", volume=str(v)) for d, v in zip(days, [10, 20, 30, 40])]
        new = [dict(r, settlement="-.250", volume=str(v)) for r, v in zip(rows, [20, 30, 30, 30])]
        report = verify_series(new, rows, sessions=days, fields=dict(settlement="exact", volume="exact"))
        self.assertEqual(report["status"], "REVIEW")
        self.assertEqual(report["fields"]["settlement"]["status"], "AGREE")
        volume = report["fields"]["volume"]
        self.assertEqual((volume["compared"], volume["differences"]), (4, 3))
        self.assertEqual(volume["adjacent_reference"], dict(previous=dict(checked=2, matches=1),
                                                           next=dict(checked=2, matches=2)))
        self.assertEqual(volume["examples"][0]["date"], days[0])
        self.assertFalse(report["research_authorized"])

    def test_joint_gap_does_not_disappear_or_create_adjacent_returns(self):
        days = [*DAYS, "2024-01-04", "2024-01-05"]
        rows = [dict(date=d, price="10") for d in (days[0], days[2], days[3])]
        report = verify_series(rows, rows, sessions=days, fields=dict(price="adjusted_return"))
        self.assertEqual(report["status"], "INCOMPLETE")
        for c in report["coverage"].values():
            self.assertEqual(c["missing_examples"], [days[1]])
        self.assertEqual(report["fields"]["price"]["compared"], 1)
        other = rows + [dict(date="2024-01-06", price="10")]
        report = verify_series(other, rows, sessions=days, fields=dict(price="exact"))
        self.assertEqual(report["status"], "REVIEW")
        self.assertEqual(report["coverage"]["candidate"]["unexpected_examples"], ["2024-01-06"])
        self.assertEqual(report["fields"]["price"]["compared"], 3)

    def test_anchoring_exact_boundary_and_tiny_breach(self):
        def check(price):
            new = [dict(date=d, adj=p) for d, p in zip(DAYS, ["1", price])]
            old = [dict(date=d, adj="50") for d in DAYS]
            return verify_series(new, old, sessions=DAYS, fields=dict(adj="adjusted_return"))

        with localcontext(prec=3):
            self.assertEqual(check("1.0001")["status"], "AGREE")
            result = check("1.00010000000000000000000000000000001")
        self.assertEqual(result["status"], "REVIEW")
        self.assertGreater(Decimal(result["fields"]["adj"]["examples"][0]["gap_bp"]), 1)

    def test_drift_that_reverses_before_the_last_close_cannot_pass(self):
        sessions = [*DAYS, "2024-01-04", "2024-01-05", "2024-01-08"]
        values = ["100", "100.008", "100.016", "100.008", "100"]
        left = [dict(date=d, adj=p) for d, p in zip(sessions, values)]
        right = [dict(date=d, adj="50") for d in sessions]
        result = verify_series(left, right, sessions=sessions, fields=dict(adj="adjusted_return"))
        field = result["fields"]["adj"]
        self.assertEqual((result["status"], field["status"], field["differences"]), ("REVIEW", "REVIEW", 0))
        self.assertEqual(field["max_abs_daily_gap_bp"], "0.8")
        self.assertEqual(field["peak_relative_gap"], dict(start=sessions[0], date=sessions[2], signed_bp="1.6"))
        self.assertEqual(field["drift_examples"], [field["peak_relative_gap"]])
        self.assertEqual((field["drift_count"], field["end_relative_gap_bp"]), (1, "0"))

    def test_no_drift_across_gap_but_later_run_is_checked(self):
        days = [*DAYS, "2024-01-04", "2024-01-05", "2024-01-08"]
        left = [dict(date=d, adj=p) for d, p in zip(days, ["5", "1", "100", "99.994", "99.988"])]
        right = [dict(date=d, adj="1") for d in days if d != DAYS[1]]
        result = verify_series(left, right, sessions=days, fields=dict(adj="adjusted_return"))
        field = result["fields"]["adj"]
        self.assertEqual((field["compared"], field["differences"], field["drift_count"]), (2, 0, 1))
        self.assertEqual(field["peak_relative_gap"], dict(start=days[2], date=days[-1], signed_bp="-1.2"))
        self.assertIsNone(field["end_relative_gap_bp"])
        self.assertEqual(result["status"], "REVIEW")
        single = verify_series(left[:1], right[:1], sessions=days[:1], fields=dict(adj="adjusted_return"))
        self.assertEqual(single["status"], "INCOMPLETE")
        self.assertIsNone(single["fields"]["adj"]["peak_relative_gap"])

    def test_relative_growth_uses_reference_and_preserves_negative_boundary(self):
        def compare(value):
            left = [dict(date=d, adj=p) for d, p in zip(DAYS, ["2", value])]
            right = [dict(date=d, adj=p) for d, p in zip(DAYS, ["100", "50"])]
            return verify_series(left, right, sessions=DAYS, fields=dict(adj="adjusted_return"))["fields"]["adj"]

        self.assertEqual(compare(".9999")["status"], "AGREE")
        above = compare(".999899999999999999999999999999999999")
        self.assertEqual((above["status"], above["differences"]), ("REVIEW", 0))
        self.assertLess(Decimal(above["end_relative_gap_bp"]), -1)
        below = compare(".999900000000000000000000000000000001")
        self.assertEqual(below["status"], "AGREE")
        self.assertGreater(Decimal(below["end_relative_gap_bp"]), -1)

    def test_late_percentage_outlier_and_unabridged_audit(self):
        days = [f"2024-01-{n:02d}" for n in range(1, 16)]
        left = [dict(date=d, value="1000001") for d in days[:7]] + [dict(date=days[7], value="1.02")]
        right = [dict(date=d, value="1000000") for d in days[:7]] + [dict(date=days[7], value="1")]
        report = verify_series(left, right, sessions=days, fields=dict(value="exact"))
        field = report["fields"]["value"]
        self.assertEqual(len(field["examples"]), 5)
        self.assertEqual(field["largest_difference"]["date"], days[0])
        self.assertEqual(field["largest_percent_difference"]["date"], days[7])
        self.assertEqual(field["over_one_percent_examples"], [
            dict(date=days[7], candidate="1.02", reference="1", gap_percent="2")])
        full = verify_series(left, right, sessions=days, fields=dict(value="exact"), all_differences=True)
        self.assertEqual(full["status"], report["status"])
        self.assertEqual(len(full["fields"]["value"]["examples"]), 8)
        self.assertEqual(full["coverage"]["candidate"]["missing_examples"], days[8:])
        self.assertEqual(full["coverage"]["candidate"]["rows_sha256"], report["coverage"]["candidate"]["rows_sha256"])

    def test_empty_or_ambiguous_and_malformed_observations(self):
        row = dict(date=DAYS[0], value="0")
        for rows in ([row, row], [dict(row, date=DAYS[1]), row], [dict(row, date="20240102")],
                     [dict(row, extra="1")], [{}], *([dict(row, value=v)] for v in (0, None, "NaN", "1e9"))):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                verify_series(rows, [], sessions=DAYS, fields=dict(value="exact"))
        for days, rule in (([], "exact"), (DAYS[::-1], "exact"), (DAYS, "unknown"), (DAYS, "adjusted_return")):
            with self.assertRaises(ValueError):
                verify_series([row], [], sessions=days, fields=dict(value=rule))
        self.assertEqual(verify_series([], [], sessions=DAYS, fields=dict(value="exact"))["status"], "INCOMPLETE")

    def test_bounded_examples_keep_worst_and_count_all(self):
        days = [f"2024-01-{x:02d}" for x in range(1, 10)]
        left = [dict(date=d, value=str(i)) for i, d in enumerate(days, 1)]
        right = [dict(r, value="0") for r in left]
        result = verify_series(left, right, sessions=days, fields=dict(value="diagnostic"))
        field = result["fields"]["value"]
        self.assertEqual((result["status"], len(field["examples"]), field["differences"]), ("UNVERIFIED", 5, 9))
        self.assertEqual((field["differences_from_zero"], field["differences_over_one_percent"]), (9, 0))
        self.assertEqual(field["largest_difference"]["date"], days[-1])

    def test_difference_size_is_diagnostic_only(self):
        left = [dict(date=d, value=v) for d, v in zip(DAYS, ["101", "-101.00000001"])]
        right = [dict(date=d, value=v) for d, v in zip(DAYS, ["100", "-100"])]
        field = verify_series(left, right, sessions=DAYS, fields=dict(value="exact"))["fields"]["value"]
        self.assertEqual((field["status"], field["differences"], field["differences_over_one_percent"]),
                         ("REVIEW", 2, 1))


class SnapshotComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "archive"
        self.old, self.manifest = capture(self.home, "Marilux", [marilux(self.base / "old", ["QQQ"])], END)
        self.new, _ = capture(self.home, "EODHD", [eodhd(self.base)], END)
        self.scope = dict(symbols=["QQQ"], start=date.fromisoformat(DAYS[0]), through=END)

    def test_cross_provider_replay_without_writes_and_cli_status(self):
        def files():
            return {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

        before = files()
        result = compare_snapshots(self.home, self.new, self.old, **self.scope)
        self.assertEqual(result["comparison"], "cross_provider")
        fields = result["funds"]["QQQ"]["fields"]
        self.assertEqual(fields["close"]["differences"], 2)
        self.assertEqual(fields["adjusted_close"]["status"], "AGREE")
        self.assertEqual(fields["volume"]["status"], "UNVERIFIED")
        self.assertEqual(fields["volume"]["differences"], 2)
        args = ["quantlab", "history", "compare", self.new, self.old, "--symbols", "QQQ",
                "--start", DAYS[0], "--through", DAYS[1]]
        with patch.dict(os.environ, QL_HOME=str(self.home)), patch("sys.argv", args), redirect_stdout(StringIO()) as out:
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(out.getvalue().encode(), json_bytes(result))
        with patch.dict(os.environ, QL_HOME=str(self.home)), patch("sys.argv", [*args, "--all-differences"]), \
                redirect_stdout(StringIO()) as full:
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 2)
        expanded = json.loads(full.getvalue())
        self.assertIsNone(expanded["funds"]["QQQ"]["example_limit"])
        self.assertEqual(expanded["candidate"]["prices"]["QQQ"]["received_utc"], "2024-01-03T22:10:00+00:00")
        self.assertEqual(files(), before)

    def test_revision_scope_and_absent_fund(self):
        folder = paired(self.base / "same", ["QQQ"], days=DAYS, retrieved=None)
        key, _ = capture(self.home, "Marilux", [folder], END)
        report = compare_snapshots(self.home, key, self.old, **self.scope)
        self.assertEqual((report["comparison"], report["status"]), ("same_provider", "AGREE"))
        self.assertEqual(report["candidate"]["capture_status"], "REVIEW")
        self.assertFalse(report["research_authorized"])
        self.assertEqual(json.loads(json_bytes(report)), report)
        report = compare_snapshots(self.home, key, self.old, **dict(self.scope, symbols=["QQQ", "BIL"]))
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["funds"]["BIL"]["coverage"]["reference"]["missing"], 2)

    def test_reimport_cannot_establish_a_second_observation(self):
        for name in ("raw.zip", "adj.zip"):
            with ZipFile(self.base / "old" / name, "a") as archive:
                archive.comment = b"repacked"
        key, _ = capture(self.home, "Marilux", [self.base / "old"], END)
        report = compare_snapshots(self.home, key, self.old, **self.scope)
        self.assertTrue(report["funds"]["QQQ"]["possible_reimport"])
        self.assertEqual(report["status"], "UNVERIFIED")
        self.assertEqual(report["funds"]["QQQ"]["fields"]["close"]["status"], "AGREE")
        self.assertIsNone(report["candidate"]["prices"]["QQQ"]["received_utc"])

    def test_identical_files_with_distinct_recorded_retrievals(self):
        keys = []
        for minute in ("10", "20"):
            folder = paired(self.base / minute, ["QQQ"], days=DAYS, retrieved=f"2024-01-03T22:{minute}:00Z")
            keys.append(capture(self.home, "Marilux", [folder], END)[0])
        result = compare_snapshots(self.home, *keys, **self.scope)
        self.assertFalse(result["funds"]["QQQ"]["possible_reimport"])
        self.assertEqual(result["status"], "AGREE")

    def test_changed_action_receipt_does_not_make_prices_new(self):
        path = self.base / "receipt.json"
        receipt = json.loads(path.read_bytes())
        receipt["files"]["QQQ-div.json"]["received"] = "2024-01-04T01:00:00Z"
        path.write_bytes(json_bytes(receipt))
        key, _ = capture(self.home, "EODHD", [self.base], END)
        result = compare_snapshots(self.home, key, self.new, **self.scope)
        self.assertTrue(result["funds"]["QQQ"]["possible_reimport"])

    def test_wrong_window_self_comparison_and_tamper_fail_closed(self):
        for start, through in (("2024-01-01", DAYS[1]), (DAYS[0], "2024-01-04"), (DAYS[0], DAYS[0])):
            with self.assertRaises(ValueError):
                compare_snapshots(self.home, self.new, self.old, symbols=["QQQ"],
                                  start=date.fromisoformat(start), through=date.fromisoformat(through))
        with self.assertRaisesRegex(ValueError, "distinct"):
            compare_snapshots(self.home, self.old, self.old, **self.scope)
        (self.home / "history" / "objects" / self.manifest["sources"][0]["files"]["raw.zip"]).write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            compare_snapshots(self.home, self.new, self.old, **self.scope)
