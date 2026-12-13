"""Use synthetic EODHD checkpoint frames, two real snapshot replays and an issuer fixture."""

import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from quantlab import eodhd_history
from quantlab.codec import digest, json_bytes
from quantlab.historical_pilot import main, review_pilot
from quantlab.history import capture
from test_history_qualification import DAYS, END, STARTS, independent, paired

START = date.fromisoformat(DAYS[0])
FUNDS = ("SPY", "BIL", "IEF")


class HistoricalPilotTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.issuer = independent(self.home / "issuer")
        self.primary, _ = capture(self.home, "Marilux", [paired(self.home / "paired", FUNDS)], END)
        self.clock = datetime(2007, 5, 31, 21, tzinfo=UTC)
        self.enterContext(patch.object(eodhd_history, "_remote", side_effect=AssertionError("offline only")))

    def reply(self, request):
        _, _, symbol, kind, first, last = request.split()
        price = 100 + list(STARTS).index(symbol)
        rows = [dict(date=day, open=price, close=price, high=price, low=price, adjusted_close=price, volume=10)
                for day in (first, last)] if kind == "eod" else []
        raw = json_bytes(rows)
        self.clock += timedelta(seconds=5)
        return dict(status="ok", request=request, reserved=(self.clock - timedelta(seconds=1)).isoformat(),
                    received=self.clock.isoformat(), sha256=digest(raw)), raw

    def download(self, batch="pilot", limit=9, symbols=FUNDS):
        with patch.object(eodhd_history, "_remote", side_effect=self.reply):
            spec = eodhd_history.plan(START, END, symbols)
            return eodhd_history.process(self.home, batch, spec, limit)

    def snapshot(self, batch="pilot"):
        delivery = self.download(batch)
        return capture(self.home, "EODHD", [Path(delivery["delivery"])], END)[0]

    def check(self, key, start=START):
        return review_pilot(self.home, "pilot", key, self.primary, self.issuer, start=start, through=END)

    def test_two_sided_review_preserves_volume_block_and_leaves_files_unchanged(self):
        key = self.snapshot()
        def inventory():
            return {p: digest(p.read_bytes()) for p in self.home.rglob("*") if p.is_file()}
        before = inventory()
        result = self.check(key)
        self.assertEqual(result["status"], "CHECKED", result["blockers"])
        self.assertEqual(result["eodhd_snapshot"], key)
        bounds = result["price_sensitivity"]["joint_bounds"]
        self.assertEqual(bounds["drawdown_bound_bp"], "0.000000")
        self.assertEqual(bounds["terminal"]["absolute_bound_bp"], "0.000000")
        self.assertEqual(result["eodhd_qualification"]["status"], "BLOCKED")
        self.assertEqual(result["eodhd_qualification"]["independent_events"]["status"], "PASS")
        self.assertFalse(result["research_authorized"])
        for fund in FUNDS:
            self.assertEqual(result["overlap"][fund], dict(closes=2, returns=1, close_differences=0,
                                                           daily_flags=0, drift_flags=0))
        self.assertEqual(inventory(), before)

    def test_rejects_new_receipt_even_with_identical_prices(self):
        key = self.snapshot()
        second = self.snapshot("repeat")
        self.assertNotEqual(key, second)
        with self.assertRaisesRegex(ValueError, "verified delivery"):
            self.check(second)
        with self.assertRaisesRegex(ValueError, "exact requested dates"):
            self.check(key, date(2007, 5, 29))

    def test_partial_and_damaged_delivery(self):
        self.download(limit=1)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.check("unused")
        self.download()
        folder = self.home / "providers/eodhd/historical/pilot/delivery"
        (folder / "BIL-eod.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "delivery differs"):
            self.check("unused")

    def test_wrong_universe(self):
        self.download(symbols=["SPY"])
        with self.assertRaisesRegex(ValueError, "BIL, IEF"):
            self.check("unused")

    def test_mixed_vintage_is_not_clean_even_when_prices_agree(self):
        self.download(limit=1)
        self.clock += timedelta(days=1)
        result = self.check(self.snapshot())
        self.assertEqual(result["delivery"]["status"], "REVIEW")
        self.assertEqual(len(result["delivery"]["retrieval_days"]), 2)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Inspect EODHD receipt warnings and retrieval days", result["blockers"])

    def test_disputed_cash_is_retained_in_both_reviews(self):
        key = self.snapshot()
        path = self.issuer / "evidence.json"
        data = json.loads(path.read_bytes())
        data["funds"]["SPY"]["dividends"]["rows"].append(dict(date=DAYS[-1], amount="1"))
        path.write_bytes(json_bytes(data))
        result = self.check(key)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["eodhd_qualification"]["independent_events"]["status"], "REVIEW")
        row, = result["marilux_review"]["funds"]["SPY"]["incidents"]
        self.assertIn("dividends_conflict", {finding["issue"] for finding in row["findings"]})

    def test_eodhd_alone_cannot_satisfy_missing_issuer_coverage(self):
        key = self.snapshot()
        path = self.issuer / "evidence.json"
        data = json.loads(path.read_bytes())
        del data["funds"]["SPY"]["splits"]
        path.write_bytes(json_bytes(data))
        with patch("sys.argv", ["pilot", "--home", str(self.home), "--batch", "pilot", "--eodhd-snapshot", key,
                                "--marilux-snapshot", self.primary, "--issuer", str(self.issuer),
                                "--start", str(START), "--through", str(END)]), patch("builtins.print") as output, \
                self.assertRaises(SystemExit) as exc:
            main()
        self.assertEqual(exc.exception.code, 2)
        result = json.loads(output.call_args.args[0])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["marilux_review"]["status"], "CHECKED")
        self.assertIn(result["delivery"]["receipt_sha256"], result["marilux_review"]["batch"]["passing_records"])

    def test_intraday_level_disagreement_stays_visible_with_matching_closes(self):
        key = self.snapshot()
        source = paired(self.home / "revised", FUNDS)
        for name in ("raw.csv", "adj.csv"):
            path = source / name
            path.write_text(path.read_text().replace("SPY,100,100,", "SPY,100,101,"))
        self.primary, _ = capture(self.home, "Marilux", [source], END)
        result = self.check(key)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Inspect the full OHLC and adjusted price comparison", result["blockers"])
        fields = result["price_sensitivity"]["funds"]["SPY"]["fields"]
        self.assertEqual(fields["high"]["differences"], 2)
        self.assertEqual(fields["high"]["examples"][0]["date"], DAYS[0])
        self.assertEqual(fields["close"]["status"], "AGREE")
        self.assertEqual(result["price_sensitivity"]["joint_bounds"]["terminal"]["absolute_bound_bp"],
                         "0.000000")

    def test_sensitivity_is_advisory_and_never_authorizes_research(self):
        key = self.snapshot()
        source = paired(self.home / "offsetting", FUNDS)
        path = source / "adj.csv"
        text = path.read_text()
        for symbol, price, new in (("SPY", "100", "100.008"), ("BIL", "101", "100.992")):
            prefix = f"{DAYS[0]},{symbol},"
            text = text.replace(prefix + (price+",")*4, prefix + (new+",")*4)
        path.write_text(text)
        self.primary, _ = capture(self.home, "Marilux", [source], END)
        result = self.check(key)
        self.assertEqual(result["status"], "CHECKED", result["blockers"])
        self.assertFalse(result["research_authorized"])
        self.assertTrue(result["review_notes"])
        self.assertIn("return_gap", result["price_sensitivity"]["joint_bounds_over_one_bp"])

    def test_missing_marilux_series_is_never_filled_from_delivery(self):
        key = self.snapshot()
        self.primary, _ = capture(self.home, "Marilux", [paired(self.home / "missing", ["SPY", "BIL"])], END)
        result = self.check(key)
        self.assertEqual(result["overlap"]["IEF"]["closes"], 0)
        self.assertIsNone(result["price_sensitivity"]["joint_bounds"])
        self.assertIn("IEF lacks exact paired price coverage", result["blockers"])
        self.assertEqual(result["status"], "BLOCKED")
