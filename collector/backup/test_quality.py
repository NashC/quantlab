"""Synthetic and offline. No personal files, network, Keychain or notifications."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

import quality as q

b, c = q.b, q.c


def row(price="100", volume=1_000_000, adjusted=None):
    return (D(price),) * 4 + (D(volume), D(adjusted or price))


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(b, "BASE", self.root))
        self.enterContext(patch.object(b, "restic", side_effect=AssertionError("real restore")))
        self.days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(220)]
        self.last = self.days[-1]
        self.ends = {self.last}
        self.bars = {d: row() for d in self.days}
        self.tables = {s: dict(eod=self.bars.copy(), div={self.days[0]: D(1)}, splits={}) for s in c.SYMBOLS}
        self.ref = dict(days=self.days, bars={s: self.bars for s in c.SYMBOLS},
                        cash={s: {self.days[0]: D(1)} for s in c.SYMBOLS})
        self.meta = dict(sessions=self.days, files={f"{s}-{k}.json": dict(revised=[])
                         for s in c.SYMBOLS for k in c.ENDPOINTS})

    def assess(self, prior=None):
        return q.analyze(self.meta, self.tables, prior, self.ref, self.ends)

    def test_uniform_rebase_and_precision(self):
        spy = self.tables["SPY"]["eod"]
        spy.update({d: row(adjusted="200") for d in self.days})
        result = self.assess()
        self.assertEqual(result["status"], "CLEAR")
        self.assertEqual(result["symbols"]["SPY"]["primary"]["targets_checked"], 1)
        spy[self.last] = row(adjusted="200.000000000000000000000000000000000001")
        result = self.assess()
        self.assertEqual(result["critical"], {"SPY.primary_target": [self.last]})
        self.assertEqual(result["symbols"]["SPY"]["primary"]["return_over_1bp"], [])

    def test_exact_threshold_and_above(self):
        for adjusted, expected in [("100.01", []), ("100.010001", [self.last])]:
            data = dict(self.bars)
            data[self.last] = row(adjusted=adjusted)
            result = q.compare(self.bars, data, self.ends, spy=False)
            self.assertEqual(result["return_over_1bp"], expected)
            self.assertEqual(result["targets_checked"], 0)

    def test_liquidity_screen_and_small_volume_rounding(self):
        self.tables["SPY"]["eod"][self.last] = row(volume=999999)
        result = self.assess()
        self.assertEqual(result["status"], "CLEAR")
        self.assertEqual(result["symbols"]["SPY"]["primary"]["raw_differences"]["volume"], [self.last])
        for day in self.days[-11:]:
            self.tables["SPY"]["eod"][day] = row(volume=99_999)
        result = self.assess()
        self.assertEqual(result["critical"]["SPY.liquidity_screen"], [self.last])
        self.assertEqual(len(result["review"]["SPY.volume"]), 11)

    def test_factor_and_action_mismatch(self):
        self.tables["BIL"]["div"][self.last] = D("2")
        result = self.assess()
        self.assertEqual(result["critical"]["BIL.factor"], [self.last])
        self.assertEqual(result["critical"]["BIL.cash_dates"], [self.last])
        self.tables["BIL"]["eod"][self.last] = row("98", adjusted="100")
        self.assertEqual(q.factors(self.tables["BIL"]["eod"], self.tables["BIL"]["div"]), [])
        self.ref["cash"]["BIL"][self.last] = D("2.000002")
        self.assertIn("BIL.cash", self.assess()["review"])
        self.tables["BIL"]["splits"][self.last] = D("0.5")
        result = self.assess()
        self.assertIn("BIL.split", result["critical"])
        self.assertIsNone(result["symbols"]["BIL"]["factor_over_1bp"])
        self.assertFalse(result["symbols"]["BIL"]["primary"]["volume_comparable"])

    def test_no_full_history_no_false_signal_match(self):
        self.ref["days"] = self.days[:199]
        self.ref["bars"] = {s: {d: self.bars[d] for d in self.ref["days"]} for s in c.SYMBOLS}
        result = self.assess()
        self.assertEqual(result["uncovered_recent"], self.days[199:])
        self.assertIn("insufficient_primary_history", result["review"])
        self.assertEqual(result["symbols"]["SPY"]["primary"]["targets_checked"], 0)
        self.assertEqual(result["symbols"]["SPY"]["primary"]["returns_checked"], 198)

    def test_target_change_below_return_threshold_between_vintages(self):
        prior = {s: dict(eod=self.bars.copy(), splits={}) for s in c.SYMBOLS}
        prior["SPY"]["eod"][self.last] = row(adjusted="100.00001")
        result = self.assess(prior)
        self.assertEqual(result["critical"], {"SPY.previous_target": [self.last]})

    def reference(self):
        raw = dict(self.ref, bars={s: {d: dict(zip(q.FIELDS, row())) for d in self.days} for s in c.SYMBOLS})
        data = json.dumps(raw, default=str).encode()
        (self.root / "reference.json").write_bytes(data)
        (self.root / "reference.sha256").write_text(b.sha(data))

    def test_reference_integrity_and_gaps(self):
        self.reference()
        q.reference(self.root, self.days)
        with self.assertRaises(b.Failure):
            q.reference(self.root, self.days[:-1])
        (self.root / "reference.json").write_text("{}")
        with self.assertRaises(b.Failure):
            q.reference(self.root, self.days)

    def test_catch_up_verified_restore_and_cache_integrity(self):
        self.reference()
        calendar = self.root / "calendar"
        calendar.write_text("\n".join(self.days))
        self.enterContext(patch.multiple(c, CALENDAR=calendar, CALENDAR_SHA256=b.sha(calendar.read_bytes())))
        weeks = ["2026-08-01", "2026-08-08"]
        history = {f"weeks/{week}/receipt.json": b.sha(week.encode()) for week in weeks}
        point = dict(snapshot="d"*64, through=weeks[-1], history=history, digest=b.sha(b"archive"))
        with patch.object(b, "restic", return_value=b"archive") as dump, \
                patch.object(b, "inspect_export", return_value=(history, weeks[-1])), \
                patch.object(q, "review_week", side_effect=[
                    dict(critical={"BIL.split": [self.last]}, review={}, through=self.last,
                         primary_through=self.last, uncovered_recent=[]),
                    dict(critical={}, review={}, through=self.last,
                         primary_through=self.last, uncovered_recent=[])]) as review:
            result = q.monitor(self.root, point)
            self.assertEqual(result["status"], "INVESTIGATE")
            self.assertEqual(q.monitor(self.root, point), result)
            dump.assert_called_once_with("collector", "dump", point["snapshot"], "/collector.tar")
            self.assertEqual(review.call_count, 2)
            report = self.root / "quality" / result["report"]
            report.write_text("{}")
            with self.assertRaisesRegex(b.Failure, "altered"):
                q.monitor(self.root, point)

    def test_analyzer_failure_isolated_from_backup(self):
        with patch.object(b, "run", side_effect=b.Failure("private")):
            self.assertEqual(b.quality_status("week"), {"ok": False, "error": "quality check unavailable"})

    def test_short_week_and_year_boundary(self):
        self.assertEqual(q.weekly_ends(["2026-12-23", "2026-12-24", "2026-12-28",
                                        "2026-12-31", "2027-01-04"]), {"2026-12-24", "2026-12-31"})
