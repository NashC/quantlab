from decimal import Decimal as D
from unittest import TestCase

from quantlab import studio_cad as cad


class TorontoLedgerTests(TestCase):
    def test_source_checks_never_grant_scoring(self):
        history = cad._fixture()
        result = cad.preflight(history)
        self.assertEqual(result["ledger_status"], "SYNTHETIC_ONLY")
        self.assertEqual(result["studio_qualification"], "BLOCKED")
        self.assertFalse(result["performance_enabled"])
        for change in ("calendar", "cash", "currency", "split"):
            with self.subTest(change=change):
                h = cad._fixture()
                if change == "calendar":
                    h["prices"][1]["session"] = "2025-01-01"
                elif change == "cash":
                    h["distributions"][0]["original_amount"] = "0.27499"
                elif change == "currency":
                    h["listing"]["currency"] = "USD"
                else:
                    h["splits"].append(dict(ex_date="2025-04-01"))
                    h["receipts"][2]["source_rows"] = 1
                self.assertEqual(cad.preflight(h)["ledger_status"], "SOURCE_BLOCKED")

    def test_shifted_session_with_same_count(self):
        from unittest.mock import patch
        history = cad._fixture()
        days = cad.pilot.sessions()
        days[1] = "2025-01-01"
        with patch.object(cad.pilot, "sessions", return_value=days):
            with self.assertRaisesRegex(ValueError,"calendar"):
                cad.preflight(history)

    def test_receivables_and_next_session(self):
        run = cad.rehearse({"2024-12-31":10000, "2025-06-30":10000}, 0)
        rows = run["rows"]
        self.assertEqual(len(rows), 251)
        self.assertEqual(rows[0]["day"], "2025-01-02")
        self.assertEqual(rows[-1]["receivable_cad"], "112.5")
        self.assertEqual([r["day"] for r in rows if r["signal"]], ["2025-01-02", "2025-07-02"])
        self.assertTrue(all(r["value_cad"] == "10000" and r["shares"] == "100"
                            and r["cash_cad"] == "0" for r in rows))

    def test_entitlement_precedes_fill(self):
        opening = cad.rehearse({"2025-02-24":10000}, 0)
        closing = cad.rehearse({"2024-12-31":10000,"2025-02-24":0}, 0)
        self.assertEqual(next(r["accrued_cad"] for r in opening["rows"]
                              if r["day"] == "2025-02-25"), "0")
        end = closing["rows"][-1]
        self.assertEqual((end["receivable_cad"],end["cash_cad"]), ("27.5","9972.5"))

    def test_two_sided_costs_and_partial_sale(self):
        run = cad.rehearse({"2024-12-31":10000,"2025-01-02":5000,"2025-01-03":0}, 100)
        entry, partial, exit_row = run["rows"][:3]
        self.assertEqual(+D(entry["trade_cad"]), D(10000)/D("1.01"))
        self.assertEqual(D(partial["shares"])*100, +D(partial["cash_cad"]))
        self.assertEqual(+D(exit_row["cash_cad"]), D(9900)/D("1.01"))
        self.assertEqual(D(exit_row["cash_cad"])+D(run["costs_cad"]),10000)

    def test_invalid_dates_and_rates(self):
        for targets in ({"2025-07-01":1},{"2025-12-31":1},{"2024-12-31":True},
                        {"2024-12-31":10001},{"2024-12-31":-1}):
            with self.assertRaises(ValueError):
                cad.rehearse(targets)
        for fee in (True,0.5,-1,10000):
            with self.assertRaises(ValueError):
                cad.rehearse({},fee)
