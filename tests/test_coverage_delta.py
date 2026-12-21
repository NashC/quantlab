"""Synthetic private snapshot pairs for coverage attribution."""
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quantlab import coverage_delta, explore, world_quality
from quantlab.codec import digest, json_bytes


def snapshot(count, previous=None):
    calendars = {y:explore.sessions_for(date(2025-y,12,31),date(2025,12,31)) for y in coverage_delta.YEARS}
    checkpoint = dict(schema=2, screen_version=2, responses=count, vintage="2026-12-13",
                      source_sha256="a"*64, receipt_lineage_sha256="b"*64, projection_key="c"*64)
    definition = dict(schedule="XNYS", venues=list(world_quality.VENUES), zero_rule=1,
                      library="fixture", sessions_sha256=digest(json_bytes(calendars)))
    rows, windows, horizons = [], [], {}
    for y, days in calendars.items():
        for code in ("A","B","C"):
            covered = code == ("B" if previous else "A")
            why = {} if covered else {"missing_session":days[int(bool(previous))]}
            rows.append(dict(years=y, code=code, status="SCREENED", removed=0, covered=covered,
                             preview_covered=covered, excluded=why, preview_excluded=why))
        windows.append(dict(years=y, opening=days[0], through=days[-1], sessions=len(days),
                            price_covered=1, preview_covered=1, by_screen={"SCREENED":1},
                            preview_by_original_screen={"SCREENED":1}, zero_bars_removed=0))
        horizons[str(y)] = {k:dict(gained=["B"], lost=["A"]) for k in
                            ("price_covered","preview_covered","screened_covered")}
    return dict(kind="us_etf_coverage", report_version=1, definition=definition,
                projection_verified=True, research_authorized=False, checkpoint=checkpoint,
                screens={"SCREENED":3}, funds=3, windows=windows,
                changes=dict(previous=previous, horizons=horizons) if previous else None), rows


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.old, self.new = (Path(temp.name)/f for f in ("first", "second"))
        first, rows = snapshot(1)
        world_quality.write_snapshot(self.old, first, rows)
        self.data = snapshot(2, first["checkpoint"])

    def test_replacement_without_net_growth(self):
        world_quality.write_snapshot(self.new, *self.data)
        diff = coverage_delta.compare(self.old,self.new)
        self.assertFalse(diff["research_authorized"])
        for window in diff["horizons"].values():
            self.assertEqual((window["before"],window["after"]), (1,1))
            self.assertEqual(window["gained"], ["B"])
            self.assertEqual(window["lost"], ["A"])
            self.assertEqual(window["revised"], ["C"])
        self.new.write_bytes(self.new.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            coverage_delta.compare(self.old,self.new)

    def test_reject_rehashed_inconsistencies(self):
        for change in (lambda r,i:r["changes"]["previous"].update(responses=0),
                       lambda r,i:r["definition"].update(library="changed"),
                       lambda r,i:i.append(i[0]),
                       lambda r,i:r["windows"][0].update(price_covered=2),
                       lambda r,i:r["changes"]["horizons"]["5"]["screened_covered"].update(lost=[]),
                       lambda r,i:i[0].update(excluded={})):
            report, rows = deepcopy(self.data)
            change(report,rows)
            world_quality.write_snapshot(self.new, report, rows, replace=True)
            with self.assertRaises(ValueError):
                coverage_delta.compare(self.old,self.new)
