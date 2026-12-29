import json
from datetime import timedelta
from unittest.mock import patch

import actions
import collect as c
import daily
from test_daily import DailyFixture


class SupplementalTests(DailyFixture):
    def setUp(self):
        super().setUp()
        self.folder = self.root / "actions"
        self.folder.mkdir()
        c.write(self.folder / "start.txt", b"2026-12-14\n")
        self.enterContext(patch.object(daily, "check_activation"))

    def test_priority_rotation_revisions_and_integrity(self):
        self.assertIn("no completed", actions.run(self.root))
        self.token.assert_not_called()
        days = []
        while len(days) < 9:
            if daily.run(self.root) != "market closed":
                days.append(str(self.clock.date()))
                if len(days) == 9:
                    self.request.side_effect = lambda *args: (200, None, b"[]")
                self.advance(600)
                self.assertIn(actions.run(self.root), ("collected", "review"))
                self.assertEqual(actions.run(self.root), "already collected")
            self.clock = (self.clock + timedelta(days=1)).replace(hour=23, minute=15, second=0)
        report = actions.verify(self.root)
        self.assertEqual(list(report["completed"].values()), [*actions.ROTATION, "IEF"])
        self.assertEqual(report["review"], {days[-1]: ["IEF-div.json"]})
        receipt = c.read(self.folder / days[-1] / "receipt.json")
        self.assertEqual(receipt["previous"], days[0])
        self.assertIsNone(receipt["files"]["IEF-div.json"]["revision"]["changes"][0]["current"])
        (self.folder / days[0] / "IEF-eod.json").write_bytes(b"[]")
        with self.assertRaises(c.Reject):
            actions.verify(self.root)

    def test_quota_and_partial_failure_never_reuse_attempt(self):
        daily.run(self.root)
        self.advance(60)
        for _ in range(2):
            c.reserve(self.root)
        self.advance(60)
        self.request.return_value = (429, None, b"")
        self.request.side_effect = None
        with self.assertRaises(c.Reject):
            actions.run(self.root)
        self.assertTrue((self.folder / self.first.name / "failure.json").is_file())
        self.assertEqual(len(c.Quota(self.root, None).times), 17)
        with self.assertRaisesRegex(c.Reject, "Interrupted"):
            actions.run(self.root)
        self.assertEqual(actions.verify(self.root)["failed"], ["2026-12-14"])

    def test_insufficient_slots_and_late_run_spend_nothing(self):
        daily.run(self.root)
        for _ in range(3):
            c.reserve(self.root)
        self.assertIn("quota", actions.run(self.root))
        self.clock = self.clock.replace(minute=50)
        self.assertIn("outside", actions.run(self.root))
        self.token.assert_called_once()
        self.assertEqual(self.request.call_count, 14)

    def test_attempt_and_response_must_match_receipt(self):
        daily.run(self.root)
        self.advance(300)
        actions.run(self.root)
        path = self.folder / self.first.name / "receipt.json"
        record = c.read(path)
        record["files"]["IEF-div.json"]["attempts"] = record["files"]["IEF-eod.json"]["attempts"]
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(c.Reject, "quota"):
            actions.verify(self.root)

    def test_missing_manifest_and_non_list(self):
        with self.assertRaises(c.Reject):
            actions._item("IEF","div",b'{}',[],None,None,None)
        daily.run(self.root)
        self.advance(300)
        actions.run(self.root)
        seal = self.folder / f"index-{self.first.name}.json"
        seal.write_bytes(b'{}')
        with self.assertRaisesRegex(c.Reject,"index"):
            actions.verify(self.root)
        seal.unlink()
        with self.assertRaisesRegex(c.Reject,"index"):
            actions.verify(self.root)

    def test_corrupted_failure_is_not_an_interruption(self):
        daily.run(self.root)
        self.advance(60)
        self.request.side_effect = None
        self.request.return_value = (429, None, b"")
        with self.assertRaises(c.Reject):
            actions.run(self.root)
        (self.folder / self.first.name / "failure.json").write_text('{"symbol":"IEF","error":"secret value"}')
        with self.assertRaisesRegex(c.Reject,"failure marker"):
            actions.verify(self.root)
