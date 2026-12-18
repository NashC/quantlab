"""Hand-calculated P25 comparisons and checks against direct daily scans."""

import json
import unittest
from decimal import Context, Decimal as D, ROUND_DOWN, localcontext

from quantlab import strategy_walk
from quantlab.allocation_tradeoffs import evaluate


class AllocationTradeoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = [d for d in strategy_walk.sessions() if d >= "2017-01-01"]

    def setUp(self):
        self.fixed = [f"fixed_{n}" for n in range(0, 81, 10)]
        self.ledgers = {key: [dict(date=d, wealth_usd="10000") for d in self.days]
                        for key in ["ewma", "baseline", "passive", *self.fixed]}

    def test_dominance_ties_and_counts(self):
        # EWMA loses 10% and finishes at $12,000. Set one tie on each
        # axis separately and another account tied on both dimensions.
        for key, low, end in [("ewma", 9000, 12000), ("fixed_0", 9000, 15000),
                              ("fixed_10", 9500, 12000), ("fixed_20", 9000, 12000),
                              ("fixed_30", 7500, 10000), ("fixed_40", 7500, 15000)]:
            self.ledgers[key][1]["wealth_usd"] = str(low)
            self.ledgers[key][-1]["wealth_usd"] = str(end)
        result = evaluate(self.ledgers)
        self.assertEqual(json.loads(json.dumps(result)), result)
        full = result["full"]
        self.assertEqual(full["fixed_no_worse"], self.fixed[:3])
        pairs = full["pairs"]
        self.assertEqual([pairs[k]["outcome"] for k in self.fixed[:5]],
                         ["control", "control", "tie", "ewma", "tradeoff"])
        self.assertEqual(D(pairs["fixed_40"]["relative_growth"]), D("-.2"))
        self.assertEqual(D(pairs["fixed_40"]["drawdown_relief"]), D(".15"))
        self.assertEqual(len(pairs), 11)
        self.assertEqual(result["rolling_counts"]["fixed_30"],
                         dict(ewma=2, tie=71, control=0, tradeoff=0))
        self.assertTrue(all(sum(counts.values()) == 73 for counts in result["rolling_counts"].values()))
        self.assertEqual(result["any_fixed_windows"], 73)

    def test_only_fixed_matches_count_and_each_window_counts_once(self):
        # Both non-grid references tie EWMA throughout. Every rolling
        # window except the last contains one of these two drawdowns.
        for key in self.fixed:
            for day in ("2019-12-31", "2022-12-30"):
                self.ledgers[key][self.days.index(day)]["wealth_usd"] = "9000"
        result = evaluate(self.ledgers)
        self.assertEqual(result["any_fixed_windows"], 1)
        self.assertEqual(result["full"]["fixed_no_worse"], [])
        self.assertEqual(result["windows"][-1]["fixed_no_worse"], self.fixed)

    def test_starting_cash_and_preceding_close(self):
        rows = self.ledgers["ewma"]
        rows[0]["wealth_usd"] = "9995"
        rows[self.days.index("2017-01-31")]["wealth_usd"] = "12500"
        rows[self.days.index("2017-02-01")]["wealth_usd"] = "6250"
        windows = evaluate(self.ledgers)["windows"]
        self.assertEqual(len(windows), 73)
        self.assertEqual([(w["start"], w["through"]) for w in (windows[0], windows[1], windows[-1])],
                         [("2017-01-03", "2019-12-31"), ("2017-02-01", "2020-01-31"),
                          ("2023-01-03", "2025-12-31")])
        for window, growth, relief in zip(windows[:3], ("0", "-.2", "0"), ("-.5", "-.5", "0"), strict=True):
            pair = window["pairs"]["baseline"]
            self.assertEqual(D(pair["relative_growth"]), D(growth))
            self.assertEqual(D(pair["drawdown_relief"]), D(relief))
        rows[self.days.index("2017-01-31")]["wealth_usd"] = "10000"
        rows[self.days.index("2017-02-01")]["wealth_usd"] = "10000"
        first = evaluate(self.ledgers)["windows"][0]["pairs"]["baseline"]
        self.assertEqual(D(first["drawdown_relief"]), D("-.0005"))

    def test_every_window_against_daily_peaks(self):
        values = [D(9000 + (i * 7919) % 4100) for i in range(len(self.days))]
        for row, value in zip(self.ledgers["ewma"], values, strict=True):
            row["wealth_usd"] = str(value)
        with localcontext(prec=6, rounding=ROUND_DOWN):
            result = evaluate(self.ledgers)
        with localcontext(Context(prec=80)):
            for period in [*result["windows"], result["full"]]:
                i = self.days.index(period["start"])
                j = self.days.index(period["through"])
                initial = peak = values[i-1] if i else D(10000)
                worst = D(0)
                for value in values[i:j+1]:
                    peak = max(peak, value)
                    worst = max(worst, 1 - value / peak)
                pair = period["pairs"]["passive"]
                self.assertEqual(D(pair["drawdown_relief"]), -worst)
                self.assertEqual(D(pair["relative_growth"]), values[j] / initial - 1)

    def test_rounding_boundary(self):
        with localcontext(prec=80):
            for key, units in zip(self.fixed, (1, 2, -1, -2)):
                self.ledgers[key][2]["wealth_usd"] = str(10000 - units * D("1e-36"))
        report = evaluate(self.ledgers)
        self.assertEqual(D(report["tolerance"]), D("1e-40"))
        pairs = report["full"]["pairs"]
        self.assertEqual([pairs[key]["outcome"] for key in self.fixed[:4]],
                         ["tie", "ewma", "tie", "ewma"])

    def test_invalid_accounts_sessions_and_wealth(self):
        for value in (None, {}, {**self.ledgers, "fixed_90": []}, {**self.ledgers, "ewma": []}):
            with self.assertRaises(ValueError):
                evaluate(value)
        for change in [dict(date=self.days[1]), *[dict(wealth_usd=v) for v in ("0", "NaN", -1)]]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                evaluate({**self.ledgers, "ewma": [{**self.ledgers["ewma"][0], **change},
                                                   *self.ledgers["ewma"][1:]]})
