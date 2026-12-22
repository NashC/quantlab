from unittest import TestCase

from quantlab.stock_master import index, resolve


FIRST, CHANGE, LATER = "2020-01-02", "2020-01-03", "2020-01-06"


def record(**overrides):
    return dict(dict(security_id="S1", listing_id="L1", ticker="OLD", start=FIRST,
                     end=None, known_on=FIRST, source="fixture-1"), **overrides)


class StockMasterTests(TestCase):
    def test_rename_and_reused_ticker_preserve_distinct_holdings(self):
        history = [record(), record(end=CHANGE, known_on=CHANGE, source="rename"),
                   record(ticker="NEW", start=CHANGE, known_on=CHANGE),
                   record(ticker="OLD", security_id="S2", listing_id="L2",
                          start=LATER, known_on=CHANGE)]
        for rows in (history, history[::-1]):
            self.assertEqual(resolve(rows, "OLD", FIRST, FIRST), "S1")
            self.assertEqual(resolve(rows, "OLD", FIRST, LATER), "S1")
            self.assertEqual(index(rows, CHANGE, CHANGE), {"NEW": "S1"})
            self.assertEqual(index(rows, LATER, LATER), {"NEW": "S1", "OLD": "S2"})
            with self.assertRaisesRegex(ValueError, "Unknown"):
                resolve(rows, "OLD", CHANGE, LATER)

    def test_visible_intervals_match_individual_queries(self):
        from quantlab.stock_master import indexes
        rows=[record(end=CHANGE), record(start=CHANGE, ticker="NEW",known_on=CHANGE)]
        dates=[LATER, FIRST, CHANGE]
        maps=indexes(rows,dates,LATER)
        self.assertEqual(maps,{day:index(rows,day,LATER) for day in dates})
        self.assertEqual(maps[FIRST],{"OLD":"S1"})
        with self.assertRaises(ValueError):
            indexes(rows,dates,CHANGE)

    def test_late_evidence_never_changes_original_decision(self):
        rows = [record(), record(end=CHANGE, known_on=LATER)]
        self.assertEqual(index(rows, CHANGE, CHANGE), {"OLD": "S1"})
        self.assertEqual(index(rows, CHANGE, LATER), {})
        self.assertEqual(index([record(known_on=CHANGE)], FIRST, FIRST), {})
        with self.assertRaisesRegex(ValueError, "future"):
            index(rows, CHANGE, FIRST)

    def test_overlaps_and_identifier_reuse_block(self):
        for other in [record(security_id="S2", listing_id="L2"),
                      record(listing_id="L2"), record(ticker="NEW"),
                      record(start=CHANGE)]:
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, "Ambiguous"):
                index([record(), other], CHANGE, CHANGE)
        with self.assertRaisesRegex(ValueError, "multiple securities"):
            index([record(end=CHANGE), record(security_id="S2", start=CHANGE)], CHANGE, CHANGE)

    def test_corroboration_and_conflicting_end_dates(self):
        rows = [record(), record(source="fixture-2")]
        self.assertEqual(index(rows, FIRST, FIRST), {"OLD": "S1"})
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            index([record(end=CHANGE), record(end=LATER)], FIRST, FIRST)
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            index(rows + [record(end=CHANGE), record(end=CHANGE, known_on=LATER)], LATER, LATER)

    def test_invalid_input_blocks(self):
        for changes in [dict(source=" "), dict(start="2020-02-30"), dict(start="20200101"),
                        dict(end=FIRST), dict(known_on=None), dict(ticker="old"),
                        dict(listing_id=""), dict(security_id=False), dict(extra="x")]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                index([record(**changes)], FIRST, FIRST)
        with self.assertRaises(ValueError):
            resolve([], "OLD", FIRST, FIRST)
        self.assertEqual(resolve([record(ticker="BRK.B")], "BRK.B", FIRST, FIRST), "S1")
