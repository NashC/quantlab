from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from quantlab import stock_exit_evidence as exits
from quantlab.codec import digest, json_bytes


def item(code, day="2026-01-05"):
    isin, venue = exits.EVENTS[code][:2]
    return dict(isin=isin,venue=venue,population="delisted",exit_review=True,
                last_positive_observation=day,observed_after_window=True)


class ExitTests(TestCase):
    def test_ticker_reuse_and_rename(self):
        cade=exits.classify("CADE",item("CADE"))["event"]
        self.assertEqual(cade["predecessor"]["predecessor_ratio"],"0.70")
        self.assertEqual(cade["successor_units"],"2.475")
        mogo=exits.classify("MOGO",item("MOGO"))
        self.assertEqual(mogo["event"]["successor"],"ORIO")
        self.assertEqual(mogo["in_window_identity_events"],["2025-12-29"])
        self.assertEqual(exits.classify("CADE",item("CADE"))["in_window_identity_events"],["2021-10-29"])
        self.assertIsNone(mogo["event"]["cash_usd"])
        self.assertTrue(any("aliasing" in s for s in mogo["notes"]))
        mgic=exits.classify("MGIC",item("MGIC","2026-02-17"))
        self.assertEqual(mgic["exchange_last_trade"],"2026-02-23")
        self.assertTrue(mgic["notes"])

    def test_gross_amount_is_not_delivered(self):
        row=exits.classify("WBS",item("WBS"))
        self.assertEqual(row["event"]["cash_usd"],"48.75")
        self.assertEqual(row["event"]["successor_units"],"2.0548")
        self.assertFalse(row["bookable"])
        self.assertIsNone(row["settlement"])
        for changes in (dict(isin="OTHER"),dict(venue="OTHER"),dict(population="active"),
                        dict(last_positive_observation="2025-12-31")):
            with self.assertRaises(ValueError):
                exits.classify("WBS",dict(item("WBS"),**changes))

    def test_hash_window_and_scope(self):
        path=Path(self.enterContext(TemporaryDirectory()))/"report.json"
        report=dict(rows={c:item(c) for c in exits.EVENTS},research_authorized=False,
                    eligible_for_backtest=False,window=dict(start_year=2021,end_year=2025))
        raw=json_bytes(report)
        path.write_bytes(raw)
        path.chmod(0o600)
        with patch.object(exits,"SHA",digest(raw)):
            self.assertEqual(exits.review(path)["summary"]["after_window"],13)
            path.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError,"Unexpected"):
                exits.review(path)
        del report["rows"]["CADE"]
        path.write_bytes(json_bytes(report))
        with patch.object(exits,"SHA",digest(path.read_bytes())):
            with self.assertRaisesRegex(ValueError,"cohort"):
                exits.review(path)
