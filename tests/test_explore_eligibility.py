import unittest

from quantlab.explore_eligibility import assess


SESSIONS = ["2017-11-29", "2017-11-30", "2017-12-01", "2017-12-04"]


def bar(day):
    return dict(session=day, open_price="100", high="102", low="98", close_price="101",
                adjusted_close="95", volume="1200")


def sample(*, code="FUND", cash=(), splits=()):
    return dict(market="US", code=code, listing=dict(venue="NYSE ARCA", asset_class="ETF",
                                                     currency="USD", isin="US0000000001"),
                screen_status="SCREENED", source_findings=[], exclusions=[], rejected_rows=[],
                prices=[bar(day) for day in SESSIONS], distributions=list(cash), splits=list(splits),
                receipts=[dict(kind=k, source_rows=n, intake_state="STORED")
                          for k, n in (("eod", 4), ("div", len(cash)), ("splits", len(splits)))])


class EligibilityTests(unittest.TestCase):
    def test_incomplete_directory_cannot_establish_identity(self):
        data = sample()
        data["screen_status"] = "REVIEW"
        data["source_findings"] = [dict(severity="REVIEW", reason="directory_pending")]
        report, terms = assess(data, SESSIONS)
        self.assertIn("Incomplete active or delisted listing evidence", report["blockers"])
        self.assertFalse(terms)

    def test_unadjusted_cash_reverse_split_and_opening_cutoff(self):
        data = sample(code="BIL", cash=[dict(ex_date=SESSIONS[0], currency="USD", original_amount="0.1"),
                                       dict(ex_date=SESSIONS[2], currency="USD", original_amount="1E-7",
                                            adjusted_amount="0.0000002")],
                      splits=[dict(ex_date=SESSIONS[1], terms="1.0000/2.0000")])
        report, terms = assess(data, SESSIONS)
        self.assertEqual(report["blockers"], [])
        self.assertEqual(report["action_counts"], dict(distributions=1, splits=1))
        self.assertEqual([(row["cash"], row["split"]) for row in terms],
                         [(None, None), ("0", "0.5"), ("0.0000001", "1"), ("0", "1")])
        self.assertEqual([row["date"] for row in terms], SESSIONS)

    def test_missing_empty_and_truncated_endpoints(self):
        data = sample()
        report, terms = assess(data, SESSIONS)
        self.assertEqual(report["empty_endpoints"], ["div", "splits"])
        self.assertEqual(len(terms), 4)
        for idx in range(3):
            with self.subTest(endpoint=idx):
                data = sample()
                receipt = data["receipts"].pop(idx)
                report, terms = assess(data, SESSIONS)
                self.assertIn(receipt["kind"], report["blockers"][0])
                self.assertNotIn(receipt["kind"], report["empty_endpoints"])
                self.assertEqual(terms, [])
                receipt["source_rows"] += 1
                data["receipts"].append(receipt)
                self.assertEqual(assess(data, SESSIONS)[1], [])

    def test_known_split_needs_exact_direction_after_entry(self):
        for splits in ([], [dict(ex_date=SESSIONS[1], terms="2/1")]):
            data = sample(code="BIL", splits=splits)
            report, terms = assess(data, SESSIONS)
            self.assertEqual(terms, [])
            self.assertEqual(report["unresolved_events"][0]["date"], SESSIONS[1])
            self.assertEqual(len(assess(data, SESSIONS[1:])[1]), 3)

    def test_invalid_and_ambiguous_actions_fail_without_aggregation(self):
        cash = dict(ex_date=SESSIONS[1], currency="USD", original_amount="1")
        split = dict(ex_date=SESSIONS[1], terms="2/1")
        for data in (sample(cash=[cash, cash]), sample(splits=[split, split]),
                     sample(cash=[cash], splits=[split]), sample(cash=[dict(cash, currency="CAD")]),
                     sample(cash=[dict(cash, original_amount="NaN")]), sample(splits=[dict(split, terms="2/0")]),
                     sample(splits=[dict(split, terms="1/1")]), sample(splits=[dict(split, terms="1")]),
                     sample(cash=[dict(cash, ex_date="2017-12-02")]),
                     sample(cash=[dict(cash, ex_date="2017-11-31")])):
            with self.subTest(cash=data["distributions"], splits=data["splits"]):
                report, terms = assess(data, SESSIONS)
                self.assertTrue(report["unresolved_events"])
                self.assertTrue(report["blockers"])
                self.assertEqual(terms, [])

    def test_exclusion_preserves_gap_and_outside_scope_blocks_do_not_spill_over(self):
        data = sample()
        removed = data["prices"].pop(0)
        data["exclusions"] = [dict(original=removed, reason="all_zero_price_bar")]
        data["screen_status"] = "BLOCK"
        data["source_findings"] = [dict(severity="BLOCK", reason="invalid_close_or_volume", occurrences=1)]
        report, terms = assess(data, SESSIONS)
        self.assertEqual(terms, [])
        self.assertEqual(report["missing_sessions"], [SESSIONS[0]])
        self.assertEqual(report["exclusions"], [dict(date=SESSIONS[0], reason="all_zero_price_bar")])
        report, terms = assess(data, SESSIONS[1:])
        self.assertEqual(len(terms), 3)
        self.assertTrue(report["warnings"])
        self.assertEqual(report["exclusions"], [])
        data["source_findings"][0]["reason"] = "ambiguous_identity"
        self.assertEqual(assess(data, SESSIONS[1:])[1], [])

    def test_duplicates_and_weekends_do_not_conceal_missing_trading_sessions(self):
        data = sample()
        data["prices"][0] = bar(SESSIONS[1])
        data["prices"][2] = bar("2017-12-02")
        report, terms = assess(data, SESSIONS)
        self.assertEqual(terms, [])
        self.assertEqual(report["observed_sessions"], 2)
        self.assertEqual(report["missing_sessions"], [SESSIONS[0], SESSIONS[2]])
        self.assertEqual(report["unusable_sessions"], [SESSIONS[1]])
        self.assertEqual(report["duplicate_sessions"], [SESSIONS[1]])
        self.assertEqual(report["extra_sessions"], ["2017-12-02"])

    def test_listing_and_in_scope_quote_requirements(self):
        for key, value in (("venue", "TO"), ("isin", None), ("currency", "CAD"), ("asset_class", "Bond")):
            data = sample()
            data["listing"][key] = value
            self.assertEqual(assess(data, SESSIONS)[1], [])
        for key, value in (("close_price", "0"), ("adjusted_close", "-1"), ("volume", "0"),
                           ("close_price", "NaN"), ("adjusted_close", "Infinity"), ("high", "99")):
            data = sample()
            data["prices"][0][key] = value
            report, terms = assess(data, SESSIONS)
            self.assertEqual(terms, [])
            self.assertIn(SESSIONS[0], report["blockers"][0])
            self.assertEqual(report["unusable_sessions"], [SESSIONS[0]])
            self.assertEqual(report["missing_sessions"], [])
            self.assertEqual(len(assess(data, SESSIONS[1:])[1]), 3)

    def test_equivalent_listing_identifiers_cannot_create_two_sleeves(self):
        from quantlab.explore import inspect_panel
        first, second = sample(code="AAA"), sample(code="BBB")
        second["listing"]["isin"] = " us0000000001 "
        report, panel = inspect_panel(dict(checkpoint={}, histories=[first, second]), SESSIONS)
        self.assertFalse(panel)
        for instrument in report["instruments"].values():
            self.assertIn("Same ISIN", instrument["blockers"][0])
