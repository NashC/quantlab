"""Exact share accounting for synthetic research studies. Only simulate is under test."""

import hashlib
import json
import unittest
from datetime import date, timedelta
from decimal import Context, Decimal, ROUND_UP, localcontext
from fractions import Fraction as F
from itertools import pairwise, product
from statistics import median
from unittest.mock import patch

from quantlab import research_engine

# Hand-specified boundaries, independent of the production calendar and period logic.
START = date(2025, 12, 29)
DAYS = [(START + timedelta(i)).isoformat() for i in range(95)
        if i % 7 < 5 and i not in (3, 21, 49)]  # New Year, MLK Day, Washington's Birthday
RESETS = {
    "buy_and_hold": (),
    "annual": ("2026-01-02",),
    "quarterly": ("2026-01-02", "2026-04-01"),
    "monthly": ("2026-01-02", "2026-02-02", "2026-03-02", "2026-04-01"),
}


def _fixture():
    # One 2:1 split, one reverse split and two same-session split/distribution pairs.
    panel = {}
    for symbol, seed in (("A", 3), ("B", 5), ("C", 11)):
        series = panel[symbol] = []
        index = F(1)
        unit = F(1)
        for i, day in enumerate(DAYS):
            split = {("A", 3): "2", ("B", 26): "0.5"}.get((symbol, i), "1")
            unit /= F(split)
            close = unit * (100 + (seed * i * i + i) % 37 + i)
            cash = "0.375" if i in (3, 26, 45) else "0"
            if i:
                growth = F(split) * (close + F(cash)) / prior
                index *= growth
            series.append(dict(date=day, close=format(close, "f"), total_index=format(index, ".50g"),
                               split=split if i else None, cash=cash if i else None,
                               total_return=format(growth - 1, ".50g") if i else None,
                               adjusted_close="999"))
            prior = close
    portfolios = {freq: dict(weights={"A": ".57", "B": ".31", "C": ".12"}, frequency=freq)
                  for freq in RESETS}
    config = dict(schema=1, portfolios=portfolios, benchmark="buy_and_hold",
                  starting_cash_usd="12345.67", fee_bp="3.25", slippage_bp="1.75",
                  rolling_sessions=7, stress=[dict(name="winter", start=DAYS[3], through=DAYS[30])])
    return panel, config


def _targets(marked, weights, rate):
    # Enumerate every buy/sell pattern. For a given pattern, cash conservation
    # is linear in invested wealth. Keep only an exact, sign-consistent solution.
    for signs in product((-1, 1), repeat=len(marked)):
        factors = [1 + rate * sign for sign in signs]
        wealth = sum(m * f for m, f in zip(marked, factors)) / sum(w * f for w, f in zip(weights, factors))
        trades = [wealth * w - m for w, m in zip(weights, marked)]
        if all(t * s >= 0 for t, s in zip(trades, signs)):
            return trades
    raise AssertionError("No feasible self-financing allocation")


def _oracle(panel, config, frequency):
    weights = [F(config["portfolios"][frequency]["weights"].get(s, "0")) for s in panel]
    fee, slip = (F(config[key]) / 10000 for key in ("fee_bp", "slippage_bp"))
    wealth = peak = F(config["starting_cash_usd"])
    shares = [F(0)] * len(panel)
    for i, day in enumerate(DAYS):
        rows = [series[i] for series in panel.values()]
        prices = [F(r["close"]) for r in rows]
        if i:
            # Reinvest the distribution in new shares at the day's raw close.
            shares = [n * F(r["split"]) * (1 + F(r["cash"]) / p)
                      for n, r, p in zip(shares, rows, prices)]
        marked = [n * p for n, p in zip(shares, prices)]
        gross = sum(marked) if i else wealth
        if not i:
            action = "entry"
            trades = [w * gross / (1 + fee + slip) for w in weights]
        elif day in RESETS[frequency]:
            action = "rebalance"
            trades = _targets(marked, weights, fee + slip)
        else:
            action = "hold"
            trades = [F(0)] * len(panel)
        shares = [n + t / p for n, t, p in zip(shares, trades, prices)]
        balances = [n * p for n, p in zip(shares, prices)]
        traded = sum(map(abs, trades))
        previous, wealth = wealth, sum(balances)
        peak = max(peak, wealth)
        # All fixture sessions are regular closes. Daylight saving starts March 8.
        close_utc = day + ("T21:00:00+00:00" if day < "2026-03-08" else "T20:00:00+00:00")
        yield dict(date=day, action=action, close_utc=close_utc,
                   gross_return=gross / previous - 1, net_return=wealth / previous - 1,
                   wealth_before_costs_usd=gross, wealth_usd=wealth, traded_usd=traded,
                   turnover=traded / gross, fees_usd=fee * traded, slippage_usd=slip * traded,
                   cost_usd=gross - wealth, drawdown=1 - wealth / peak,
                   sleeves={s: dict(marked_usd=m, trade_usd=t, after_usd=b, weight=b / wealth)
                            for s, m, t, b in zip(panel, marked, trades, balances)})


def _decimal(x):
    return Decimal(x.numerator) / x.denominator


def _risk(returns):
    n = len(returns)
    variance = (n * sum(x * x for x in returns) - sum(returns) ** 2) / (n * (n - 1))
    return _decimal(variance * 252).sqrt()


def _drawdown(days, path):
    # Exhaustively compare all ordered pairs, breaking ties by earliest
    # trough then latest peak. Check recovery against the chosen peak.
    loss, neg_end, start = max((1 - path[j] / path[i], -j, i)
                               for j in range(len(path)) for i in range(j + 1))
    if not loss:
        return None
    end = -neg_end
    recovery = next((days[k] for k in range(end + 1, len(path)) if path[k] >= path[start]), None)
    elapsed = date.fromisoformat(recovery or days[-1]) - date.fromisoformat(days[end])
    return dict(peak=days[start], trough=days[end], recovery=recovery, days_from_trough=elapsed.days, loss=loss)


def _canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


class IndependentResearchTests(unittest.TestCase):
    def assertFields(self, actual, expected):
        for key, target in expected.items():
            value = actual[key]
            if isinstance(target, dict):
                self.assertFields(value, target)
            elif isinstance(target, (F, Decimal)):
                exact = _decimal(target) if isinstance(target, F) else target
                self.assertAlmostEqual(Decimal(value), exact, delta=Decimal("1e-42") * max(1, abs(exact)), msg=key)
            else:
                self.assertEqual(value, target, key)

    def test_fractional_shares_costs_and_risk(self):
        panel, config = _fixture()
        cash = F(config["starting_cash_usd"])
        with localcontext(Context(prec=80)):
            for costs in (("3.25", "1.75"), ("0", "0")):
                config["fee_bp"], config["slippage_bp"] = costs
                output = research_engine.simulate(panel, config)
                reference = list(_oracle(panel, config, config["benchmark"]))
                base = [row["wealth_usd"] for row in reference]
                for freq in RESETS:
                    with self.subTest(costs=costs, frequency=freq):
                        ledger = output["ledgers"][freq]
                        rows = list(_oracle(panel, config, freq))
                        for actual, expected in zip(ledger, rows, strict=True):
                            self.assertFields(actual, expected)
                        path = [row["wealth_usd"] for row in rows]
                        returns = [b / a - 1 for a, b in pairwise(path)]
                        relative = [r - row["net_return"] for r, row in zip(returns, reference[1:])]
                        days = (date.fromisoformat(DAYS[-1]) - START).days
                        cagr = (_decimal(path[-1] / cash).ln() * Decimal("365.25") / days).exp() - 1
                        summary = output["summary"][freq]
                        self.assertFields(summary, dict(
                            sessions=len(DAYS), ending_wealth_usd=path[-1], total_return=path[-1] / cash - 1,
                            closing_weights={s: item["weight"] for s, item in rows[-1]["sleeves"].items()},
                            excess_return=(path[-1] - base[-1]) / cash, cagr=cagr,
                            annualized_volatility=_risk(returns), annualized_tracking_error=_risk(relative),
                            max_drawdown=max(r["drawdown"] for r in rows),
                            drawdown=_drawdown(["initial_cash", *DAYS], [cash, *path]),
                            stress=dict(winter=dict(total_return=path[30] / path[3] - 1,
                                                    benchmark_return=base[30] / base[3] - 1,
                                                    drawdown=_drawdown(DAYS[3:31], path[3:31]))),
                            ledger_sha256=hashlib.sha256(_canonical(ledger)).hexdigest(),
                            **{k: sum(r[k] for r in rows) for k in ("fees_usd", "slippage_usd", "cost_usd", "turnover")},
                        ))
                        windows = [path[i] / path[i-7] - 1 for i in range(7, len(path))]
                        excess = [v - (base[i+7] / base[i] - 1) for i, v in enumerate(windows)]
                        self.assertFields(summary["rolling"], dict(
                            windows=len(windows), median_return=median(windows), worst_return=min(windows),
                            median_excess_return=median(excess), worst_excess_return=min(excess),
                            wins=sum(v > 0 for v in excess), losses=sum(v < 0 for v in excess),
                            ties=excess.count(0), win_rate=F(sum(v > 0 for v in excess), len(windows)),
                            worst_start=DAYS[windows.index(min(windows))],
                            worst_end=DAYS[windows.index(min(windows)) + 7],
                            benchmark_same_window=min(windows) - excess[windows.index(min(windows))],
                            worst_excess_start=DAYS[excess.index(min(excess))],
                            worst_excess_end=DAYS[excess.index(min(excess)) + 7],
                            portfolio_at_worst_excess=windows[excess.index(min(excess))],
                            benchmark_at_worst_excess=windows[excess.index(min(excess))] - min(excess),
                        ))

    def test_sparse_mandates_and_zero_exposure_allow_no_negative_holdings(self):
        panel, config = _fixture()
        for frequency, weights in zip(RESETS, ({"A": "1"}, {"A": ".8", "B": ".2"},
                                              {"A": ".8", "C": ".2"}, {"B": ".5", "C": ".5"}), strict=True):
            config["portfolios"][frequency]["weights"] = weights
        result = research_engine.simulate(panel, config)
        with localcontext(Context(prec=80)):
            for name, ledger in result["ledgers"].items():
                for actual, expected in zip(ledger, _oracle(panel, config, name), strict=True):
                    self.assertFields(actual, expected)
        hold = result["ledgers"]["buy_and_hold"]
        for field in ("after_usd", "marked_usd", "trade_usd", "weight"):
            with self.subTest(field=field), patch.dict(hold[0]["sleeves"]["B"], {field: "1E-44"}):
                with self.assertRaisesRegex(ValueError, "zero-weight"):
                    research_engine._audit_ledger(panel, config, config["portfolios"]["buy_and_hold"], hold)
        for record, field, invalid in ((hold[1], "turnover", False), (hold[1], "cost_usd", "-1E-45"),
                                       (hold[1], "fees_usd", "NaN"), (hold[1], "slippage_usd", "bad"),
                                       (hold[0]["sleeves"]["B"], "weight", "-1E-45"),
                                       (hold[0]["sleeves"]["B"], "after_usd", "-1E-43"),
                                       (hold[0]["sleeves"]["A"], "weight", "1." + "0" * 44 + "1")):
            with self.subTest(field=field), patch.dict(record, {field: invalid}):
                with self.assertRaisesRegex(ValueError, "ledger value"):
                    research_engine._audit_ledger(panel, config, config["portfolios"]["buy_and_hold"], hold)

    def test_equal_peaks_and_tied_troughs_with_censored_stress_window(self):
        prices = [100, 125, 125, 75, 90, 75, 125, 75]
        rows = [dict(date=DAYS[i], close=str(p), total_index=format(F(p, 100), "f"),
                     cash="0" if i else None, split="1" if i else None,
                     total_return=format(F(p, prices[i-1]) - 1, ".50g") if i else None)
                for i, p in enumerate(prices)]
        config = dict(schema=1, benchmark="only", starting_cash_usd="100", fee_bp="0", slippage_bp="0",
                      portfolios=dict(only=dict(frequency="buy_and_hold", weights={"A": "1"})),
                      rolling_sessions=2, stress=[dict(name="cut", start=DAYS[1], through=DAYS[5])])
        summary = research_engine.simulate({"A": rows}, config)["summary"]["only"]
        self.assertFields(summary["drawdown"], dict(peak=DAYS[2], trough=DAYS[3], recovery=DAYS[6],
                                                     days_from_trough=5, loss=F(2, 5)))
        self.assertFields(summary["stress"]["cut"]["drawdown"],
                          dict(peak=DAYS[2], trough=DAYS[3], recovery=None, days_from_trough=4, loss=F(2, 5)))

    def test_repeatable_under_reordering_and_changed_decimal_context(self):
        panel, config = _fixture()
        inputs = _canonical([panel, config])
        result = _canonical(research_engine.simulate(panel, config))
        self.assertEqual(inputs, _canonical([panel, config]))
        config["portfolios"] = dict(reversed(config["portfolios"].items()))
        with localcontext(prec=6, rounding=ROUND_UP):
            repeated = research_engine.simulate(dict(reversed(panel.items())), config)
        self.assertEqual(_canonical(repeated), result)

    def test_rejects_corrupt_ledger_source_fields_before_hashing(self):
        panel, config = _fixture()
        emit = research_engine._entry
        for field in ("close", "total_index", "close_utc"):
            def corrupt(*args):
                row = emit(*args)
                if row["date"] == "2026-01-02":
                    if field == "close_utc":
                        row[field] = "2026-01-02T20:00:00+00:00"
                    else:
                        row["sleeves"]["A"][field] = "9999"
                return row

            with self.subTest(field=field), patch.object(research_engine, "_entry", corrupt):
                with self.assertRaisesRegex(ValueError, "ledger source"):
                    research_engine.simulate(panel, config)
