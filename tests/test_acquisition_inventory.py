"""Coverage and duplicate protection across local sessions using isolated fixtures."""

import json
import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import UTC, date, datetime
from io import StringIO
from unittest.mock import patch
from zipfile import ZipFile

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

    def diagnostic(self):
        """Archive one original pair with neither a reviewed receipt nor transfer timestamps."""
        f = self.f
        f.write(f.reviewed())
        bundle = f.out / "BIL_SPY"
        path = bundle / "bundle.toml"
        path.write_text("".join(line for line in path.read_text().splitlines(keepends=True)
                                if not any(field in line for field in ("retrieved_at", "time_source", "acquisition"))))
        return capture(self.home, "Marilux", [bundle], LAST)[0]

    def test_provenance_distinguishes_staged_pair_from_a_receipt(self):
        original = self.diagnostic()
        staged = stage(self.home, self.f.folder, LAST)[0]
        audit, _ = self.cli("provenance", original, *self.scope, code=2)
        self.assertEqual(audit["status"], "BLOCKED")
        self.assertEqual(len(audit["blockers"]), 3)
        self.assertIsNone(audit["time_source"])
        self.assertTrue(all(row["retrieved_at_utc"] is None for row in audit["files"].values()))
        self.assertEqual(audit["matched_inventory_ids"], [staged])
        self.assertTrue(audit["replacement"]["eligible"])
        self.assertFalse(audit["download_authorized"])
        self.assertFalse(audit["research_authorized"])
        self.assertFalse((self.home / "history/acquisition-requests").exists())
        subset = catalog.provenance(self.home, original, ["SPY"], FIRST, LAST)
        self.assertFalse(subset["replacement"]["eligible"])

    def test_reviewed_receipt_prevents_replacement_and_remains_pinned(self):
        f = self.f
        reviewed = f.reviewed()
        f.write(reviewed)
        original = capture(self.home, "Marilux", [f.out / "BIL_SPY"], LAST)[0]
        audit, _ = self.cli("provenance", original, *self.scope)
        self.assertEqual(audit["status"], "RECEIPTED")
        self.assertEqual(audit["files"], reviewed["files"])
        self.assertEqual(audit["terms_reviewed_on"], "2007-06-01")
        self.assertEqual(audit["acquisition_sha256"], catalog.digest(catalog.json_bytes(reviewed)))
        self.assertFalse(audit["replacement"]["eligible"])
        with patch.object(catalog, "now", return_value=datetime(2007, 6, 1, 21, tzinfo=UTC)):
            key, _ = catalog.reserve(self.home, plan(["SPY", "BIL"], FIRST, LAST), "retry", replace_unreceipted=audit)
            self.assertIsNone(key)
        (self.home / "history/objects" / audit["acquisition_sha256"]).write_text("changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            catalog.provenance(self.home, original, ["SPY", "BIL"], FIRST, LAST)

    def test_rehashed_unplanned_receipt_must_match_each_funds_coverage(self):
        f = self.f
        reviewed = f.reviewed()
        f.write(reviewed)
        bundle = f.out / "BIL_SPY"
        receipt = f.out / "acquisition.json"
        prior = catalog.digest(receipt.read_bytes())
        reviewed["coverage"]["SPY"]["paired"] += 1
        receipt.write_bytes(catalog.json_bytes(reviewed))
        config = bundle / "bundle.toml"
        config.write_text(config.read_text().replace(prior, catalog.digest(receipt.read_bytes())))
        original = capture(self.home, "Marilux", [bundle], LAST)[0]
        with self.assertRaisesRegex(ValueError, "SPY acquisition coverage"):
            catalog.provenance(self.home, original, ["SPY", "BIL"], FIRST, LAST)

    def test_recovery_respects_the_first_observation_of_each_zip(self):
        f = self.f
        original = self.diagnostic()
        reviewed = f.reviewed()
        f.adj.rename(f.base / f.adj.name)
        with patch("quantlab.history_inventory.now", return_value=datetime(2007, 6, 1, 20, 2, tzinfo=UTC)):
            stage(self.home, f.folder, LAST)
        with patch.object(catalog, "scan", return_value=(reviewed, {})):
            kwargs = dict(downloads=f.folder, chrome_history=f.base / "History")
            result = catalog.provenance(self.home, original, ["SPY", "BIL"], FIRST, LAST, **kwargs)
            self.assertEqual(result["status"], "RECOVERABLE")
            self.assertFalse(result["matched_inventory_ids"])
            reviewed["files"][f.raw.name]["retrieved_at_utc"] = "2007-06-01T20:03:00Z"
            with self.assertRaisesRegex(ValueError, "conflict with the archive"):
                catalog.provenance(self.home, original, ["SPY", "BIL"], FIRST, LAST, **kwargs)

    def test_recovery_also_checks_an_earlier_snapshot_of_the_same_zips(self):
        f = self.f
        earlier_time = datetime(2007, 6, 1, 20, 10, tzinfo=UTC)
        with (patch("quantlab.history.now", return_value=earlier_time),
              patch("quantlab.history_acquisition.now", return_value=earlier_time)):
            earlier = self.diagnostic()
        with patch("quantlab.history.now", return_value=datetime(2007, 6, 1, 20, 20, tzinfo=UTC)):
            selected = capture(self.home, "Marilux", [f.out / "BIL_SPY"], LAST)[0]
        self.assertNotEqual(earlier, selected)
        reviewed = f.reviewed()
        kwargs = dict(downloads=f.folder, chrome_history=f.base / "History")
        with patch.object(catalog, "scan", return_value=(reviewed, {})):
            result = catalog.provenance(self.home, selected, ["SPY", "BIL"], FIRST, LAST, **kwargs)
            self.assertEqual(result["status"], "RECOVERABLE")
            reviewed["files"][f.adj.name]["retrieved_at_utc"] = "2007-06-01T20:15:00Z"
            with self.assertRaisesRegex(ValueError, "conflict with the archive"):
                catalog.provenance(self.home, selected, ["SPY", "BIL"], FIRST, LAST, **kwargs)

    def test_recovery_matches_both_originals_without_exposing_local_records_or_granting_approval(self):
        original = self.diagnostic()
        f, db_file = self.f, self.f.base / "History"
        args = ("provenance", original, *self.scope, "--downloads", str(f.folder), "--chrome-history", str(db_file))
        with closing(sqlite3.connect(db_file, isolation_level=None)) as db:
            db.execute("CREATE TABLE downloads(id,current_path,target_path,start_time,end_time,"
                       "received_bytes,total_bytes,hash,state)")
            db.execute("CREATE TABLE downloads_url_chains(id,chain_index,url)")
            for key, path in enumerate((f.raw, f.adj)):
                end = 11644473600000000 + 1180728300 * 1000000
                size = path.stat().st_size
                db.execute("INSERT INTO downloads VALUES (?,?,?,?,?,?,?,?,1)",
                           (key, str(path), str(path), end - 1, end, size, size, b""))
                db.execute("INSERT INTO downloads_url_chains VALUES (?,0,'https://marilux.dev/data?private')", (key,))
            audit, _ = self.cli(*args, code=2)
            self.assertEqual(audit["status"], "RECOVERABLE")
            self.assertEqual(audit["files"][f.adj.name]["retrieved_at_utc"], "2007-06-01T20:05:00+00:00")
            self.assertFalse(audit["replacement"]["eligible"])
            self.assertNotIn(str(f.folder), json.dumps(audit))
            self.assertNotIn("private", json.dumps(audit))
            self.assertIsNone(audit["acquisition_sha256"])
            db.execute("UPDATE downloads SET start_time=start_time+86400000000,end_time=end_time+86400000000 WHERE id=1")
            with self.assertRaisesRegex(ValueError, "New York days"):
                catalog.provenance(self.home, original, ["SPY", "BIL"], FIRST, LAST,
                                   downloads=f.folder, chrome_history=db_file)
            db.execute("UPDATE downloads SET start_time=start_time-86400000000,end_time=end_time-86400000000 WHERE id=1")
            # A changed original with the same CSVs and a usable Chrome record is still ineligible.
            with ZipFile(f.raw, "a") as archive:
                archive.comment = b"changed"
            db.execute("UPDATE downloads SET total_bytes=?,received_bytes=? WHERE id=0", (f.raw.stat().st_size,) * 2)
            with self.assertRaisesRegex(ValueError, "archived pair"):
                catalog.provenance(self.home, original, ["SPY", "BIL"], FIRST, LAST,
                                   downloads=f.folder, chrome_history=db_file)

    def test_explicit_replacement_preserves_old_records_and_stops_on_new_delivery(self):
        original = self.diagnostic()
        staged = stage(self.home, self.f.folder, LAST)[0]
        audit, _ = self.cli("provenance", original, *self.scope, code=2)
        saved = self.f.base / "audit.json"
        saved.write_text(json.dumps(audit))
        request = ["plan", "--symbols", "SPY", "BIL", "--start", str(FIRST), "--through", "2007-06-04",
                   "--verification-reason", "No original completion records after checking the archive"]
        self.cli(*request, code=2)
        with patch.object(catalog, "now", return_value=datetime(2007, 6, 4, 21, tzinfo=UTC)):
            planned, message = self.cli(*request, "--replace-unreceipted", str(saved))
            key = message.split()[-1]
            result = catalog.check_request(self.home, key, planned)
            self.assertEqual(result["status"], "OPEN")
            self.assertEqual(result["replacement"]["overlap_ids"], sorted([original, staged]))
            self.assertEqual(result["replacement"]["audit_sha256"], catalog.digest(catalog.json_bytes(audit)))
            self.assertFalse(result["download_authorized"])
            self.cli(*request, "--replace-unreceipted", str(saved), code=2)
            self.assertEqual(len(catalog._open(self.home / "history")), 1)
            stage(self.home, self.f.folder, LAST)
            self.assertEqual(catalog.check_request(self.home, key, planned)["status"], "BLOCKED")
            self.assertEqual(catalog.close_request(self.home, key)["request"], key)
            self.cli(*request, "--replace-unreceipted", str(saved), code=2)
            self.assertFalse(catalog._open(self.home / "history"))

    def test_replacement_rejects_altered_audits_other_pairs_and_stale_windows(self):
        original = self.diagnostic()
        symbols = ["BIL", "SPY"]
        audit = catalog.provenance(self.home, original, symbols, FIRST, LAST)
        request = plan(symbols, FIRST, LAST)
        def reserve(report):
            return catalog.reserve(self.home, request, "No receipt", replace_unreceipted=report)[0]

        at_close = datetime(2007, 6, 1, 20, tzinfo=UTC)
        with patch.object(catalog, "now", return_value=at_close):
            self.assertIsNone(reserve(dict(audit, blockers=[])))
            key = reserve(audit)
        with patch.object(catalog, "now", return_value=datetime(2007, 6, 4, 13, 30, tzinfo=UTC)):
            self.assertEqual(catalog.check_request(self.home, key, request)["status"], "BLOCKED")
            catalog.close_request(self.home, key)
            self.assertIsNone(reserve(audit))
        # Use a different grouping containing the same requested funds and the original CSVs.
        self.f.raw.unlink()
        self.f.adj.unlink()
        for mode in ("raw", "adj"):
            self.f.export(mode, ("BIL", "SPY", "IEF"))
        alternative = stage(self.home, self.f.folder, LAST)[0]
        refreshed = catalog.provenance(self.home, original, symbols, FIRST, LAST)
        self.assertEqual(refreshed["replacement"]["alternative_ids"], [alternative])
        self.assertFalse(refreshed["matched_inventory_ids"])
        self.assertFalse(refreshed["replacement"]["eligible"])

    def test_malformed_and_misscoped_replacements_never_fall_back_to_an_ordinary_reservation(self):
        saved = self.f.base / "report.json"
        args = ["quantlab", "history-acquire", "plan", *self.scope, "--verification-reason", "check",
                "--replace-unreceipted", str(saved)]
        for payload in (None, {}, [], {"purpose": "marilux_provenance", "schema": 1, "replacement": []}):
            saved.write_text(json.dumps(payload))
            with self.subTest(payload=payload), patch.dict(os.environ, QL_HOME=str(self.home)), \
                    patch("sys.argv", args), redirect_stderr(StringIO()) as error, self.assertRaises(SystemExit) as result:
                main()
            self.assertEqual(result.exception.code, 1)
            self.assertIn("provenance report", error.getvalue())
        self.assertFalse((self.home / "history/acquisition-requests").exists())
        audit = catalog.provenance(self.home, self.diagnostic(), ["SPY"], FIRST, LAST)
        with self.assertRaisesRegex(ValueError, "full original group"):
            catalog.reserve(self.home, plan(["SPY"], FIRST, LAST), "verify", replace_unreceipted=audit)
        self.assertFalse(catalog._open(self.home / "history"))
