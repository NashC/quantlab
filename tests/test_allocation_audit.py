"""Adversarial checks for the P25 daily audit and cross-cost dashboard."""

from decimal import Decimal as D, localcontext
from unittest import TestCase
from unittest.mock import patch

from quantlab import allocation_audit as audit, allocation_report as report


class AllocationAuditTests(TestCase):
    def test_window_uses_previous_close_and_correct_end(self):
        marks = {"ewma": [D(8000), D(6000), D(10000)], "fixed_0": [D(5000)] * 3}
        pair = dict(outcome="tradeoff", relative_growth=".25", drawdown_relief="-.25")
        period = dict(start="b", through="c", pairs={"fixed_0": pair})
        with localcontext(prec=75):
            audit._compare(period, marks, "abc", 1, 3)
            for key, value in (("outcome", "ewma"), ("relative_growth", "0"), ("drawdown_relief", "0")):
                with patch.dict(pair, {key: value}), self.assertRaises(ValueError):
                    audit._compare(period, marks, "abc", 1, 3)
            with patch.dict(period, through="b"), self.assertRaisesRegex(ValueError, "interval"):
                audit._compare(period, marks, "abc", 1, 3)

    def test_window_counts_must_match_the_daily_scan(self):
        dates = [f"{year}-{month:02d}-01" for year in range(2017, 2026) for month in range(1, 13)]
        panel = {"SPY": [dict(date=d) for d in dates]}
        ledgers = {k: [dict(wealth_usd="10000")] * len(dates) for k in ("ewma", "baseline")}
        stats = {k: dict(cagr="0", volatility="0", max_drawdown="0") for k in ledgers}

        def period(start, stop):
            return dict(start=dates[start], through=dates[stop-1],
                        pairs={"baseline": dict(relative_growth="0", drawdown_relief="0", outcome="tie")})

        counts = dict(control=0, ewma=0, tradeoff=0, tie=73)
        analysis = dict(full=period(0, 108), windows=[period(i, i+36) for i in range(73)],
                        rolling_counts=dict(baseline=counts))
        audit.verify(panel, "SPY", "0", ledgers, stats, analysis)
        with patch.dict(counts, tie=72, ewma=1), self.assertRaisesRegex(ValueError, "counts"):
            audit.verify(panel, "SPY", "0", ledgers, stats, analysis)

    def test_fixed_cash_entry_and_holding_costs(self):
        rows = [dict(date="2017-01-0"+d, close="100", split="1", cash="0") for d in "34"]
        panel = dict(SPY=rows, BIL=rows)
        with localcontext(prec=75):
            rate = D(".0005")
            net = D(10000) / (1 + rate)
            summary = dict(mean_weight="0", turnover=net/10000, cost_usd=rate*net)
            audit._fixed(panel, "SPY", 0, D(0), rate, [net, net], summary)
            with self.assertRaisesRegex(ValueError, "hold"):
                audit._fixed(panel, "SPY", 0, D(0), rate, [net, net - 1], summary)
            with patch.dict(summary, cost_usd="0"), self.assertRaisesRegex(ValueError, "cost"):
                audit._fixed(panel, "SPY", 0, D(0), rate, [net, net], summary)

    def test_same_window_requires_a_common_weight(self):
        a = dict(start="a", through="b", fixed_no_worse=["fixed_50", "fixed_60"])
        b = dict(a, fixed_no_worse=["fixed_40"])
        self.assertEqual(report._shared([a, a], [a, b]), [{"fixed_50", "fixed_60"}, set()])
        with patch.dict(b, start="other"), self.assertRaisesRegex(ValueError, "Misaligned"):
            report._shared([a], [b])
