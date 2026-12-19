"""Historical stress boundaries, recovery and ledger checks."""

from decimal import Decimal as D, localcontext
import unittest
from unittest.mock import patch

from quantlab import downside_crises as crises, history_accounts


class CrisisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()
        changes = {"2008-01-02": 9995, "2009-03-09": 5000, "2010-01-04": 10000,
                   "2018-01-02": 20000, "2019-12-31": 10000, "2020-01-02": 7500,
                   "2020-03-31": 7500, "2020-04-01": 5000, "2020-06-01": 10000,
                   "2025-04-01": 12000, "2025-06-30": 9000}
        cls.rows = []
        with localcontext(prec=50):
            previous = D(10000)
            for i, day in enumerate(cls.days):
                value = D(changes.get(day, previous))
                cost = 0 if i else 5
                cls.rows.append(dict(date=day, wealth_usd=str(value), cost_usd=str(cost),
                                     wealth_before_costs_usd=str(value+cost), net_return=str(value/previous-1)))
                previous = value
        with localcontext(prec=4):
            cls.events = crises.evaluate(cls.rows, cls.days)

    def test_entry_and_overlapping_windows(self):
        year, pair = self.events[:2]
        self.assertEqual([e["name"] for e in self.events], ["2008", "2008–2009", "2020 Q1", "2022", "2025 Q2"])
        self.assertEqual(D(year["total_return"]), D("-.0005"))
        self.assertEqual(D(year["max_drawdown"]), D(".0005"))
        self.assertEqual(year["trough"], "2008-01-02")
        self.assertEqual(D(pair["max_drawdown"]), D(".5"))
        self.assertEqual(pair["trough"], "2009-03-09")
        self.assertEqual(pair["recovery"], "2010-01-04")
        self.assertEqual(year["recovery"], pair["recovery"])

    def test_local_peak_first_tie_and_censoring(self):
        quarter, flat, last = self.events[2:]
        self.assertEqual(quarter, dict(name="2020 Q1", start="2020-01-02", through="2020-03-31",
                                      total_return="-0.25", max_drawdown="0.25", trough="2020-01-02",
                                      recovery="2020-06-01"))
        self.assertIsNone(flat["trough"])
        self.assertIsNone(flat["recovery"])
        self.assertEqual(last["trough"], "2025-06-30")
        self.assertEqual(D(last["max_drawdown"]), D(".25"))
        self.assertIsNone(last["recovery"])

    def test_reject_altered_or_missing_evidence(self):
        for change in (dict(net_return="0.1"), dict(cost_usd="2"), dict(date="2025-12-30")):
            with patch.dict(self.rows[-1], change), self.assertRaises(ValueError):
                crises.evaluate(self.rows, self.days)
        with self.assertRaises(ValueError):
            crises.evaluate(self.rows[:-1], self.days[:-1])
