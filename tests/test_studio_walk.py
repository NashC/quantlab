from copy import deepcopy
from decimal import Decimal as D
from unittest import TestCase

from quantlab import rotation_dates, rotation_report, studio_walk


class WalkTests(TestCase):
    @classmethod
    def setUpClass(cls):
        base = dict(schema=1, start_year=2019, end_year=2025, frequency="quarterly",
                    allocation="equal", lookback=63, fee_bp=5, equities=["AAA"],
                    equity_cap_pct=100, symbols=["AAA","BBB"], top_n=1)
        dates = rotation_dates.sessions(base)
        cls.panel = {}
        for name in ("AAA","BBB","BIL"):
            rows = cls.panel[name] = []
            previous = 100
            for day in dates:
                price = 100
                if name == "AAA":
                    if day >= "2021-08-02":
                        price = 200
                    if day >= "2024-05-01":
                        price = 50
                rows.append(dict(date=day,close=str(price),total_index=str(D(price)/100),
                                 cash="0" if rows else None,split="1" if rows else None,
                                 total_return=str(D(price)/previous-1) if rows else None))
                previous = price
        policy = dict(schema=3,through=dates[-1],entry=rotation_dates.entry(base),
                      bundle_sha256="e"*64, controls=["equal_hold","equal_reset"],
                      starting_cash_usd="10000", retrospective=True, research_authorized=False)
        cls.cases = [rotation_report.evaluate(dict(policy,spec=dict(base,top_n=n)),cls.panel,[])
                     for n in (1,2)]

    def test_switch_and_costs(self):
        result = studio_walk.evaluate(self.panel,self.cases)
        self.assertFalse(result["unseen"])
        self.assertEqual([f["trial"] for f in result["folds"]],[1,2])
        for f in result["folds"]:
            self.assertLess(f["training_end"],f["first_fill"])
        account = result["accounts"]["strategy"]["summary"]
        self.assertGreater(D(account["cost_usd"]),D(5))
        self.assertLess(D(account["ending_wealth_usd"]),2500)
        self.assertLess(D(account["years"]["2025"]),0)
        self.assertIn("Previously examined",studio_walk.render(result))

    def test_offsetting_errors_cannot_hide_in_combined_growth(self):
        days = [f"{y}-12-31" for y in range(2019,2024)]
        years = dict.fromkeys((day[:4] for day in days), "0")
        years.update({"2020":"1", "2021":"-0.5"})
        with self.assertRaisesRegex(ValueError, "training"):
            studio_walk._training(dict(wealth=["10000"]*5, summary=dict(years=years)), days, 2024)

    def test_selection_is_causal_and_ties_use_frozen_order(self):
        cases = deepcopy(self.cases)
        cases[1]["accounts"]["strategy"] = deepcopy(cases[0]["accounts"]["strategy"])
        for case in cases:
            account = case["accounts"]["strategy"]
            account["wealth"][-1] = "garbage"
            account["summary"]["years"]["2025"] = "garbage"
        result = studio_walk.evaluate(self.panel,cases)
        self.assertEqual([f["trial"] for f in result["folds"]],[1,1])

    def test_reject_mixed_fees_and_inconsistent_training_history(self):
        cases = deepcopy(self.cases)
        cases[1]["policy"]["spec"]["fee_bp"] += 1
        with self.assertRaisesRegex(ValueError,"matching"):
            studio_walk.evaluate(self.panel,cases)
        cases = deepcopy(self.cases)
        cases[1]["accounts"]["strategy"]["summary"]["years"]["2020"] = "1"
        with self.assertRaisesRegex(ValueError,"training"):
            studio_walk.evaluate(self.panel,cases)
        with self.assertRaisesRegex(ValueError,"Repeated"):
            studio_walk.evaluate(self.panel,[cases[0],cases[0]])
