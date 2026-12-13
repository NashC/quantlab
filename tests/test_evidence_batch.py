import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from quantlab.codec import digest, json_bytes
from quantlab.evidence_batch import _action_tasks, _conflict, _overlap, reconcile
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

    def test_rounding_is_a_diagnostic_and_never_a_coverage_gap(self):
        sources = {"a": "issuer", "b": "EODHD"}
        event = dict(date=DAYS[-1], values={"a": "1.234565", "b": "1.23457"})
        ledger = dict(uncovered=[], conflicts=[event], expected_sessions=1,
                      sources={key: dict(sessions=1, warnings=[]) for key in sources})
        task, = _action_tasks("IEF", "dividends", ledger, sources)
        self.assertEqual(task["action"], "resolve_conflict")
        self.assertEqual(task["compatible_rounding"], ["ROUND_HALF_UP"])
        self.assertEqual(task["spread_usd_per_share"], "0.000005")
        for amount, reason in [("1.23456", "consistent_with_5dp_rounding"),
                               ("1.23458", "cash_amount"), (None, "missing_event")]:
            event["values"]["b"] = amount
            self.assertEqual(_conflict("dividends", event, sources)["reason"], reason)
        event["values"]["b"] = "1.23457"
        self.assertEqual(_conflict("splits", event, sources)["reason"], "share_ratio")
        self.assertEqual(_conflict("dividends", event, dict.fromkeys(sources, "issuer"))["reason"], "cash_amount")

    def test_identical_raw_closes_do_not_hide_adjustment_drift(self):
        days = [*DAYS, "2007-06-01", "2007-06-04"]
        left = [dict(date=d, close="100", adjusted_close="100") for d in days]
        right = [dict(row, adjusted_close=v) for row, v in zip(left, ("50", "50.004", "50.008", "50.008"))]
        raw, adjusted = _overlap(left, right, days)
        self.assertEqual(raw["differences"], [])
        self.assertEqual(adjusted["differences"], 0)
        self.assertEqual(adjusted["drift_count"], 2)
        raw, partial = _overlap(left, [right[0], *right[2:]], days)
        self.assertEqual(partial["compared"], 1)
        self.assertEqual(partial["drift_count"], 0)
        self.assertEqual(partial["status"], "INCOMPLETE")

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
