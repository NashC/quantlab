from decimal import Decimal, localcontext
import unittest

from quantlab.lag_periods import compare


def account():
    periods = ("2011–2025", "2011–2013", "2014–2016", "2017–2019", "2020–2022", "2023–2025")
    return dict(ledger_sha256="a"*64, mean_bil=".2", cost_usd="132.09", periods={
        w: dict(cagr=".042", max_drawdown=".15", turnover="2", total_return=".12") for w in periods})


class LagPeriodsTests(unittest.TestCase):
    def test_units_signs_and_strict_paired_growth_wins(self):
        base, lag = account(), account()
        lag["periods"]["2011–2025"].update(cagr=".04325", max_drawdown=".18")
        lag["periods"]["2011–2013"]["cagr"] = ".04200000000000000000000000000001"
        lag["periods"]["2014–2016"]["cagr"] = "-.01"
        lag["periods"]["2023–2025"]["cagr"] = ".06"
        lag["cost_usd"] = "128.77"
        with localcontext(prec=2):
            result = compare(base, lag)
        self.assertEqual(result, dict(growth_pp="0.12500", loss_pp="3.00", cost_usd="-3.32",
                                      wins=2, windows=5))
        self.assertEqual(compare(lag, base)["wins"], 1)
        self.assertEqual(compare(lag, lag)["wins"], 0)
        self.assertEqual(Decimal(compare(lag, base)["loss_pp"]), -3)

    def test_independent_check_catches_rounded_comparisons(self):
        from quantlab.lag_audit import paired
        a,b = account(),account()
        b["periods"]["2011–2013"]["cagr"] = ".04200000000000000001"
        gap = compare(a,b)
        paired(a,b,gap)
        for corrupt in (dict(gap,wins=0),dict(gap,loss_pp="0.1"),dict(gap,cost_usd="1")):
            with self.assertRaises(ValueError):
                paired(a,b,corrupt)

    def test_rejects_unpaired_periods_and_invalid_numbers(self):
        broken = account()
        del broken["periods"]["2017–2019"]
        invalid = account()
        invalid["periods"]["2011–2025"]["max_drawdown"] = "-.15"
        for bad in (broken, invalid, dict(account(), cost_usd="NaN")):
            for pair in ((bad, account()), (account(), bad)):
                with self.assertRaises(ValueError):
                    compare(*pair)
