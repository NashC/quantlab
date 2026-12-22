from datetime import date
from unittest import TestCase
from unittest.mock import patch

import duckdb
import test_explore as fixtures
from quantlab import archive_hygiene as audit, archive_qualification, explore, explore_inputs, world_quality


class ArchiveTests(TestCase):
    def setUp(self):
        self.fx = fixtures.ExplorationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.days = ["2025-03-28", "2025-03-31", "2025-04-01", "2025-04-02"]
        self.source = dict(database=self.fx.database, quality=self.fx.quality)

    def test_database_and_pin_keep_originals(self):
        report = audit.audit(self.source, self.days)
        qualification = archive_qualification.qualify(self.source, self.days, lambda *_: None)
        self.assertEqual(report["checkpoint"], qualification["checkpoint"])
        self.assertEqual(report["summary"]["listings"], len(qualification["instruments"]))
        self.assertEqual(report["summary"]["invalid_price"], 2)
        self.assertEqual(report["summary"]["invalid_volume"], 2)
        self.assertEqual(report["summary"]["leading_gap"], 4)
        self.assertEqual(report["summary"]["internal_gap"], 1)
        self.assertIn("2025-04-01", str(report["findings"]["GAP"]))
        pin = explore_inputs.pin(self.fx.database, self.fx.quality, self.fx.root/"pins",
                                 addresses=["US:BIL","US:QQQ","US:ZERO"])
        snapshot = audit.audit(dict(bundle=pin), self.days)
        self.assertEqual(snapshot["checkpoint"], report["checkpoint"])
        self.assertEqual(snapshot["findings"], {c:report["findings"][c] for c in ("BIL","QQQ","ZERO")})
        clean = audit.audit(dict(bundle=pin), self.days[1:])
        self.assertEqual(clean["findings"], {})
        self.assertEqual(clean["summary"]["flagged"], 0)
        self.assertEqual(clean["summary"]["listings"], 3)

    def test_bad_source_or_window(self):
        with self.assertRaises(ValueError):
            audit.audit(self.source, self.days[::2])
        with self.assertRaises(ValueError):
            audit.audit(dict(self.source,bundle="x"), self.days)
        quality = world_quality.read_snapshot(self.fx.quality)
        quality["report"]["checkpoint"]["responses"] += 1
        with patch.object(world_quality, "read_snapshot", return_value=quality):
            with self.assertRaisesRegex(ValueError,"matching"):
                audit.audit(self.source, self.days)


class SessionTests(TestCase):
    def setUp(self):
        self.days = explore.sessions_for(date(2025,1,21), date(2025,2,3))
        self.bars = [dict(session=d, open_price="10", high="10", low="10", close_price="10",
                          adjusted_close="10", volume="5") for d in self.days]

    def scan(self, **funds):
        with duckdb.connect(":memory:") as db:
            return audit._scan(db, self.days, list(funds),
                               [dict(prices=p, exclusions=[]) for p in funds.values()])

    def test_shared_single_gaps_and_duplicates(self):
        bars = self.bars
        gap = bars[:3]+bars[4:]
        bad = dict(bars[0], high="9", volume="0")
        extra = dict(bars[0], session="2025-01-25")
        report = self.scan(A=gap+[bad], B=gap, C=bars[4:], D=bars[:3], E=[extra], F=bars)
        self.assertEqual(report["summary"], dict(listings=6, flagged=6, no_rows=1, leading_gap=1,
            trailing_gap=1, internal_gap=2, single_gap=2, shared_gap=2, duplicate=1, extra=1,
            invalid_price=1, invalid_volume=1, stale=1))
        self.assertIn("2 lack only this session", str(report["findings"]["A"]))
        self.assertIn(self.days[3], str(report["findings"]["B"]))
        self.assertEqual(report["findings"]["A"], self.scan(A=[bad]+gap, B=gap)["findings"]["A"])

    def test_stale_requires_consecutive_unique_valid_sessions(self):
        bars = self.bars
        report = self.scan(A=bars, B=bars+[bars[3]], C=bars[:3]+[dict(bars[3], volume="0")]+bars[4:],
                           D=bars[:-1]+[dict(bars[-1], close_price="10.0000000000000001", high="11")])
        self.assertEqual(report["summary"]["stale"], 1)
        self.assertIn("10 unchanged closes", str(report["findings"]["A"]))
        self.assertNotIn("D", report["findings"])
        self.assertFalse(any(self.scan()["summary"].values()))
