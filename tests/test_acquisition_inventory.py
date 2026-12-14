"""Coverage and duplicate protection across local sessions using isolated fixtures."""

import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from unittest.mock import patch

import test_history_acquisition as fixtures
from quantlab import acquisition_inventory as catalog
from quantlab.cli import main
from quantlab.history import capture
from quantlab.history_acquisition import plan
from quantlab.history_inventory import stage

FIRST, LAST = date(2007, 5, 31), fixtures.END


class InventoryTests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.AcquisitionTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.home = f.home
        (self.home / "history").mkdir(parents=True)
        self.scope = ["--start", str(FIRST), "--through", str(LAST), "--symbols", "SPY", "BIL"]

    def cli(self, *args, code=0):
        stdout, stderr = StringIO(), StringIO()
        with patch.dict(os.environ, QL_HOME=str(self.home)), redirect_stdout(stdout), redirect_stderr(stderr), \
                patch("sys.argv", ["quantlab", "history-acquire", *args]):
            if code:
                with self.assertRaises(SystemExit) as result:
                    main()
                self.assertEqual(result.exception.code, code)
            else:
                main()
        return json.loads(stdout.getvalue()), stderr.getvalue()

    def test_identical_csvs_across_import_and_regrouped_staging(self):
        f = self.f
        f.write(f.reviewed())
        original, _ = capture(self.home, "Marilux", [f.out / "BIL_SPY"], LAST)
        f.adj.unlink()
        f.raw.unlink()
        f.export("raw", ("SPY", "BIL", "IEF"))
        f.export("adj", ("SPY", "BIL", "IEF"))
        grouped, _ = stage(self.home, f.folder, LAST)
        report, _ = self.cli("inventory", *self.scope)
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["primary"], "EODHD")
        self.assertEqual(len(report["duplicate_members"]), 4)
        for row in report["duplicate_members"]:
            self.assertEqual(row["records"], [original, grouped])
        for fund in report["funds"].values():
            self.assertEqual(fund["marilux"], "REUSE_FOR_REVIEW")
        blocked, _ = self.cli("plan", *self.scope, "--verification-reason", "check", code=2)
        self.assertEqual(blocked, report)
        self.assertEqual(catalog._open(self.home / "history"), {})
        later = catalog.inventory(self.home, ["SPY"], FIRST, date(2007, 6, 4))
        self.assertEqual(later["funds"]["SPY"]["marilux"], "REVIEW_OVERLAP")
        self.assertEqual(later["funds"]["SPY"]["sources"][0]["gaps"][0]["sessions"], 1)

    def test_disjoint_adjustments_never_form_a_pair_and_corruption_stops_planning(self):
        f = self.f
        moved = f.adj.rename(f.base / f.adj.name)
        _, manifest = stage(self.home, f.folder, LAST)
        f.raw.rename(f.base / f.raw.name)
        moved.rename(f.adj)
        stage(self.home, f.folder, LAST)
        report, _ = self.cli("inventory", *self.scope)
        spy = report["funds"]["SPY"]
        self.assertEqual(spy["marilux"], "REVIEW_OVERLAP")
        self.assertEqual([v["paired"] for v in spy["sources"]], [0, 0])
        path = self.home / "history/objects" / manifest["files"][f.raw.name]
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            catalog.reserve(self.home, plan(["SPY"], FIRST, LAST), "verify")
        self.assertEqual(catalog._open(self.home / "history"), {})

    def test_overlapping_requests_serialize_and_close_by_id(self):
        first = plan(["SPY", "BIL"], FIRST, LAST)
        second = plan(["SPY", "IEF"], LAST, date(2007, 6, 4))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda p: catalog.reserve(self.home, p, "cash review"), [first, second]))
        key, = [k for k, report in results if k]
        blocked, = [report for k, report in results if not k]
        self.assertEqual(blocked["funds"]["SPY"]["open_requests"], [key])
        self.assertEqual(blocked["funds"]["SPY"]["marilux"], "ALREADY_REQUESTED")
        row, _ = self.cli("close-request", key)
        self.assertEqual(row["request"], key)
        with self.assertRaises(ValueError):
            catalog.close_request(self.home, key)
        self.assertTrue(catalog.reserve(self.home, first, "cash review")[0])

    def test_overlapping_csv_dates_in_different_groups_are_not_a_matched_pair(self):
        self.f.adj.unlink()
        self.f.export("adj", ("SPY",))
        stage(self.home, self.f.folder, LAST)
        report, _ = self.cli("inventory", *self.scope)
        fund = report["funds"]["SPY"]
        self.assertEqual(fund["marilux"], "REVIEW_OVERLAP")
        self.assertEqual(fund["sources"][0]["paired"], 0)
        self.assertFalse(fund["sources"][0]["matched_group"])

    def test_only_explicit_questions_create_requests(self):
        report, _ = self.cli("plan", *self.scope, code=2)
        self.assertFalse(report["download_authorized"])
        self.assertFalse((self.home / "history/acquisition-requests").exists())
        output, message = self.cli("plan", *self.scope, "--verification-reason", "Check a cash gap")
        self.assertEqual(output, plan(["SPY", "BIL"], FIRST, LAST))
        report, _ = self.cli("inventory", *self.scope)
        key, = report["funds"]["SPY"]["open_requests"]
        self.assertIn(key, message)
        self.assertEqual((self.home / "history/acquisition-requests" / key).stat().st_mode & 0o777, 0o600)

    def test_preview_cannot_stand_in_for_a_reserved_plan(self):
        from quantlab.history_acquisition import _check_plan

        with patch.dict(os.environ, QL_HOME=""), redirect_stdout(StringIO()) as output, \
                redirect_stderr(StringIO()), patch("sys.argv", ["quantlab", "history-acquire", "plan", *self.scope]):
            main()
        preview = json.loads(output.getvalue())
        self.assertEqual(preview["purpose"], "calendar_preview")
        self.assertFalse(preview["download_authorized"])
        with self.assertRaisesRegex(ValueError, "original plan"):
            catalog.reserve(self.home, preview, "preview")
        with self.assertRaisesRegex(ValueError, "Plan differs"):
            _check_plan(preview, self.f.reviewed())

    def test_recheck_blocks_changed_closed_and_newly_covered_requests(self):
        requested, message = self.cli("plan", *self.scope, "--verification-reason", "cash review")
        key = message.split()[-1]
        path = self.f.base / "plan.json"
        path.write_text(json.dumps(requested))
        args = ["check-request", key, "--plan", str(path)]
        check, _ = self.cli(*args)
        self.assertEqual(check["status"], "OPEN")
        self.assertFalse(check["download_authorized"])
        with self.assertRaisesRegex(ValueError, "original plan"):
            catalog.check_request(self.home, key, dict(requested, through="2007-06-04"))
        self.f.adj.unlink()
        stage(self.home, self.f.folder, LAST)
        check, _ = self.cli(*args, code=2)
        self.assertEqual(check["status"], "BLOCKED")
        self.assertEqual(check["overlaps"], ["BIL", "SPY"])
        self.assertFalse(check["inventory"]["common_comparison_ids"])
        catalog.close_request(self.home, key)
        with self.assertRaisesRegex(ValueError, "open request"):
            catalog.check_request(self.home, key, requested)

    def test_bad_anchor_is_present_but_not_recommended_for_reuse(self):
        self.f.export("adj", change=1)
        stage(self.home, self.f.folder, LAST)
        report, _ = self.cli("inventory", *self.scope)
        self.assertEqual(report["common_comparison_ids"], [])
        for item in report["funds"].values():
            self.assertEqual(item["marilux"], "REVIEW_OVERLAP")
            self.assertEqual(item["unarchived"], {"raw": [], "adjusted": []})
            self.assertEqual(item["sources"][0]["adjustment_flags"][0]["reason"], "terminal_anchor_mismatch")

    def test_content_addressed_request_still_needs_a_valid_plan_digest(self):
        key, _ = catalog.reserve(self.home, plan(["SPY"], FIRST, LAST), "cash")
        folder = self.home / "history/acquisition-requests"
        row = json.loads((folder / key).read_bytes())
        row["plan_sha256"] = "invalid"
        catalog.record(folder / catalog.digest(catalog.json_bytes(row)), row)
        with self.assertRaisesRegex(ValueError, "Invalid verification request"):
            catalog.inventory(self.home, ["SPY"], FIRST, LAST)

    def test_orphaned_closure_cannot_silently_release_a_request(self):
        key, _ = catalog.reserve(self.home, plan(["SPY"], FIRST, LAST), "cash")
        catalog.close_request(self.home, key)
        (self.home / "history/acquisition-requests" / key).unlink()
        with self.assertRaisesRegex(ValueError, "Unmatched"):
            catalog.reserve(self.home, plan(["SPY"], FIRST, LAST), "retry")

    def test_added_session_is_reported_without_opening_a_full_history_request(self):
        key, _ = stage(self.home, self.f.folder, LAST)
        report, _ = self.cli("inventory", *self.scope)
        self.assertEqual(report["common_comparison_ids"], [key])
        later = date(2007, 6, 4)
        denied, extended = catalog.reserve(self.home, plan(["SPY", "BIL"], FIRST, later), "new close")
        self.assertIsNone(denied)
        self.assertEqual(extended["funds"]["BIL"]["unarchived"]["raw"][0]["sessions"], 1)
        self.assertTrue(catalog.reserve(self.home, plan(["SPY", "BIL"], later, later), "new close")[0])

    def test_no_single_delivery_and_next_session_gap_are_explicit(self):
        f = self.f
        f.raw.unlink()
        f.adj.unlink()
        for symbol in ("BIL", "SPY"):
            paths = [f.export(mode, (symbol,)) for mode in ("raw", "adj")]
            stage(self.home, f.folder, LAST)
            for p in paths:
                p.unlink()
        report, _ = self.cli("inventory", *self.scope)
        self.assertEqual(report["common_comparison_ids"], [])
        self.assertTrue(all(f["comparison_ids"] for f in report["funds"].values()))
        later = catalog.inventory(self.home, ["BIL", "SPY"], FIRST, date(2007, 6, 4))
        for fund in later["funds"].values():
            for gaps in fund["unarchived"].values():
                self.assertEqual(gaps, [dict(first="2007-06-04", last="2007-06-04", sessions=1, kind="trailing")])
