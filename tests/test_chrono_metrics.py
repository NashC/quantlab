from datetime import date
from decimal import Decimal as D, localcontext
import unittest

from quantlab import chrono_metrics, history_accounts


class ChronoMetricsTests(unittest.TestCase):
    def setUp(self):
        self.days = history_accounts.sessions()
        self.rows = []
        wealth = D(10000)
        for day in self.days:
            change = D({"2010-12-31": "1", "2011-01-03": "-.5", "2014-01-02": "-.1",
                        "2025-12-31": "1"}.get(day, "0"))
            wealth *= 1 + change
            self.rows.append(dict(date=day, wealth_usd=str(wealth), net_return=str(change),
                                  turnover="2" if change else "0"))

    def test_continuity_local_peaks_and_annualization(self):
        with localcontext(prec=4):
            report = chrono_metrics.evaluate(self.rows)
        self.assertEqual(list(report), ["2011–2025", "2011–2013", "2014–2016", "2017–2019",
                                        "2020–2022", "2023–2025"])
        full = report["2011–2025"]
        self.assertEqual(D(full["total_return"]), D("-.1"))
        self.assertEqual(D(full["max_drawdown"]), D(".55"))
        self.assertEqual(D(full["turnover"]), 6)
        self.assertEqual(D(report["2014–2016"]["max_drawdown"]), D(".1"))
        self.assertEqual(D(report["2017–2019"]["max_drawdown"]), 0)
        self.assertEqual(D(report["2023–2025"]["total_return"]), 1)
        elapsed = (date(2013, 12, 31) - date(2010, 12, 31)).days
        self.assertAlmostEqual(float(report["2011–2013"]["cagr"]), .5**(365.25/elapsed)-1, places=14)

    def test_bad_links_dates_and_turnover(self):
        for field, value in (("net_return", "0"), ("date", "2025-12-30"), ("turnover", "-1")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                chrono_metrics.evaluate(self.rows[:-1] + [dict(self.rows[-1], **{field:value})])
        with self.assertRaises(ValueError):
            chrono_metrics.evaluate(self.rows[1:])
