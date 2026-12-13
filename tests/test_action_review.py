"""Corporate action diagnostics on invented adjacent sessions and immutable deliveries."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.action_review import replay, review
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_inventory import stage
from quantlab.history_qualification import qualify
from test_history import END as EODHD_END, eodhd, marilux
from test_history_inventory import HEADER
from test_history_qualification import DAYS, END, independent, paired

DAY = DAYS[1]


class ActionReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.home = self.base / "archive"
        self.root = self.home / "history"
        self.events = independent(self.base / "events")
        self.evidence = self.events / "evidence.json"
        self.original = json.loads(self.evidence.read_bytes())

    def event(self, symbol, *, cash=None, split=None, through=DAY, no_splits=False):
        group = self.original["funds"][symbol]
        for name, field, value in (("dividends", "amount", cash), ("splits", "ratio", split)):
            group[name]["rows"] = [dict(date=through, **{field: value})] if value else []
            group[name]["through"] = through
            group[name]["received"] = f"{through}T22:00:00Z"
        if no_splits:
            group = {"dividends": group["dividends"]}
        self.evidence.write_bytes(json_bytes(dict(schema=1, funds={symbol: group})))

    def capture(self, name, symbol="IEF", *, raw=("100", "99"), adjusted=("99", "99")):
        folder = paired(self.base / name, [symbol])
        for mode, closes in (("raw", raw), ("adj", adjusted)):
            lines = ["date,ticker,open,high,low,close,volume"]
            for day, price in zip(DAYS, closes, strict=True):
                lines.append(f"{day},{symbol},{price},{price},{price},{price},10")
            (folder / f"{mode}.csv").write_text("\n".join(lines) + "\n")
        key, _ = capture(self.home, "Marilux", [folder], END)
        return key

    def cli(self, *args):
        with patch.dict("os.environ", QL_HOME=str(self.home)), redirect_stdout(StringIO()) as stream, \
                patch("sys.argv", ["quantlab", "action-review", *map(str, args)]):
            main()
        return json.loads(stream.getvalue())

    def test_price_only_omission_followup_resolution_reopen_and_replay(self):
        self.event("IEF", cash="1")
        first = self.capture("first", adjusted=("100", "99"))
        baseline = qualify(self.home, first, evidence=self.events)
        common = ["--events", self.events, "--symbol", "IEF"]
        scan = self.cli("scan", "--snapshot", first, *common)
        row = scan["observations"][DAY]
        self.assertEqual(row["returns"]["within_one_bp"], ["price_only", "split_only"])
        self.assertEqual(row["returns"]["adjusted_bp"], "-100")
        self.assertEqual(row["returns"]["economic_bp"], "0")
        self.assertEqual(row["status"], "OPEN")
        self.assertFalse((self.root / "action-reviews").exists())
        original = self.cli("record", "--snapshot", first, *common)
        self.assertEqual(original, dict(scan, review_sha256=digest(json_bytes(scan))))
        self.assertEqual(original, self.cli("record", "--snapshot", first, *common))
        self.assertEqual(qualify(self.home, first, evidence=self.events), baseline)
        second = self.capture("second")
        resolved = self.cli("record", "--snapshot", second, *common, "--previous", original["review_sha256"])
        self.assertFalse(resolved["research_authorized"])
        self.assertEqual(resolved["status"], "RECONCILED")
        self.assertEqual(resolved["open_dates"], [])
        self.assertEqual(resolved["observations"][DAY]["status"], "RESOLVED")
        third = self.capture("third", adjusted=("100", "99"))
        reopened = self.cli("record", "--snapshot", third, *common, "--previous", resolved["review_sha256"])
        self.assertEqual(reopened["observations"][DAY]["status"], "REOPENED")
        self.evidence.unlink()
        self.assertEqual(self.cli("replay", reopened["review_sha256"]), reopened)
        (self.root / "action-reviews" / original["review_sha256"]).write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            replay(self.home, reopened["review_sha256"])

    def test_backward_adjustment_does_not_clear_cash_plus_price_gap(self):
        self.event("SPY", cash="10")
        snapshot = self.capture("spy", "SPY", raw=("100", "81"), adjusted=("90", "81"))
        result = review(self.home, key=snapshot, kind="snapshot", symbol="SPY", evidence=self.events)
        row = result["observations"][DAY]
        self.assertEqual(row["status"], "OPEN")
        self.assertEqual(row["returns"]["within_one_bp"], ["backward"])
        self.assertEqual(row["returns"]["economic_bp"], "-900")
        self.assertEqual(row["returns"]["backward_bp"], "-1000")
        self.assertEqual(row["flags"][0]["diagnostic"], "consistent_with_backward_adjustment")

    def test_vanished_cash_stays_open_until_the_payment_is_corroborated(self):
        self.event("IEF", cash="1")
        common = dict(kind="snapshot", symbol="IEF", evidence=self.events, record=True)
        first = review(self.home, key=self.capture("first", adjusted=("100", "99")), **common)
        self.event("IEF")
        previous = first
        for name in ("missing", "still-missing"):
            revised = self.capture(name, adjusted=("100", "99"))
            previous = review(self.home, key=revised, previous=previous["review_sha256"], **common)
            self.assertEqual(previous["status"], "FOLLOW_UP")
            self.assertEqual(previous["observations"][DAY]["flags"][0]["reason"], "disappeared_cash")
        self.event("IEF", cash="1")
        corrected = review(self.home, key=self.capture("corrected"), previous=previous["review_sha256"], **common)
        self.assertEqual(corrected["observations"][DAY]["status"], "RESOLVED")
        self.assertEqual(replay(self.home, corrected["review_sha256"]), corrected)

    def test_previously_matched_split_disappearing_reopens_review(self):
        self.event("BIL", split="0.5")
        first = self.capture("first", "BIL", raw=("100", "200"), adjusted=("200", "200"))
        common = dict(kind="snapshot", symbol="BIL", evidence=self.events)
        previous = review(self.home, key=first, record=True, **common)
        self.assertEqual(previous["observations"][DAY]["status"], "MATCHED")
        self.event("BIL")
        later = self.capture("later", "BIL", adjusted=("100", "99"))
        result = review(self.home, key=later, previous=previous["review_sha256"], **common)
        self.assertEqual(result["open_dates"], [DAY])
        self.assertEqual(result["observations"][DAY]["flags"][0]["reason"], "disappeared_split")

    def test_cash_per_post_reverse_split_share_and_missing_ledger(self):
        self.event("BIL", cash="2", split="0.5")
        snapshot = self.capture("bil", "BIL", raw=("100", "198"))
        args = dict(key=snapshot, kind="snapshot", symbol="BIL", evidence=self.events)
        record = review(self.home, **args, record=True)
        row = record["observations"][DAY]
        self.assertEqual(row["returns"]["economic_bp"], "0")
        self.assertEqual(row["returns"]["split_only_bp"], "-100")
        self.assertEqual(row["returns"]["within_one_bp"], ["economic", "backward"])
        self.assertEqual(row["status"], "MATCHED")
        self.event("BIL", cash="2", no_splits=True)
        conditional = review(self.home, **args, previous=record["review_sha256"])
        case = conditional["observations"][DAY]
        self.assertEqual(case["uncovered"], ["splits"])
        self.assertEqual(case["returns"]["assumption"], "no_simultaneous_split")
        self.assertEqual(conditional["status"], "FOLLOW_UP")
        document = self.root / "objects" / record["documents"]["BIL-dividends.csv"]
        document.write_text("corrupt")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            replay(self.home, record["review_sha256"])

    def test_stage_without_adjacent_closes_never_resolves_missing_provider_cash(self):
        last = "2007-06-01"
        self.event("IEF", cash="1", through=last)
        folder = self.base / "delivery"
        folder.mkdir()
        for mode in ("raw", "adj"):
            name = f"IEF_day_{mode}_{DAYS[0]}_{last}"
            with ZipFile(folder / f"{name}.zip", "w") as zipfile:
                zipfile.writestr(f"{name}.csv", "date,open,high,low,close,volume\n"
                                 f"{DAYS[0]},10,10,10,10,20\n{last},10,10,10,10,20\n")
        cash = folder / "IEF_dividends.csv"
        cash.write_text(HEADER + f"{DAY},{last},1,1,0.9,0\n")
        first, _ = stage(self.home, folder, date.fromisoformat(last))
        args = ["--events", self.events, "--symbol", "IEF"]
        result = self.cli("record", "--inventory", first, *args)
        case = result["observations"][last]
        self.assertIsNone(case["returns"])
        self.assertEqual(case["status"], "OPEN")
        self.assertIn("missing_provider_cash", {f["reason"] for f in case["flags"]})
        cash.write_text(HEADER + f"{last},{last},1,1,0.9,0\n")
        second, _ = stage(self.home, folder, date.fromisoformat(last))
        updated = self.cli("record", "--inventory", second, *args, "--previous", result["review_sha256"])
        continued = updated["observations"][last]
        self.assertEqual(continued["status"], "CONTINUING")
        self.assertEqual({flag["reason"] for flag in continued["flags"]}, {"action_without_prior_close"})
        self.assertEqual(replay(self.home, updated["review_sha256"]), updated)
        cash.unlink()
        third, _ = stage(self.home, folder, date.fromisoformat(last))
        with self.assertRaisesRegex(ValueError, "same ETF and feeds"):
            review(self.home, kind="inventory", key=third, symbol="IEF", evidence=self.events,
                   previous=result["review_sha256"], record=True)

    def test_disappearing_coverage_cannot_close_a_finding(self):
        self.event("IEF", cash="1")
        snapshot = self.capture("before", adjusted=("100", "99"))
        review_id = review(self.home, key=snapshot, kind="snapshot", symbol="IEF",
                           evidence=self.events, record=True)["review_sha256"]
        self.event("IEF", cash="1", no_splits=True)
        after = review(self.home, key=self.capture("after"), kind="snapshot", symbol="IEF",
                       evidence=self.events, previous=review_id)
        self.assertEqual(after["observations"][DAY]["status"], "UNVERIFIED")
        self.assertEqual(after["open_dates"], [DAY])

    def test_rejects_edited_status_even_with_new_content_id(self):
        self.event("IEF", cash="2")
        record = review(self.home, kind="snapshot", key=self.capture("prices"),
                        symbol="IEF", evidence=self.events, record=True)
        record.pop("review_sha256")
        record["observations"][DAY]["status"] = "RESOLVED"
        raw = json_bytes(record)
        (self.root / "action-reviews" / digest(raw)).write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "differs"):
            replay(self.home, digest(raw))

    def test_partial_eodhd_receipt_rebuilds_from_its_original_responses(self):
        folder = self.base / "secondary"
        folder.mkdir()
        eodhd(folder)
        (folder / "unrelated.txt").write_text("skip this file")
        source = marilux(self.base / "primary", ["QQQ"])
        snapshot, _ = capture(self.home, "Marilux", [source], EODHD_END)
        report = review(self.home, kind="snapshot", key=snapshot, symbol="QQQ", evidence=folder, record=True)
        self.assertEqual(report["status"], "FOLLOW_UP")
        self.assertEqual(report["independent_events"]["overlap_returns_checked"], 1)
        self.assertEqual(set(report["documents"]), {"receipt.json", "QQQ-eod.json", "QQQ-div.json", "QQQ-splits.json"})
        (folder / "QQQ-div.json").unlink()
        self.assertEqual(replay(self.home, report["review_sha256"]), report)
