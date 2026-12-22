from unittest import TestCase

from quantlab import rotation_dates, studio_horizons as horizons


def sample(start):
    spec = dict(start_year=start, end_year=2025)
    entry = rotation_dates.entry(spec)
    days = [d for d in rotation_dates.sessions(spec) if d >= entry]
    return dict(policy=dict(entry=entry, through=days[-1], spec=spec), days=days,
                accounts={k:dict(wealth=["100"]*len(days)) for k in ("strategy","monthly","benchmark")})


class HorizonTests(TestCase):
    def test_month_end_dates_and_anchored_net_returns(self):
        result = sample(2020)
        for i,day in enumerate(result["days"]):
            if day == "2020-01-30":
                result["accounts"]["strategy"]["wealth"][i] = "1"
            if day == "2025-12-31":
                result["accounts"]["strategy"]["wealth"][i] = "75"
                result["accounts"]["monthly"]["wealth"][i] = "125"
            result["accounts"]["benchmark"]["wealth"][i] = "200" if day < "2025-12-31" else "100"
        data = horizons.analyze(result)
        self.assertEqual([x["count"] for x in data["comparisons"]], [60,60,36,36,12,12])
        first, second = data["comparisons"][:2]
        self.assertEqual((first["wins"], first["ties"], first["losses"]), (0,59,1))
        self.assertEqual((first["start"],first["through"]),("2024-12-31","2025-12-31"))
        self.assertEqual(float(first["worst"]),-.5)
        self.assertEqual((second["wins"],second["ties"],second["losses"]),(1,59,0))
        self.assertEqual(second["start"],"2020-01-31")
        self.assertIn("-50.00",horizons.render(data))

    def test_no_inferred_opening_mark(self):
        data = horizons.analyze(sample(2025))
        self.assertTrue(all(r["count"] == 0 for r in data["comparisons"]))
        self.assertIn("Insufficient history",horizons.render(data))

    def test_reject_missing_session_and_nonpositive_wealth(self):
        result = sample(2024)
        result["days"].pop(10)
        with self.assertRaisesRegex(ValueError,"calendar"):
            horizons.analyze(result)
        result = sample(2024)
        result["accounts"]["monthly"]["wealth"][1] = "0"
        with self.assertRaisesRegex(ValueError,"wealth"):
            horizons.analyze(result)
