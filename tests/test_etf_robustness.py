"""Calendar and strictly lagged regime diagnostics."""
import json
from math import prod
from unittest import TestCase

from quantlab.etf_robustness import analyze
from quantlab.etf_rolling import summarize
from quantlab.rotation_dates import sessions


class RobustnessTests(TestCase):
    days = [day for day in sessions(dict(start_year=2021, end_year=2025)) if day >= "2021-01-01"]

    def test_prior_close_only(self):
        # A flat 63-session window precedes the loss. A down window precedes the gain.
        market = [10000.]*64 + [8000.,12000.]
        path = [10000.]*64 + [9000.,9900.]
        r = analyze(self.days[:66], path, market)
        up, down = r["regimes"]
        self.assertEqual((up["sessions"],down["sessions"]), (1,1))
        self.assertAlmostEqual(up["strategy"], -.10)
        self.assertAlmostEqual(up["benchmark"], -.20)
        self.assertAlmostEqual(down["strategy"], .10)
        self.assertAlmostEqual(down["benchmark"], .50)
        self.assertEqual(r["rolling"],summarize(self.days[:66], path, market))
        json.dumps(r,allow_nan=False)

    def test_short_window_has_no_conditional_estimate(self):
        r = analyze(self.days[:64], [9995.]*64, [9995.]*64)
        for group in r["regimes"]:
            self.assertEqual(group["sessions"],0)
            self.assertIsNone(group["strategy"])
            self.assertIsNone(group["benchmark"])
        self.assertAlmostEqual(r["years"][0]["strategy"], -.0005)
        self.assertTrue(r["years"][0]["partial"])

    def test_partial_boundaries_full_year_and_overnight_move(self):
        days = self.days[10:-10]
        market = [9900. if d < "2022" else 10890. for d in days]
        path = [11000. if d < "2022" else 10450. for d in days]
        rows = analyze(days,path,market)["years"]
        self.assertEqual([r["partial"] for r in rows], [True,False,False,False,True])
        self.assertAlmostEqual(rows[1]["strategy"], -.05)
        self.assertAlmostEqual(rows[1]["benchmark"], .10)
        self.assertAlmostEqual(prod(1+r["strategy"] for r in rows),path[-1]/10000)
        self.assertAlmostEqual(prod(1+r["benchmark"] for r in rows),market[-1]/10000)

    def test_missing_session_marks_year_partial_and_bad_alignment_fails(self):
        days = self.days[:30]+self.days[31:]
        values = [10000.]*len(days)
        self.assertTrue(analyze(days,values,values)["years"][0]["partial"])
        with self.assertRaises(ValueError):
            analyze(days,values,values[:-1])

    def test_regime_never_bridges_a_gap(self):
        days = self.days[:30]+self.days[31:90]
        values = [10000.]*len(days)
        report = analyze(days,values,values)
        self.assertEqual(sum(r["sessions"] for r in report["regimes"]),0)
