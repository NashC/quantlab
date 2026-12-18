"""P26.4 synthetic annual evidence, year boundaries and adverse receipt checks."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import json
import unittest
from unittest.mock import patch

from quantlab import annual_evidence, strategy_account, strategy_walk
from quantlab.codec import digest, json_bytes
from test_strategy_walk import fixture


class AnnualEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = [d for d in strategy_walk.sessions() if d >= "2020-01-01"]
        cls.panel = fixture(cls.days)
        # Two successive halvings span the year boundary. Neither individual
        # year's maximum loss captures the continuous account's drawdown.
        prices = {"2020-06-01": 200, "2020-12-01": 100, "2021-01-04": 50, "2022-01-03": 150}
        previous = 100
        for row in cls.panel["SPY"][1:]:
            price = prices.get(row["date"], previous)
            row.update(close=str(price), total_index=str(D(price) / 100),
                       total_return=str(D(price) / previous - 1))
            previous = price
        cls.panel["EFA"] = cls.panel.pop("SPY")
        cls.ledgers = cls.accounts("0")

    @classmethod
    def accounts(cls, slip):
        fills = [d for i, d in enumerate(cls.days) if not i or cls.days[i-1][:7] != d[:7]]
        orders = dict(annual={d: D(".8") if d[:4] == "2020" else D(0) for d in fills},
                      initial=dict.fromkeys(fills, D(".8")), ewma=dict.fromkeys(fills, D(0)),
                      passive={fills[0]: D(".8")})
        return {k: strategy_account.ledger(cls.panel, targets, symbol="EFA", slippage_bp=slip)
                for k, targets in orders.items()}

    def test_two_costs_and_linked_years(self):
        for slip, ledgers in (("0", self.ledgers), ("10", self.accounts("10"))):
            with localcontext(prec=6, rounding=ROUND_DOWN):
                result = annual_evidence.evaluate("EFA", slip, ledgers)
            self.assertEqual(result, json.loads(json.dumps(result)))
            self.assertEqual(result["cost_bp"], 5 + int(slip))
            years = result["years"]
            self.assertEqual([y["year"] for y in years], list(range(2020, 2026)))
            self.assertEqual(years[0]["pairs"]["initial"]["outcome"], "tie")
            self.assertEqual(years[1]["pairs"]["passive"]["outcome"], "control")
            self.assertEqual(years[2]["pairs"]["passive"]["outcome"], "control")
            self.assertEqual(set(result["full"]), {"initial", "ewma", "passive"})
            for key, summary in result["accounts"].items():
                self.assertEqual(summary["ledger_sha256"], digest(json_bytes(ledgers[key])))
                ending = D(10000)
                for y in years:
                    ending *= 1 + D(y["accounts"][key]["total_return"])
                self.assertAlmostEqual(ending, D(summary["ending_wealth_usd"]))

            # Entry fees hit 2020, while 2021 earns the Jan 4 return from
            # December's close before the annual account exits the ETF.
            net = D(10000) / (1 + D(result["cost_bp"]) / 10000)
            self.assertAlmostEqual(D(years[0]["accounts"]["passive"]["total_return"]), net / 10000 - 1)
            self.assertAlmostEqual(D(years[1]["accounts"]["passive"]["total_return"]), D("-.4"))
            self.assertAlmostEqual(D(years[1]["accounts"]["passive"]["max_drawdown"]), D(".4"))
            self.assertLess(D(years[1]["accounts"]["annual"]["total_return"]), D("-.4"))
            passive = result["accounts"]["passive"]
            self.assertAlmostEqual(D(passive["max_drawdown"]), 1 - D(".6") / D("1.8"))
            self.assertEqual(passive["trough"], "2021-01-04")
            self.assertIsNone(passive["recovery"])
            self.assertEqual(D(result["accounts"]["ewma"]["volatility"]), 0)

    def test_comparison_signs_and_tie_tolerance(self):
        def metrics(r, dd):
            return dict(total_return=r, max_drawdown=dd)

        accounts = dict(annual=metrics("0", ".2"), initial=metrics("-1e-41", ".2"),
                        ewma=metrics("-.2", ".3"), passive=metrics(".25", ".3"))
        with localcontext(prec=80):
            result = annual_evidence._pairs(accounts)
        self.assertEqual(result["initial"]["outcome"], "tie")
        self.assertEqual(result["ewma"]["outcome"], "annual")
        self.assertEqual(D(result["ewma"]["relative_growth"]), D(".25"))
        self.assertEqual(D(result["ewma"]["drawdown_relief"]), D(".1"))
        self.assertEqual(result["passive"]["outcome"], "tradeoff")
        self.assertEqual(D(result["passive"]["relative_growth"]), D("-.2"))

    def test_malformed_calendar_account_and_cost_conventions(self):
        for symbol, slip in (("IEF", "0"), ("EFA", "5"), ("EFA", "10")):
            with self.subTest(symbol=symbol, slip=slip), self.assertRaises(ValueError):
                annual_evidence.evaluate(symbol, slip, self.ledgers)
        for changes in (dict(initial=self.ledgers["ewma"]), dict(annual=self.ledgers["annual"][1:]),
                        dict(extra=[])):
            with self.subTest(keys=list(changes)), self.assertRaises(ValueError):
                annual_evidence.evaluate("EFA", "0", dict(self.ledgers, **changes))

    def test_changed_daily_evidence_fails(self):
        for i, changes in ((0, dict(fees_usd="0")), (1, dict(action="entry")),
                           (1, dict(date=self.days[0])), (1, dict(wealth_usd="1")),
                           (2, dict(gross_return="0.1")), (2, dict(net_return="0.1")), (2, dict(wealth_before_costs_usd="1"))):
            with self.subTest(changes=changes), patch.dict(self.ledgers["annual"][i], changes):
                with self.assertRaises(ValueError):
                    annual_evidence.evaluate("EFA", "0", self.ledgers)

    def test_daily_reconstruction_rejects_incorrect_labels_and_drawdowns(self):
        case = annual_evidence.evaluate("EFA", "0", self.ledgers)
        y = case["years"][0]
        stop = sum(d.startswith("2020") for d in self.days)
        with localcontext(prec=80):
            with patch.dict(y["pairs"]["initial"], outcome="annual"), self.assertRaisesRegex(ValueError, "outcome"):
                annual_evidence._audit_period(self.ledgers, y["accounts"], y["pairs"], 0, stop)
            with patch.dict(y["accounts"]["initial"], max_drawdown="1"), self.assertRaisesRegex(ValueError, "drawdown"):
                annual_evidence._audit_period(self.ledgers, y["accounts"], y["pairs"], 0, stop)
