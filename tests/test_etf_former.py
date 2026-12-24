from copy import deepcopy
from unittest import TestCase

from quantlab.etf_former import screen, summary


class FormerListingsTests(TestCase):
    def setUp(self):
        self.packet = dict(symbols=["AAA"], days=["2023-06-14"], instruments=[
            dict(code="AAA", name="Candidate", venue="NYSE"),
            dict(code="NIB", name="Cocoa", venue="NYSE",
                 hygiene=["Missing final 12 sessions."],
                 reasons=["Insufficient price rows including warm-up (3 of 15)", "Other"])])
        self.directory = {row["code"]:dict(row, identities=1, isin="US06739H3130",
                                           population="delisted") for row in self.packet["instruments"]}

    def test_missing_prices_do_not_establish_exit(self):
        out = summary(self.packet)
        self.assertIsNone(out["former"])
        self.assertIsNone(out["former_eligible"])
        self.assertEqual(out["missing_final"], 1)
        self.assertEqual(out["reasons"], {"Incomplete prices or warm-up":1})

    def test_join_keeps_membership_and_preserves_packet(self):
        before = deepcopy(self.packet)
        out = summary(self.packet, self.directory)
        self.assertEqual((out["eligible"], out["excluded"], out["former"]), (1, 1, 2))
        self.assertEqual(out["former_symbols"], ["AAA"])
        self.assertEqual(out["exit_evidence"]["terms"], ["NIB"])
        self.assertEqual(out["additions"], 0)
        self.assertEqual(before, self.packet)

    def test_exit_screen_respects_publication_and_identity(self):
        self.assertEqual(screen(self.directory, "2023-04-17")["counts"], {})
        self.assertEqual(screen(self.directory, "2023-06-13")["counts"], {"pending":1})
        self.directory["NIB"]["isin"] = "US0000000000"
        self.assertEqual(screen(self.directory, "2023-06-14")["counts"], {"identifier_conflict":1})

    def test_no_partial_or_ambiguous_join(self):
        self.directory["AAA"]["venue"] = "OTHER"
        with self.assertRaises(ValueError):
            summary(self.packet, self.directory)
        self.packet["symbols"].append("AAA")
        with self.assertRaises(ValueError):
            summary(self.packet)
