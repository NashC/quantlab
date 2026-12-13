"""Synthetic source workbooks and deliberately incorrect issuer declarations."""

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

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


def invesco(*, legacy=False, date="01/03/2024", amount="0.36269000000000001", estimated="", duplicate=False,
            date_system="0", name="Primary ICI Report", cusip="46090E103", formula="", heading="Ex-Dividend Date"):
    strings = []
    def row(**cells):
        parts = []
        for col, value in cells.items():
            if col == "J" and "A" in cells:
                parts.append(f'<c r="J5">{formula}<v>{value}</v></c>')
            else:
                strings.append(value)
                parts.append(f'<c r="{col}5" t="s"><v>{len(strings) - 1}</v></c>')
        return "<row>" + "".join(parts) + "</row>"

    if legacy:
        header = row(J="Total") + row(J="Distribution", M="2024") + row(C="Ticker", H="Ex-Dividend", J="Per Share")
    else:
        header = row(C="Ticker Symbol", H=heading, J="Total Distribution Per Share (11+12+13)", M="2024 (Current Year)")
    payment = row(A="Invesco QQQ Trust", B=cusip, C="QQQ", D=estimated, H=date, J=amount)
    out = BytesIO()
    with ZipFile(out, "w") as book:
        book.writestr("xl/workbook.xml", '<book xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
                      f'2006/relationships"><workbookPr date1904="{date_system}"/><sheets>'
                      f'<sheet name="{name}" r:id="rId3"/></sheets></book>')
        book.writestr("xl/_rels/workbook.xml.rels",
                      '<rels><rel Id="rId3" Target="worksheets/sheet2.xml"/></rels>')
        book.writestr("xl/sharedStrings.xml", "<sst>" + "".join(f"<si>{s}</si>" for s in strings) + "</sst>")
        book.writestr("xl/worksheets/sheet2.xml",
                      "<sheet><sheetData>" + header + payment * (1 + duplicate) + "</sheetData></sheet>")
    return out.getvalue()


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

    def check_qqq(self, **settings):
        path = self.folder / "income.xlsx"
        path.write_bytes(invesco(**settings))
        cash = dict(self.cash, file=path.name, sha256=digest(path.read_bytes()),
                    rows=[dict(date="2024-01-03", amount="0.36269")])
        check_workbooks(self.folder, {"QQQ": dict(dividends=cash)})

    def test_invesco_layouts_shared_strings_and_excel_serial(self):
        self.check_qqq()
        self.check_qqq(legacy=True, date="45294")

    def test_reject_wrong_or_unverified_invesco_cash(self):
        for change in [dict(cusip="OTHER"), dict(heading="Payable Date"), dict(duplicate=True),
                       dict(date_system="1"), dict(name="Secondary ICI Report"), dict(estimated="E"),
                       dict(formula="<f>1+1</f>"), dict(date="1/4/2024"), dict(amount="0.362691"),
                       dict(amount="0.36268"), dict(amount="0.362690000000001"),
                       dict(amount="0.3626900000000001"), dict(amount="0.36268999999999999")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check_qqq(**change)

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

    def test_vanguard_components_use_original_precision_and_actual_ex_date(self):
        from quantlab.history_workbooks import VNQ_EXPORT, VNQ_URL

        header = ("\ufeffReal Estate ETF (VNQ)\n\nNote: Microsoft Excel rounds values\n\n"
                  "TYPE,$/SHARE,PAYABLE DATE,RECORD DATE,EX-DIVIDEND DATE\n")
        footer = "\nFor more information about Vanguard funds visit Vanguard.\n"
        income = "Income,$0.123456,01/05/2024,01/04/2024,01/03/2024\n"
        capital = "Return of Capital,$0.010001,01/05/2024,01/04/2024,01/03/2024\n"
        source = self.folder / VNQ_EXPORT
        meta = dict(file=source.name, url=VNQ_URL, first="2024-01-03", through="2024-01-03",
                    rows=[dict(date="2024-01-03", amount="0.133457")])

        def check(text, **updates):
            source.write_text(text)
            item = dict(meta, sha256=digest(source.read_bytes())) | updates
            check_workbooks(self.folder, {"VNQ": {"dividends": item}})

        original = header + income + capital + footer
        check(original)
        renamed = "renamed.csv"
        (self.folder / renamed).write_text(original)
        alias = dict(meta, file=renamed, url="https://investor.vanguard.com/investment-products/etfs/profile/vnq",
                     sha256=digest((self.folder / renamed).read_bytes()))
        check_workbooks(self.folder, {"VNQ": {"dividends": alias}})
        alias["rows"] = [dict(date="2024-01-03", amount="0.13")]
        with self.assertRaisesRegex(ValueError, "Reviewed cash"):
            check_workbooks(self.folder, {"VNQ": {"dividends": alias}})
        for bad in (original.replace("VNQ", "VNQI"), original.replace("Income", "Total"),
                    original.replace("0.123456", "0.12"), header + income + income + footer,
                    header + income + capital.replace("01/05", "01/06") + footer,
                    header + income + capital, original + income):
            with self.subTest(text=bad), self.assertRaises(ValueError):
                check(bad)
        with self.assertRaisesRegex(ValueError, "exceeds observed"):
            check(original, through="2024-01-04")
        with self.assertRaisesRegex(ValueError, "Reviewed cash"):
            check(original, rows=[dict(date="2024-01-03", amount="0.13")])
