"""Exercise the offline P18 renderer with synthetic checks, contributions and run IDs."""

from copy import deepcopy
import unittest

from quantlab import explore_report, explore_studies


def readiness():
    plans = explore_studies.plans()
    studies = {key: dict(state="READY", common_sessions=250, expected_sessions=250, warnings=[], blockers=[],
                         bundle_sha256="d" * 64) for key in plans}
    studies["nasdaq"].update(state="BLOCKED", common_sessions=249, blockers=["QQQ <missing>"],
                             bundle_sha256=None)
    studies["gold-2025"]["warnings"] = ["<script>alert(1)</script>"]
    return dict(schema=1, research_authorized=False, checked_utc="2026-12-16T11:00:00Z",
                checkpoint=dict(vintage="test", responses=12000), database_state="behind",
                projection_lag_receipts=39, plans=plans, studies=studies,
                changes={"gold": "New & checked"}, results={})


def result():
    summary = dict(benchmark=dict(ending_wealth_usd="10000", cagr="0", max_drawdown="0.3", cost_usd="11"),
                   portfolio=dict(ending_wealth_usd="12000", cagr="0.0184", max_drawdown="0.25", cost_usd="10"))
    event = dict(peak="initial_cash", trough="2020-03-20", recovery=None, days_from_trough=2000, loss=".25",
                 benchmark=dict(net_return="-.3", sleeves=dict(SPY="-.299", GLD="0"), costs="-.001"),
                 portfolio=dict(net_return="-.25", sleeves=dict(SPY="-.299", GLD=".05"), costs="-.001"),
                 difference=dict(net_return=".05", sleeves=dict(SPY="0", GLD=".05"), costs="0"))
    summary["portfolio"]["rolling"] = dict(
        windows=200, wins=150, win_rate=".75", median_excess_return=".015",
        worst_return="-.22", benchmark_same_window="-.18", worst_start="2019-04-02",
        worst_end="2020-04-01", worst_excess_start="2020-05-04", worst_excess_end="2021-05-04",
        benchmark_at_worst_excess="-.08", portfolio_at_worst_excess="-.1375")
    summary["benchmark"]["rolling"] = dict(worst_return="-.25")
    return dict(id="e" * 64, summary=summary,
                episodes=dict(portfolio=event, benchmark=event | dict(loss=".3", recovery="2020-10-06",
                                                                      days_from_trough=200)))


class OfflineReportTests(unittest.TestCase):
    def test_readiness_has_six_checks_in_study_order_without_scores(self):
        body = readiness()
        body["plans"] = dict(reversed(list(body["plans"].items())))
        page = explore_report.render(body)
        self.assertIn("2 of 3 full periods ready", page)
        self.assertIn("12,000 responses", page)
        self.assertIn("Projection lag 39 receipts", page)
        self.assertNotIn("249 of 250 common sessions", page)
        self.assertIn("250 of 250 common sessions", page)
        self.assertIn("New &amp; checked", page)
        self.assertIn("No complete pin", page)
        self.assertEqual(page.count("2025 check</b>"), 3)
        titles = [page.index(body["plans"][k]["name"]) for k in ("gold", "nasdaq", "international")]
        self.assertEqual(titles, sorted(titles))
        self.assertNotIn("CAGR", page)
        self.assertNotIn("<table", page)

    def test_text_is_escaped_and_no_active_content_is_loaded(self):
        body = readiness()
        body["plans"]["gold"]["name"] = '</style><img src="//example.invalid">'
        body["results"]["gold"] = result() | dict(id="<iframe>")
        page = explore_report.render(body)
        self.assertIn("default-src 'none'", page)
        self.assertIn("QQQ &lt;missing&gt;", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&lt;iframe&gt;", page)
        self.assertNotRegex(page, r"<(?:script|iframe|img|link)\b")

    def test_matched_signs_recovery_and_contributions(self):
        body = readiness()
        body["results"]["gold"] = result()
        before = deepcopy(body)
        page = explore_report.render(body)
        self.assertEqual(body, before)
        for text in ("10% GLD", "+$2,000.00", "+1.84 pp", "−$1.00", "Initial cash",
                     "-30.00%</td><td>-25.00%</td><td>+5.00 pp", "GLD accounted", "−0.10 pp",
                     "Still below the peak", "Recovered on 2020-10-06", "e" * 64):
            self.assertIn(text, page)
        body["results"]["gold"]["episodes"]["portfolio"] = None
        self.assertIn("No drawdown", explore_report.render(body))

    def test_protected_or_blocked_windows_cannot_show_results(self):
        for key in ("nasdaq", "gold-2025"):
            body = readiness()
            body["results"][key] = result()
            with self.subTest(key=key), self.assertRaises(ValueError):
                explore_report.render(body)

    def test_rolling_drawdown_tradeoff_uses_same_dates_and_correct_sign(self):
        body = readiness()
        score = result()
        body["results"]["gold"] = score
        page = explore_report.render(body)
        for text in ("Growth and downside", "150 of 200", "Windows overlap", "2019-04-02",
                     "-18.00%</td><td>-22.00%</td><td>−4.00 pp", "−5.75 pp", "2021-05-04", "+1.50 pp"):
            self.assertIn(text, page)

    def test_incomplete_or_blocked_checks_never_display_ready(self):
        for change in (dict(common_sessions=249), dict(bundle_sha256=None), dict(blockers=["gap"]),
                       dict(research_authorized=True)):
            body = readiness()
            body["studies"]["gold-2025"].update(change)
            with self.assertRaises(ValueError):
                explore_report.render(body)
        body = readiness()
        body["temporary_export"] = True
        body["results"]["gold"] = result()
        with self.assertRaises(ValueError):
            explore_report.render(body)

if __name__ == "__main__":
    from pathlib import Path
    import sys

    output = Path(sys.argv[1])
    body = readiness()
    body["maintenance"] = dict(collection="provider_stop", issues=["collection_stopped"],
                               verification="verified", finished=body["checked_utc"])
    (output / "readiness.html").write_text(explore_report.render(body))
    body["results"]["gold"] = result()
    (output / "studies.html").write_text(explore_report.render(body))
