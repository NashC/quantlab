"""Offline end-to-end tests with a disposable Pi archive and fake provider."""
import json
import tempfile
import unittest
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch

import warehouse as w
import investigate
import test_daily_backup as fixture

b, c = w.b, w.c


class FollowTests(unittest.TestCase):
    def setUp(self):
        self.day = "2026-12-10"
        self.bars = {d: (D(10),) * 4 + (D("10000"), D(10)) for d in ("2026-12-09", self.day)}
        self.ref = dict(bars={"SPY": self.bars}, cash={"SPY": {self.day: D("1.903516")}})

    def capture(self, name, volume=10000, amount="1.90352", split=False, expired=False):
        bars = self.bars.copy()
        bars[self.day] = (D(10),) * 4 + (D(volume), D(10))
        if expired:
            bars = {}
        return name, {"SPY": (bars, {self.day: D(amount)} if amount else {}, split)}

    def test_thresholds_and_precision_do_not_clear_flags(self):
        report = investigate.follow([self.capture("first", 9900)], self.ref, set())
        event, = report["events"]
        self.assertTrue(event["rounding"] and event["flag"])
        self.assertEqual(event["cash_gap_bp"], D(".004"))
        self.assertEqual(event["gap"], D(".000004"))
        self.assertEqual(investigate.follow([self.capture("b", 10100, "1.903517")],
                                            self.ref, set())["events"], [])
        cash, vol = investigate.follow([self.capture("c", 9899, "1.903521")], self.ref, set())["events"]
        self.assertFalse(cash["rounding"])
        self.assertEqual(vol["percent"], D("-1.01"))
        self.assertTrue(vol["flag"])

    def test_corrections_missing_events_splits_and_expiry(self):
        captures = [self.capture("first", 9800), self.capture("second", 10000, None)]
        cash, volume = investigate.follow(captures, self.ref, set())["events"]
        self.assertEqual(cash["status"], "missing event")
        self.assertIsNone(cash["gap"])
        self.assertEqual((volume["original"], volume["revisions"], volume["status"]),
                         (9800, 1, "within threshold"))
        captures.append(self.capture("third", 12000, split=True))
        self.assertEqual(investigate.follow(captures, self.ref, set())["events"][1]["status"], "split review")
        captures.append(self.capture("fourth", expired=True))
        event = investigate.follow(captures, self.ref, set())["events"][1]
        self.assertEqual((event["status"], event["last"], event["samples"]), ("outside coverage", "second", 2))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.pi = fixture.DailyBackupTests()
        self.addCleanup(self.pi.doCleanups)
        self.pi.setUp()
        self.root = self.pi.work / "Market"
        self.pin = self.pi.work / "provider"
        self.pin.mkdir()
        self.enterContext(patch.object(w.q, "ROOT", self.pin))
        self.restic = self.enterContext(patch.object(b, "restic"))
        days = [day for day in c.CALENDAR.read_text().splitlines() if day.startswith("2026-")][:210]
        ref = dict(days=days, cash={s: {} for s in c.SYMBOLS}, bars={s: {
            day: dict(zip(w.q.FIELDS, (2, 3, 1, 2, 100, 2))) for day in days} for s in c.SYMBOLS})
        data = json.dumps(ref).encode()
        (self.pin / "reference.json").write_bytes(data)
        (self.pin / "reference.sha256").write_text(c.sha(data))
        self.stage()

    def stage(self):
        raw = self.pi.export()
        self.restic.return_value = raw
        history, daily = self.pi.inspect()
        state = dict(history=history, daily=daily, snapshot=c.sha(raw), digest=c.sha(raw),
                     through="2026-01-03", verified_ids=[c.sha(raw)])
        state["replay_checksum"] = b.replay_checksum(state)
        b.save(b.BASE / "collector.json", state)
        b.save(b.BASE / "status.json", dict(collector=dict(ok=True, snapshot=state["snapshot"])))

    def test_real_replay_point_in_time_no_stitching(self):
        first = w.refresh(self.root)
        self.assertEqual(first, w.refresh(self.root))
        self.restic.assert_called_once()
        self.assertEqual(self.root.stat().st_mode & 0o077, 0)
        def reply(symbol, kind, *args):
            if kind == "div" and symbol == "SPY":
                return 200, None, (b'[{"date":"2026-01-02","currency":"USD","unadjustedValue":0.123456,'
                                   b'"paymentDate":"2026-01-09"}]')
            return self.pi.reply(symbol, kind, *args)
        self.pi.request.side_effect = reply
        fixture.daily.run(self.pi.root)
        self.stage()
        second = w.refresh(self.root)
        self.assertNotEqual(first, second)
        self.pi.clock = datetime(2026, 1, 6, 23, 15, tzinfo=UTC)
        self.pi.request.side_effect = self.pi.reply
        fixture.daily.run(self.pi.root)
        self.stage()
        third = w.refresh(self.root)
        self.assertNotEqual(second, third)
        with w.connect(self.root, first) as old:
            self.assertEqual(old.execute("select count(*) from bars").fetchone(), (2,))
        with w.connect(self.root) as db:
            def count(table, stamp):
                return db.execute(f"select count(*) from {table}_at('daily', ?::TIMESTAMPTZ)", [stamp]).fetchone()[0]
            self.assertEqual(count("bars", "2026-01-05 23:15:01+00"), 0)
            self.assertEqual(count("bars", "2026-01-05 23:30:00+00"), 20)
            self.assertEqual(count("sources", "2026-01-05 23:30:00+00"), 14)
            self.assertEqual(count("actions", "2026-01-05 23:30:00+00"), 1)
            self.assertEqual(count("actions", "2026-01-06 23:30:00+00"), 0)
            self.assertEqual(db.execute("select usd, payable::varchar from actions").fetchone(),
                             (D(".123456"), "2026-01-09"))
            self.assertEqual(db.execute("select count(*) from bars where session < '2026-01-01'").fetchone(), (0,))
            self.assertEqual(db.execute("select count(*) from bars where received > completed").fetchone(), (0,))
        self.assertEqual(w.load(self.root)["batches"].keys() & w.load(self.root, first)["batches"].keys(),
                         {"weeks/2026-01-03/receipt.json"})
        self.assertFalse(any(self.pi.secret in p.read_bytes() for p in self.root.iterdir() if p.is_file()))

    def test_bad_restore_does_not_advance_and_tampering_fails_closed(self):
        before = w.refresh(self.root)
        fixture.daily.run(self.pi.root)
        self.stage()
        self.restic.return_value = b"broken"
        with self.assertRaises(b.Failure):
            w.refresh(self.root)
        self.assertEqual((self.root / "CURRENT").read_text().strip(), before)
        next(self.root.glob("*.parquet")).write_bytes(b"damaged")
        with self.assertRaises(b.Failure):
            w.connect(self.root)
        with self.assertRaises(b.Failure):
            w.load(self.root, "../invalid")

    def test_pending_backup_or_bad_pin_and_excess_precision_are_rejected(self):
        with self.assertRaises(b.Failure):
            w.number(D(".12345678901234567"))
        (self.pin / "reference.json").write_text("{}")
        with self.assertRaises(b.Failure):
            w.refresh(self.root)
        b.save(b.BASE / "status.json", dict(collector=dict(ok=False, pending=True)))
        with self.assertRaises(b.Failure):
            w.refresh(self.root)
        self.assertFalse((self.root / "CURRENT").exists())
