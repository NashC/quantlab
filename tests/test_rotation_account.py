from decimal import Decimal as D
from unittest import TestCase
from unittest.mock import patch

from quantlab import research_engine, rotation_account, strategy_walk
from test_strategy_walk import fixture


class RotationAccountTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = fixture(strategy_walk.sessions())
        cls.panel["QQQ"] = cls.panel["BIL"]
        cls.entry = {"SPY": D(".5"), "BIL": D(".5"), "QQQ": D(0)}
        cls.switch = {"QQQ": D(1), "BIL": D(0), "SPY": D(0)}

    def test_costs_and_old_holdings_through_fill(self):
        orders = {"2017-02-01": self.switch, "2017-01-03": self.entry}
        rows = rotation_account.ledger(self.panel, orders, 100)
        initial = D(10000) / D("1.01")
        self.assertAlmostEqual(D(rows[0]["wealth_usd"]), initial)
        reset = next(r for r in rows if r["date"] == "2017-02-01")
        self.assertEqual(reset["action"], "rebalance")
        self.assertEqual(D(reset["gross_return"]), D("-.25"))
        self.assertAlmostEqual(D(reset["wealth_usd"]), initial * D(".75") * D(".99") / D("1.01"))
        self.assertEqual(rows[-1]["wealth_usd"], reset["wealth_usd"])

    def test_drift_without_rebalance(self):
        rows = rotation_account.ledger(self.panel, {"2017-01-03": self.entry}, 0)
        drift = next(r for r in rows if r["date"] == "2017-02-01")
        self.assertAlmostEqual(D(drift["sleeves"]["SPY"]["weight"]), D(1)/3)
        self.assertEqual(D(drift["wealth_usd"]), 7500)
        self.assertEqual(D(rows[-1]["wealth_usd"]), 10000)

    def test_invalid_mandates(self):
        base = {"2017-01-03": self.entry}
        for orders, fee in (({}, 5), (base, True), (base, 101), (base, -1),
                            ({**base, "2017-01-07": self.entry}, 5),
                            ({**base, "2016-12-30": self.entry}, 5),
                            ({"2017-01-03": dict(self.entry, QQQ=D(".01"))}, 5),
                            ({"2017-01-03": {"SPY": D(1)}}, 5)):
            with self.subTest(orders=orders, fee=fee), self.assertRaises(ValueError):
                rotation_account.ledger(self.panel, orders, fee)

    def test_missing_warmup(self):
        with self.assertRaisesRegex(ValueError, "calendar"):
            rotation_account.ledger(dict(self.panel, QQQ=self.panel["QQQ"][1:]),
                                    {"2017-01-03": self.entry}, 5)

    def test_detects_changed_cost(self):
        emit = research_engine._entry

        def altered(*args):
            return dict(emit(*args), fees_usd="0")

        with patch.object(research_engine, "_entry", altered), self.assertRaisesRegex(ValueError, "fees_usd"):
            rotation_account.ledger(self.panel, {"2017-01-03": self.entry}, 5)
