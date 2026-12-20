import unittest

from quantlab.liquidity_quotes import HEADER, parse
from quantlab.quote_coverage import evaluate


def sample(*quotes):
    return "\n".join((HEADER, *quotes)).encode()


def target(symbol, **orders):
    return dict(symbol=symbol, session="2024-07-03", close_utc="2024-07-03T17:00:00Z", orders=orders)


class QuoteCoverageTests(unittest.TestCase):
    def test_early_close_latest_half_open_window_and_matched_dollar_weights(self):
        targets = [target("BIL", a="-300", b="50"), target("GLD", a="100"), target("EWA", a="400")]
        raw = sample("BIL,2024-07-03T16:59:59.999999Z,99,101,,,,,",
                     "BIL,2024-07-03T17:00:00Z,90,110,,,,,",
                     "BIL,2024-07-03T16:59:15Z,95,105,,,,,",
                     "GLD,2024-07-03T16:59:00+00:00,98,102,2024-07-03T17:00:00Z,BUY,1,103,1",
                     "EWA,2024-07-03T16:58:59.999999Z,95,105,,,,,",
                     "EWA,2024-07-02T19:59:58Z,95,105,,,,,")
        with self.assertRaises(ValueError):
            parse(raw)
        self.assertEqual(evaluate(targets, raw), {
            "a": dict(tickets=3, matched=2, gross="800", covered="400", half_spread_bp="125"),
            "b": dict(tickets=1, matched=1, gross="50", covered="50", half_spread_bp="100")})

    def test_independent_midpoint_and_portfolio_reconciliation(self):
        from quantlab import quote_audit
        rows = [target("BIL", a="-300", b="100"), target("GLD", a="100")]
        raw = sample("BIL,2024-07-03T16:59:59Z,99,101,,,,,",
                     "GLD,2024-07-03T16:59:00Z,98,102,,,,,")
        coverage = evaluate(rows, raw)
        for row, second in zip(rows, ("59","00"), strict=True):
            row["quote_utc"] = f"2024-07-03T16:59:{second}+00:00"
        quote_audit.verify(rows, coverage, raw)
        for field, bad in (("gross","401"), ("covered","399"), ("half_spread_bp","126"), ("matched",1)):
            with self.assertRaises(ValueError):
                quote_audit.verify(rows, dict(coverage, a={**coverage["a"],field:bad}), raw)

    def test_missing_and_zero_are_distinct(self):
        targets = [target("AGG", a="15")]
        for raw in (None, sample("AGG,2024-07-03T17:00:00Z,10,10,,,,,"),
                    sample("EWA,2024-07-03T16:59:59Z,10,10,,,,,")):
            self.assertEqual(evaluate(targets, raw)["a"],
                             dict(tickets=1, matched=0, gross="15", covered="0", half_spread_bp=None))
        result = evaluate(targets, sample("AGG,2024-07-03T16:59:59Z,10,10,,,,,"))
        self.assertEqual(result["a"]["half_spread_bp"], "0")

    def test_bad_targets_and_invalid_unused_quote(self):
        item = target("GLD", a="-10")
        for targets in ([item, item], [dict(item, close_utc="2024-07-03T20:00:00Z")],
                        [target("SPY", a="2")], [target("GLD", a="NaN")], [target("GLD", a="0")]):
            with self.assertRaises(ValueError):
                evaluate(targets)
        with self.assertRaises(ValueError):
            evaluate([item], sample("EWA,2024-07-03T15:00:00Z,11,10,,,,,"))
