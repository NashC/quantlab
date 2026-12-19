from decimal import localcontext
import unittest

from quantlab import friction_gaps as gaps


def fixture():
    def account():
        return dict(cost_usd="32.10", mean_bil=".3", ledger_sha256="a"*64, periods={
            w: dict(cagr="0.04", max_drawdown="0.18", turnover="3", total_return="0.2")
            for w in (gaps.FULL, *gaps.WINDOWS)})
    return {name: {case:account() for case in gaps.CASES} for name in gaps.NAMES}


class FrictionGapsTests(unittest.TestCase):
    def test_signed_gaps_pair_exact_fees_and_ignore_ties(self):
        accounts = fixture()
        q = accounts["mix"]["quarterly15"]
        q["cost_usd"] = "12.01"
        q["periods"][gaps.FULL].update(cagr="0.04349", max_drawdown="0.21", turnover="1.5")
        q["periods"]["2011–2013"].update(cagr=".05", max_drawdown=".14")
        q["periods"]["2014–2016"].update(cagr=".03", max_drawdown=".14")
        accounts["fixed"]["monthly30"]["cost_usd"] = "2.00"
        with localcontext(prec=2):
            results = gaps.evaluate(accounts)
        self.assertEqual(results["mix"]["15"], dict(growth="0.00349", relief="-0.03",
            turnover_saved="1.5", cost_saved="20.09", growth_wins=1, loss_wins=2))
        self.assertEqual(results["fixed"]["30"]["cost_saved"], "-30.10")
        self.assertEqual(results["bills"]["5"]["growth_wins"], 0)
        self.assertEqual(results["mix"]["5"]["loss_wins"], 0)

    def test_reject_incomplete_comparisons(self):
        for path in (("fixed",), ("mix","quarterly5"), ("bills","monthly30","periods",gaps.WINDOWS[-1])):
            accounts = fixture()
            node = accounts
            for key in path[:-1]:
                node = node[key]
            del node[path[-1]]
            with self.assertRaises(ValueError):
                gaps.evaluate(accounts)

    def test_invalid_costs(self):
        for value in ("NaN", "-1", "Infinity", "bad", 0.25, None):
            accounts = fixture()
            accounts["bills"]["monthly15"]["cost_usd"] = value
            with self.assertRaises(ValueError):
                gaps.evaluate(accounts)
