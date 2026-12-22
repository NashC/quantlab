from unittest import TestCase

from quantlab import rotation_dates, rotation_report, studio_walk


def grid(start):
    spec = dict(schema=1, start_year=start, end_year=2025, frequency="quarterly",
                lookback=63, fee_bp=0, equities=["AAA"], equity_cap_pct=100,
                symbols=["AAA","BBB"], top_n=1)
    days = rotation_dates.sessions(spec)
    panel = {s:[dict(date=d, close="100", total_index="1", cash="0" if i else None,
                     split="1" if i else None, total_return="0" if i else None)
                for i,d in enumerate(days)] for s in ("AAA","BBB","BIL")}
    policy = dict(schema=3, through=days[-1], entry=rotation_dates.entry(spec),
                  bundle_sha256="e"*64, controls=["equal_hold","equal_reset"],
                  starting_cash_usd="10000", retrospective=True, research_authorized=False)
    cases = [rotation_report.evaluate(dict(policy,spec=dict(spec,top_n=n)),panel,[])
             for n in (1,2)]
    return panel, cases


class WindowTests(TestCase):
    def test_near_ties_keep_grid_order_and_preserve_old_receipts(self):
        from fractions import Fraction
        scores = [Fraction(1),Fraction(1)+Fraction(1,10**15)]
        self.assertEqual(studio_walk._winner(scores),0)
        self.assertEqual(studio_walk._winner(scores,legacy=True),1)
        scores.append(Fraction(1)+Fraction(1,10**9))
        self.assertEqual(studio_walk._winner(scores),2)

    def test_nonstandard_evaluation_start_rejected(self):
        with self.assertRaisesRegex(ValueError,"training window"):
            studio_walk._evaluate({},[],3,4)

    def test_matched_selection_and_causality(self):
        panel, cases = grid(2018)
        # Model a verified candidate that doubled in 2019. Only the seven-year
        # training sample contains that gain. Never inspect test-year returns.
        a = cases[1]["accounts"]["strategy"]
        a["summary"]["years"]["2019"] = "1"
        a["wealth"] = ["20000" if d >= "2019" else "10000" for d in cases[1]["days"]]
        a["wealth"][-1] = "invalid"
        a["summary"]["years"]["2025"] = "invalid"
        html = studio_walk.windows(panel,cases)
        self.assertIn("2025-01-02 – 2025-12-31",html)
        self.assertIn("#1 · 2022-01-03",html)
        self.assertIn("#1 · 2020-01-02",html)
        self.assertIn("#2 · 2018-01-02",html)
        self.assertEqual(html.count("$10,000.00"),5)

    def test_short_grid_preserves_standard_five_year_run(self):
        panel, cases = grid(2020)
        before = studio_walk.render(studio_walk.evaluate(panel,cases))
        html = studio_walk.windows(panel,cases)
        self.assertIn("at least eight", html)
        self.assertNotIn("<th>7 years",html)
        self.assertIn("2025-01-02 – 2025-12-31",html)
        self.assertEqual(before, studio_walk.render(studio_walk.evaluate(panel,cases)))
