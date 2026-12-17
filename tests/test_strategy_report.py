"""Synthetic P19 paths for the offline strategy report and browser suite."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

from quantlab import strategy_report, strategy_walk


def synthetic():
    # SPY doubles just as a new year opens. The allocation from the
    # previous month cannot react to that jump at its own closing fill.
    panel = {}
    for symbol in ("SPY", "BIL"):
        rows = []
        for i, day in enumerate(strategy_walk.sessions()):
            doubled = symbol == "SPY" and day >= "2019-01-02"
            rows.append(dict(date=day, close="200" if doubled else "100", total_index="2" if doubled else "1",
                             cash="0" if i else None, split="1" if i else None,
                             total_return=("1" if doubled and day == "2019-01-02" else "0") if i else None))
        panel[symbol] = rows
    data = strategy_walk.evaluate(panel, strategy_walk.policy("momentum", "d" * 64))
    data["warnings"] = ['</script><img src="https://example.invalid/">']
    return data


class StrategyPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic()

    def test_read_only_page_uses_signed_gaps_and_escapes_warnings(self):
        copy = deepcopy(self.data)
        page = strategy_report.render(copy)
        self.assertEqual(copy, self.data)
        for text in ("−80.08 pp", "SPY momentum", "2019-01-02", "2019-02-01",
                     "default-src 'none'", "script-src 'sha256-", "&lt;/script&gt;", "d" * 64):
            self.assertIn(text, page)
        self.assertNotIn("<img", page)
        self.assertNotIn("SPY volatility targeting", page)

    def test_drawdown_dates_include_unrecovered_and_initial_cash(self):
        page = strategy_report.render(self.data)
        for text in ("Opening cash", "Still below peak", "At least", "Rule trough 2020-02-03",
                     "Passive recovery 2019-01-02"):
            self.assertIn(text, page)
        for field in ("duplicate", "wrong_session"):
            body = deepcopy(self.data)
            if field == "duplicate":
                body["decisions"].append(body["decisions"][-1])
            else:
                body["decisions"][1]["signal_date"] = "2017-01-30"
            with self.assertRaises(ValueError):
                strategy_report.render(body)

    def test_other_policy_has_distinct_labels(self):
        page = strategy_report.render(dict(self.data, rule="volatility"))
        self.assertIn("Annualized volatility", page)
        self.assertIn("10% risk target", page)
        self.assertNotIn("252-session", page)

    def test_inconsistent_inputs_fail(self):
        copy = deepcopy(self.data)
        copy["ledgers"]["benchmark"].pop()
        with self.assertRaises(ValueError):
            strategy_report.render(copy)
        copy = deepcopy(self.data)
        copy["decisions"][0]["signal_date"] = copy["decisions"][0]["fill_date"]
        with self.assertRaises(ValueError):
            strategy_report.render(copy)


if __name__ == "__main__":
    (Path(sys.argv[1]) / "strategy.html").write_text(strategy_report.render(synthetic()))
