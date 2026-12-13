import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.evidence_batch import reconcile
from quantlab.history import capture
from test_history_qualification import DAYS, END, RETRIEVED, independent, paired


class EvidenceBatchTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp)
        self.home = self.root / "archive"
        self.issuer = independent(self.root / "issuer")
        self.key, _ = capture(self.home, "Marilux", [paired(self.root / "prices")], END)

    def check(self, *folders):
        return reconcile(self.home, self.key, folders, start=date.fromisoformat(DAYS[0]), through=END)

    def test_complete_replay_and_duplicate_refusal(self):
        result = self.check(self.issuer)
        self.assertEqual(result["tasks"], [])
        self.assertFalse(result["research_authorized"])
        self.assertEqual(len(result["passing_records"]), 1)
        with self.assertRaises(ValueError):
            self.check(self.issuer, self.issuer)

    def test_split_sources_do_not_jointly_pass(self):
        other = independent(self.root / "other")
        for folder, removed in [(other, "splits"), (self.issuer, "dividends")]:
            path = folder / "evidence.json"
            data = json.loads(path.read_bytes())
            for ledger in data["funds"].values():
                del ledger[removed]
            path.write_bytes(json_bytes(data))
        result = self.check(other, self.issuer)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["passing_records"])
        self.assertEqual(json_bytes(result), json_bytes(self.check(self.issuer, other)))

    def test_price_and_event_disagreements_are_both_visible(self):
        folder = self.root / "eod"
        folder.mkdir()
        files = {}
        for suffix, data in [
            ("eod", [dict(date=d, open=5, close=5, low=5, high=5, volume=2, adjusted_close=5) for d in DAYS]),
            ("div", [dict(date=DAYS[1], currency="USD", unadjustedValue=1)]),
            ("splits", []),
        ]:
            name = f"SPY-{suffix}.json"
            (folder / name).write_bytes(json_bytes(data))
            files[name] = dict(sha256=digest(json_bytes(data)), rows=len(data), received=RETRIEVED,
                               first=DAYS[0], through=DAYS[1])
        (folder / "receipt.json").write_bytes(json_bytes(dict(source="EODHD", status="collected", files=files)))
        result = self.check(folder, self.issuer)
        self.assertEqual(result["status"], "BLOCKED")
        actions = {item["action"] for item in result["tasks"]}
        self.assertTrue({"inspect_close_differences", "resolve_conflict"} <= actions)
        (folder / "SPY-div.json").write_bytes(b"[]")
        with self.assertRaises(ValueError):
            self.check(folder, self.issuer)
