import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from quantlab import etf_universe as u
from quantlab import historian as h
from quantlab.codec import digest, json_bytes

DAYS = ["2024-01-02", "2024-01-03"]


def capture(values, days=DAYS):
    return ([dict(date=day, close=str(price)) for day, price in zip(days, values, strict=True)],
            dict(source="etf_warehouse", archive_blockers=[], warnings=[], snapshot="ref", integrity_gaps=[]))


class UniverseTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / "history").mkdir()
        self.source = self.home / "world.sqlite"

    def test_membership_and_scoped_failures(self):
        self.assertEqual(set(u.GROUP), set(u.ARCHIVE_STARTS) | set(u.WORLD))
        self.assertEqual(len(u.GROUP), 47)
        self.assertEqual(sum(map(len, u.GROUPS.values())), 47)
        selected = dict(BIL=capture([1, 2]), SPY=capture([1, "2.0"]), XHB=capture([3, 4]),
                        XSW=capture([2, 0]), IEF=capture([4], DAYS[:1]),
                        EFA=capture([10, 11], DAYS[::-1]), IWM=capture([8, 8], DAYS[:1] * 2))
        items = u._rank(selected, DAYS)
        self.assertEqual([s for s, f in items.items() if f["grade"] == "C"], ["XHB"])
        self.assertIn("archive-only", items["XHB"]["next_step"])
        self.assertIn("Repeated", items["BIL"]["integrity_gaps"][0])
        self.assertEqual(items["IEF"]["missing_examples"], [DAYS[-1]])
        self.assertEqual(items["LQD"]["archive_status"], "MISSING")
        self.assertTrue(all(f["research_authorized"] is False for f in items.values()))

    def test_routes_only_core_replays_and_preserves_raw_grade(self):
        inventory = dict(BIL=capture([1, 2]), XHB=capture([3, 4]), EEM=capture([4, 5]))
        inventory["EEM"][1]["integrity_gaps"].append("Unresolved changes")
        self.enterContext(patch.object(u, "_warehouse", return_value=(inventory, "audit")))
        kwargs = dict(start=DAYS[0], through=DAYS[1])
        raw = u.assess(self.home, Path("example"), **kwargs)
        self.assertEqual(raw["counts"], dict(A=0, B=0, C=2, D=45))
        (self.home / "evidence.json").write_text("{}")
        detail = dict(grade="B", bounds={"terminal_relative_bp": "0"}, identity_blockers=[],
                      raw_blockers=[], evidence_blockers=[])
        proposal = dict(grade="B", next_step="Review", research_authorized=False, warnings=[],
                        funds={"BIL": detail}, grade_b_exceptions=[],
                        blockers=[], strict_blockers=["Gap"], qualification_sha256="test", grade_b_policy={})
        with patch.object(u.research_grades, "assess", return_value=proposal) as fn:
            report = u.assess(self.home, Path("example"), snapshot="pair", events=self.home, **kwargs)
            fn.assert_called_once_with(self.home, self.home, snapshot="pair", references=["ref"],
                                       symbols=["BIL"], profile="buy_and_hold", **kwargs)
            self.assertEqual(report["counts"], dict(A=0, B=1, C=1, D=45))
            self.assertEqual(report["archive_counts"], dict(C=2, D=45))
            self.assertFalse(report["research_authorized"] or report["study_authorized"])
            proposal["research_authorized"] = True
            with self.assertRaisesRegex(ValueError, "Unexpected research grade"):
                u.assess(self.home, Path("example"), snapshot="pair", events=self.home, **kwargs)

    def test_world_overlap_comparison_does_not_stitch_and_flags_changes(self):
        listing = [dict(code="SPY", market="US", population="active", asset="ETF", currency="USD")]
        rows = [dict(date=d, open=5, high=6, low=4, close=5, adjusted_close=5, volume=1) for d in DAYS]
        def compare(values, records=rows, identity=listing):
            return u._compare_delivery("SPY", capture(values)[0], {}, records, identity, DAYS)
        self.assertEqual(compare(["5.000", 5])["status"], "MATCH")
        self.assertEqual(compare([5, 6])["differences"], [DAYS[1]])
        self.assertEqual(compare([5, 5], rows[:1])["status"], "INCOMPLETE")
        self.assertEqual(compare([5, 5], identity=listing * 2)["status"], "INVALID")
        self.assertEqual(compare([5, 5], rows*2)["status"], "INVALID")

    def test_missing_inputs_or_invalid_scope(self):
        for first, last in (("2024-01-01", DAYS[1]), (DAYS[0], DAYS[0]), (DAYS[1], DAYS[0])):
            with self.assertRaises(ValueError):
                u._sessions(first, last)
        with self.assertRaises(ValueError):
            u.assess(self.home, "database", snapshot="pair")
        screen = dict(schema=1, purpose="historian_reference_screen", research_authorized=False,
                      audit=dict(source_reconciliation="FAIL"))
        with patch.object(u.subprocess, "check_output", return_value=json_bytes(screen)):
            with self.assertRaisesRegex(ValueError, "reconciled"):
                u._warehouse(self.home, "db", "python")

    def test_warehouse_revisions_and_corrupt_object(self):
        def write(kind, data):
            key = digest(json_bytes(data))
            folder = self.home / "history" / kind
            folder.mkdir()
            (folder / key).write_bytes(json_bytes(data))
            return key

        normalized = write("objects", dict(IEF=dict(bars=capture([2, 3])[0])))
        key = write("snapshots", dict(schema=2, provider="EODHD", normalized_sha256=normalized))
        fund = dict(snapshot=key, research_authorized=False, bars=2, first=DAYS[0], through=DAYS[-1],
                    comparisons=[dict(raw_changes=1)], status="BLOCKED", blockers=[], warnings=[])
        screen = dict(schema=1, purpose="historian_reference_screen", research_authorized=False,
                      audit=dict(source_reconciliation="PASS"), funds={"IEF.US": fund})
        with patch.object(u.subprocess, "check_output", return_value=json_bytes(screen)):
            archive, _ = u._warehouse(self.home, "db", "python")
            result = u._rank(archive, DAYS)["IEF"]
            self.assertEqual(result["grade"], "D")
            self.assertIn("revisions", result["next_step"])
            (self.home / "history/objects" / normalized).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                u._warehouse(self.home, "db", "python")

    def _save(self, *, duplicate=False, partial=False):
        listing = dict(Code="AGG", Currency="USD", Type="ETF", Isin=u.WORLD["AGG"])
        bars = [dict(date=d, open=5, high=6, low=4, close=5, adjusted_close=5, volume=1) for d in DAYS]
        deliveries = {"active US": [listing], "delisted US": [listing] if duplicate else [],
                      "eod US AGG": bars, "div US AGG": []}
        if not partial:
            deliveries["splits US AGG"] = []
        with closing(h.connection(self.source, create=True)) as db:
            for i, (job, rows) in enumerate(deliveries.items()):
                stamp = f"2025-01-01T00:00:{i:02}+00:00"
                raw = json.dumps(rows).encode()
                meta = dict(status="ok", job=job, sha256=digest(raw), received=stamp, reserved=stamp)
                h.save(db, job, meta, raw)

    def test_world_replays_quoted_originals_and_rejects_corruption(self):
        self._save()
        inventory, audit = u._world(self.source)
        self.assertEqual(audit["last_rowid"], 5)
        self.assertEqual(u._rank(inventory, DAYS)["AGG"]["grade"], "C")
        with closing(h.connection(self.source, create=True)) as db:
            db.execute("UPDATE responses SET rows=10 WHERE job='eod US AGG'")
            db.commit()
        with self.assertRaisesRegex(ValueError, "Intake changed"):
            u._world(self.source)

    def test_world_duplicate_or_pending_blocks(self):
        self._save(duplicate=True)
        item = u._rank(u._world(self.source)[0], DAYS)["AGG"]
        self.assertEqual(item["grade"], "D")
        self.assertIn("ISIN", item["next_step"])
        self.source = self.home / "partial.sqlite"
        self._save(partial=True)
        item = u._rank(u._world(self.source)[0], DAYS)["AGG"]
        self.assertEqual((item["grade"], item["rows"]), ("D", 2))
        self.assertIn("splits", item["next_step"])


if __name__ == "__main__":
    unittest.main()
