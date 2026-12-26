import unittest

from quantlab.gold_distribution_paths import classify, level


class DistributionPaths(unittest.TestCase):
    def test_receipts(self):
        def status(raw):
            return classify(raw, "USD", "1.0000000000000002", True, "matched")
        self.assertEqual(status(None), "missing receipt")
        self.assertEqual(status(("USD", "1")), "issuer")
        self.assertEqual(status(("EUR", "1")), "receipt conflict")
        self.assertEqual(status(("USD", "1.00001")), "receipt conflict")

    def test_conflicts_cannot_be_overridden_by_archive(self):
        for route in ("date review", "withdrawn", "amount review", "unknown"):
            self.assertEqual(classify(("USD","1"), "USD", "1", True, route), "issuer review")
        self.assertEqual(classify(("USD","1"), "USD", "1", False, "matched"), "missing sensitivity")

    def test_all_marks_required(self):
        self.assertEqual(level(["issuer","archive"]), "archive")
        self.assertEqual(level(["issuer","issuer"]), "issuer")
        for bad in ("missing receipt", "other", "issuer review", "missing sensitivity"):
            self.assertEqual(level(["issuer",bad]), "blocked")
        self.assertEqual(level([]), "blocked")

    def test_invalid_amounts_and_empty_paths(self):
        for value in ("NaN", "Infinity", "0", "-1"):
            self.assertEqual(classify(("USD",value), "USD", value, True, "matched"),
                             "receipt conflict")
        self.assertEqual(level(iter([])), "blocked")
