"""Independent checks use invented cash records, split terms and prices only."""

import tempfile
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path

from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history_coverage import STARTS
from quantlab.history_events import verify_events

FIRST = "2024-01-02"
EX = "2024-01-03"
END = "2024-01-04"
RECEIVED = "2024-01-04T23:00:00Z"
ISSUERS = dict(SPY="ssga", BIL="ssga", GLD="spdrgoldshares", QQQ="invesco", IWM="ishares",
               EFA="ishares", EEM="blackrock", IEF="ishares", TLT="ishares", VNQ="vanguard")


def bar(day, price, adjusted):
    return dict(date=day, open=price, high=price, low=price, close=price, volume="100", adjusted_close=adjusted)


def panel():
    # One old share worth $200 becomes two $99 shares plus $1 per *new* share.
    return dict(actions="missing", dividends=[], splits=[],
                bars=[bar(FIRST, "200", "99"), bar(EX, "99", "99"), bar(END, "100", "100")])


class EventTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.record = self.folder / "evidence.json"
        self.panels = {symbol: panel() for symbol in ISSUERS}
        self.manifest = dict(provider="Marilux", through=END)
        self.entries = {}
        for symbol, host in ISSUERS.items():
            self.entries[symbol] = {}
            for kind, basis, row in (
                ("dividends", "ex_date_usd_per_new_share", dict(date=EX, amount="1")),
                ("splits", "new_per_old", dict(date=EX, ratio="2")),
            ):
                name = f"{symbol}-{kind}.csv"
                data = json_bytes(row)
                (self.folder / name).write_bytes(data)
                self.entries[symbol][kind] = dict(
                    first=FIRST, through=END, received=RECEIVED, basis=basis, file=name,
                    url=f"https://funds.{host}.com/{name}", sha256=digest(data), rows=[row])
        self.gld = self.entries["GLD"]
        self.gld["dividends"]["rows"] = []
        self.gld["splits"]["rows"] = []
        self.panels["GLD"]["bars"][0] = bar(FIRST, "99", "99")

    def check(self, *, issuer=True, missing=False):
        if issuer:
            self.record.write_bytes(json_bytes(dict(schema=1, funds=self.entries)))
        return verify_events(self.manifest, self.panels, None if missing else self.folder,
                             start=date.fromisoformat(FIRST), through=date.fromisoformat(END))

    def test_all_ten_explicit_empty_ledgers_and_combined_cash_split(self):
        original = deepcopy(self.panels)
        result = self.check()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["source"], "issuer")
        self.assertEqual(result["evidence_sha256"], digest(self.record.read_bytes()))
        self.assertEqual(result["funds"].keys(), STARTS.keys())
        for symbol, fund in result["funds"].items():
            self.assertEqual(fund["returns_checked"], 2)
            self.assertEqual(fund["split_ratios"], {} if symbol == "GLD" else {EX: "2"})
            self.assertEqual(fund["dividends"], int(symbol != "GLD"))
        self.assertEqual(original, self.panels)
        self.assertEqual(result, self.check())

    def test_renaming_a_linked_workbook_cannot_bypass_automatic_verification(self):
        for ticker, suffix in (("QQQ", ".xlsx"), ("SPY", ".xlsx"), ("TLT", ".xls")):
            cash = self.entries[ticker]["dividends"]
            old = cash["url"]
            cash["url"] = old + suffix
            with self.subTest(ticker=ticker), self.assertRaisesRegex(ValueError, "extension"):
                self.check()
            cash["url"] = old

    def test_cash_periods_are_contiguous_and_bind_all_originals(self):
        cash = self.entries["QQQ"]["dividends"]
        earlier = dict(cash, through=EX)
        path = self.folder / "later.csv"
        path.write_bytes(b"second issuer report")
        later = dict(cash, first=END, rows=[dict(date=END, amount="2")],
                     file=path.name, sha256=digest(path.read_bytes()), url="https://invesco.com/later")
        self.entries["QQQ"]["dividends"] = {"periods": [earlier, later]}
        result = self.check()["funds"]["QQQ"]["evidence"]["dividends"]
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["document_sha256"], [cash["sha256"], later["sha256"]])
        for bad in ([later, earlier], [earlier, dict(later, first=EX)],
                    [dict(earlier, first=FIRST, through=FIRST, rows=[dict(date=FIRST, amount="2")]), later],
                    [earlier, dict(later, rows=[])], [earlier, dict(later, rows=cash["rows"])], []):
            self.entries["QQQ"]["dividends"] = {"periods": bad}
            with self.assertRaises(ValueError):
                self.check()
        self.entries["QQQ"]["dividends"] = {"periods": [earlier, later]}
        self.manifest["sources"] = [{"files": {"raw.csv": later["sha256"]}}]
        with self.assertRaisesRegex(ValueError, "price provider"):
            self.check()
        path.write_bytes(b"revision")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check()

    def test_schedule_requires_distinct_issuer_dates_and_cannot_authorize_cash(self):
        cash = self.entries["VNQ"]["dividends"]
        schedule = self.folder / "dates.pdf"
        schedule.write_bytes(b"scheduled ex date")
        extra = dict(file=schedule.name, received=RECEIVED, url="https://vanguard.com/calendar",
                     sha256=digest(schedule.read_bytes()), ex_dates=[EX])
        self.entries["VNQ"]["dividends"] = {"periods": [dict(cash, schedule=extra)]}
        result = self.check()["funds"]["VNQ"]
        self.assertEqual(result["status"], "REVIEW")
        self.assertIn("Confirm scheduled ex-dates against actual distributions", result["issues"])
        # The scheduled date itself is only the opening balance in this narrower study.
        scoped = verify_events(self.manifest, self.panels, self.folder, symbols=["VNQ"],
                               start=date.fromisoformat(EX), through=date.fromisoformat(END))
        self.assertEqual(scoped["status"], "PASS")
        self.assertEqual(scoped["funds"]["VNQ"]["returns_checked"], 1)
        for change in [dict(ex_dates=[END]), dict(url="https://invesco.com/calendar"),
                       dict(file=cash["file"], sha256=cash["sha256"]), dict(received="1990-01-01T00:00:00Z")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.entries["VNQ"]["dividends"] = {"periods": [dict(cash, schedule=extra | change)]}
                self.check()
        self.entries["VNQ"]["dividends"] = {"periods": [dict(cash, schedule=extra)]}
        schedule.write_bytes(b"changed dates")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.check()

    def test_renamed_vanguard_cash_export_cannot_supply_split_evidence(self):
        original = b"Real Estate ETF (VNQ)\n"
        (self.folder / "renamed.data").write_bytes(original)
        self.entries["VNQ"]["splits"].update(file="renamed.data", sha256=digest(original))
        with self.assertRaisesRegex(ValueError, "only dividend evidence"):
            self.check()

    def test_absence_partial_window_and_missing_prices_never_mean_zero_events(self):
        self.assertEqual(self.check(missing=True)["status"], "UNVERIFIED")
        del self.entries["EFA"]
        del self.gld["splits"]
        self.entries["EEM"]["dividends"]["through"] = EX
        del self.panels["VNQ"]
        result = self.check()
        self.assertEqual(result["status"], "UNVERIFIED")
        for symbol in ("GLD", "EEM", "EFA", "VNQ"):
            fund = result["funds"][symbol]
            self.assertEqual(fund["status"], "UNVERIFIED")
            self.assertTrue(fund["issues"])
            self.assertEqual(fund["returns_checked"], 0)

    def test_partial_action_coverage_only_compares_overlap_and_split_evidence_stands_alone(self):
        self.entries["BIL"]["dividends"]["through"] = EX
        self.panels["BIL"].update(actions="EODHD reported", splits=[dict(date=EX, ratio="2")],
                                  dividends=[dict(date=END, amount="1")])
        result = self.check()["funds"]["BIL"]
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["flags"], [
            dict(date=EX, reason="dividend_mismatch", reported=None, independent="1")])
        self.assertTrue(result["splits_verified"])
        self.assertEqual(result["returns_checked"], 0)
        self.entries["BIL"]["splits"]["through"] = EX
        self.assertFalse(self.check()["funds"]["BIL"]["splits_verified"])

    def test_exchange_notice_can_only_attest_one_split_date(self):
        split = self.entries["EEM"]["splits"]
        split["url"] = "https://www.nasdaqtrader.com/notice.pdf"
        with self.assertRaisesRegex(ValueError, "announced split date"):
            self.check()
        split.update(first=EX, through=EX)
        fund = self.check()["funds"]["EEM"]
        self.assertFalse(fund["splits_verified"])
        self.assertEqual(fund["status"], "UNVERIFIED")
        self.entries["EEM"]["dividends"].update(url=split["url"], first=EX, through=EX)
        with self.assertRaisesRegex(ValueError, "issuer URL"):
            self.check()

    def test_provider_document_cannot_be_relabeled_as_issuer_evidence(self):
        sha = self.entries["SPY"]["dividends"]["sha256"]
        self.manifest["sources"] = [dict(files={"adjusted.zip": sha})]
        with self.assertRaisesRegex(ValueError, "reuses"):
            self.check()

    def test_compare_union_of_native_and_independent_dates_at_exact_precision(self):
        self.manifest["provider"] = "EODHD"
        self.panels["BIL"].update(actions="EODHD reported", dividends=[
            dict(date=EX, amount="1.00000000000000001"), dict(date=END, amount=".5")])
        fund = self.check()["funds"]["BIL"]
        self.assertEqual(fund["status"], "REVIEW")
        self.assertFalse(fund["splits_verified"])
        self.assertEqual(fund["flags"], [
            dict(date=EX, reason="dividend_mismatch", reported="1.00000000000000001", independent="1"),
            dict(date=EX, reason="split_mismatch", reported=None, independent="2"),
            dict(date=END, reason="dividend_mismatch", reported=".5", independent=None),
        ])

    def test_reverse_split_and_opening_ex_date_is_not_a_return(self):
        self.entries["BIL"]["splits"]["rows"] = [dict(date=EX, ratio="0.5")]
        self.entries["BIL"]["dividends"]["rows"].insert(0, dict(date=FIRST, amount="7"))
        self.panels["BIL"]["bars"][0] = bar(FIRST, "50", "99")
        fund = self.check()["funds"]["BIL"]
        self.assertEqual((fund["status"], fund["dividends"], fund["split_ratios"]), ("PASS", 1, {EX: "0.5"}))
        self.entries["BIL"]["splits"]["rows"][0]["ratio"] = "2"
        self.assertEqual(self.check()["funds"]["BIL"]["status"], "REVIEW")

    def test_return_convention_and_price_only_diagnostics_remain_flagged(self):
        self.entries["SPY"]["splits"]["rows"] = []
        self.entries["SPY"]["dividends"]["rows"][0]["amount"] = "10"
        self.panels["SPY"]["bars"][0] = bar(FIRST, "100", "90")
        for adjusted, diagnostic in (("90", "consistent_with_backward_adjustment"),
                                     ("100", "consistent_with_price_only")):
            self.panels["SPY"]["bars"][0]["adjusted_close"] = adjusted
            fund = self.check()["funds"]["SPY"]
            self.assertEqual(fund["status"], "REVIEW")
            flags = [flag for flag in fund["flags"] if flag["reason"] == "return_gap"]
            self.assertEqual(flags[0]["diagnostic"], diagnostic)

    def test_gapped_prices_and_missing_edges_block_returns(self):
        self.panels["SPY"]["bars"].pop()
        self.panels["TLT"]["bars"].pop(1)
        self.panels["GLD"]["bars"].clear()
        funds = self.check()["funds"]
        for symbol in ("SPY", "TLT", "GLD"):
            self.assertEqual(funds[symbol]["status"], "REVIEW")
            self.assertLess(funds[symbol]["returns_checked"], 2)

    def test_issuer_rejects_mislabeled_incomplete_and_ambiguous_sources(self):
        entry = self.entries["QQQ"]["splits"]
        for key, value in (
            ("basis", "old_per_new"), ("file", "../QQQ-splits.csv"), ("sha256", "0" * 64),
            ("url", "https://invesco.com.invalid/x"), ("url", "https://www.ssga.com/x"),
            ("url", "https://user:password@invesco.com/x"), ("url", "https://invesco.com/x?token=a"),
            ("url", "https://marilux.dev/x"), ("received", "2024-01-04T20:59:00Z"),
            ("received", "2024-01-04T23:00:00"), ("received", "2999-01-01T00:00:00Z"),
            ("rows", [dict(date=EX, ratio="1")]), ("rows", [dict(date=EX, ratio=2)]),
            ("rows", [dict(date=EX, ratio="2")] * 2), ("rows", [dict(date="2024-01-01", ratio="2")]),
        ):
            with self.subTest(key=key, value=value):
                self.entries["QQQ"]["splits"] = {**entry, key: value}
                with self.assertRaises(ValueError):
                    self.check()
        self.entries["QQQ"]["splits"] = entry
        self.record.write_bytes(b'{"schema":1,"schema":1}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.check(issuer=False)
        path = self.folder / entry["file"]
        path.unlink()
        path.symlink_to(self.folder / "BIL-splits.csv")
        with self.assertRaisesRegex(ValueError, "regular"):
            self.check()

    def test_partial_ledgers_check_only_joint_overlap_without_certifying_full_window(self):
        # The last cash date is covered, and adjusted close wrongly matches price only.
        self.entries["SPY"]["dividends"].update(first=END, rows=[dict(date=END, amount="1")])
        spy = self.check()["funds"]["SPY"]
        self.assertEqual(spy["status"], "REVIEW")
        self.assertEqual((spy["overlap_first"], spy["overlap_through"]), (EX, END))
        self.assertEqual((spy["overlap_returns_checked"], spy["returns_checked"]), (1, 0))
        self.assertTrue(all(f["date"] == END for f in spy["flags"]))
        self.assertIn("consistent_with_price_only", [f.get("diagnostic") for f in spy["flags"]])
        self.entries["SPY"]["splits"].update(through=EX)
        spy = self.check()["funds"]["SPY"]
        self.assertNotIn("overlap_first", spy)
        self.assertEqual(spy["status"], "UNVERIFIED")

    def test_event_free_drift_accumulating_below_the_daily_threshold(self):
        bars = self.panels["GLD"]["bars"]
        bars[1]["adjusted_close"] = "99.006"
        bars[2]["adjusted_close"] = "100.012"
        self.assertEqual(self.check()["funds"]["GLD"]["flags"],
                         [dict(date=END, reason="cumulative_factor_drift")])
        del bars[1]
        flags = self.check()["funds"]["GLD"]["flags"]
        self.assertNotIn("cumulative_factor_drift", {flag["reason"] for flag in flags})

    def _flat_window(self, symbols, first, last):
        left, right = date.fromisoformat(first), date.fromisoformat(last)
        sessions = xnys(left, right).sessions_in_range(left, right)
        self.manifest["through"] = last
        panels = {}
        entries = {}
        for symbol in symbols:
            entries[symbol] = self.entries[symbol]
            for item in entries[symbol].values():
                item.update(first=first, through=last, received=last + "T23:00:00Z", rows=[])
            panels[symbol] = dict(actions="missing", splits=[], dividends=[],
                                  bars=[bar(day.date().isoformat(), "100", "100") for day in sessions])
        self.record.write_bytes(json_bytes(dict(schema=1, funds=entries)))
        return verify_events(self.manifest, panels, self.folder, start=left, through=right, symbols=symbols)["funds"]

    def test_selected_funds_before_the_common_start_check_june_2005_splits(self):
        funds = self._flat_window(["EEM", "EFA", "IWM"], "2005-06-08", "2005-06-10")
        for symbol, expected in (("EEM", "3"), ("EFA", "3"), ("IWM", "2")):
            self.assertFalse(funds[symbol]["splits_verified"])
            self.assertEqual(funds[symbol]["flags"], [
                dict(date="2005-06-09", reason="known_split_disagreement", reported=None, independent=expected)])

    def test_empty_cash_records_do_not_certify_long_gaps_even_when_both_prices_match(self):
        result = self._flat_window(ISSUERS, "2020-01-02", "2021-03-01")
        for symbol in ISSUERS:
            if symbol in ("BIL", "GLD"):
                self.assertEqual(result[symbol]["status"], "PASS")
            else:
                self.assertEqual(result[symbol]["status"], "REVIEW")
                self.assertIn("Independent cash gap", result[symbol]["issues"][0])

    def test_known_bil_split_omitted_from_both_prices_and_actions(self):
        fund = self._flat_window(["BIL"], "2017-11-29", "2017-12-01")["BIL"]
        self.assertEqual(fund["status"], "REVIEW")
        self.assertFalse(fund["splits_verified"])
        self.assertEqual(fund["flags"], [
            dict(date="2017-11-30", reason="known_split_disagreement", reported=None, independent="0.5")])
        eem = self._flat_window(["EEM"], "2008-07-23", "2008-07-25")["EEM"]
        self.assertEqual(eem["flags"], [
            dict(date="2008-07-24", reason="known_split_disagreement", reported=None, independent="3")])

    def test_partial_native_actions_do_not_pass_as_complete_eodhd_records(self):
        self.manifest["provider"] = "EODHD"
        result = self.check()["funds"]["QQQ"]
        self.assertIn("Incomplete primary EODHD action coverage", result["issues"])
        self.assertEqual(result["status"], "REVIEW")

    def test_relabeling_known_documents_cannot_extend_their_scope(self):
        entry = self.entries["BIL"]["splits"]
        for name in ("receipts.json", "distributions.xlsx", "split.pdf"):
            with self.subTest(name=name):
                self.manifest["sources"] = [dict(files={name: entry["sha256"]})]
                with self.assertRaises(ValueError):
                    self.check()

    def test_secondary_receipt_unadjusted_cash_split_and_review_flags(self):
        receipt = dict(source="EODHD", status="collected", files={}, flags=[], completed=RECEIVED)
        for kind, rows in (
            ("div", [dict(date=EX, currency="USD", unadjustedValue=1, value=9)]),
            ("splits", [dict(date=EX, split="2/1")]),
            ("eod", self.panels["QQQ"]["bars"]),
        ):
            data = json_bytes(rows)
            name = f"QQQ-{kind}.json"
            (self.folder / name).write_bytes(data)
            receipt["files"][name] = dict(sha256=digest(data), first=FIRST, through=END,
                                           received=RECEIVED, rows=len(rows))
        path = self.folder / "receipt.json"
        path.write_bytes(json_bytes(receipt))
        result = self.check(issuer=False)
        self.assertEqual(result["source"], "EODHD")
        self.assertEqual(result["funds"]["QQQ"]["status"], "PASS")
        self.assertEqual(result["funds"]["EFA"]["status"], "UNVERIFIED")
        receipt.update(status="review", flags=["QQQ-div.json"])
        path.write_bytes(json_bytes(receipt))
        self.assertEqual(self.check(issuer=False)["funds"]["QQQ"]["status"], "REVIEW")
        self.manifest["provider"] = "EODHD"
        with self.assertRaisesRegex(ValueError, "own price feed"):
            self.check(issuer=False)
        self.manifest["provider"] = "Marilux"
        (self.folder / "QQQ-div.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.check(issuer=False)
