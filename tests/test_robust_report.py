"""Synthetic P20 metrics for the offline report and browser audit."""

from pathlib import Path
import sys
import unittest

from quantlab import robust_report


def synthetic():
    def row(key):
        def scope(a, b):
            control = key in ("passive", "monthly", "matched", "lagged")
            return dict(start=a, through=b, ending_wealth_usd="22000.25" if control else "20111.12",
                        total_return="0.14503" if control else "0.12497",
                        max_drawdown="0.17" if control else "0.12", turnover="3.1",
                        mean_spy_weight="0.700001" if control else "0.70", cost_usd="5.32" if key == "cost" else "3.17")
        return dict(key=key, label=key.title(), description="Signal at the prior month end",
                    summary=scope("2017-01-03", "2025-12-31"),
                    folds=[scope(f"{y}-01-03", f"{y}-12-31") for y in range(2017, 2026)],
                    stress=[scope("2020-02-19", "2020-03-23"), scope("2021-12-31", "2022-12-30")],
                    ledger_sha256=("e" if key == "combined" else "a") * 64)

    rules = {}
    for name in ("momentum", "volatility"):
        rows = [row(k) for k in ("base", "passive", "monthly", "matched", "lagged", "short",
                                  "medium" if name == "momentum" else "long",
                                  "quarterly", "delay", "cost", "combined")]
        rows[-1]["description"] = '</script><img src="https://example.invalid/">'
        rules[name] = dict(rows=rows)
    return dict(source_sha256="b"*64, warnings=["<img>"], rules=rules)


class RobustReportTests(unittest.TestCase):
    def test_decimal_gaps_and_signs(self):
        data = robust_report._prepare(synthetic())
        scope = data["rules"]["momentum"][0]["periods"][0]
        self.assertEqual(scope["total_return"][1]["passive"][0], "−2.01 pp")
        self.assertEqual(scope["max_drawdown"][0], "-12.00%")
        self.assertEqual(scope["max_drawdown"][1]["monthly"][0], "+5.00 pp")
        self.assertEqual(scope["mean_spy_weight"][1]["matched"][0], "−<0.01 pp")
        self.assertEqual(scope["ending_wealth_usd"][1]["lagged"][0], "−$1,889.13")

    def test_original_rule_is_a_reference_in_every_window(self):
        for rows in robust_report._prepare(synthetic())["rules"].values():
            cases = {row["key"]: row["periods"] for row in rows}
            for period in cases["base"]:
                self.assertTrue(all(gaps["base"][1] == 0 for _, gaps in period.values()))
            for period in cases["cost"]:
                self.assertEqual(period["cost_usd"][1]["base"][0], "+$2.15")

    def test_impossible_values(self):
        for key, value in (("turnover", "-0.1"), ("cost_usd", "-0.01"),
                           ("ending_wealth_usd", "0"), ("total_return", "-1")):
            body = synthetic()
            body["rules"]["momentum"]["rows"][0]["stress"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                robust_report.render(body)

    def test_sealed_offline_page(self):
        body = synthetic()
        page = robust_report.render(body)
        self.assertEqual(body, synthetic())
        for text in ("default-src 'none'", "script-src 'sha256-", "&lt;img&gt;", "retrospective diagnostic",
                     "Previously seen history", "2020-02-19", "2022-12-30"):
            self.assertIn(text, page)
        self.assertNotIn("<img", page)

    def test_reject_incomplete_and_misaligned_data(self):
        for problem in ("case", "duplicate", "date", "year", "bad_weight"):
            body = synthetic()
            rows = body["rules"]["volatility"]["rows"]
            if problem == "case":
                rows.pop()
            elif problem == "duplicate":
                rows[-1] = rows[0]
            elif problem == "date":
                rows[2]["stress"][0]["start"] = "2020-02-20"
            elif problem == "year":
                rows[1]["folds"].pop()
            else:
                rows[1]["summary"]["mean_spy_weight"] = "1.1"
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                robust_report.render(body)


if __name__ == "__main__":
    (Path(sys.argv[1]) / "robust.html").write_text(robust_report.render(synthetic()))
