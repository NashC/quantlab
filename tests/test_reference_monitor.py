"""Restored reference monitoring uses no network or private archives."""
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from quantlab import reference, reference_monitor as monitor, treasury
from test_treasury import entry, feed
from test_fund_flows import workbook


class ReferenceMonitorTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.due = datetime(2004, 2, 2, 23, tzinfo=UTC)
        self.clock = self.enterContext(patch("quantlab.reference.now", return_value=self.due))
        self.fetch = self.enterContext(patch("quantlab.treasury.fetch", side_effect=self.response))

    @staticmethod
    def response(series, year):
        bills = series == "bills"
        return treasury.url(series, year), feed(entry("2004-01-02", bills), bills=bills)

    def test_one_direct_pair_and_no_offline_network(self):
        reference.capture(self.home, "treasury", "curve", self.response("curve", 2004)[1], year=2004)
        self.assertEqual(monitor.collect(self.home, self.due), {"failed": []})
        self.assertEqual(monitor.collect(self.home, self.due), {"failed": []})
        report = monitor.audit(self.home)
        self.assertEqual(report["captures"], 3)
        self.assertEqual(set(report["series"]), {"curve", "bills", "local_curve"})
        self.assertEqual(self.fetch.call_count, 2)
        self.clock.return_value += timedelta(days=1)
        monitor.collect(self.home, self.clock.return_value)
        self.assertEqual(self.fetch.call_count, 4)

    def test_partial_failure_retries_only_missing_endpoint_without_leaks(self):
        self.fetch.side_effect = [OSError("private"), self.response("bills", 2004), self.response("curve", 2004)]
        self.assertEqual(monitor.collect(self.home, self.due), {"failed": ["curve"]})
        self.assertEqual(monitor.collect(self.home, self.due), {"failed": []})
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual(monitor.audit(self.home)["captures"], 2)

    def test_removed_dates_revisions_and_mismatched_endpoint_dates(self):
        old = feed(entry("2004-01-02"), entry("2004-01-05"))
        self.fetch.side_effect = [(treasury.url("curve", 2004), old), self.response("bills", 2004),
                                  (treasury.url("curve", 2004), feed(entry("2004-01-05")).replace(b"3.72", b"3.73"))]
        monitor.collect(self.home, self.due)
        self.clock.return_value += timedelta(hours=1)
        reference.capture(self.home, "treasury", "curve", None, year=2004)
        row = monitor.audit(self.home)["series"]["curve"]
        self.assertEqual((row["removed"], row["changed"]), (1, 1))
        self.assertIn("Dates differ", row["flags"])
        self.assertIn("Dates removed", row["flags"])

    def test_manual_inputs_replay_and_tampering_fails(self):
        raw = workbook(("Jan 02, 2004", "11", "100"), ("Jan 05, 2004", "11", "200"))
        _, meta = reference.capture(self.home, "flows", "EEM", raw)
        reference.capture(self.home, "factors", "US_daily", b",Mkt-RF,SMB,HML,RF\n20040102,1,2,3,0\n")
        report = monitor.audit(self.home)
        self.assertEqual(report["series"]["EEM"]["flags"], ["1 withheld"])
        self.assertEqual(report["series"]["FF3"]["flags"], ["Unknown vintage"])
        (self.home / "history/objects" / meta["normalized_sha256"]).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            monitor.audit(self.home)
        self.fetch.assert_not_called()
