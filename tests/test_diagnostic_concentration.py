"""Synthetic paired P22 closing ledgers for P23 concentration diagnostics."""

import json
import unittest
from decimal import Decimal as D, localcontext

from quantlab.diagnostic_concentration import evaluate


def ledger(dates, amounts):
    return [dict(date=d, wealth_usd=str(v)) for d, v in zip(dates, amounts, strict=True)]


class ConcentrationTests(unittest.TestCase):
    def test_monthly_growth_and_fixed_path_omissions(self):
        dates = ["2020-11-02", "2020-11-30", "2020-12-31", "2021-01-29",
                 "2021-02-26", "2021-03-31", "2021-04-30"]
        base = ledger(dates, [9900, 9000, 9000, 4500, 9000, 9000, 18000])
        ewma = ledger(dates, [9800, 4500, 18000, 18000, 18000, 144000, 576000])
        with localcontext(prec=6):
            result = evaluate(base, ewma)
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual(result, evaluate(base, ewma))
        rows = result["months"]
        self.assertEqual([r["month"] for r in rows], [d[:7] for d in dates[1:]])
        for row, growth in zip(rows, [".5", "4", "2", ".5", "8", "2"], strict=True):
            self.assertAlmostEqual(D(row["log_relative"]), D(growth).ln(), delta=D("1e-26"))
        self.assertEqual(result["positive_months"], 4)
        self.assertEqual(result["strongest"], [rows[4], rows[1], rows[2]])
        self.assertEqual(result["weakest"], [rows[0], rows[3], rows[2]])
        self.assertEqual(+D(result["top3_positive_share"]), D(6) / 7)
        self.assertEqual(D(result["relative_return"]), 31)
        self.assertEqual(D(result["without_top1"]), 3)
        self.assertEqual(D(result["without_top3"]), D("-.5"))
        self.assertEqual(D(result["without_2020"]), 15)

    def test_each_loss_compares_both_accounts_on_the_same_dates(self):
        dates = [f"2020-01-0{i}" for i in (2, 3, 6, 7, 8, 9)]
        base = ledger(dates, [10000, 12000, 12000, 9000, 12000, 11600])
        ewma = ledger(dates, [10000, 10000, 12500, 13000, 9100, 12000])
        a, b = evaluate(base, ewma)["drawdowns"]
        self.assertEqual((a["path"], a["peak"], a["trough"], a["recovery"]),
                         ("baseline", dates[2], dates[3], dates[4]))
        self.assertEqual(D(a["baseline_return"]), D("-.25"))
        self.assertEqual(D(a["ewma_return"]), D(".04"))
        self.assertEqual((b["path"], b["peak"], b["trough"], b["recovery"]),
                         ("ewma", dates[3], dates[4], None))
        self.assertEqual(+D(b["baseline_return"]), D(1) / 3)
        self.assertEqual(D(b["ewma_return"]), D("-.3"))

    def test_cash_entry_ties_and_absent_positive_gains(self):
        dates = ["2020-01-02", "2020-02-03"]
        base = ledger(dates, [10000, 10000])
        result = evaluate(base, ledger(dates, [9800, 9800]))
        self.assertEqual(result["positive_months"], 0)
        self.assertIsNone(result["top3_positive_share"])
        for key in ("relative_return", "without_top1", "without_top3"):
            self.assertEqual(D(result[key]), D("-.02"))
        self.assertEqual(result["without_2020"], "0")
        self.assertEqual(result["drawdowns"], [dict(path="ewma", peak="initial_cash", trough=dates[0],
                                                   recovery=None, baseline_return="0", ewma_return="-0.02")])
        self.assertEqual(evaluate(base, base)["drawdowns"], [])

    def test_ledger_roundoff_counts_as_a_tie_without_changing_wealth(self):
        dates = ["2020-01-02", "2020-02-03", "2020-03-02", "2020-04-01"]
        base = ledger(dates, [10000]*4)
        almost = "10000." + "0"*44 + "1"
        recent = ledger(dates, [almost, 10000, 10001, 9999])
        old = evaluate(base, recent, legacy=True)
        corrected = evaluate(base, recent)
        self.assertEqual(old["positive_months"], 2)
        self.assertNotIn("tied_months", old)
        self.assertEqual((corrected["positive_months"], corrected["tied_months"]), (1, 2))
        self.assertEqual(corrected["without_top3"], corrected["without_top1"])
        for k in ("relative_return", "months", "drawdowns"):
            self.assertEqual(old[k], corrected[k])

    def test_reject_incomplete_or_malformed_paths(self):
        rows = ledger(["2020-01-02", "2020-01-03"], [10000, 9900])
        invalid = [([], []), (None, rows), (rows, rows[:1]), (rows, rows[::-1]), (rows[::-1], rows[::-1])]
        for bad in [None, {}, rows[0], dict(rows[1], date="2020-02-30"),
                    *(dict(rows[1], wealth_usd=x) for x in (0, "0", "-1", "NaN", "Infinity", None))]:
            pair = [rows[0], bad]
            invalid.append((pair, pair))
        for a, b in invalid:
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                evaluate(a, b)
