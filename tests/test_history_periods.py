"""Synthetic P29 checks for year boundaries, local peaks and independent net returns."""

from datetime import date
from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import equity_mix, explore, history_periods


class HistoryPeriodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = explore.sessions_for(date(2008, 1, 2), date(2025, 12, 31))
        # An old peak exceeds the late period's opening wealth. The second loss
        # spans two calendar years, so neither annual drawdown captures it all.
        events = {"2008-01-02": (9995, 5), "2009-01-02": (20000, 0), "2019-12-31": (10000, 0),
                  "2020-01-02": (8000, 2), "2021-01-04": (6000, 1), "2025-12-31": (15000, 0)}
        cls.rows = []
        previous = D(10000)
        with localcontext(prec=50):
            for day in cls.days:
                balance, cost = events.get(day, (previous, 0))
                cls.rows.append(dict(date=day, wealth_usd=str(balance), cost_usd=str(cost),
                                     net_return=str(D(balance) / previous - 1),
                                     wealth_before_costs_usd=str(balance + cost)))
                previous = D(balance)
        cls.ledgers = dict.fromkeys(equity_mix.targets(), cls.rows)
        with localcontext(prec=5, rounding=ROUND_DOWN):
            cls.output = history_periods.evaluate(cls.ledgers, cls.days)

    def test_spans_and_years(self):
        self.assertEqual(self.output.keys(), self.ledgers.keys())
        data = self.output["spy_40"]
        self.assertEqual([r["name"] for r in data], ["2008–2019", "2020–2025", *map(str, range(2008, 2026))])
        self.assertEqual((data[0]["start"], data[0]["through"]), ("2008-01-02", "2019-12-31"))
        self.assertEqual((data[1]["start"], data[1]["through"]), ("2020-01-02", "2025-12-31"))
        for i, growth, loss, cost in [(0, "0", ".5", 5), (1, ".5", ".4", 3), (2, "-.0005", ".0005", 5),
                                      (14, "-.2", ".2", 2), (15, "-.25", ".25", 1), (19, "1.5", "0", 0)]:
            with self.subTest(period=data[i]["name"]):
                self.assertEqual(D(data[i]["total_return"]), D(growth))
                self.assertEqual(D(data[i]["max_drawdown"]), D(loss))
                self.assertEqual(D(data[i]["cost_usd"]), cost)

    def test_reject_corrupt_ledgers_and_calendar(self):
        for change in (dict(net_return="0.2"), dict(cost_usd="4"), dict(date=self.days[1]),
                       dict(wealth_usd="NaN")):
            with self.subTest(change=change), patch.dict(self.rows[0], change), self.assertRaises(ValueError):
                history_periods.evaluate(self.ledgers, self.days)
        for ledgers, days in ((dict(self.ledgers, spy_40=self.rows[1:]), self.days), ({}, self.days),
                              (self.ledgers, self.days[:10] + self.days[11:])):
            with self.assertRaises(ValueError):
                history_periods.evaluate(ledgers, days)

    def test_reject_offsetting_year_errors_with_unchanged_total(self):
        original = history_periods._period

        for field, values in (("cost_usd", {"2019": "1", "2020": "1"}),
                              ("total_return", {"2019": "-0.2", "2020": "-0.5"})):
            def corrupt(name, *args):
                result = original(name, *args)
                if name in values:
                    result[field] = values[name]
                return result

            with self.subTest(field=field), patch.object(history_periods, "_period", side_effect=corrupt):
                with self.assertRaisesRegex(ValueError, "linked"):
                    history_periods.evaluate(self.ledgers, self.days)
