"""P28 synthetic split, dividend, execution timing and P27 control replication."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import equity_accounts, equity_mix, multi_accounts, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.explore_multi import UNIVERSE
from test_strategy_walk import fixture


class EquityAccountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sessions = strategy_walk.sessions()
        base = fixture(cls.sessions)
        cls.panel = {s: [r.copy() for r in base.get(s, base["BIL"])] for s in UNIVERSE}
        # The entry price halves before purchase. The first 2021 close doubles
        # SPY and applies a two-for-one split plus $1 per new GLD share.
        for row in cls.panel["SPY"]:
            if "2020-01-02" <= row["date"] < "2021-01-04":
                row.update(close="50", total_index="0.5", total_return="-0.5" if row["date"] == "2020-01-02" else "0")
            if row["date"] == "2021-01-04":
                row.update(total_return="1")
        for row in cls.panel["GLD"]:
            if row["date"] >= "2021-01-04":
                row.update(close="50", total_index="1.02")
            if row["date"] == "2021-01-04":
                row.update(split="2", cash="1", total_return="0.02")
        cls.targets = equity_mix.targets()

    def test_continuous_wealth_raw_actions_and_both_costs(self):
        fills = [d for i, d in enumerate(self.sessions) if d >= "2020" and self.sessions[i-1][:7] != d[:7]]
        with localcontext(prec=50):
            risky = sorted(set(UNIVERSE) - {"BIL"})
            equal = dict.fromkeys(risky, D("0.07272727272727"))
            equal[risky[0]] += D(".8") - sum(equal.values())
            original = {k: format(v, "f") for k, v in equal.items()}
            original["BIL"] = "0.20"
        decisions = [dict(signal_date=self.sessions[self.sessions.index(d)-1], fill_date=d,
                          weights=dict.fromkeys(("equal", "inverse", "parity"), original)) for d in fills]
        for slip in ("0", "10"):
            controls = multi_accounts.evaluate(self.panel, decisions, slip)
            with localcontext(prec=4, rounding=ROUND_DOWN):
                accounts = equity_accounts.evaluate(self.panel, self.targets, slip)
            self.assertEqual(accounts.keys(), self.targets.keys())
            for key, old in (("equal", "equal"), ("spy_80", "benchmark"), ("passive", "passive")):
                self.assertEqual(digest(json_bytes(accounts[key])), digest(json_bytes(controls[old])))
            for key, rows in accounts.items():
                self.assertEqual([r["date"] for r in rows], self.sessions[self.sessions.index(fills[0]):])
                self.assertEqual([r["date"] for r in rows if r["action"] != "hold"],
                                 fills[:1] if key == "passive" else fills)
                self.assertEqual(set(rows[-1]["sleeves"]), set(UNIVERSE))
                self.assertEqual(rows[-1]["action"], "hold")
            rate = D(5 + int(slip)) / 10000
            entry = D(10000) / (1 + rate)
            account = accounts["spy_50"]
            self.assertEqual(D(account[0]["gross_return"]), 0)
            self.assertAlmostEqual(D(account[0]["wealth_usd"]), entry)
            reset = next(r for r in account if r["date"] == "2021-01-04")
            self.assertAlmostEqual(D(reset["gross_return"]), D(".501"))
            # Only SPY is sold. At a 50% target the net balance cancels
            # out of purchases plus sales, leaving traded = 2*SPY - gross.
            gross = D("1.501") * entry
            net = gross - rate * (2 * entry - gross)
            self.assertAlmostEqual(D(reset["wealth_usd"]), net)
            self.assertAlmostEqual(D(reset["cost_usd"]), gross - net)
            self.assertAlmostEqual(D(account[-1]["wealth_usd"]), net)
            self.assertAlmostEqual(D(accounts["passive"][-1]["wealth_usd"]), D("1.8") * entry)
            del accounts, controls

    def test_reject_bad_grid_calendar_and_slippage(self):
        with patch.dict(self.targets["spy_50"], SPY="0.49", BIL="0.21"), self.assertRaises(ValueError):
            equity_accounts.evaluate(self.panel, self.targets, "0")
        for panel, slip in ((dict(self.panel, QQQ=self.panel["SPY"]), "0"),
                            (dict(self.panel, TLT=self.panel["TLT"][1:]), "0"), (self.panel, "5")):
            with self.assertRaises(ValueError):
                equity_accounts.evaluate(panel, self.targets, slip)

    def test_corrupted_trade_prevents_publication(self):
        engine = equity_accounts.research_engine
        original = engine._entry

        def corrupt(*args):
            row = original(*args)
            if row["date"] == "2020-01-02":
                row["sleeves"]["BIL"]["trade_usd"] = "0"
            return row

        with patch.object(engine, "_entry", side_effect=corrupt), self.assertRaisesRegex(ValueError, "reconciliation"):
            equity_accounts.evaluate(self.panel, self.targets, "10")
