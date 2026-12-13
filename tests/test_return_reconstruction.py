"""Single-vintage reconstruction on invented raw, adjusted and issuer records."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from fractions import Fraction
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.action_review import review
from quantlab.cli import main
from quantlab.codec import json_bytes
from quantlab.history import capture
from quantlab.history_events import _Ledger
from quantlab.history_inventory import stage
from quantlab.return_reconstruction import _chain, reconstruct
from test_history_inventory import HEADER
from test_history_qualification import DAYS, independent, paired

FIRST, EX = DAYS
END = "2007-06-01"
SESSIONS = [FIRST, EX, END]


class ReturnReconstructionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.home = self.base / "archive"
        self.events = independent(self.base / "events")
        self.path = self.events / "evidence.json"
        self.issuer = json.loads(self.path.read_bytes())["funds"]["IEF"]
        self.folder = self.base / "source"

    def evidence(self, cash=(), splits=()):
        fund = {}
        for name, rows, field in (("dividends", cash, "amount"), ("splits", splits, "ratio")):
            if rows is not None:
                fund[name] = dict(self.issuer[name], through=END, received=END + "T22:00:00Z",
                                  rows=[dict(date=day, **{field: value}) for day, value in rows])
        self.path.write_bytes(json_bytes(dict(schema=1, funds={"IEF": fund})))

    def snapshot(self, raw, adj, days=SESSIONS):
        paired(self.folder, ["IEF"], retrieved=END + "T22:00:00Z", days=days)
        for mode, values in (("raw", raw), ("adj", adj)):
            rows = ["date,ticker,open,high,low,close,volume"]
            for day, value in zip(days, values, strict=True):
                rows.append(f"{day},IEF,{value},{value},{value},{value},10")
            (self.folder / f"{mode}.csv").write_text("\n".join(rows) + "\n")
        return capture(self.home, "Marilux", [self.folder], date.fromisoformat(END))[0]

    def scan(self, key, kind="snapshot"):
        return reconstruct(self.home, key=key, kind=kind, symbol="IEF", evidence=self.events)

    def test_split_then_cash_per_new_share_and_opening_distribution_excluded(self):
        self.evidence([(FIRST, "5"), (EX, "2")], [(EX, "0.5")])
        key = self.snapshot([100, 198, 217.8], [198, 198, 217.8])
        result = self.scan(key)
        self.assertFalse(result["research_authorized"])
        self.assertEqual(result["status"], "COMPARED")
        self.assertEqual(result["compared"], 2)
        self.assertNotIn(FIRST, result["events"])
        self.assertEqual(result["events"][EX]["economic_bp"], "0")
        self.assertEqual(result["cumulative"]["economic_bp"], "1000")
        self.assertEqual(result["cumulative"]["relative_gap_bp"], "0")
        self.assertFalse((self.home / "history" / "action-reviews").exists())
        (self.events / "IEF-splits.csv").write_text("changed")
        with self.assertRaises(ValueError):
            self.scan(key)

    def test_reinvest_before_next_payment_and_keep_disputed_adjustment_visible(self):
        self.evidence([(EX, "10"), (END, "9")])
        key = self.snapshot([100, 90, 99], [81, 81, 99])
        result = self.scan(key)
        # One share becomes 10/9 at the first close and receives $10 at the second.
        self.assertEqual(result["cumulative"]["economic_bp"], "2000")
        self.assertAlmostEqual(float(result["cumulative"]["adjusted_minus_economic_bp"]), 2000 / 9)
        self.assertTrue(result["cumulative"]["relative_gap_over_one_bp"])
        self.assertEqual(result["daily_gaps_over_one_bp"], [END])
        self.assertEqual(result["events"][END]["comparison"]["classification"], "backward")
        self.assertEqual(result["status"], "REVIEW")

    def test_drift_across_subthreshold_intervals(self):
        self.evidence()
        result = self.scan(self.snapshot([100] * 3, ["99.986", "99.993", "100"]))
        self.assertEqual(result["daily_gaps_over_one_bp"], [])
        self.assertTrue(result["cumulative"]["relative_gap_over_one_bp"])
        self.assertEqual(result["status"], "REVIEW")

    def test_constant_scale_error_cannot_pass_by_cancelling_in_every_return(self):
        self.evidence()
        result = self.scan(self.snapshot([100] * 3, [50] * 3))
        self.assertEqual(result["cumulative"]["relative_gap_bp"], "0")
        self.assertEqual(result["status"], "REVIEW")
        self.assertIn("terminal_anchor_mismatch", [f["reason"] for f in result["source_flags"]])

    def test_transient_error_survives_recovery_without_compounding_over_gaps(self):
        days = [*SESSIONS, "2007-06-04", "2007-06-05"]
        ledger = _Ledger(FIRST, days[-1], "a" * 64, {})
        actions = dict(dividends=ledger, splits=ledger)
        raw = dict.fromkeys(days, "100")
        adjusted = dict(zip(days, ("100", "100.006", "100.012", "100.006", "100")))
        result = _chain("IEF", days, raw, adjusted, actions, {})
        self.assertEqual(result["daily_gaps_over_one_bp"], [])
        self.assertEqual(result["cumulative"]["relative_gap_bp"], "0")
        self.assertEqual(result["peak_relative_gap"], dict(date=END, signed_bp="1.2", over_one_bp=True))
        del adjusted[EX]
        result = _chain("IEF", days, raw, adjusted, actions, {})
        self.assertIsNone(result["peak_relative_gap"])
        self.assertIsNone(result["cumulative"]["adjusted_bp"])

    def test_suspicious_cash_silence_blocks_full_compounding(self):
        days = [FIRST, EX, END, "2007-08-01"]
        ledger = _Ledger(FIRST, days[-1], "a" * 64, {})
        raw = dict.fromkeys(days, "100")
        result = _chain("IEF", days, raw, raw, dict(dividends=ledger, splits=ledger), {})
        self.assertIsNone(result["cumulative"])
        self.assertEqual(result["missing_intervals"], {"cash_schedule_gap": 3})

    def test_exact_boundary_and_tiny_excess_remain_distinct_in_status_and_display(self):
        raw = dict.fromkeys([FIRST, EX], "100")
        ledger = _Ledger(FIRST, EX, "a" * 64, {})
        for value, exceeds in [("100.01", False), ("100.0100000000000000000000000001", True)]:
            result = _chain("IEF", [FIRST, EX], raw, {FIRST: "100", EX: value},
                            {"dividends": ledger, "splits": ledger}, {})
            self.assertEqual(bool(result["daily_gaps_over_one_bp"]), exceeds)
            self.assertEqual(Fraction(result["max_abs_daily_gap_bp"]) > 1, exceeds)
            self.assertEqual(result["cumulative"]["relative_gap_over_one_bp"], exceeds)
            self.assertEqual(Fraction(result["cumulative"]["relative_gap_bp"]) > 1, exceeds)

    def test_conditional_cash_never_compounds_and_cli_returns_two(self):
        self.evidence([(EX, "10")], None)
        key = self.snapshot([100, 81, 81], [90, 81, 81])
        args = ["quantlab", "return-reconstruction", "--symbol", "IEF", "--snapshot", key,
                "--events", str(self.events)]
        with patch.dict("os.environ", QL_HOME=str(self.home)), patch("sys.argv", args), \
                redirect_stdout(StringIO()) as stream, self.assertRaises(SystemExit) as exit_code:
            main()
        self.assertEqual(exit_code.exception.code, 2)
        result = json.loads(stream.getvalue())
        self.assertIsNone(result["cumulative"])
        self.assertEqual(result["conditional_compared"], 1)
        self.assertEqual(result["compared"], 0)
        self.assertEqual(result["daily_gaps_over_one_bp"], [EX])
        self.assertEqual(result["events"][EX]["assumption"], "no_simultaneous_split")

    def test_gap_cannot_be_bridged_even_if_the_endpoints_match(self):
        self.evidence([(EX, "1")])
        result = self.scan(self.snapshot([100, 100], [100, 100], [FIRST, END]))
        self.assertEqual(result["missing_intervals"]["raw_pair"], 2)
        self.assertIsNone(result["cumulative"])
        self.assertEqual(result["reconstructed"], 0)
        self.assertIsNone(result["events"][EX]["economic_bp"])

    def test_cli_subwindow_excludes_opening_cash_and_earlier_mismatch(self):
        self.evidence([(EX, "10")])
        key = self.snapshot([100, 81, 89.1], [90, 81, 89.1])
        args = ["quantlab", "return-reconstruction", "--symbol", "IEF", "--snapshot", key,
                "--events", str(self.events), "--start", EX, "--through", END]
        with patch.dict("os.environ", QL_HOME=str(self.home)), patch("sys.argv", args), \
                redirect_stdout(StringIO()) as stream:
            main()
        result = json.loads(stream.getvalue())
        self.assertEqual(result["intervals"], 1)
        self.assertEqual(result["events"], {})
        self.assertEqual(result["cumulative"]["economic_bp"], "1000")
        self.assertEqual(result["status"], "COMPARED")
        for start, end in [(EX, EX), (END, EX), ("2007-05-29", EX), (EX, "2007-06-04")]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                reconstruct(self.home, key=key, kind="snapshot", symbol="IEF", evidence=self.events,
                            start=date.fromisoformat(start), through=date.fromisoformat(end))

    def test_weekend_inside_capture_is_not_a_boundary(self):
        self.evidence()
        folder = paired(self.folder, ["IEF"], days=[*SESSIONS, "2007-06-04"], retrieved="2007-06-04T22:00:00Z")
        key = capture(self.home, "Marilux", [folder], date(2007, 6, 4))[0]
        with self.assertRaisesRegex(ValueError, "XNYS"):
            reconstruct(self.home, key=key, kind="snapshot", symbol="IEF", evidence=self.events,
                        through=date(2007, 6, 3))

    def stage(self, low="98"):
        self.folder.mkdir()
        name = f"IEF_day_raw_{FIRST}_{END}"
        with ZipFile(self.folder / f"{name}.zip", "w") as archive:
            archive.writestr(f"{name}.csv", "date,open,high,low,close,volume\n"
                             f"{FIRST},100,100,100,100,20\n{EX},99,99,{low},99,20\n{END},99,99,99,99,20\n")
        (self.folder / "IEF_dividends.csv").write_text(HEADER + f"{END},{END},0.33,0.33,0.99,0\n")
        return stage(self.home, self.folder, date.fromisoformat(END))[0]

    def test_raw_only_omission_and_rounding_have_sensitivities_but_no_adjustment_claim(self):
        self.evidence([(EX, "1"), (END, "0.330001")], None)
        key = self.stage()
        report = self.scan(key, kind="inventory")
        self.assertEqual(report["missing_intervals"], dict(adjusted_pair=2, splits=2))
        self.assertIsNone(report["cumulative"])
        event = report["events"][EX]
        self.assertEqual(event["cash"]["classification"], "independent_only")
        self.assertEqual(event["price_only_bp"], "-100")
        self.assertEqual(event["economic_bp"], "0")
        self.assertEqual(event["cash_sensitivity_bp"], "100")
        self.assertIsNone(event["comparison"])
        other = report["events"][END]
        self.assertEqual(other["cash"]["classification"], "compatible_with_rounding")
        self.assertAlmostEqual(float(other["cash_sensitivity_bp"]), -0.01 / 99)
        self.evidence([(EX, "1"), (END, "0.330001")])
        result = self.scan(key, kind="inventory")
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIsNone(result["cumulative"]["adjusted_bp"])
        self.assertAlmostEqual(float(result["cumulative"]["economic_bp"]), 3300.01 / 99)
        previous = review(self.home, key=key, kind="inventory", symbol="IEF", evidence=self.events)
        self.assertIsNone(previous["observations"][EX]["returns"])

    def test_invalid_raw_ohlc_removes_both_adjacent_intervals(self):
        self.evidence([(EX, "1")])
        result = self.scan(self.stage(low="100"), kind="inventory")
        self.assertEqual(result["missing_intervals"]["raw_pair"], 2)
        self.assertIsNone(result["events"][EX]["cash_sensitivity_bp"])
        self.assertIsNone(result["cumulative"])

    def test_unsupported_actions_never_default_to_zero_even_on_flat_prices(self):
        days = ["2017-11-29", "2017-11-30"]
        raw = dict.fromkeys(days, "100")
        ledger = _Ledger(*days, "a" * 64, {})
        warned = _Ledger(*days, "b" * 64, {}, review=True)
        unknown = _chain("BIL", days, raw, raw, {"dividends": ledger}, {})
        self.assertEqual(unknown["missing_intervals"], {"splits": 1})
        for symbol, ledgers, reason in [
            ("BIL", {"dividends": ledger, "splits": ledger}, "known_split_conflict"),
            ("IEF", {"dividends": warned, "splits": ledger}, "dividends"),
            ("SPY", {"splits": ledger}, "dividends"),
        ]:
            with self.subTest(symbol=symbol):
                result = _chain(symbol, days, raw, raw, ledgers, {})
                self.assertIsNone(result["cumulative"])
                self.assertEqual(result["missing_intervals"][reason], 1)
