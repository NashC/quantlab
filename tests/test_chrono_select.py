from decimal import Decimal, localcontext
import unittest

from quantlab import chrono_select, history_accounts


class ChronoSelectTests(unittest.TestCase):
    def setUp(self):
        self.days = history_accounts.sessions()
        self.rows = {k: [dict(date=d, net_return="0") for d in self.days]
                     for k in reversed(chrono_select.CANDIDATES)}

    def test_calendar_and_compounding(self):
        self.rows["relative_126"][0]["net_return"] = "-0.01"
        self.rows["relative_126"][1]["net_return"] = "0.1"
        with localcontext(prec=2):
            choices = chrono_select.choose(self.rows)
        self.assertEqual([c["year"] for c in choices], list(range(2011, 2026)))
        self.assertEqual(choices[0]["start"], "2008-01-02")
        self.assertEqual(choices[0]["through"], "2010-12-31")
        self.assertEqual(Decimal(choices[0]["scores"]["relative_126"]), Decimal(".089"))
        self.assertEqual(choices[0]["winner"], "relative_126")
        self.assertEqual(choices[1]["winner"], "relative_105")
        self.assertEqual(choices[-1]["through"], "2024-12-31")

    def test_first_scored_day_never_affects_own_choice(self):
        first = self.days.index("2011-01-03")
        self.rows["relative_126"][first-1]["net_return"] = "0.01"
        before = chrono_select.choose(self.rows)
        self.rows["relative_147"][first]["net_return"] = "1"
        after = chrono_select.choose(self.rows)
        self.assertEqual(before[0], after[0])
        self.assertEqual(after[0]["winner"], "relative_126")
        self.assertEqual(after[1]["winner"], "relative_147")
        self.assertEqual(after[4]["winner"], "relative_105")
        self.rows["relative_105"][-1]["net_return"] = "100"
        self.assertEqual(after, chrono_select.choose(self.rows))

    def test_corrupt_inputs(self):
        rows = self.rows["relative_105"]
        for invalid in ("NaN", "-1", 0):
            rows[0]["net_return"] = invalid
            with self.assertRaises(ValueError):
                chrono_select.choose(self.rows)
        rows[0] = rows[1]
        with self.assertRaisesRegex(ValueError, "calendar"):
            chrono_select.choose(self.rows)
        with self.assertRaisesRegex(ValueError, "three"):
            chrono_select.choose({})
