from decimal import localcontext
import unittest

from quantlab import general_gaps as gaps


def fixture():
    return {name: dict(ledger_sha256="a"*64, periods={
        w: dict(cagr="0.04", max_drawdown="0.18", turnover="3", total_return="0.2")
        for w in (gaps.FULL, *gaps.WINDOWS)})
        for name in ("equal", *gaps.RULES)}


class GeneralGapsTest(unittest.TestCase):
    def test_signed_gaps_and_strict_disjoint_counts(self):
        accounts = fixture()
        periods = accounts["adaptive"]["periods"]
        periods[gaps.FULL].update(cagr="0.06345", max_drawdown="0.14")
        periods["2011–2013"].update(cagr="0.01", max_drawdown="0.17")
        periods["2014–2016"].update(cagr="0.05", max_drawdown="0.21")
        periods["2023–2025"].update(cagr="0.040", max_drawdown="0.13")
        accounts["blend"]["periods"][gaps.FULL].update(cagr="-0.02", max_drawdown="0.20")
        with localcontext(prec=2):
            report = gaps.evaluate(accounts)
        self.assertEqual(set(report), set(accounts)-{"equal"})
        self.assertEqual(report["adaptive"], dict(growth_gap="0.02345", loss_relief="0.04",
                                                   growth_wins=1, loss_wins=2))
        self.assertEqual(report["blend"], dict(growth_gap="-0.06", loss_relief="-0.02",
                                                growth_wins=0, loss_wins=0))

    def test_incomplete_inputs(self):
        for key in ("equal", "relative_147"):
            accounts = fixture()
            accounts.pop(key)
            with self.assertRaises(ValueError):
                gaps.evaluate(accounts)
        for field in ("periods", "ledger_sha256"):
            accounts = fixture()
            accounts["adaptive"].pop(field)
            with self.assertRaises(ValueError):
                gaps.evaluate(accounts)
        accounts = fixture()
        del accounts["equal"]["periods"]["2023–2025"]
        with self.assertRaises(ValueError):
            gaps.evaluate(accounts)

    def test_invalid_period_values(self):
        for field, value in (("turnover","NaN"), ("cagr", "-1.1"), ("total_return", "bad"),
                             ("max_drawdown","1.2"), ("max_drawdown",0.1), ("cagr", "Infinity")):
            accounts = fixture()
            accounts["relative_105"]["periods"]["2017–2019"][field] = value
            with self.assertRaises(ValueError):
                gaps.evaluate(accounts)
