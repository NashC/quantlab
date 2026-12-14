"""Replay invented two-window deliveries, including actual paired ZIP preparation."""

import json
import unittest
from datetime import date
from unittest.mock import patch
from zipfile import ZipFile

import test_historical_pilot as fixtures
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_acquisition import prepare, scan
from quantlab.pilot_refresh import main, refresh
from test_history_qualification import DAYS, END, STARTS, paired

LATER = date(2007, 6, 1)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        # Reuse the offline EODHD reply and issuer fixture without inheriting the pilot tests.
        self.pilot = fixtures.HistoricalPilotTests()
        self.addCleanup(self.pilot.doCleanups)
        self.pilot.setUp()
        self.home = self.pilot.home
        self.secondary = self.pilot.snapshot()

    def delivery(self, cutoff=END, *, groups=(("BIL", "SPY"), ("IEF",))):
        folder = self.home / "downloads"
        folder.mkdir()
        for group in groups:
            for mode in ("raw", "adj"):
                suffix = f"_day_{mode}_{DAYS[0]}_{cutoff}"
                with ZipFile(folder / ("_".join(group) + suffix + ".zip"), "w") as z:
                    for symbol in group:
                        price = 100 + list(STARTS).index(symbol)
                        days = DAYS if cutoff == END else (*DAYS, cutoff.isoformat())
                        z.writestr(symbol + suffix + ".csv", "date,open,high,low,close,volume\n" + "".join(
                            f"{day},{price},{price},{price},{price},10\n" for day in days))
        draft, _ = scan(folder, fixtures.FUNDS, cutoff)
        draft.update(confirmed_originals_times_and_settings=True, terms_reviewed_on=cutoff.isoformat())
        for name, entry in draft["files"].items():
            entry["retrieved_at_utc"] = f"{cutoff}T20:0{1 if '_raw_' in name else 2}:00Z"
        path = self.home / "receipt.json"
        path.write_bytes(json_bytes(draft))
        out = self.home / "prepared"
        bundles = prepare(folder, path, out, self.home / "history")["bundles"]
        return capture(self.home, "Marilux", [out / name for name in bundles], cutoff)[0]

    def review(self, key, cutoff=END):
        return refresh(self.home, "pilot", self.secondary, key, self.pilot.issuer, start=fixtures.START,
                       through=END, capture_through=cutoff)

    def test_confirmed_pairs_and_pinned_pilot_hash(self):
        key = self.delivery()
        self.pilot.primary = key
        result = self.review(key)
        self.assertEqual(result["status"], "CHECKED", result["blockers"])
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["pilot_sha256"], digest(json_bytes(self.pilot.check(self.secondary))))
        for fund in result["funds"].values():
            self.assertTrue(fund["timestamped"] and fund["capture_complete"])
            self.assertEqual(fund["receipt"]["adjusted_utc"], "2007-05-31T20:02:00Z")
            self.assertEqual(fund["receipt"]["raw_utc"], "2007-05-31T20:01:00Z")
            self.assertEqual(fund["issuer_complete"], dict(dividends=True, splits=True))

    def test_bundle_timestamp_alone_is_insufficient(self):
        result = self.review(self.pilot.primary)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(all(not f["timestamped"] and f["capture_complete"] for f in result["funds"].values()))

    def test_rehashed_receipt_cannot_assign_a_symbol_twice(self):
        from quantlab.pilot_refresh import _receipts
        from quantlab.history import verify
        manifest = verify(self.home, self.delivery(), current=True)
        objects = self.home / "history" / "objects"
        files = manifest["sources"][0]["files"]
        receipt = json.loads((objects / files["acquisition.json"]).read_bytes())
        receipt["pairs"][1]["symbols"].append("SPY")
        with patch("quantlab.pilot_refresh._blob", return_value=json_bytes(receipt)), \
                self.assertRaisesRegex(ValueError, "Reviewed pair"):
            _receipts(objects, manifest)

    def test_rehashed_receipt_cannot_invent_session_coverage(self):
        self.delivery()
        prepared = self.home / "prepared"
        receipt = prepared / "acquisition.json"
        previous = digest(receipt.read_bytes())
        data = json.loads(receipt.read_bytes())
        data["coverage"]["IEF"]["paired"] += 1
        receipt.write_bytes(json_bytes(data))
        folders = [prepared / "BIL_SPY", prepared / "IEF"]
        for folder in folders:
            bundle = folder / "bundle.toml"
            bundle.write_text(bundle.read_text().replace(previous, digest(receipt.read_bytes())))
        key, _ = capture(self.home, "Marilux", folders, END)
        with self.assertRaisesRegex(ValueError, "IEF acquisition coverage"):
            self.review(key)

    def test_future_target_cannot_be_satisfied_by_an_earlier_receipt(self):
        result = self.review(self.delivery(), LATER)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertTrue(all(f["timestamped"] and not f["capture_complete"] for f in result["funds"].values()))
        self.assertEqual(result["funds"]["BIL"]["missing_sessions"], 1)
        self.assertIn("Expected Marilux cutoff", str(result["blockers"]))

    def test_later_capture_does_not_extend_the_study_but_extends_split_checks(self):
        result = self.review(self.delivery(LATER), LATER)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["expected_sessions"], 2)
        self.assertEqual(result["capture_sessions"], 3)
        for fund in result["funds"].values():
            self.assertTrue(fund["capture_complete"])
            self.assertEqual((fund["closes"], fund["returns"]), (2, 1))
            self.assertEqual(fund["issuer_complete"], dict(dividends=True, splits=False))

    def test_cli_reports_missing_fund_instead_of_substituting_eodhd(self):
        group = paired(self.home / "incomplete", ("BIL", "SPY"), retrieved=None)
        key = capture(self.home, "Marilux", [group], END)[0]
        with patch("sys.argv", ["refresh", "--home", str(self.home), "--batch", "pilot",
                                "--eodhd-snapshot", self.secondary, "--marilux-snapshot", key,
                                "--issuer", str(self.pilot.issuer), "--start", DAYS[0], "--through", DAYS[-1],
                                "--capture-through", DAYS[-1]]), patch("builtins.print") as output, \
                self.assertRaises(SystemExit) as exc:
            main()
        self.assertEqual(exc.exception.code, 2)
        result = json.loads(output.call_args.args[0])
        self.assertEqual(result["funds"]["IEF"]["missing_sessions"], 2)
        self.assertEqual(result["funds"]["IEF"]["closes"], 0)
        self.assertFalse(result["funds"]["BIL"]["timestamped"])

    def test_bad_cutoffs_rejected(self):
        for cutoff in (fixtures.START, date(2007, 6, 2)):
            with self.assertRaisesRegex(ValueError, "capture session"):
                self.review(self.pilot.primary, cutoff)
