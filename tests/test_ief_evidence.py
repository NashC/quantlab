"""Synthetic secondary prices and staged deliveries. No public feed required."""

import tempfile
import unittest
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.codec import digest
from quantlab.history_inventory import _build
from quantlab.ief_evidence import _EX, _PRIOR, _compare, _event, _imported, _public, _staged


class IEFEvidenceTests(unittest.TestCase):
    def test_unknown_public_file_is_rejected_before_parsing(self):
        with self.assertRaisesRegex(ValueError, "pinned"):
            _public(b"Date,Close,Adj Close\n2007-08-31,100,100\n")

    def test_exact_tolerance_controls_missing_observations_and_cash_scenario(self):
        days = [_PRIOR, _EX, "2007-09-05"]
        raw = {day: {"close": "100"} for day in days}
        ref = {day: {"close": "100.01"} for day in days}
        ref[_PRIOR] = raw[_PRIOR]
        public = {_PRIOR: dict(close="100.00501", adjusted_close="50"),
                  _EX: dict(close="100.005", adjusted_close="50.5")}
        result = _compare(days, raw, ref, public)
        self.assertEqual(result["controls"], 1)
        control, = result["control_exceptions"]
        self.assertEqual(control["matches"], [])
        self.assertEqual(result["matches"], {"eodhd": 1, "marilux": 1})
        self.assertEqual(result["disputed_covered"], 1)
        self.assertIsNone(result["disputed"][1]["matches"])
        self.assertEqual(result["returns"]["public"]["adjusted_bp"], "100")
        self.assertEqual(result["returns"]["eodhd"]["with_cash_bp"], "33.3602")
        self.assertIsNone(result["returns"]["marilux"]["adjusted_bp"])
        public[days[-1]] = public.pop(_EX)
        with self.assertRaisesRegex(ValueError, "Missing public"):
            _compare(days, raw, ref, public)
        with self.assertRaisesRegex(ValueError, "Missing study"):
            _compare(days, {}, ref, public)

    def test_discounted_prior_close_is_distinct_from_ex_date_reinvestment(self):
        bars = {_PRIOR: dict(close="100.333602", adjusted_close="100"),
                _EX: dict(close="101", adjusted_close="101")}
        result = _event(bars)
        self.assertEqual(result["backward_adjustment_bp"], "100")
        self.assertEqual(result["adjusted_minus_backward_bp"], "0")
        self.assertNotEqual(result["adjusted_minus_with_cash_bp"], "0")
        del bars[_EX]["adjusted_close"]
        self.assertIsNone(_event(bars)["adjusted_minus_backward_bp"])

    def staged(self, *, imported=False, adj=True, start=_PRIOR, extra=False, first="50", last="100", missing=False):
        files = {}
        for mode in (["raw", "adj"] if adj else ["raw"]):
            left = start if mode == "adj" else _PRIOR
            suffix = f"_day_{mode}_{left}_{_EX}"
            tickers = ["IEF", "SPY"] if extra and mode == "adj" else ["IEF"]
            buf = BytesIO()
            with ZipFile(buf, "w") as z:
                for ticker in tickers:
                    content = "date,open,high,low,close,volume\n"
                    if mode != "adj" or not missing:
                        value = first if mode == "adj" else "100"
                        content += _PRIOR + f",{value},{value},{value},{value},1\n"
                    value = last if mode == "adj" else "100"
                    content += _EX + f",{value},{value},{value},{value},1\n"
                    z.writestr(ticker + suffix + ".csv", content)
            files["_".join(tickers) + suffix + ".zip"] = buf.getvalue()
        if imported:
            with tempfile.TemporaryDirectory() as temp:
                home = Path(temp)
                objects = home / "history" / "objects"
                objects.mkdir(parents=True)
                for data in files.values():
                    (objects / digest(data)).write_bytes(data)
                group = dict(symbols=["IEF"], files={k: digest(v) for k, v in files.items()})
                source = dict(provider="Marilux", sources=[group], through=_EX,
                              observed_at_utc="2008-01-01T00:00:00+00:00")
                with patch("quantlab.ief_evidence.verify", return_value=source):
                    return _imported(home, "snapshot")[1]
        manifest, _, prices = _build(files, date.fromisoformat(_EX), datetime(2008, 1, 1, tzinfo=UTC))
        return _staged(files, manifest, prices)

    def test_only_matching_staged_pair_supplies_adjusted_prices(self):
        self.assertNotIn("adjusted_close", self.staged(adj=False)[_EX])
        pair = self.staged()
        self.assertEqual(pair[_PRIOR]["adjusted_close"], "50")
        self.assertEqual(pair[_PRIOR]["close"], "100")
        self.assertEqual(pair, self.staged(imported=True))
        with self.assertRaisesRegex(ValueError, "ZIPs"):
            self.staged(imported=True, adj=False)
        for args in (dict(start="2007-08-30"), dict(missing=True), dict(extra=True),
                     dict(first="0"), dict(last="90"), dict(first="100")):
            for imported in (False, True):
                with self.subTest(args=args, imported=imported), self.assertRaises(ValueError):
                    self.staged(imported=imported, **args)
