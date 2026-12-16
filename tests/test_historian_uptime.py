import json
import unittest
from datetime import UTC, datetime, timedelta

from quantlab import historian_uptime as uptime


class UptimeTests(unittest.TestCase):
    start = datetime(2026, 12, 15, tzinfo=UTC)

    def stamp(self, minute):
        return (self.start + timedelta(minutes=minute)).isoformat()

    def account(self, checkpoint, receipts=(), groups=()):
        return uptime.account(self.start.date(), self.start + timedelta(hours=1),
                              receipts, groups, checkpoint)

    def test_partial_transfer_over_break_and_legacy_stop(self):
        names = ["eod US A", "div US A", "splits US A"]
        rows = [(1,names[0],self.stamp(26),self.stamp(27)), (2,names[1],self.stamp(29),self.stamp(30))]
        result = self.account(dict(state="provider_stop", updated=self.stamp(31), requested=3),
                              rows, [(json.dumps(names), 2)])
        self.assertEqual(result["seconds"], dict(saved_transfer=240, scheduled_break=720,
                                                stop_legacy_provider_stop=1080, unattributed=1560))
        self.assertEqual(result["linked_units"], 3)
        self.assertEqual(result["saved_per_transfer_hour"], 30)
        self.assertEqual(result["saved_per_elapsed_hour"], 2)

    def test_no_wake_does_not_invent_a_cause(self):
        result = self.account({})
        self.assertEqual(result["seconds"], dict(scheduled_break=840, unattributed=2760))
        self.assertIsNone(result["saved_per_transfer_hour"])

    def test_wait_intervals_exclude_scheduled_breaks(self):
        stops = [dict(started=self.stamp(5), ended=self.stamp(40), reason_code="backup_wait"),
                 dict(started=self.stamp(40), reason_code="ssh_timeout")]
        result = self.account(dict(stops=stops))
        self.assertEqual(result["seconds"], dict(scheduled_break=840, unattributed=300,
                                                stop_backup_wait=1380, stop_ssh_timeout=1080))
        stops[1]["started"] = self.stamp(35)
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.account(dict(stops=stops))

    def test_saturday_and_zero_intake(self):
        saturday = self.start + timedelta(days=4)
        result = uptime.account(saturday.date(), saturday+timedelta(days=1), [], [], {})
        self.assertEqual(result["seconds"]["scheduled_break"], (20*14+54)*60)
        self.assertEqual(sum(result["seconds"].values()), 72000)
