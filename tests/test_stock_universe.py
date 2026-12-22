from unittest import TestCase

from quantlab.stock_universe import select


START = "2024-01-01"
FRI, MON, TUE, WED = "2025-01-17", "2025-01-20", "2025-01-21", "2025-01-22"


def listing(sid, ticker, start=START, end=None):
    return dict(security_id=sid, listing_id="L"+sid, ticker=ticker, start=start,
                end=end, known_on=start, source="synthetic")


def event(sid, member=True, effective=START, known=START):
    return dict(security_id=sid, member=member, effective=effective, known=known)


def bar(ticker, day, close=10, volume=10):
    return dict(ticker=ticker, session=day, known=day, close=close, volume=volume)


class PointInTimeTests(TestCase):
    def setUp(self):
        self.master = [listing("S1", "OLD", end=TUE), listing("S1", "NEW", TUE),
                       listing("S2", "OLD", TUE), listing("S3", "OUT")]
        self.membership = [event("S1"), event("S2"), event("S3", False)]
        self.bars = [bar("OLD", FRI, "10.5"), bar("NEW", TUE, "9.5"), bar("OLD", TUE, 10000)]

    def screen(self, threshold=100):
        return select(self.master, self.membership, self.bars, TUE, lookback=2,
                      min_dollar_volume=threshold)

    def test_rename_retains_liquidity_and_reuse_does_not(self):
        result = self.screen()
        self.assertEqual(result["sessions"], [FRI, TUE])
        self.assertEqual(result["eligible"], ["S1"])
        self.assertEqual(result["exclusions"], {"S2":"incomplete_liquidity_window", "S3":"not_member"})
        self.assertEqual(result["mean_dollar_volume"], {"S1":"100.0"})
        self.assertFalse(result["research_authorized"])
        self.assertEqual(self.screen(101)["exclusions"]["S1"], "below_liquidity_threshold")

    def test_reject_consumable_inputs(self):
        for membership,bars in [(iter(self.membership),self.bars),(self.membership,iter(self.bars))]:
            with self.assertRaisesRegex(ValueError,"replayable"):
                select(self.master,membership,bars,TUE,lookback=2)

    def test_future_changes_do_not_affect_decision(self):
        prior = self.screen()
        self.membership.extend([event("S1", False, FRI, WED), event("S2", False, WED, FRI)])
        self.bars.extend([bar("NEW", WED), dict(bar("OLD", FRI, 1), known=WED)])
        self.master.append(listing("S4", "IPO", WED))
        self.assertEqual(self.screen(), prior)

    def test_corrections_available_at_decision_and_order(self):
        self.bars.append(dict(bar("OLD", FRI, 1), known=TUE))
        self.bars.reverse()
        self.assertEqual(self.screen()["eligible"], [])
        self.membership.append(event("S1", False, FRI, TUE))
        self.membership.reverse()
        self.assertEqual(self.screen()["exclusions"]["S1"], "not_member")

    def test_missing_or_ambiguous_evidence_stops_selection(self):
        for mutation in (self.membership[:-1], self.membership+[event("S2", False)],
                         self.membership+[event("UNMAPPED")], self.membership+[event("S1", 1)]):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                select(self.master, mutation, self.bars, TUE, lookback=2)

    def test_reject_bad_dates_prices_and_duplicate_bars(self):
        for extra in (bar("OLD", FRI), bar("OLD", MON), bar("BAD", TUE),
                      dict(bar("NEW", TUE), known=FRI)):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                select(self.master, self.membership, self.bars+[extra], TUE, lookback=2)
        for raw in (True, 0, -1, "NaN", "Infinity", "1e999", None):
            self.bars[0]["close"] = raw
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.screen()
        for day in (MON, "20250121", "2025-01-32"):
            with self.subTest(day=day), self.assertRaises(ValueError):
                select(self.master, self.membership, [], day)
