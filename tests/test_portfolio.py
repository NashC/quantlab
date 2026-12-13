"""Hand checks for fixed-weight portfolios. All observations are invented."""

import unittest
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_DOWN, localcontext
from functools import cache
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, Portfolio, SourceRow, ValidatedDataset
from quantlab.evaluate import evaluate
from quantlab.fixture import load_fixture
from quantlab.portfolio import Rebalance, aligned_bars, ordered_weights, simulate_portfolio

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HALF = {"A": D(".5"), "B": D(".5")}


@cache
def _fixture():
    return load_fixture({p.name: p.read_bytes() for p in FIXTURES.glob("accounting-*")})


def _panel(bars):
    manifest = _fixture()[0].manifest
    key = digest(json_bytes(bars))
    return ValidatedDataset(replace(manifest, snapshot_sha256=key, normalized_sha256=key), tuple(bars))


def _prices(prices, start=date(2025, 12, 31)):
    first = _fixture()[0].bars[0]
    calendar = xnys(start, start + timedelta(days=14))
    bars = []
    for session, row in zip(calendar.sessions_in_range(start, calendar.last_session), prices):
        close = calendar.session_close(session).to_pydatetime()
        for i, value in enumerate(row):
            ref = SourceRow(first.raw_source.sha256, len(bars) + 1)
            bars.append(replace(
                first, session=session.date(), close_utc=close, retrieved_at_utc=close, first_seen_at_utc=close,
                symbol=chr(ord("A") + i), adjusted_close=D(value),
                raw_open=D(value), raw_close=D(value), raw_high=D(value), raw_low=D(value),
                raw_source=ref, adjusted_source=ref,
            ))
    return _panel(bars)


class PortfolioTest(unittest.TestCase):
    def test_legacy_passive_paths_match_through_distribution_and_reverse_split(self):
        dataset, schedule, settings, targets = _fixture()
        reference = evaluate(dataset, schedule, settings, fixture_targets=targets)
        for case, spy in ((Portfolio.BUY_HOLD_SPY, D(1)), (Portfolio.BUY_HOLD_80_20, D(".8"))):
            result = simulate_portfolio(
                dataset, {"SPY": spy, "BIL": 1 - spy}, first_session=settings.first_fill_session,
                starting_cash_usd=settings.starting_cash_usd,
            )
            expected = [m for m in reference.ledger if m.portfolio == case]
            for mark, check in zip(result.ledger, expected, strict=True):
                self.assertEqual(mark.session, check.session)
                self.assertEqual(mark.wealth_after_fees_usd, check.wealth_after_fees_usd)
                self.assertEqual(mark.traded_usd, check.traded_usd)
                self.assertEqual(mark.fees_usd, check.fees_usd)
            summary = next(s for s in reference.summaries if s.portfolio == case)
            self.assertEqual(result.cagr, summary.cagr)
            self.assertEqual(result.max_drawdown, summary.max_drawdown)
            self.assertEqual(result.fees_usd, D(".05"))

    def test_mark_first_then_pay_both_legs_at_new_year(self):
        dataset = _prices([(10, 10), (20, 10), (20, 30)])
        params = dict(starting_cash_usd=D("101"), fee_basis_points_per_leg=D(100))
        result = simulate_portfolio(dataset, HALF, frequency=Rebalance.ANNUAL, **params)
        first, reset, hold = result.ledger
        self.assertEqual(first.wealth_after_fees_usd, D(100))
        self.assertEqual(first.fees_usd, D(1))
        self.assertEqual(first.drawdown, first.net_interval_return.copy_negate())
        self.assertEqual(reset.session, date(2026, 1, 2))
        self.assertEqual(reset.action, "rebalance")
        self.assertEqual(reset.gross_interval_return, D(".5"))
        self.assertEqual(reset.wealth_before_fees_usd, D(150))
        self.assertEqual([s.trade_usd for s in reset.sleeves], [D("-25.25"), D("24.75")])
        self.assertEqual(reset.traded_usd, D(50))
        self.assertEqual(reset.fees_usd, D(".5"))
        self.assertEqual([s.after_usd for s in reset.sleeves], [D("74.75")] * 2)
        self.assertEqual([s.weight_for_interval for s in hold.sleeves], [D(".5")] * 2)
        self.assertEqual(hold.wealth_after_fees_usd, D(299))
        self.assertEqual(hold.action, "hold")
        self.assertEqual(hold.fees_usd, 0)
        self.assertEqual(result.fees_usd, D("1.5"))
        with localcontext(prec=50):
            self.assertEqual(result.turnover, D(100) / 101 + D(50) / 150)
        passive = simulate_portfolio(dataset, HALF, **params)
        self.assertEqual(passive.ending_wealth_usd, D(250))
        self.assertEqual(passive.fees_usd, D(1))
        self.assertEqual(passive.ledger[1].action, "hold")

    def test_buy_becomes_a_sale_when_fees_shrink_target(self):
        dataset = _prices([(100, 3000, 2000), (130, 2999, 501)])
        weights = {"A": D(".5"), "B": D(".3"), "C": D(".2")}
        result = simulate_portfolio(dataset, weights, frequency=Rebalance.MONTHLY,
                                    starting_cash_usd=D(101), fee_basis_points_per_leg=D(100))
        last = result.ledger[-1]
        # A and B fund C. The pre-cost target for B ($30) would call for a buy.
        self.assertEqual([s.marked_usd for s in last.sleeves], [D(65), D("29.99"), D("5.01")])
        self.assertLess(last.sleeves[1].trade_usd, 0)
        with localcontext(prec=60):
            tol = D("1e-45")
            # Remaining wealth = $100 less 1% of both sales and the purchase.
            expected = D("99.1002") / D(".994")
            self.assertAlmostEqual(last.wealth_after_fees_usd, expected, delta=tol)
            self.assertAlmostEqual(sum(s.trade_usd for s in last.sleeves) + last.fees_usd, 0, delta=tol)
            self.assertAlmostEqual(last.fees_usd, sum(abs(s.trade_usd) for s in last.sleeves) / 100, delta=tol)
            for s in last.sleeves:
                self.assertAlmostEqual(s.weight_after_close, weights[s.symbol], delta=tol)

    def test_calendar_boundaries_and_no_phantom_turnover(self):
        for start, periods in (
            (date(2026, 1, 30), {Rebalance.MONTHLY}),
            (date(2026, 3, 31), {Rebalance.MONTHLY, Rebalance.QUARTERLY}),
        ):
            dataset = _prices([(10, 10), (11, 11)], start)
            for frequency in Rebalance:
                result = simulate_portfolio(dataset, {"A": D(".23"), "B": D(".77")}, frequency=frequency)
                mark = result.ledger[-1]
                self.assertEqual(mark.action, "rebalance" if frequency in periods else "hold")
                self.assertEqual(mark.traded_usd, 0)
                self.assertEqual(mark.fees_usd, 0)

    def test_prefix_invariance_and_deterministic_order_under_low_precision(self):
        prices = [(10, 10), (20, 10)]
        result = simulate_portfolio(_prices(prices), HALF, frequency=Rebalance.MONTHLY)
        longer = _prices(prices + [(1, 1000)])
        with localcontext(prec=6, rounding=ROUND_DOWN):
            changed = simulate_portfolio(longer, dict(reversed(HALF.items())), frequency=Rebalance.MONTHLY)
        self.assertEqual(changed.ledger[:2], result.ledger)
        self.assertEqual(changed.target_weights, result.target_weights)
        self.assertEqual(changed.snapshot_sha256, longer.manifest.snapshot_sha256)
        self.assertEqual(changed.ledger[1].sleeves[0].adjusted_source, longer.bars[2].adjusted_source)
        self.assertIn(b'"synthetic"', json_bytes(result))

    def test_explicit_window_and_single_sleeve(self):
        dataset = _prices([(10, 10), (20, 10), (20, 30)])
        result = simulate_portfolio(dataset, {"B": D(1)}, first_session=date(2026, 1, 2),
                                    last_session=date(2026, 1, 2), fee_basis_points_per_leg=D(0))
        self.assertEqual(len(result.ledger), 1)
        self.assertIsNone(result.cagr)
        self.assertEqual(result.max_drawdown, 0)
        self.assertEqual(result.ending_wealth_usd, result.starting_cash_usd)

    def test_reject_invalid_targets_and_settings(self):
        for weights in ({}, {"": D(1)}, {"A": D(".99")}, {"A": D(1), "B": D("1e-80")},
                        {"A": 1.0}, {"A": D("Infinity")}, {"A": D("NaN")},
                        {"A": D(-1), "B": D(2)}):
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                ordered_weights(weights)
        dataset = _prices([(10, 10)])
        for kwargs in ({"frequency": "monthly"}, {"starting_cash_usd": D("NaN")},
                       {"starting_cash_usd": D(0)}, {"fee_basis_points_per_leg": D(-1)},
                       {"fee_basis_points_per_leg": D("9999." + "9" * 60)},
                       {"fee_basis_points_per_leg": D(10000)}, {"last_session": date(2026, 1, 1)},
                       {"first_session": date(2026, 1, 2)}, {"first_session": date(2025, 12, 30)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                simulate_portfolio(dataset, HALF, **kwargs)

    def test_reject_untraceable_sources_and_calendar_drift(self):
        dataset = _prices([(10, 10), (20, 10)])
        first, *tail = dataset.bars
        for changes in (dict(source_sha256=()), dict(snapshot_sha256="bad"), dict(calendar_version="stale"),
                        dict(source_sha256=("0" * 64,))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                simulate_portfolio(replace(dataset, manifest=replace(dataset.manifest, **changes)), HALF)
        for field in ("raw_source", "adjusted_source"):
            for source in (SourceRow("0" * 64, 1), replace(first.raw_source, row_number=0)):
                bar = replace(first, **{field: source})
                with self.subTest(field=field, source=source), self.assertRaisesRegex(ValueError, "declared source"):
                    simulate_portfolio(_panel((bar, *tail)), HALF)

    def test_ten_assets_against_independent_fee_bisection(self):
        # Solve from the traded notionals alone without classifying buys or sells.
        start = tuple(100 for _ in range(10))
        end = (40, 80, 120, 106, 103, 101, 99, 100, 140, 110)
        weights = dict(zip("ABCDEFGHIJ", map(D, (".3", ".2", ".1", ".1", ".1", ".05", ".05", ".05", ".05", "0"))))
        result = simulate_portfolio(_prices([start, end]), weights, frequency=Rebalance.MONTHLY,
                                    starting_cash_usd=D("100.50"), fee_basis_points_per_leg=D(50))
        with localcontext(prec=65):
            marks = [w * price for w, price in zip(weights.values(), end)]
            lo, hi = D(0), sum(marks)
            for _ in range(190):
                mid = (lo + hi) / 2
                fees = sum(abs(mid * w - value) for w, value in zip(weights.values(), marks)) / 200
                if mid + fees > sum(marks):
                    hi = mid
                else:
                    lo = mid
            self.assertAlmostEqual(lo, result.ending_wealth_usd, delta=D("1e-45"))
            self.assertAlmostEqual(fees, result.ledger[-1].fees_usd, delta=D("1e-45"))
            self.assertEqual(result.ledger[-1].sleeves[-1].after_usd, 0)

    def test_reject_bad_bars_and_market_data(self):
        dataset = _prices([(10, 10), (20, 10), (20, 30)])
        a, b, *tail = dataset.bars
        for panel in (
            replace(dataset, manifest=replace(dataset.manifest, data_kind=DataKind.MARKET)),
            replace(dataset, bars=(replace(a, adjusted_close=D(12)), b, *tail)),
            _panel((a, b, *tail[2:])), _panel((a, *tail)), _panel((a, a, b, *tail)),
            _panel((tail[0], a, b, *tail[1:])), _panel((replace(a, close_utc=tail[0].close_utc), b, *tail)),
            _panel((replace(a, adjusted_close=D(0)), b, *tail)),
            _panel((replace(a, adjusted_close=D("NaN")), b, *tail)),
        ):
            with self.assertRaises(ValueError):
                aligned_bars(panel, ("A", "B"))
        for symbols in ((), ("A", "A"), ("A", "C")):
            with self.assertRaises(ValueError):
                aligned_bars(dataset, symbols)
