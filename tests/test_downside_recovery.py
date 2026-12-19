"""Synthetic P32.3 tied highs, initial cash, censored losses and recovery closes."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import downside_recovery as study, history_accounts


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()

    def ledger(self, events):
        rows = []
        peak = prior = D(10000)
        with localcontext(prec=50):
            for i, day in enumerate(self.days):
                value = D(events.get(i, prior))
                peak = max(peak, value)
                rows.append(dict(date=day, wealth_usd=str(value), drawdown=str(1-value/peak),
                                 net_return=str(value/prior-1)))
                prior = value
        return rows

    def test_entry_loss_and_unfinished_longest(self):
        d = self.days
        rows = self.ledger({0: 7000, 2: 10000, 4: 8000, 6: 9000})
        with localcontext(prec=3, rounding=ROUND_DOWN):
            a = study.evaluate(rows, d)
        self.assertEqual(a["deepest"], dict(peak="initial_cash", trough=d[0], recovery=d[2],
                                           max_drawdown="0.3", underwater_sessions=2))
        self.assertEqual(a["longest"], dict(peak=d[3], trough=d[4], recovery=None,
                                           max_drawdown="0.2", underwater_sessions=len(d)-4))
        self.assertEqual(a["underwater_sessions"], len(d)-2)
        self.assertEqual(a["open_sessions"], len(d)-4)

    def test_equal_peak_loss_and_terminal_recovery(self):
        d = self.days
        rows = self.ledger({2: 8000, 3: 10000, len(d)-2: 8000, len(d)-1: 11000})
        a = study.evaluate(rows, d)
        self.assertEqual(a["deepest"], a["longest"])
        self.assertEqual(a["longest"]["peak"], d[1])
        self.assertEqual(a["underwater_sessions"], 2)
        self.assertEqual(a["open_sessions"], 0)

    def test_no_drawdown_and_censored_deepest(self):
        a = study.evaluate(self.ledger({}), self.days)
        self.assertEqual(a["underwater_sessions"], 0)
        self.assertIsNone(a["deepest"]["trough"])
        b = study.evaluate(self.ledger({0: 9995}), self.days)
        self.assertIsNone(b["deepest"]["recovery"])
        self.assertEqual(b["open_sessions"], len(self.days))

    def test_bad_ledger_or_reference(self):
        rows = self.ledger({1: 9000})
        for field, value in (("date", self.days[0]), ("net_return", "0"), ("drawdown", ".5")):
            with patch.dict(rows[1], {field: value}), self.assertRaises(ValueError):
                study.evaluate(rows, self.days)
        with self.assertRaises(ValueError):
            study.evaluate(rows[:-1], self.days[:-1])
        with patch.object(study.diagnostics, "drawdown_detail", return_value=None), self.assertRaises(ValueError):
            study.evaluate(rows, self.days)
