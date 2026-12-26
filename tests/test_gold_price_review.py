from unittest import TestCase

from quantlab.gold_price_review import compare


class Reconcile(TestCase):
    def setUp(self):
        self.row = dict(prior=100, close=95, adj0=99, adj=95, cash=1.0, gross=-.04)

    def test_different_conventions_are_not_an_execution_release(self):
        x = compare(self.row, ("100","95"), "1.00")
        self.assertTrue(x["fits"])
        self.assertFalse(x["execution_authorized"])
        self.assertAlmostEqual(x["back_gap_bp"], 0)
        self.assertAlmostEqual(x["gross_gap_bp"], 400/99)

    def test_cash_is_not_close_evidence(self):
        self.assertEqual(compare(self.row, None, "1")["result"], "Awaiting raw closes")

    def test_disagreement_does_not_pass(self):
        for pair, cash in [(("101","95"),"1"), (("100","95"),"2")]:
            self.assertEqual(compare(self.row, pair, cash)["result"], "Review conflict")
        self.row["adj"] = 96
        self.assertFalse(compare(self.row, ("100","95"), "1")["fits"])

    def test_wrong_gross_is_rejected(self):
        with self.assertRaises(ValueError):
            compare(dict(self.row,gross=-.05), ("100","95"), "1")

    def test_short_decimal_does_not_hide_a_material_difference(self):
        self.assertEqual(compare(self.row, ("100","95"), "1.04")["result"], "Review conflict")
        self.assertEqual(compare(self.row, None, "1.04")["result"], "Review conflict")

    def test_source_precision_is_preserved(self):
        result = compare(self.row, ("100","95"), "1.000001")
        self.assertEqual(result["cash_check"], "Rounded")
        self.assertNotEqual(result["gross_return"], result["reference_return"])
        self.assertTrue(result["closes_match"])
