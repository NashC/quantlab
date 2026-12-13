"""Synthetic source workbooks and deliberately incorrect issuer declarations."""

import tempfile
import unittest
from pathlib import Path

from quantlab.codec import digest
from quantlab.history_workbooks import check_workbooks
from test_history import issuer


def sheet(name, rows):
    def render(row):
        cells = "".join(f"<ss:Cell><ss:Data>{value}</ss:Data></ss:Cell>" for value in row)
        return f"<ss:Row>{cells}</ss:Row>"

    return (f'<ss:Worksheet ss:Name="{name}"><ss:Table>' + "".join(map(render, rows))
            + "</ss:Table></ss:Worksheet>")


def workbook():
    return (sheet("Holdings", [["01/04/2024"], ["iShares MSCI Emerging Markets ETF"]])
            + sheet("Historical", [
                ["As Of", "NAV per Share", "Ex-Dividends", "Shares Outstanding"],
                ["Jan 04, 2024", "20", "--", "500"],
                ["Jan 03, 2024", "19", "0.1", "500"],
                ["Jan 02, 2024", "19", "--", "500"],
            ])
            + sheet("Distributions", [
                ["Record Date", "Ex-Date", "Payable Date", "Total Distribution", "Income",
                 "ST Cap Gains", "LT Cap Gains", "Return of Capital"],
                ["Jan 03, 2024", "Jan 03, 2024", "Jan 05, 2024", "0.1000", "0.09", "0", "0", "0.01"],
            ]))


class WorkbookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "EEM.xls"
        self.cash = dict(file=self.source.name, first="2024-01-02", through="2024-01-04",
                         rows=[dict(date="2024-01-03", amount="0.30")])
        self.entries = dict(dividends=self.cash, splits=dict(rows=[dict(date="2024-01-04", ratio="3")]))

    def check(self, text):
        self.source.write_text(text)
        self.cash["sha256"] = digest(self.source.read_bytes())
        check_workbooks(self.folder, {"EEM": self.entries})

    def test_issuer_totals_match_only_after_exact_share_conversion(self):
        self.check(workbook())
        self.entries["splits"]["rows"][0]["date"] = "2024-01-03"
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.check(workbook())
        self.cash["rows"][0]["amount"] = "0.1"
        self.check(workbook())

    def test_reject_transcribed_omission_or_wrong_amount_even_with_valid_hash(self):
        for rows in ([], [dict(date="2024-01-03", amount="0.30000000000000001")]):
            self.cash["rows"] = rows
            with self.assertRaisesRegex(ValueError, "does not match"):
                self.check(workbook())

    def test_check_daily_coverage_identity_and_both_cash_columns(self):
        for old, new in (("Emerging Markets", "Other Fund"), ("0.1000", "0.2"),
                         ("Jan 02, 2024", "Jan 01, 2024"), ("Jan 02, 2024", "Jan 03, 2024"),
                         ("Ex-Date", "Pay-Date"), ("Total Distribution", "Income"),
                         ("<ss:Table>", "<ss:Table/><ss:Table>")):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                self.check(workbook().replace(old, new))

    def test_state_street_includes_capital_gains_and_verifies_ticker_and_original(self):
        folder = issuer(self.folder / "state")
        path = folder / "distributions.xlsx"
        self.cash.update(file=path.name, sha256=digest(path.read_bytes()),
                         rows=[dict(date="2024-01-03", amount="0.75")])
        check_workbooks(folder, {"BIL": {"dividends": self.cash}})
        with self.assertRaisesRegex(ValueError, "No State Street"):
            check_workbooks(folder, {"SPY": {"dividends": self.cash}})
        self.cash["through"] = "2024-06-03"
        with self.assertRaisesRegex(ValueError, "No State Street"):
            check_workbooks(folder, {"BIL": {"dividends": self.cash}})
        self.cash["through"] = "2024-01-04"
        self.cash["rows"][0]["amount"] = "0.5"
        with self.assertRaisesRegex(ValueError, "does not match"):
            check_workbooks(folder, {"BIL": {"dividends": self.cash}})
        path.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "changed"):
            check_workbooks(folder, {"BIL": {"dividends": self.cash}})
