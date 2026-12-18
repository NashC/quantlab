"""P27.2 synthetic ex-date accounting, controls and mandate checks."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import multi_accounts, strategy_walk
from test_strategy_walk import fixture


class MultiAccountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = strategy_walk.sessions()
        cls.panel = fixture(cls.days)
        cls.panel["GLD"] = [r.copy() for r in cls.panel["BIL"]]
        for s in ("SPY", "GLD"):
            for row in cls.panel[s]:
                day = row["date"]
                if s == "SPY":
                    # A 50% loss on entry earns nothing. The subsequent
                    # doubling belongs to January's position, before the switch.
                    if "2020-01-02" <= day < "2020-02-03":
                        row.update(close="50", total_index="0.5", total_return="-0.5" if day == "2020-01-02" else "0")
                    if day == "2020-02-03":
                        row["total_return"] = "1"
                elif day >= "2020-02-03":
                    row.update(close="50", total_index="1.02")
                    if day == "2020-02-03":
                        row.update(split="2", cash="1", total_return="0.02")
        cls.decisions = []
        for i, day in enumerate(cls.days):
            if day < "2020-01-01" or cls.days[i-1][:7] == day[:7]:
                continue
            inverse = ("0.6", "0.2") if not cls.decisions else ("0.1", "0.7")
            weights = dict(equal=dict(BIL=".2", SPY=".4", GLD=".4"),
                           inverse=dict(SPY=inverse[0], GLD=inverse[1], BIL=".2"),
                           parity=dict(BIL=".2", SPY=".3", GLD=".5"))
            cls.decisions.append(dict(signal_date=cls.days[i-1], fill_date=day, weights=weights))
        with localcontext(prec=4, rounding=ROUND_DOWN):
            cls.runs = [multi_accounts.evaluate(cls.panel, cls.decisions, slip) for slip in ("0", "10")]

    def test_self_financing_switch_includes_dividend_split_and_both_legs(self):
        for bp, ledgers in zip((5, 15), self.runs, strict=True):
            rows = ledgers["inverse"]
            rate = D(bp) / 10000
            initial = D(10000) / (1 + rate)
            self.assertEqual(D(rows[0]["gross_return"]), 0)
            self.assertAlmostEqual(D(rows[0]["wealth_usd"]), initial)
            feb = next(r for r in rows if r["date"] == "2020-02-03")
            self.assertAlmostEqual(D(feb["gross_return"]), D(".604"))
            gross = initial * D("1.604")
            # SPY is the only sale. GLD and BIL are both purchased.
            net = ((1 + rate) * gross - 2 * rate * initial * D("1.2")) / (1 + rate - 2 * rate * D(".1"))
            self.assertAlmostEqual(D(feb["wealth_usd"]), net)
            self.assertAlmostEqual(D(feb["cost_usd"]), gross - net)
            self.assertAlmostEqual(D(feb["sleeves"]["SPY"]["after_usd"]), D(".1") * net)
            self.assertAlmostEqual(D(rows[-1]["wealth_usd"]), net)
            self.assertEqual(rows[-1]["action"], "hold")

    def test_controls_and_calendar(self):
        for ledgers in self.runs:
            self.assertEqual(set(ledgers), {"equal", "inverse", "parity", "benchmark", "passive"})
            fills = [d["fill_date"] for d in self.decisions]
            for key, rows in ledgers.items():
                self.assertEqual([r["date"] for r in rows], self.days[self.days.index(fills[0]):])
                self.assertEqual([r["date"] for r in rows if r["action"] != "hold"],
                                 fills[:1] if key == "passive" else fills)
                self.assertEqual(set(rows[-1]["sleeves"]), set(self.panel))
            for key in ("benchmark", "passive"):
                self.assertTrue(all(D(r["sleeves"]["GLD"]["after_usd"]) == 0 for r in ledgers[key]))
            self.assertAlmostEqual(D(ledgers["benchmark"][-1]["sleeves"]["SPY"]["weight"]), D(".8"))
            self.assertAlmostEqual(D(ledgers["passive"][-1]["sleeves"]["SPY"]["weight"]), D(8) / 9)

    def test_invalid_choices_and_costs(self):
        d = self.decisions[0]
        for obj, change in ((d, dict(signal_date=d["fill_date"])), (d, dict(fill_date="2020-01-03")),
                            (d["weights"], dict(other={})), (d["weights"]["parity"], dict(SPY=".31")),
                            (d["weights"]["equal"], dict(GLD=".5", SPY=".3")),
                            (d["weights"]["equal"], dict(GLD=".5", BIL=".1")),
                            (d["weights"]["inverse"], dict(GLD="0", SPY=".8")),
                            (d["weights"]["inverse"], dict(GLD="NaN")),
                            (d["weights"]["inverse"], dict(GLD=0.2))):
            with patch.dict(obj, change), self.assertRaises(ValueError):
                multi_accounts.evaluate(self.panel, self.decisions, "0")
        for stream, slip in ((self.decisions[:-1], "0"), (self.decisions[::-1], "0"), (self.decisions, "15")):
            with self.assertRaises(ValueError):
                multi_accounts.evaluate(self.panel, stream, slip)

    def test_incomplete_warmup_and_corrupt_trades(self):
        with self.assertRaises(ValueError):
            multi_accounts.evaluate(dict(self.panel, GLD=self.panel["GLD"][1:]), self.decisions, "0")
        engine = multi_accounts.research_engine
        entry = engine._entry

        def corrupt(*args):
            row = entry(*args)
            if row["date"] == "2020-02-03":
                row["sleeves"]["GLD"]["trade_usd"] = "0"
            return row

        with patch.object(engine, "_entry", side_effect=corrupt), self.assertRaisesRegex(ValueError, "reconciliation"):
            multi_accounts.evaluate(self.panel, self.decisions, "0")
