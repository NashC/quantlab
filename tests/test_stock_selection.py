from decimal import Decimal, localcontext
from unittest import TestCase

from quantlab.stock_selection import select


def series(*values):
    return list(map(Decimal, values))


class SelectionTests(TestCase):
    def test_exact_trailing_window_threshold_and_alphabetical_ties(self):
        # B and A have identical 20% growth despite different starting wealth.
        paths = {"B": series(1, 20, 17, 24), "A": series(1000, 10, 13, 12),
                 "C": series(1, 10, 9, 15), "D": series(1, 10, 10, 11)}
        dollars = {k: series(1, 1, 1, 19) for k in paths}
        dollars["C"] = series(1, 1000, 9, 10)
        options = dict(lookback=2, min_dollar_volume=10)
        self.assertEqual(select(paths, dollars, top=2, **options), ["A", "B"])
        self.assertEqual(select(paths, dollars, top=4, **options), ["A", "B", "D"])
        self.assertEqual(select(paths, dollars, top=1, lookback=2, min_dollar_volume=0), ["C"])
        self.assertEqual(select(paths, dollars, top=2, lookback=2, min_dollar_volume=11), [])

    def test_one_interval_and_strict_order_even_at_low_precision(self):
        paths = {"A": series(2, 1), "B": series(2, "1.000000001"), "C": series(1, 9)}
        dollars = {k: series(1, 2) for k in paths}
        dollars["C"] = series(2, "1.99999999999")
        with localcontext() as ctx:
            ctx.prec = 2
            self.assertEqual(select(paths, dollars, top=3, lookback=1,
                                    min_dollar_volume=Decimal(2)), ["B", "A"])

    def test_reject_incomplete_and_misaligned_panels(self):
        base, long = series(1, 2, 3), series(1, 2, 3, 4)
        for paths, dollars in [
            ({}, {}), ({"A": base}, {"B": base}), ({"A": base}, {"A": base, "B": base}),
            ({"A": base[:2]}, {"A": base[:2]}), ({"A": long}, {"A": base}),
            ({"A": base, "B": long}, {"A": base, "B": long}),
            ({"": base}, {"": base}), ({"A": None}, {"A": base}),
        ]:
            with self.subTest(paths=paths, dollars=dollars), self.assertRaises(ValueError):
                select(paths, dollars, top=1, lookback=2, min_dollar_volume=0)

    def test_invalid_data_cannot_hide_behind_liquidity_screen(self):
        for value in (None, True, 1, 1.0, "1", *series(0, -1, "Infinity", "NaN", "sNaN")):
            for side in (0, 1):
                panels = [{"A": series(1, 1, 1), "B": series(10, 10, 10)} for _ in range(2)]
                panels[side]["A"][1] = value
                with self.subTest(value=value, side=side), self.assertRaises(ValueError):
                    select(*panels, top=1, lookback=2, min_dollar_volume=10)

    def test_invalid_settings(self):
        panel = {"X": series(1, 2, 3)}
        cases = {"top": (0, -1, True, 1.5), "lookback": (0, -1, False, 1.5),
                 "min_dollar_volume": (-1, True, "1", Decimal("NaN"), Decimal("Infinity"))}
        for name, values in cases.items():
            for value in values:
                settings = dict(lookback=1, top=1, min_dollar_volume=0)
                settings[name] = value
                with self.subTest(settings=settings), self.assertRaises(ValueError):
                    select(panel, panel, **settings)
