from datetime import date, timedelta
from unittest import TestCase

from quantlab.calendar import xnys
from quantlab.stock_notices import NOTICES


class StockNoticesTests(TestCase):
    def test_every_quarter_including_holiday_and_missing_release(self):
        calendar = xnys(date(2023, 1, 1), date(2025, 12, 31))
        expected = []
        for year in range(2023, 2026):
            for month in (3, 6, 9, 12):
                fifteenth = date(year, month, 15)
                friday = fifteenth + timedelta(days=(4 - fifteenth.weekday()) % 7)
                expected.append(calendar.next_session(friday).date().isoformat())
        self.assertEqual(list(NOTICES), expected)
        self.assertEqual(NOTICES["2023-06-20"]["added"], ["PANW"])
        self.assertEqual([d for d, v in NOTICES.items() if not v["verified"]], ["2025-06-23"])
        self.assertEqual(NOTICES["2025-06-23"],
                         dict(announced=None, source=None, added=[], removed=[], verified=False))

    def test_primary_notices_precede_effective_sessions(self):
        for effective, row in NOTICES.items():
            if not row["verified"]:
                continue
            with self.subTest(effective=effective):
                announcement = date.fromisoformat(row["announced"])
                self.assertLess(announcement, date.fromisoformat(effective))
                self.assertEqual(row["announced"][:7], effective[:7])
                self.assertTrue(row["source"].startswith(
                    "https://press.spglobal.com/" + row["announced"] + "-"
                ))
                self.assertEqual(len(row["added"]), len(row["removed"]))
                symbols = row["added"] + row["removed"]
                self.assertEqual(len(symbols), len(set(symbols)))

    def test_sp500_rows_only_in_notice_order(self):
        self.assertEqual([len(v["added"]) for v in NOTICES.values()],
                         [1, 1, 2, 3, 2, 3, 3, 2, 4, 0, 3, 3])
        self.assertEqual([s for v in NOTICES.values() for s in v["added"]],
                         ("FICO PANW BX ABNB UBER JBL BLDR SMCI DECK KKR CRWD GDDY PLTR DELL "
                          "ERIE APO WDAY DASH TKO WSM EXE APP HOOD EME CRH CVNA FIX").split())
        self.assertEqual([s for v in NOTICES.values() for s in v["removed"]],
                         ("LUMN DISH LNC NWL SEE ALK SEDG WHR ZION RHI CMA ILMN AAL ETSY BIO "
                          "QRVO AMTM BWA TFX CE FMC MKTX CZR ENPH LKQ SOLS MHK").split())
