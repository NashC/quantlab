"""Invented ALFRED periods. No provider access or registered evaluation."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from quantlab import macro
from quantlab.codec import digest


def text(name, *records):
    return (f"observation_date\t{name}\trealtime_start_date\trealtime_end_date\r\n"
            + "".join(row.replace(" ", "\t") + "\r\n" for row in records)).encode()


RELEASE = "2024-01-01 3.8 2024-02-02 ."
THROUGH = date(2024, 3, 31)
AT = datetime(2024, 3, 12, 16, tzinfo=UTC)


class MacroTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "private"

    def save(self, series, *records):
        return macro.capture(self.home, series, text(series, *records), through=THROUGH)[0]

    def invoke(self, *args):
        with patch.dict(os.environ, QL_HOME=str(self.home)), redirect_stdout(io.StringIO()) as out:
            macro.main(args)
        return json.loads(out.getvalue())

    def test_cli_import_replay_and_integrity(self):
        data = text("UNRATE", RELEASE)
        path = self.root / "UNRATE.txt"
        path.write_bytes(data)
        result = self.invoke("import", "UNRATE", str(path), "--through", THROUGH.isoformat())
        key = result["snapshot"]
        self.assertEqual(result["source_sha256"], digest(data))
        self.assertEqual(self.invoke("verify", key), dict(result, replay="matched"))
        report = self.invoke("as-of", key, "--at", AT.isoformat(), "--history")
        self.assertEqual(report["observations"]["UNRATE"]["2024-01-01"]["value"], "3.8")
        self.assertEqual(report["basis"], "historical_reconstruction")
        for folder, sha in (("macro", key), ("objects", digest(data)), ("objects", result["normalized_sha256"])):
            blob = self.home / "history" / folder / sha
            original = blob.read_bytes()
            blob.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                macro.as_of(self.home, [key], AT)
            blob.write_bytes(original)

    def test_vintage_is_previous_central_day_even_across_dst(self):
        key = self.save("UNRATE", "2024-02-01 4.1 2024-03-10 .",
                        "2024-01-01 3.8 2024-02-02 2024-03-09",
                        "2024-01-01 3.9 2024-03-10 .")
        before = datetime.fromisoformat("2024-03-11T04:59:59Z")
        after = datetime.fromisoformat("2024-03-11T05:00:00Z")
        report = macro.as_of(self.home, [key], before, history=True)
        self.assertEqual(report["vintage"], "2024-03-09")
        self.assertEqual(report["observations"]["UNRATE"], {
            "2024-01-01": dict(value="3.8", start="2024-02-02", status="reported")
        })
        updated = self.invoke("as-of", key, "--at", after.isoformat(), "--since", before.isoformat())
        self.assertNotIn("observations", updated)
        self.assertEqual([row["kind"] for row in updated["changes"]["series"]["UNRATE"]], ["revised", "added"])
        self.assertEqual(updated["summary"]["unemployment_percent"]["value"], "4.1")

    def test_unreleased_missing_and_expired_are_distinct(self):
        key = self.save("UNRATE", "2024-01-01 3.8 2024-02-02 2024-03-09",
                        "2024-01-01 3.9 2024-03-20 .", "2024-02-01 . 2024-03-08 .")
        before = datetime(2024, 2, 2, 16, tzinfo=UTC)
        self.assertEqual(macro.as_of(self.home, [key], before, history=True)["observations"]["UNRATE"], {})
        rows = macro.as_of(self.home, [key], AT, history=True)["observations"]["UNRATE"]
        self.assertEqual([row["status"] for row in rows.values()], ["expired", "missing"])
        self.assertTrue(all(row["value"] is None for row in rows.values()))

    def test_credit_spread_never_carries_an_old_leg_to_new_date(self):
        low = self.save(macro.A2, "2024-02-02 5.26 2024-02-05 .", "2024-02-05 5.22 2024-02-06 .")
        high = self.save(macro.AA, "2024-02-02 5.01 2024-02-06 .", "2024-02-06 . 2024-02-07 .")
        report = macro.as_of(self.home, [low, high], AT, history=True)
        name = "nonfinancial_cp_90d_a2p2_minus_aa_bp"
        self.assertEqual(report["indicators"][name], {
            "2024-02-02": "25.00", "2024-02-05": None, "2024-02-06": None})
        self.assertIsNone(report["summary"][name]["value"])
        self.assertEqual(report["summary"][name]["last_available_date"], "2024-02-02")
        self.assertEqual(report["summary"][name]["observation_age_days"], 38)
        self.assertEqual(macro.as_of(self.home, [low], AT)["summary"], {})

    def test_cpi_requires_same_month_and_same_vintage_denominator(self):
        key = self.save("CPIAUCSL", "2023-01-01 98 2023-02-10 2024-03-10",
                        "2023-01-01 100 2024-03-11 .", "2024-01-01 101 2024-02-12 .",
                        "2024-02-01 105 2024-03-11 .")
        rows = macro.as_of(self.home, [key], AT, history=True)["indicators"]["cpi_yoy_percent"]
        self.assertEqual(Decimal(rows["2024-01-01"]), 1)
        self.assertIsNone(rows["2024-02-01"])
        earlier = macro.as_of(self.home, [key], datetime(2024, 3, 11, 12, tzinfo=UTC))
        self.assertGreater(Decimal(earlier["summary"]["cpi_yoy_percent"]["value"]), 3)

    def test_changes_recompute_indicator_denominators_and_match_dates(self):
        key = self.save("CPIAUCSL", "2023-01-01 100 2023-02-10 2024-03-10",
                        "2023-01-01 101 2024-03-11 .", "2024-01-01 101 2024-02-12 .")
        low = self.save(macro.A2, "2024-03-06 5.2 2024-03-07 .", "2024-03-07 5.1 2024-03-08 .")
        high = self.save(macro.AA, "2024-03-06 5.0 2024-03-07 2024-03-10", "2024-03-07 4.9 2024-03-11 .")
        report = macro.as_of(self.home, [key, low, high], AT, since=AT.replace(day=11))
        self.assertNotIn("history", report)
        changes = report["changes"]["indicators"]
        revision, = changes["cpi_yoy_percent"]
        self.assertEqual(revision["date"], "2024-01-01")
        self.assertEqual(Decimal(revision["change"]), -1)
        lost, restored = changes["nonfinancial_cp_90d_a2p2_minus_aa_bp"]
        self.assertEqual((lost["kind"], restored["kind"]), ("unavailable", "restored"))
        self.assertIsNone(lost["change"])
        self.assertEqual(Decimal(restored["current"]), 20)

    def test_horizon_receipt_and_time_guards(self):
        with patch.object(macro, "now", return_value=AT):
            key = macro.capture(self.home, "UNRATE", text("UNRATE", RELEASE), through=AT.date())[0]
        macro.as_of(self.home, [key], AT, local_only=True)
        for when, options in [
            (AT.replace(tzinfo=None), {}), (AT.replace(year=2099), {}), (AT.replace(day=14), {}),
            (AT.replace(hour=15), {"local_only": True}), (AT, {"since": AT}),
        ]:
            with self.subTest(when=when), self.assertRaises(ValueError):
                macro.as_of(self.home, [key], when, **options)
        with self.assertRaises(ValueError):
            macro.as_of(self.home, [key, key], AT)
        with self.assertRaises(ValueError):
            macro.capture(self.home, "UNRATE", text("UNRATE", RELEASE), through=date(2024, 1, 1))

    def test_rejects_false_identity_overlaps_unknown_values_and_invalid_dates(self):
        for data in [
            text("CPIAUCSL", RELEASE), b"observation_date,UNRATE\n2024-01-01,4.1\n",
            text("UNRATE", RELEASE, RELEASE), text("UNRATE", "2024-01-01 4 2024-02-02 2024-03-05",
                                                   "2024-01-01 5 2024-03-05 ."),
            *[text("UNRATE", RELEASE.replace("3.8", bad)) for bad in ("-1", "101", "NaN", "inf", ".", "")],
            *[text("UNRATE", row) for row in ("2024-01-02 4 2024-02-05 .", "2024-02-01 4 2024-02-29 .",
                                              "2024-02-01 4 2024-01-31 .", "2024-01-01 4 2024-02-05 2024-02-04",
                                              "2024-01-01 4 2024-04-01 .", "2024-01-01 4 2024-02-15")],
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                macro.parse("UNRATE", data, THROUGH)

    def test_demo_does_not_touch_archive_or_require_credentials(self):
        report = self.invoke("demo")
        self.assertTrue(report["synthetic"])
        self.assertEqual(len(report["decisions"]), 2)
        self.assertFalse(self.home.exists())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke("verify", "bad-id")
