"""P26.3 synthetic price jumps, distributions, liquidation and continuous accounting."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import annual_accounts, forecast_model, strategy_account, strategy_walk
from test_strategy_walk import fixture


class AnnualAccountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = strategy_walk.sessions()
        data = fixture(days)
        cls.panel = {"QQQ": data["SPY"], "BIL": data["BIL"]}
        # Halve at entry (unearned), then double on the January 2021 liquidation
        # close. In 2023, split two for one with a $1 payment per new share.
        for row in data["SPY"]:
            day = row["date"]
            if "2020-01-02" <= day < "2021-01-04":
                row.update(close="50", total_index="0.5", total_return="-0.5" if day == "2020-01-02" else "0")
            if day == "2021-01-04":
                row["total_return"] = "1"
            if day >= "2023-01-03":
                row.update(close="50", total_index="1.02")
            if day == "2023-01-03":
                row.update(split="2", cash="1", total_return="0.02")
        cls.slots = strategy_walk.schedule(days, "volatility")
        cls.predictions = forecast_model.predict(cls.panel, cls.slots, symbol="QQQ")
        cls.fills = [s["fill_date"] for s in cls.slots if s["fill_date"] >= "2020-01-01"]
        cls.choices = [dict(year=2020+i, weight_percent=w, fill_date=cls.fills[i*12],
                            through=cls.slots[36+i*12]["signal_date"])
                       for i, w in enumerate([50, 0, 80, 20, 20, 60])]
        with localcontext(prec=3, rounding=ROUND_DOWN):
            cls.ledgers = [annual_accounts.evaluate(cls.panel, "QQQ", cls.predictions, cls.choices, slip)
                           for slip in ("0", "10")]

    def test_annual_switch_earns_previous_holdings_no_reset(self):
        for ledgers in self.ledgers:
            by_day = {r["date"]: r for r in ledgers["annual"]}
            entry = by_day["2020-01-02"]
            self.assertEqual(D(entry["gross_return"]), 0)
            exit_row = by_day["2021-01-04"]
            self.assertAlmostEqual(D(exit_row["gross_return"]), D(".5"))
            self.assertGreater(D(exit_row["wealth_usd"]), D(14900))
            self.assertEqual(D(exit_row["sleeves"]["QQQ"]["after_usd"]), 0)
            self.assertEqual(D(by_day["2021-02-01"]["cost_usd"]), 0)
            self.assertAlmostEqual(D(by_day["2023-01-03"]["gross_return"]), D(".016"))
            for choice in self.choices:
                for day in self.fills:
                    if day.startswith(str(choice["year"])):
                        self.assertAlmostEqual(D(by_day[day]["sleeves"]["QQQ"]["weight"]),
                                               D(choice["weight_percent"]) / 100)

    def test_controls_and_costs(self):
        recent = {p["fill_date"]: D(p["ewma_weight"]) for p in self.predictions}
        for bp, ledgers in zip((5, 15), self.ledgers, strict=True):
            self.assertEqual(set(ledgers), {"annual", "initial", "ewma", "passive"})
            for key, rows in ledgers.items():
                self.assertEqual((rows[0]["date"], rows[-1]["date"]), ("2020-01-02", "2025-12-31"))
                fills = [r for r in rows if r["action"] != "hold"]
                self.assertEqual([r["date"] for r in fills], self.fills[:1] if key == "passive" else self.fills)
                self.assertAlmostEqual(D(rows[0]["wealth_usd"]), D(10000)/(1+D(bp)/10000))
                for r in fills:
                    self.assertAlmostEqual(D(r["cost_usd"]), D(r["traded_usd"])*bp/10000)
                    if key in ("initial", "ewma"):
                        target = recent[r["date"]] if key == "ewma" else D(".5")
                        self.assertAlmostEqual(D(r["sleeves"]["QQQ"]["weight"]), target)
            self.assertGreater(D(ledgers["passive"][-1]["sleeves"]["QQQ"]["weight"]), D(".8"))
            self.assertEqual(ledgers["annual"][:10], ledgers["initial"][:10])

    def test_malformed_mandates_dates_forecasts_and_costs(self):
        for changes in (dict(weight_percent=55), dict(weight_percent=0.0), dict(weight_percent=False),
                        dict(year=2021), dict(through="2020-01-02"), dict(fill_date="2020-01-03")):
            with patch.dict(self.choices[0], changes), self.assertRaisesRegex(ValueError, "mandate"):
                annual_accounts._orders(self.slots, self.choices, self.predictions)
        missing = self.choices[0].copy()
        missing.pop("through")
        with self.assertRaisesRegex(ValueError, "mandate"):
            annual_accounts._orders(self.slots, [missing, *self.choices[1:]], self.predictions)
        for stream in (self.choices[:-1], self.choices[::-1]):
            with self.assertRaises(ValueError):
                annual_accounts._orders(self.slots, stream, self.predictions)
        with patch.dict(self.predictions[-1], ewma_weight="0"), self.assertRaisesRegex(ValueError, "forecast"):
            annual_accounts.evaluate(self.panel, "QQQ", self.predictions, self.choices, "0")
        for symbol, slip in (("GLD", "0"), ("QQQ", "15"), ("QQQ", 0)):
            with self.assertRaises(ValueError):
                annual_accounts.evaluate(self.panel, symbol, self.predictions, self.choices, slip)

    def test_independent_audit_rejects_wrong_but_self_financing_orders(self):
        # Substituting the initial-weight account is valid accounting but the
        # wrong mandate. The independent raw-term reconstruction must catch it.
        with patch.object(strategy_account, "ledger", return_value=self.ledgers[0]["initial"]):
            with self.assertRaisesRegex(ValueError, "annual"):
                annual_accounts.evaluate(self.panel, "QQQ", self.predictions, self.choices, "0")
