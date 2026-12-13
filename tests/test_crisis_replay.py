"""Exercise fixed windows, sleeve contributions and recovery on invented positions."""

import unittest
from dataclasses import replace
from decimal import Decimal as D
from unittest.mock import patch

from quantlab.contracts import DataKind
from quantlab.crisis_replay import crisis_replay
from quantlab.portfolio import simulate_portfolio
from quantlab.study_registration import WEIGHTS
from test_portfolio import _panel, _prices


class CrisisReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # SPY doubles before the window. Equal peaks and lows test tie handling.
        source = _prices([(v, 100, 100) for v in (100, 200, 200, 100, 100, 150, 50, 200)])
        symbols = dict(A="SPY", B="IEF", C="BIL")
        data = _panel([replace(bar, symbol=symbols[bar.symbol]) for bar in source.bars])
        cls.paths = {arm: simulate_portfolio(data, {s: D(w) for s, w in weights.items()},
                                             fee_basis_points_per_leg=D(5))
                     for arm, weights in WEIGHTS.items()}
        cls.days = [m.session for m in cls.paths["equity"].ledger]

    def replay(self, paths):
        case = {k: replace(p, data_kind=DataKind.MARKET) for k, p in paths.items()}
        windows = {"event": (self.days[1].isoformat(), self.days[5].isoformat()),
                   "unavailable": ("2020-02-19", "2020-03-23")}
        with patch("quantlab.crisis_replay.STRESS_WINDOWS", windows):
            return crisis_replay(case)

    def test_carry_drift_and_follow_peak_past_event_without_moving_trough(self):
        result = self.replay(self.paths)
        self.assertIsNone(result["unavailable"])
        event = result["event"]
        self.assertEqual(event["intervals"], 4)
        candidate = event["portfolios"]["candidate"]
        self.assertAlmostEqual(candidate["gain"], D("-0.1875"))
        self.assertAlmostEqual(candidate["contributions"]["SPY"], D("-0.1875"))
        self.assertEqual(candidate["contributions"]["BIL"], 0)
        draw = candidate["drawdown"]
        self.assertAlmostEqual(draw["loss"], D(".375"))
        self.assertAlmostEqual(draw["contributions"]["SPY"], D("-.375"))
        self.assertAlmostEqual(sum(draw["contributions"].values()), -draw["loss"])
        self.assertEqual([draw[k] for k in ("peak", "trough", "recovery")],
                         [self.days[i] for i in (2, 3, 7)])
        self.assertEqual(draw["sessions_from_trough"], 4)
        self.assertEqual(draw["days_from_trough"], (self.days[7] - self.days[3]).days)
        self.assertEqual(list(crisis_replay(self.paths)), ["Synthetic example"])

    def test_open_loss_and_recovery_during_window(self):
        shorter = {k: replace(p, ledger=p.ledger[:-1]) for k, p in self.paths.items()}
        draw = self.replay(shorter)["event"]["portfolios"]["equity"]["drawdown"]
        self.assertIsNone(draw["recovery"])
        self.assertEqual(draw["sessions_from_trough"], 3)
        demo = crisis_replay(self.paths)["Synthetic example"]["portfolios"]["equity"]
        self.assertEqual(demo["drawdown"]["trough"], self.days[6])
        self.assertEqual(demo["drawdown"]["recovery"], self.days[7])

    def test_no_loss_and_corruption_outside_endpoints(self):
        rising = {k: replace(p, ledger=p.ledger[:3]) for k, p in self.paths.items()}
        self.assertIsNone(crisis_replay(rising)["Synthetic example"]["portfolios"]["equity"]["drawdown"])
        p = self.paths["candidate"]
        marks = list(p.ledger)
        a, b, c = marks[3].sleeves
        # A fabricated transfer leaves the aggregate drawdown unchanged.
        marks[3] = replace(marks[3], sleeves=(replace(a, after_usd=a.after_usd+D(1)),
                                               replace(b, after_usd=b.after_usd-D(1)), c))
        with self.assertRaisesRegex(ValueError, "buy-and-hold positions"):
            self.replay(dict(self.paths, candidate=replace(p, ledger=tuple(marks))))
        equity = self.paths["equity"]
        with self.assertRaisesRegex(ValueError, "contributions"):
            self.replay(dict(self.paths, equity=replace(equity, ledger=(
                *equity.ledger[:-1], replace(equity.ledger[-1], wealth_after_fees_usd=D(1))))))

    def test_reject_missing_intermediate_close_and_wrong_amount(self):
        with self.assertRaisesRegex(ValueError, "complete XNYS"):
            self.replay({k: replace(p, ledger=p.ledger[:2] + p.ledger[3:]) for k, p in self.paths.items()})
        equity = self.paths["equity"]
        marks = list(equity.ledger)
        marks[5] = replace(marks[5], wealth_after_fees_usd=D(100))
        with self.assertRaisesRegex(ValueError, "contributions"):
            self.replay(dict(self.paths, equity=replace(equity, ledger=tuple(marks))))
