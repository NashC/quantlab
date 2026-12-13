import unittest
from decimal import Decimal as D, localcontext

from quantlab.codec import json_bytes
from quantlab.tax_lots import Close, Lot, Rates, demo, simulate

RATES = Rates(D(".20"), D(".30"), D(".10"), 2)


def run(rows, rates=RATES, cash=D(1000), method="fifo"):
    return simulate(rows, starting_cash=cash, rates=rates, method=method)["ledger"]


class TaxLotsTests(unittest.TestCase):
    def test_demo_crosses_lots_and_matches_independent_cash_and_liquidation(self):
        fifo, high = [p["ledger"] for p in demo()["paths"]]
        for path in fifo, high:
            self.assertEqual(path[-1]["pretax_wealth"], D(1130))
            self.assertEqual(path[-1]["cumulative_distributions"], D(9))
            self.assertEqual(path[-1]["holdings"], D(4*115 + 10*52))
            self.assertEqual(path[-1]["liquidation_wealth"], D("1110.50"))
            self.assertEqual(path[0]["lots"]["A"], (Lot(0, D(5), D(100)),))
        self.assertEqual(fifo[2]["realized_gain"], D(75))
        self.assertEqual(fifo[2]["gain_tax"], D(9))
        self.assertEqual(fifo[-1]["cash"], D("139.38"))
        self.assertEqual(fifo[-1]["after_tax_wealth"], D("1119.38"))
        self.assertEqual([(s["opened"], s["units"], s["tax"]) for s in high[2]["sales"]],
                         [(1, D(2), D("2.4")), (0, D(1), D(3))])
        self.assertEqual(high[-1]["after_tax_wealth"], D("1122.98"))

    def test_prior_units_receive_cash_once_even_on_sale_date(self):
        first, last = run([Close({"A": D(20)}, {"A": D("2.5")}, {"A": D(3)}),
                           Close({"A": D(18)}, {"A": D("-2.5")}, {"A": D(2)})])
        self.assertEqual(first["distribution"], 0)
        self.assertEqual(last["distribution_tax"], 1)
        self.assertEqual(last["realized_gain"], -5)
        self.assertEqual(last["gain_tax"], 0)
        self.assertEqual(last["cash"], 999)
        self.assertEqual(last["lots"]["A"], ())
        self.assertEqual(last["hypothetical_exit_tax"], 0)

    def test_positive_lot_taxed_even_if_combined_sale_loses_money(self):
        rows = [Close({"A": D(p)}, {"A": D(q)}) for p, q in [(90, 1), (120, 1), (100, -2)]]
        last = run(rows)[-1]
        self.assertEqual(last["realized_gain"], -10)
        self.assertEqual(last["gain_tax"], 1)
        self.assertEqual(last["cash"], 989)
        zero = run(rows, rates=Rates(D(0), D(0), D(0), 1))
        self.assertTrue(all(row["after_tax_wealth"] == row["pretax_wealth"] for row in zero))

    def test_full_cash_budget_includes_sale_tax_even_when_buy_comes_first(self):
        rows = [Close({"A": D(10), "B": D(10)}, {"B": D(1)}),
                Close({"A": D(10), "B": D(20)}, {"A": D(2), "B": D(-1)})]
        with self.assertRaisesRegex(ValueError, "Insufficient cash"):
            run(rows, cash=D(10))
        self.assertEqual(run(rows, cash=D(13))[-1]["cash"], 0)

    def test_equal_basis_prioritizes_older_lot_and_local_precision_is_fixed(self):
        rows = [Close({"A": D(p)}, {"A": D(q)}) for p, q in [(90, 1), (90, 1), (100, -1)]]
        self.assertEqual(run(rows, method="highest_basis")[-1]["gain_tax"], 1)
        normal = json_bytes(demo())
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(json_bytes(demo()), normal)

    def test_invalid_schedules_and_inputs(self):
        opened = Close({"A": D(1)}, {"A": D(1)})
        for row in (Close({}), Close({"A": D(0)}), Close({"A": D("NaN")}),
                    Close({"A": D(1)}, {"A": D(-2)}), Close({"A": D(1)}, {"B": D(1)}),
                    Close({"A": D(1)}, distributions={"A": D(-1)}), Close({"A": 2.0})):
            with self.subTest(row=row), self.assertRaises(ValueError):
                run([opened, row])
        for opts in (dict(cash=D(-1)), dict(method="lifo"), dict(rates=Rates(D(2), D(0), D(0), 1)),
                     dict(rates=Rates(D(0), D(0), D(0), False))):
            with self.assertRaises(ValueError):
                run([opened], **opts)
