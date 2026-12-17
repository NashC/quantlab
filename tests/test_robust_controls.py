"""P20.1 exposure matching and lagged control timing on synthetic panels."""

from copy import deepcopy
from datetime import date
from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest

from quantlab import explore, strategy_account
from quantlab.robust_controls import controls


def panel(through="2019-01-03", shock=True):
    days = explore.sessions_for(date(2016, 12, 29), date.fromisoformat(through))
    result = {}
    for name in ("SPY", "BIL"):
        rows = []
        for day in days:
            price = 100
            if shock:
                if name == "SPY" and "2017-01-10" <= day < "2018-01-02":
                    price = 400
                if name == "BIL" and day >= "2017-02-07":
                    price = 200
            rows.append(dict(date=day, close=str(price), total_index=str(D(price) / 100),
                             total_return=str(D(price) / previous - 1) if rows else None,
                             cash="0" if rows else None, split="1" if rows else None))
            previous = price
        result[name] = rows
    return result


def held(rows):
    return sum(D(r["sleeves"]["SPY"]["weight"]) for r in rows[:-1]) / (len(rows) - 1)


class ControlTests(unittest.TestCase):
    def test_monthly_exposure_match_includes_drift_and_excludes_final_close(self):
        data = panel("2017-03-01")
        rows = strategy_account.ledger(data, {"2017-01-03": D(".6"), "2017-03-01": D(0)})
        weights = controls(data, rows)
        matched = weights["matched"]
        self.assertEqual(list(matched), ["2017-01-03", "2017-02-01", "2017-03-01"])
        self.assertEqual(len(set(matched.values())), 1)
        self.assertGreater(abs(matched["2017-01-03"] - held(rows)), D(".001"))
        self.assertAlmostEqual(held(strategy_account.ledger(data, matched)), held(rows), delta=D("1e-12"))
        alternative = strategy_account.ledger(data, {"2017-01-03": D(".6"), "2017-03-01": D(1)})
        self.assertEqual(weights, controls(data, alternative))
        with localcontext(prec=4, rounding=ROUND_DOWN):
            self.assertEqual(weights, controls(data, rows))

    def test_year_end_switch_and_no_future_knowledge(self):
        data = panel(shock=False)
        first = {"2017-01-03": D(".05"), "2017-12-29": D(".9")}
        rows = strategy_account.ledger(data, {**first, "2018-01-02": D(".3")})
        changed = strategy_account.ledger(data, {**first, "2018-01-02": D(".8")})
        original = controls(data, rows)
        other = controls(data, changed)
        lagged = original["lagged"]
        self.assertEqual(len(lagged), 25)
        for day, weight in lagged.items():
            if day < "2019":
                self.assertEqual(weight, D(".8") if day < "2018" else D(".05"))
                self.assertEqual(weight, other["lagged"][day])
        # December's post-close .9 is earned on the first interval ending in 2018.
        n = sum(r["date"].startswith("2018") for r in rows)
        self.assertAlmostEqual(lagged["2019-01-02"], (D(".9") + (n-1)*D(".3")) / n, delta=D("1e-24"))
        self.assertNotEqual(lagged["2019-01-02"], other["lagged"]["2019-01-02"])
        self.assertNotEqual(original["matched"], other["matched"])
        strategy_account.ledger(data, lagged)

    def test_small_repeating_prior_exposure_is_an_executable_weight(self):
        data = panel("2018-01-03", shock=False)
        rows = strategy_account.ledger(data, {"2017-01-03": D(".8"), "2017-01-04": D(0)})
        lagged = controls(data, rows)["lagged"]
        self.assertTrue(0 < lagged["2018-01-02"] < D(".01"))
        strategy_account.ledger(data, lagged)

    def test_boundary_allocations(self):
        data = panel("2017-02-03")
        for weight in (D(0), D(1)):
            rows = strategy_account.ledger(data, {"2017-01-03": weight})
            self.assertEqual(set(controls(data, rows)["matched"].values()), {weight})

    def test_incomplete_or_mismatched_inputs_fail(self):
        data = panel("2017-02-03")
        rows = strategy_account.ledger(data, {"2017-01-03": D(".5")})
        for bad in (rows[:-1], rows[1:], rows[:2] + rows[3:], rows[::-1], []):
            with self.assertRaises(ValueError):
                controls(data, bad)
        for field, value in (("weight", "NaN"), ("weight", "1.1"), ("weight", "0.1"), ("total_index", "5")):
            bad = deepcopy(rows)
            bad[2]["sleeves"]["SPY"][field] = value
            with self.assertRaises(ValueError):
                controls(data, bad)
        data["SPY"].pop(5)
        data["BIL"].pop(5)
        with self.assertRaises(ValueError):
            controls(data, rows[:3] + rows[4:])
