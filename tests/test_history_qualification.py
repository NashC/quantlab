"""Synthetic, end-to-end qualification at the shared first close."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from quantlab.codec import digest, json_bytes
from quantlab.history import capture
from quantlab.history_coverage import STARTS
from quantlab.history_qualification import qualify
from quantlab.ingest import EXPORT_SETTINGS

DAYS = ("2007-05-30", "2007-05-31")
END = date.fromisoformat(DAYS[-1])
RETRIEVED = "2007-05-31T22:00:00Z"


def paired(directory, symbols=STARTS, *, retrieved=RETRIEVED, days=DAYS, volume="10", bad_volume=False):
    directory.mkdir()
    config = ('raw_file = "raw.csv"\nadjusted_file = "adj.csv"\nsource_url = "https://marilux.dev/en/data"\n'
              'terms_reference = "synthetic 2007-05-31"\n')
    if retrieved:
        config += f"retrieved_at_utc = {retrieved}\n"
    config += "[settings]\n" + "".join(f'{key} = "{value}"\n' for key, value in EXPORT_SETTINGS.items())
    (directory / "bundle.toml").write_text(config)
    for name in ("raw", "adj"):
        rows = ["date,ticker,open,high,low,close,volume"]
        for symbol in symbols:
            price = 100 + list(STARTS).index(symbol)
            for day in days:
                shares = "20" if bad_volume and name == "adj" and symbol == "SPY" and day == DAYS[0] else volume
                rows.append(f"{day},{symbol},{price},{price},{price},{price},{shares}")
        (directory / f"{name}.csv").write_text("\n".join(rows) + "\n")
    return directory


def independent(directory):
    directory.mkdir()
    funds = {}
    for symbol in STARTS:
        host = {"SPY": "ssga", "BIL": "ssga", "GLD": "ssga", "QQQ": "invesco", "VNQ": "vanguard"}.get(symbol, "ishares")
        funds[symbol] = {}
        for kind, basis in (("dividends", "ex_date_usd_per_new_share"), ("splits", "new_per_old")):
            path = directory / f"{symbol}-{kind}.csv"
            path.write_text(f"Synthetic {symbol} {kind} report with no events\n")
            funds[symbol][kind] = dict(first=DAYS[0], through=DAYS[-1], received=RETRIEVED,
                                       basis=basis, file=path.name, sha256=digest(path.read_bytes()),
                                       url=f"https://www.{host}.com/{path.name}", rows=[])
    (directory / "evidence.json").write_bytes(json_bytes(dict(schema=1, funds=funds)))
    return directory


class QualificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.events = independent(self.base / "events")

    def check(self, *groups, through=END):
        key, _ = capture(self.home, "Marilux", groups, through)
        return qualify(self.home, key, evidence=self.events)

    def test_pass_is_bounded_read_only_and_does_not_authorize_use(self):
        source = paired(self.base / "source", days=("2007-05-29", *DAYS))
        # BIL has an unexpected extra bar before the start. Other funds have leading gaps.
        key, manifest = capture(self.home, "Marilux", [source], END)
        self.assertEqual(manifest["status"], "REVIEW")
        def inventory():
            return {path: digest(path.read_bytes()) for path in self.home.rglob("*") if path.is_file()}
        before = inventory()
        report = qualify(self.home, key, evidence=self.events)
        self.assertEqual(report["verified_snapshot"], key)
        self.assertEqual(report["current_assessment"], manifest)
        self.assertEqual(report["panel"]["common_returns"], 1)
        self.assertEqual(report["funds_passing"], 10)
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["research_authorized"])
        self.assertFalse(report["blockers"])
        self.assertEqual(inventory(), before)

    def test_extracted_capture_member_cannot_be_independent_evidence(self):
        from zipfile import ZipFile
        from test_history import END as cutoff, marilux

        folder = marilux(self.base / "provider", ["QQQ"])
        with ZipFile(folder / "raw.zip") as archive:
            data = archive.read("QQQ_daily.csv")
        record = json.loads((self.events / "evidence.json").read_text())
        ledger = record["funds"]["QQQ"]["splits"]
        (self.events / ledger["file"]).write_bytes(data)
        ledger["sha256"] = digest(data)
        (self.events / "evidence.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "ZIP member"):
            self.check(folder, through=cutoff)

    def test_missing_independent_events_never_assume_no_payments(self):
        key, _ = capture(self.home, "Marilux", [paired(self.base / "source")], END)
        report = qualify(self.home, key)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["funds_passing"], 0)
        self.assertEqual(report["independent_events"]["status"], "UNVERIFIED")
        self.assertEqual(report["funds"]["QQQ"]["volume"]["status"], "UNVERIFIED")

    def test_missing_fund_does_not_hide_individual_findings(self):
        report = self.check(paired(self.base / "source", list(STARTS)[:-1], bad_volume=True))
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["panel"]["common_returns"], 0)
        self.assertEqual(report["funds_passing"], 8)
        self.assertIn("Missing price history", report["funds"]["VNQ"]["blockers"])
        self.assertEqual(report["funds"]["SPY"]["volume"]["flags"],
                         [dict(date=DAYS[0], reason="volume_unit_mismatch")])

    def test_no_return_interval_cannot_pass(self):
        report = self.check(paired(self.base / "source", days=DAYS[:1]), through=date.fromisoformat(DAYS[0]))
        self.assertEqual(report["status"], "BLOCKED")
        self.assertIn("No return intervals in the window", report["blockers"])

    def test_fractional_volume_and_unknown_retrieval_block(self):
        report = self.check(paired(self.base / "source", retrieved=None, volume="10.125"))
        self.assertEqual(report["status"], "BLOCKED")
        bil = report["funds"]["BIL"]
        self.assertIn("Actual retrieval time unknown", bil["blockers"])
        self.assertEqual(len(bil["volume"]["flags"]), 2)

    def test_separate_vintages_block_even_with_a_common_cutoff(self):
        report = self.check(paired(self.base / "a", ["BIL"]),
                            paired(self.base / "b", sorted(STARTS.keys() - {"BIL"}), retrieved="2007-06-01T14:00:00Z"))
        self.assertEqual(report["status"], "BLOCKED")
        self.assertIn("A common retrieval day is unconfirmed across groups", report["blockers"])
        self.assertIn("Adjustment basis may include splits after the cutoff", report["funds"]["SPY"]["blockers"])
        self.assertEqual(report["funds"]["SPY"]["volume"]["status"], "UNVERIFIED")

    def test_unknown_retrieval_cannot_prove_volume_basis_or_terminal_anchor(self):
        folder = paired(self.base / "source", ["SPY"], retrieved=None)
        path = folder / "adj.csv"
        path.write_text(path.read_text().replace(",100,100,100,100,", ",50,50,50,50,"))
        result = self.check(folder)["funds"]["SPY"]
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["volume"]["status"], "UNVERIFIED")
        self.assertFalse(result["price_flags"])

    def test_terminal_price_anchor_catches_constant_rescaling_at_exact_boundary(self):
        folder = paired(self.base / "source")
        path = folder / "adj.csv"
        original = path.read_text()
        for value, expected in (("100.01", "PASS"), ("100.010000000000000000001", "BLOCKED")):
            with self.subTest(value=value):
                path.write_text(original.replace("SPY,100,100,100,100,", "SPY," + (value + ",") * 4))
                report = self.check(folder)
                self.assertEqual(report["status"], expected)
                self.assertEqual(report["independent_events"]["status"], "PASS")
        self.assertEqual(report["funds"]["SPY"]["price_flags"], [dict(
            date=DAYS[-1], reason="terminal_anchor_mismatch", fields=["open", "high", "low", "close"])])

    def test_adjusted_high_must_follow_close_factor_even_if_ohlc_bounds_hold(self):
        folder = paired(self.base / "source")
        path = folder / "adj.csv"
        path.write_text(path.read_text().replace("SPY,100,100,100,100,", "SPY,100,100.02,100,100,", 1))
        result = self.check(folder)
        self.assertEqual(result["funds_passing"], 9)
        self.assertEqual(result["funds"]["SPY"]["price_flags"], [dict(
            date=DAYS[0], reason="inconsistent_ohlc_adjustment", fields=["high"])])

    def test_copied_close_column_cannot_hide_in_distinct_volume(self):
        folder = paired(self.base / "source")
        for name in ("raw.csv", "adj.csv"):
            path = folder / name
            path.write_text(path.read_text().replace("QQQ,102,102,102,102,10", "QQQ,102,102,99,100.0,20"))
        result = self.check(folder)
        self.assertEqual(result["funds_passing"], 8)
        self.assertEqual(result["status"], "BLOCKED")
        for symbol in ("QQQ", "SPY"):
            self.assertEqual(result["funds"][symbol]["blockers"], ["Repeated raw close history across QQQ, SPY"])

    def test_tampered_capture_fails_before_external_evidence(self):
        key, m = capture(self.home, "Marilux", [paired(self.base / "source")], END)
        (self.home / "history" / "objects" / m["normalized_sha256"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            qualify(self.home, key, evidence=self.events)

    def test_pass_label_cannot_override_incomplete_count_or_flag(self):
        key, _ = capture(self.home, "Marilux", [paired(self.base / "source")], END)
        events = qualify(self.home, key, evidence=self.events)["independent_events"]
        events["funds"]["SPY"]["returns_checked"] = 0
        events["funds"]["QQQ"]["flags"].append(dict(date=DAYS[-1], reason="return_gap"))
        with patch("quantlab.history_qualification.verify_events", return_value=events):
            report = qualify(self.home, key, evidence=self.events)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["funds_passing"], 8)
        self.assertIn("Incomplete independent return reconciliation", report["funds"]["SPY"]["blockers"])

    def test_raw_and_adjusted_volumes_follow_the_independent_split_schedule(self):
        source = paired(self.base / "source", ["QQQ"])
        (source / "raw.csv").write_text("date,ticker,open,high,low,close,volume\n"
                                        "2007-05-30,QQQ,100,100,100,100,10\n"
                                        "2007-05-31,QQQ,50,50,50,50,10\n")
        (source / "adj.csv").write_text("date,ticker,open,high,low,close,volume\n"
                                        "2007-05-30,QQQ,50,50,50,50,20\n"
                                        "2007-05-31,QQQ,50,50,50,50,10\n")
        path = self.events / "evidence.json"
        data = json.loads(path.read_bytes())
        data["funds"]["QQQ"]["splits"]["rows"] = [dict(date=DAYS[1], ratio="2")]
        path.write_bytes(json_bytes(data))
        report = self.check(source)
        self.assertFalse(report["funds"]["QQQ"]["price_flags"])
        self.assertEqual(report["funds"]["QQQ"]["status"], "PASS")
        self.assertEqual(report["funds"]["QQQ"]["volume"]["sessions_checked"], 2)
        # A discrepancy in cash cannot erase separate evidence of a unit error.
        data["funds"]["QQQ"]["dividends"]["rows"] = [dict(date=DAYS[1], amount="1")]
        path.write_bytes(json_bytes(data))
        adj = source / "adj.csv"
        adj.write_text(adj.read_text().replace(",20\n", ",10\n"))
        report = self.check(source)
        self.assertEqual(report["funds"]["QQQ"]["status"], "BLOCKED")
        self.assertEqual(report["funds"]["QQQ"]["volume"]["flags"],
                         [dict(date=DAYS[0], reason="volume_unit_mismatch")])
        self.assertTrue(report["independent_events"]["funds"]["QQQ"]["flags"])

    def test_reverse_split_with_cash_preserves_the_post_event_close_and_volume(self):
        folder = paired(self.base / "source", ["QQQ"])
        header = "date,ticker,open,high,low,close,volume\n"
        last = "2007-05-31,QQQ,198,198,198,198,30\n"
        # One old $100 share becomes half of a $198 share and receives half of $2.
        (folder / "raw.csv").write_text(header + "2007-05-30,QQQ,100,100,100,100,10\n" + last)
        (folder / "adj.csv").write_text(header + "2007-05-30,QQQ,198,198,198,198,5\n" + last)
        path = self.events / "evidence.json"
        data = json.loads(path.read_bytes())
        events = data["funds"]["QQQ"]
        events["splits"]["rows"] = [dict(date=DAYS[1], ratio="0.5")]
        events["dividends"]["rows"] = [dict(date=DAYS[1], amount="2")]
        path.write_bytes(json_bytes(data))
        result = self.check(folder)["funds"]["QQQ"]
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["volume"]["status"], "PASS")
        self.assertFalse(result["price_flags"])

    def test_non_session_cannot_compensate_for_missing_volume_observation(self):
        # Saturday replaces Friday, preserving the expected count but losing a session.
        end = "2007-06-04"
        when = end + "T22:00:00Z"
        folder = paired(self.base / "source", ["QQQ"], days=(*DAYS, "2007-06-02", end), retrieved=when)
        path = self.events / "evidence.json"
        data = json.loads(path.read_bytes())
        for entry in data["funds"]["QQQ"].values():
            entry.update(through=end, received=when)
        path.write_bytes(json_bytes(data))
        result = self.check(folder, through=date.fromisoformat(end))["funds"]["QQQ"]
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Missing XNYS sessions", result["blockers"])
        self.assertIn("Unexpected trading dates", result["blockers"])
        self.assertEqual(result["volume"]["status"], "REVIEW")

    def test_eodhd_requires_as_traded_volume_evidence_and_review_clearance(self):
        folder = self.base / "provider"
        folder.mkdir()
        receipt = dict(source="EODHD", status="collected", files={})
        for kind in ("eod", "div", "splits"):
            name = f"SPY-{kind}.json"
            rows = [] if kind != "eod" else [
                dict(date=d, open=1, high=1, low=1, close=1, adjusted_close=1, volume=40) for d in DAYS]
            (folder / name).write_bytes(json_bytes(rows))
            receipt["files"][name] = dict(rows=len(rows), sha256=digest(json_bytes(rows)), first=DAYS[0],
                                          through=DAYS[1], received=RETRIEVED)
        receipt["files"]["SPY-div.json"]["revision"] = {"review": True}
        (folder / "receipt.json").write_bytes(json_bytes(receipt))
        key, _ = capture(self.home, "EODHD", [folder], END)
        report = qualify(self.home, key, evidence=self.events)
        self.assertEqual(report["independent_events"]["funds"]["SPY"]["status"], "PASS")
        spy = report["funds"]["SPY"]
        self.assertEqual(spy["status"], "BLOCKED")
        self.assertIn("Provider receipt requires review", spy["blockers"])
        self.assertIn("As-traded volume conversion requires independent reconciliation", spy["blockers"])

    def test_identical_in_window_prices_with_different_earlier_coverage_block(self):
        a = paired(self.base / "a", ["SPY"], days=("2007-05-29", *DAYS))
        b = paired(self.base / "b", ["QQQ"])
        for name in ("raw.csv", "adj.csv"):
            path = b / name
            path.write_text(path.read_text().replace("102", "100.00"))
        report = self.check(a, b)
        for symbol in ("SPY", "QQQ"):
            self.assertIn("Repeated price and volume history across QQQ, SPY", report["funds"][symbol]["blockers"])

    def test_stale_fund_cannot_shorten_window_or_bridge_missing_close(self):
        report = self.check(paired(self.base / "a", sorted(STARTS.keys() - {"BIL"})),
                            paired(self.base / "b", ["BIL"], days=DAYS[:1]))
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["funds_passing"], 9)
        self.assertEqual(report["panel"]["common_returns"], 0)
        self.assertEqual(report["through"], DAYS[-1])
        self.assertIn("Missing XNYS sessions", report["funds"]["BIL"]["blockers"])

    def test_scope_rejects_invalid_boundaries_or_names_and_preserves_unselected_duplicates(self):
        folder = paired(self.base / "source", ["SPY", "QQQ"])
        for name in ("raw.csv", "adj.csv"):
            path = folder / name
            path.write_text(path.read_text().replace("QQQ,102,102,102,102,10", "QQQ,102,102,99,100,20"))
        key, _ = capture(self.home, "Marilux", [folder], END)
        result = qualify(self.home, key, evidence=self.events, symbols=["SPY"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["funds"]["SPY"]["blockers"], ["Repeated raw close history across QQQ, SPY"])
        for invalid in (
            dict(symbols=[]), dict(symbols=["SPY", "SPY"]), dict(symbols=["QQQQ"]),
            dict(symbols=["BIL"], start=date(2007, 5, 29)),
            dict(symbols=["SPY"], start=date(2007, 5, 27)),
            dict(symbols=["SPY"], start=date(2007, 5, 24), through=date(2007, 5, 27)),
            dict(through=date(2007, 6, 1)), dict(start=END, through=date(2007, 5, 30)),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                qualify(self.home, key, evidence=self.events, **invalid)

    def test_scope_checks_only_requested_sessions_but_keeps_each_requested_symbol(self):
        days = ("2007-05-29", *DAYS)
        folder = paired(self.base / "source", ["SPY", "IEF"], days=days)
        path = folder / "adj.csv"
        path.write_text(path.read_text().replace("2007-05-30,SPY,100,100,100,100,10", "2007-05-30,SPY,100,100,100,100,20"))
        key, _ = capture(self.home, "Marilux", [folder], END)
        for symbols, issue in ((["IEF", "BIL"], "Missing price history"), (["SPY"], "Share units")):
            result = qualify(self.home, key, evidence=self.events, symbols=symbols)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertIn(issue, result["funds"][symbols[-1]]["blockers"][0])
        result = qualify(self.home, key, evidence=self.events, symbols=["IEF"], start=date(2007, 5, 29))
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["panel"]["common_returns"], 2)
        self.assertEqual(result["start"], days[0])
