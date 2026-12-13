"""Decision arithmetic, common windows and source identity on invented portfolios."""

import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal as D, ROUND_DOWN, localcontext

from quantlab.calendar import xnys
from quantlab.contracts import DataKind
from quantlab.portfolio import simulate_portfolio
from quantlab.study_dashboard import decision, diagnostics, render_dashboard
from quantlab.study_registration import WEIGHTS
from test_portfolio import _panel, _prices


class StudyDashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = _prices([(100, 100, 100), (120, 100, 100), (120, 110, 100),
                        (60, 100, 100), (60, 120, 100), (120, 90, 100)])
        symbols = dict(A="SPY", B="IEF", C="BIL")
        dataset = _panel([replace(bar, symbol=symbols[bar.symbol]) for bar in data.bars])
        cls.scenarios = {
            fee: {key: simulate_portfolio(dataset, {s: D(v) for s, v in weights.items()},
                                          fee_basis_points_per_leg=D(fee))
                  for key, weights in WEIGHTS.items()} for fee in ("5", "15")
        }
        cls.terms = dict(min_drawdown_relief="0.05", max_growth_cost="0.01", registration_sha256="a" * 64)

    def test_equal_high_first_low_and_shared_intervals(self):
        portfolios = self.scenarios["5"]
        details = diagnostics(portfolios)
        spy = details["drawdowns"]["equity"]
        self.assertEqual(spy["peak"], date(2026, 1, 5))
        self.assertEqual(spy["trough"], date(2026, 1, 6))
        self.assertEqual(spy["recovery"], date(2026, 1, 8))
        self.assertEqual(spy["days_from_trough"], 2)
        self.assertIsNone(details["drawdowns"]["candidate"]["recovery"])
        stress = details["stress"]["SPY peak to trough"]
        self.assertAlmostEqual(stress["equity"], D("-0.5"), delta=D("1e-48"))
        # Per $100 invested, candidate holds 0.6 shares of SPY and 0.2 each of IEF and BIL.
        self.assertAlmostEqual(stress["candidate"], D(76) / D(114) - 1, delta=D("1e-26"))
        self.assertIsNone(details["stress"]["Calendar 2022"])

    def test_pre_entry_peak_and_no_decline(self):
        p = self.scenarios["5"]["equity"]

        def path(prices):
            marks = tuple(replace(row, wealth_after_fees_usd=D(price))
                          for row, price in zip(p.ledger, prices, strict=True))
            return replace(p, ledger=marks, max_drawdown=D(1) - min(prices) / p.starting_cash_usd)

        flat = path([10000] * 6)
        declining = path([9900, 8000, 8800, 9000, 9500, 9900])
        result = diagnostics({"equity": declining, "candidate": flat})
        self.assertEqual(result["drawdowns"]["equity"]["peak"], "initial_cash")
        self.assertIsNone(result["drawdowns"]["candidate"])
        self.assertEqual(result["stress"]["SPY peak to trough"], {"equity": D("-0.2"), "candidate": 0})
        self.assertIsNone(diagnostics({"equity": flat})["stress"]["SPY peak to trough"])

    def test_stress_window_needs_both_exact_endpoints(self):
        source = self.scenarios["5"]["equity"]
        start, end = date(2020, 2, 19), date(2020, 3, 23)
        sessions = xnys(start, end).sessions_in_range(start, end)
        marks = tuple(replace(source.ledger[0], session=d.date(),
                              wealth_after_fees_usd=D(8000 if d.date() == end else 10000))
                      for d in sessions)
        equity = replace(source, ledger=marks, max_drawdown=D(".2"))
        label = "COVID-19 selloff"
        self.assertEqual(diagnostics({"equity": equity})["stress"][label]["equity"], D("-.2"))
        partial = replace(equity, ledger=marks[1:])
        self.assertIsNone(diagnostics({"equity": partial})["stress"][label])

    def test_inclusive_thresholds_at_accounting_precision(self):
        def controlled(arm, loss, cagr):
            original = self.scenarios["5"][arm]
            marks = tuple(replace(row, drawdown=D(loss)) for row in original.ledger)
            return replace(original, max_drawdown=D(loss), ledger=marks, cagr=D(cagr))
        primary = dict(self.scenarios["5"], passive=controlled("passive", ".20", ".10"),
                       candidate=controlled("candidate", ".15", ".09"))
        cases = {"5": primary, "15": self.scenarios["15"]}
        with localcontext(prec=6):
            self.assertEqual(decision(self.terms, cases)["status"], "worth_observation")
            primary["candidate"] = controlled("candidate", ".150000000000000000000000000000001", ".09")
            self.assertFalse(decision(self.terms, cases)["drawdown_passed"])
            primary["candidate"] = controlled("candidate", ".15", ".089999999999999999999999999999999")
            self.assertFalse(decision(self.terms, cases)["growth_passed"])
            primary["candidate"] = controlled("candidate", ".15", ".13")
            self.assertEqual(decision(self.terms, cases)["growth_cost"], D("-.03"))

    def test_market_dashboard_rejects_different_release_or_period(self):
        cases = {fee: {arm: replace(p, data_kind=DataKind.MARKET) for arm, p in group.items()}
                 for fee, group in self.scenarios.items()}
        candidate = cases["5"]["candidate"]
        release = dict(release_sha256="b" * 64, snapshot_sha256=candidate.snapshot_sha256)
        terms = dict(self.terms, release_sha256=release["release_sha256"],
                     first_session=candidate.ledger[0].session.isoformat(),
                     last_session=candidate.ledger[-1].session.isoformat(),
                     starting_cash_usd=str(candidate.starting_cash_usd))
        for changes in (dict(release_sha256="c" * 64), dict(last_session="2026-01-09"),
                        dict(starting_cash_usd="9000")):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "registered dataset"):
                render_dashboard(dict(terms, **changes), release, cases)

    def test_render_and_reject_mismatched_cases(self):
        release = {"release_sha256": "b" * 64}
        html = render_dashboard(self.terms, release, self.scenarios)
        with localcontext(prec=6, rounding=ROUND_DOWN):
            self.assertEqual(render_dashboard(self.terms, release, self.scenarios), html)
        self.assertIn("Synthetic example", html)
        self.assertIn("2026-01-05 → 2026-01-06", html)
        self.assertNotIn("Release SHA-256", html)
        self.assertNotIn("Registration SHA-256", html)
        self.assertIn("Intermediate Treasuries versus bills", html)
        # IEF finishes at 90 and bills at 100, on an initial 20% allocation.
        self.assertIn("−$199.90", html)
        delta = diagnostics(self.scenarios["5"])["same_equity"]
        self.assertAlmostEqual(delta["ending_wealth_difference_usd"], -D(200) / D("1.0005"),
                               delta=D("1e-23"))
        primary = self.scenarios["5"]
        for changed in (replace(primary["defensive"], data_kind=DataKind.MARKET),
                        replace(primary["defensive"], ledger=primary["defensive"].ledger[:-1]),
                        primary["passive"]):
            cases = {"5": dict(primary, defensive=changed), "15": self.scenarios["15"]}
            with self.assertRaisesRegex(ValueError, "Study inputs differ"):
                render_dashboard(self.terms, release, cases)
