"""Reconstruct synthetic stress assumptions from the daily return stream."""

import unittest
from decimal import Decimal as D, localcontext
from math import prod

from quantlab.crisis import crisis_scenarios

SYMBOLS = ("SPY", "IEF", "BIL")


class CrisisTest(unittest.TestCase):
    def test_phase_targets_compound_from_each_new_base(self):
        cases = crisis_scenarios()
        self.assertEqual([c.key for c in cases], ["equity_crash", "inflation", "joint_decline"])
        for case in cases:
            self.assertEqual(len(case.returns), 252)
            self.assertEqual(case.shock_sessions, case.phases[0].sessions)
            start = 0
            for phase in case.phases:
                with self.subTest(key=case.key, phase=phase.name):
                    self.assertGreater(phase.sessions, 0)
                    day_rows = case.returns[start:start + phase.sessions]
                    self.assertEqual(len(day_rows), phase.sessions)
                    self.assertEqual(set(phase.targets), set(SYMBOLS))
                    self.assertEqual(set(day_rows[0]), set(SYMBOLS))
                    self.assertTrue(all(row == day_rows[0] for row in day_rows))
                    for s in SYMBOLS:
                        self.assertIsInstance(day_rows[0][s], D)
                        self.assertGreater(day_rows[0][s], -1)
                        result = prod(1 + row[s] for row in day_rows) - 1
                        self.assertAlmostEqual(result, phase.targets[s], delta=D("1e-24"))
                    start += phase.sessions
            self.assertEqual(start, 252)

    def test_independent_terminal_multiples_and_equal_weight_recovery(self):
        # Multiples calculated by hand from the three successive shocks.
        expected = {
            "equity_crash": (("1.054152", "1.01808", "1.010027018"), 21, 187),
            "inflation": (("0.97632", "0.894534", "1.04249856"), 147, None),
            "joint_decline": (("0.87696", "0.936785", "1.03423935"), 42, None),
        }
        for case in crisis_scenarios():
            terminal, trough, recovery = expected[case.key]
            sleeves = dict.fromkeys(SYMBOLS, D(1))
            path = [D(3)]
            for row in case.returns:
                for s in SYMBOLS:
                    sleeves[s] += sleeves[s] * row[s]
                path.append(sum(sleeves.values()))
            for s, target in zip(SYMBOLS, terminal, strict=True):
                self.assertAlmostEqual(sleeves[s], D(target), delta=D("1e-24"))
            self.assertEqual(path.index(min(path)), trough)
            self.assertEqual(next((i for i in range(trough + 1, 253) if path[i] >= 3), None), recovery)

    def test_timing_changes_first_day_but_preserves_each_phase(self):
        with self.assertRaises(ValueError):
            crisis_scenarios(front_loaded="false")
        for smooth, fast in zip(crisis_scenarios(), crisis_scenarios(front_loaded=True), strict=True):
            self.assertEqual(smooth.phases, fast.phases)
            self.assertTrue(fast.front_loaded)
            self.assertFalse(smooth.front_loaded)
            i = 0
            for phase in fast.phases:
                j = i + phase.sessions
                for s, target in phase.targets.items():
                    self.assertGreater(abs(fast.returns[i][s]), abs(smooth.returns[i][s]))
                    self.assertAlmostEqual((1 + fast.returns[i][s]) ** 2, 1 + target, places=24)
                    self.assertAlmostEqual(prod(1 + r[s] for r in fast.returns[i:j]), 1 + target, places=24)
                i = j
            self.assertEqual(i, len(fast.returns))

    def test_daily_records_are_independent_and_replay_ignores_ambient_precision(self):
        cases = crisis_scenarios()
        with localcontext(prec=4):
            again = crisis_scenarios()
        self.assertEqual(cases, again)
        cases[0].returns[0]["SPY"] = D(0)
        self.assertLess(cases[0].returns[1]["SPY"], 0)
        self.assertLess(again[0].returns[0]["SPY"], 0)
