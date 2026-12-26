from unittest import TestCase

from quantlab.gold_window_gaps import window_gaps


class WindowGaps(TestCase):
    def setUp(self):
        self.data = {"funds": {"SPY": 3}, "quarters": [
            {"days": ["2020-01-02"], "picks": {"rank": [[1, "A"]]},
             "tape": {1: [0, None], 3: [0, 0]}},
            {"days": ["2020-04-01"], "picks": {"rank": [[2, "B"]]},
             "tape": {2: [0], 3: [0]}},
        ]}

    def test_sale_only_required_for_continuing_accounts(self):
        result, = window_gaps(self.data, 1)
        self.assertEqual((result["ready"], result["total"]), (2, 3))
        self.assertEqual(result["isolated"], [["2020-04-01", "A", 1, 1]])

    def test_multiple_missing_marks_are_not_isolated(self):
        self.data["quarters"][0]["tape"][3][1] = None
        self.data["quarters"][1]["tape"][3][0] = None
        result, = window_gaps(self.data, 1)
        self.assertEqual(result["ready"], 1)
        self.assertEqual(result["isolated"], [["2020-04-01", "SPY", 3, 1]])

    def test_bad_observations_cannot_look_ready(self):
        for value in (float("nan"), -1, True):
            self.data["quarters"][0]["tape"][1][0] = value
            with self.assertRaises(ValueError):
                window_gaps(self.data, 1)

    def test_disagreeing_boundary(self):
        self.data["quarters"][0]["tape"][3][1] = None
        with self.assertRaises(ValueError):
            window_gaps(self.data, 1)
