"""Cross-check the vector engine with a daily share ledger on synthetic prices."""
from datetime import date
from math import log
from unittest import TestCase

import numpy as np

from quantlab import archive_engine, rotation_dates


def ledger(days, prices, spec, account):
    first = next(i for i, day in enumerate(days) if day.year == spec["start_year"])
    shares = [0.] * len(prices[0])
    cash = peak = 10_000.
    costs = turnover = drawdown = 0.
    path = []
    seen = set()
    for i in range(first, len(days)):
        day, quote = days[i], prices[i]
        marks = [q * n for q, n in zip(quote, shares, strict=True)]
        wealth = cash + sum(marks)
        period = (day.year, (day.month - 1) // (3 if spec["frequency"] == "quarterly" else 1))
        if period not in seen and (account != "hold" or not seen):
            seen.add(period)
            selected = list(range(len(shares)))
            if account == "strategy" and spec["top_n"]:
                start, stop = prices[i - 1 - spec["lookback"]], prices[i - 1]
                selected.sort(key=lambda j: (-round(log(stop[j] / start[j]), 12), j))
                selected = selected[:spec["top_n"]]

            # Find equal dollars per position that exhaust the budget including fees.
            rate = spec["fee_bp"] / 10_000
            low, high = 0., wealth / len(selected)
            for _ in range(60):
                amount = (low + high) / 2
                target = [amount if j in selected else 0. for j in range(len(shares))]
                volume = sum(abs(a - b) for a, b in zip(target, marks, strict=True))
                if sum(target) + rate * volume > wealth:
                    high = amount
                else:
                    low = amount
            costs += rate * volume
            turnover += volume / wealth
            shares = [a / q for a, q in zip(target, quote, strict=True)]
            cash = 0.
            wealth = sum(target)
        path.append(wealth)
        peak = max(peak, wealth)
        drawdown = max(drawdown, 1 - wealth / peak)
    years = (days[-1] - days[first]).days / 365.25
    return path, dict(ending_wealth=path[-1], cost=costs, turnover=turnover,
                      max_drawdown=drawdown, cagr=(path[-1] / 10_000)**(1 / years) - 1)


class ArchiveReferenceTests(TestCase):
    def test_daily_share_ledger_across_year_boundary(self):
        window = dict(start_year=2021, end_year=2022)
        stamps = rotation_dates.sessions(window)
        days = list(map(date.fromisoformat, stamps))
        symbols = ["AAA", "BBB", "CCC", "DDD", "EEE"]
        changes = np.random.default_rng(81).normal(0, .018, (len(days), len(symbols)))
        prices = 100 * np.cumprod(1 + changes, axis=0)
        returns = prices[1:] / prices[:-1] - 1
        quotes = prices.tolist()
        for frequency, lookback, count, fee in [
            ("monthly", 63, 2, 100), ("quarterly", 252, 3, 17),
            ("quarterly", 126, 0, 50), ("monthly", 126, 5, 0),
        ]:
            spec = dict(window, frequency=frequency, lookback=lookback, top_n=count, fee_bp=fee)
            with self.subTest(spec=spec):
                result = archive_engine.run(stamps, symbols, returns, spec)
                self.assertEqual(result["days"], [s for s in stamps if s >= "2021-01-01"])
                self.assertEqual(result["fills"], 24 if frequency == "monthly" else 8)
                for account in ("strategy", "reset", "hold"):
                    path, metrics = ledger(days, quotes, spec, account)
                    np.testing.assert_allclose(result["wealth"][account], path, rtol=1e-12)
                    for key, value in metrics.items():
                        np.testing.assert_allclose(result["accounts"][account][key], value,
                                                   rtol=1e-12, atol=1e-12, err_msg=f"{account} {key}")
