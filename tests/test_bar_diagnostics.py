"""Offline ETF discrepancy explanations, with synthetic and replayed inputs."""

import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal, localcontext
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from quantlab.bar_diagnostics import diagnose_bars
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.history import capture, verify
from quantlab.history_compare import diagnose_snapshot
from quantlab.history_inventory import stage
from quantlab.history_validation import validate_history
from quantlab.history_workbooks import gld_prices
from test_history import DAYS, END, eodhd, marilux

DATES = [*DAYS, "2024-01-04", "2024-01-05"]


def bar(day, value, adjusted=None, volume="10"):
    return dict(date=day, open=value, high=value, low=value, close=value, volume=volume,
                adjusted_close=adjusted or value)


def raw(row, **changes):
    return dict({k: v for k, v in row.items() if k != "adjusted_close"}, **changes)


class BarTests(unittest.TestCase):
    def test_precision_tail_cannot_turn_a_flat_return_into_a_confirmed_reversal(self):
        rows = [bar(d, p) for d, p in zip(DAYS, ["100", "101"])]
        reference = [raw(bar(d, p)) for d, p in zip(DAYS, ["100", "99.99999999999999"])]
        current = diagnose_bars(rows, sessions=DAYS, reference=reference)
        previous = diagnose_bars(rows, sessions=DAYS, reference=reference, schema=1)
        self.assertEqual(previous["closes"]["price_returns"]["direction_flips"], 1)
        self.assertEqual(current["closes"]["price_returns"]["direction_flips"], 0)
        self.assertEqual(current["closes"]["price_returns"]["over_one_bp"], 1)
        evidence = current["findings"]["precision_sensitive_direction_flip"]["largest"]
        self.assertTrue(evidence["literal_direction_flip"])
        self.assertLess(Decimal(evidence["reference_bp"]), 0)
        self.assertFalse(evidence["direction_flip"])

    def test_reported_gaps_agree_with_original_validation_and_exclude_undefined_factors(self):
        rows = [bar(d, p, a) for d, p, a in zip(DATES, ["100", "99", "100", "100"], ["100", "99", "100", "101"])]
        cash = [dict(date=DAYS[1], amount="1"), dict(date=DATES[2], amount="99")]
        checks = validate_history(rows, cash, [])
        a = diagnose_bars(rows, sessions=DATES, dividends=cash, splits=[])["adjustments"]
        self.assertEqual(a["checked"], checks["returns_checked"])
        self.assertEqual(a["backward_checked"], 2)
        self.assertEqual(a["economic_gaps_over_one_bp"], sum(f["reason"] == "return_gap" for f in checks["flags"]))
        self.assertEqual(a["factor_gaps_over_one_bp"], sum(f["reason"] == "factor_gap" for f in checks["flags"]))
        self.assertEqual(a["backward_gaps_over_one_bp"], 2)

    def test_tiny_breaches_do_not_display_as_exact_ten_bp_or_ten_percent(self):
        rows = [bar(d, "100") for d in DAYS]
        rows[1] = bar(DAYS[1], "100.10000000000001")
        other = [raw(bar(d, "100"), high="110.0000000000001") for d in DAYS]
        groups = diagnose_bars(rows, sessions=DAYS, reference=other)["findings"]
        self.assertGreater(Decimal(groups["close_over_ten_bp"]["largest"]["gap_bp"]), 10)
        self.assertGreater(Decimal(groups["extreme_ohl"]["largest"]["gap_bp_of_candidate"]), 1000)

    def test_missing_data_and_invalid_empty_ledger_are_distinguishable(self):
        report = diagnose_bars([], sessions=DAYS, reference=[])
        self.assertEqual(report["limitations"], ["candidate_incomplete", "reference_incomplete",
                                                  "actions_unavailable", "no_paired_intervals"])
        for bad in ("", {}, b""):
            with self.assertRaises(ValueError):
                diagnose_bars([], sessions=DAYS, dividends=bad, splits=[])
        for invalid in (True, 0, "1", 3):
            with self.assertRaises(ValueError):
                diagnose_bars([], sessions=DAYS, schema=invalid)

    def test_volume_ledger_has_its_own_direction_and_must_have_usable_dates(self):
        rows = [bar(d, "100") for d in DAYS]
        params = dict(sessions=DAYS, reference=[raw(b, volume="30") for b in rows],
                      candidate_volume_basis="as_traded_shares", reference_volume_basis="provider_post_split_shares",
                      dividends=[], splits=[])
        missing = diagnose_bars(rows, **params)
        self.assertIsNone(missing["volume"]["eras"][0]["split_hypothesis_ratio"])
        self.assertIn("volume_splits_unavailable", missing["limitations"])
        future = [dict(date=DATES[2], ratio="3")]
        report = diagnose_bars(rows, **params, volume_splits=future)
        self.assertEqual(report["volume"]["eras"][0]["within_one_percent_of_hypothesis"], 2)
        self.assertEqual(report["adjustments"]["splits"], 0)
        params.update(sessions=[DAYS[0], DATES[3]])
        invalid = diagnose_bars(rows, **params, volume_splits=future)
        self.assertIsNone(invalid["volume"]["eras"][0]["split_hypothesis_ratio"])

    def test_distinguish_conventions_even_with_simultaneous_split(self):
        # Prior price per new share 100, distribution 10, new price 99.
        def check(observed, amount="10"):
            rows = [bar(DAYS[0], "200", "100"), bar(DAYS[1], "99", observed)]
            return diagnose_bars(rows, sessions=DAYS, dividends=[dict(date=DAYS[1], amount=amount)],
                                 splits=[dict(date=DAYS[1], ratio="2")])

        backward = check("110")
        self.assertFalse(backward["research_authorized"])
        group = backward["findings"]["consistent_with_backward_adjustment"]
        self.assertEqual(group["resolution"], "convention_only")
        evidence = group["examples"][0]
        self.assertEqual((evidence["economic_bp"], evidence["observed_bp"], evidence["backward_bp"]),
                         ("900", "1000", "1000"))
        self.assertEqual(backward["adjustments"]["max_backward_gap_bp"], "0")
        for value, reason in (("109", "consistent_with_cash_reinvestment"), ("99", "possible_price_only"),
                              ("115", "unexplained_adjustment")):
            self.assertIn(reason, check(value)["findings"])
        self.assertIn("nonpositive_ex_basis", check("100", amount="100")["findings"])

    def test_missing_actions_are_not_empty_and_missing_intervals_never_bridge(self):
        bars = [bar(d, "100") for d in DATES if d != DAYS[1]]
        self.assertIsNone(diagnose_bars(bars, sessions=DATES)["adjustments"])
        with self.assertRaises(ValueError):
            diagnose_bars(bars, sessions=DATES, dividends=[])
        result = diagnose_bars(bars, sessions=DATES, dividends=[dict(date=d, amount="1") for d in DATES[:3]],
                               splits=[], reference=[raw(b) for b in bars])
        self.assertEqual(result["adjustments"]["unchecked_actions"], 3)
        self.assertEqual(result["adjustments"]["checked"], 1)
        self.assertEqual(result["closes"]["price_returns"]["compared"], 1)
        self.assertEqual(result["findings"]["repeated_raw_bar"]["count"], 2)
        self.assertEqual(result["coverage"]["reference"]["missing_examples"], [DAYS[1]])

    def test_fraction_boundaries_and_numeric_tail_preserve_originals(self):
        rows = [bar(d, "100") for d in DATES]
        values = ["100.00000000000003", "100.005", "100.00500001", "100.000000000000031"]
        other = [dict(date=d, close=p, volume="10") for d, p in zip(DATES, values)]
        before = json_bytes([rows, other])
        result = diagnose_bars(rows, sessions=DATES, reference=other)
        self.assertEqual(result["closes"]["unequal"], 4)
        self.assertEqual(result["closes"]["over_one_bp"], 0)
        groups = result["findings"]
        self.assertEqual(groups["close_cent_tail"]["count"], 1)
        self.assertEqual(groups["close_within_half_cent"]["count"], 2)
        self.assertEqual(groups["close_above_half_cent"]["count"], 1)
        self.assertEqual(groups["close_cent_tail"]["examples"][0]["reference"], other[0])
        self.assertEqual(before, json_bytes([rows, other]))
        self.assertEqual(json.loads(json_bytes(result)), result)

    def test_one_bp_boundary_and_low_price_half_cent_still_material(self):
        with localcontext(prec=3):
            rows = [bar(DAYS[0], "1.0001"), bar(DAYS[1], "1.000100000000000000000000000000001")]
            other = [raw(bar(d, "1")) for d in DAYS]
            result = diagnose_bars(rows, sessions=DAYS, reference=other)
        self.assertEqual(result["closes"]["over_one_bp"], 1)
        peak = result["closes"]["largest"]
        self.assertEqual(peak["precision"], "within_half_cent")
        self.assertGreater(Decimal(peak["gap_bp"]), 1)
        self.assertEqual(peak["date"], DAYS[1])

    def test_range_precision_is_independent_of_close_precision(self):
        rows = [dict(bar(day, "85"), high="86.79") for day in DAYS]
        other = [dict(date=d, close=p, volume="10") for d, p in zip(DAYS, ["86.79000000000001", "86.80"])]
        result = diagnose_bars(rows, sessions=DAYS, reference=other)
        self.assertEqual(result["closes"]["over_one_bp"], 2)
        self.assertEqual(result["closes"]["outside_range_over_one_bp"], 1)
        self.assertEqual(result["findings"]["cent_tail_outside_range"]["examples"][0]["date"], DAYS[0])
        self.assertEqual(result["findings"]["close_outside_other_range"]["examples"][0]["date"], DAYS[1])

    def test_direction_flip_and_neighboring_disputes_count_intervals_once(self):
        rows = [bar(d, p) for d, p in zip(DATES, ["100", "101", "99", "100"])]
        other = [raw(bar(d, p)) for d, p in zip(DATES, ["100", "99", "101", "100"])]
        result = diagnose_bars(rows, sessions=DATES, reference=other)
        closes = result["closes"]
        self.assertEqual(closes["price_returns"], dict(compared=3, over_one_bp=3, direction_flips=3))
        self.assertEqual(closes["outside_range_over_one_bp"], 2)
        peak = closes["largest"]
        self.assertEqual(peak["into"]["gap_bp"], "200")
        self.assertEqual(peak["out"]["closes"]["reference"], ["99", "101"])
        self.assertEqual(result["findings"]["price_return_direction_flip"]["count"], 3)

    def test_invalid_rows_break_pairs_extreme_low_and_stale_row_remain_visible(self):
        bars = [bar(d, "100", volume=str(i)) for i, d in enumerate(DATES, 1)]
        other = [raw(b) for b in bars]
        other[0]["low"] = "90"
        other[1]["low"] = "101"
        other[2]["low"] = "89.99"
        other[3]["volume"] = "3"
        result = diagnose_bars(bars, sessions=DATES, reference=other)
        self.assertEqual(result["coverage"]["reference"]["usable_sessions"], 3)
        self.assertEqual(result["closes"]["price_returns"]["compared"], 1)
        self.assertEqual(result["closes"]["extreme_ohl"], 1)
        self.assertEqual(result["findings"]["invalid_bar"]["examples"][0]["bar"], other[1])
        self.assertEqual(result["findings"]["repeated_close_volume"]["count"], 1)

    def test_split_volume_is_a_hypothesis_and_price_impact_uses_new_shares(self):
        rows = [bar(d, p, "50", v) for d, p, v in zip(DATES, ["150", "50", "100", "100"], ["15", "5", "10", "12"])]
        other = [raw(bar(d, p)) for d, p in zip(DATES, ["150", "51", "100", "100"])]
        splits = [dict(date=DAYS[1], ratio="3"), dict(date=DATES[2], ratio=".5")]
        report = diagnose_bars(rows, sessions=DATES, dividends=[], splits=splits, reference=other,
                               candidate_volume_basis="provider_post_split_shares", reference_volume_basis="as_traded_shares")
        self.assertTrue(report["volume"]["diagnostic_only"])
        eras = report["volume"]["eras"]
        self.assertEqual([e["split_hypothesis_ratio"] for e in eras], ["1.5", "0.5", "1"])
        self.assertEqual([e["within_one_percent_of_hypothesis"] for e in eras], [1, 1, 1])
        self.assertEqual(report["closes"]["largest"]["into"]["gap_bp"], "-200")
        self.assertEqual(report["adjustments"]["max_economic_gap_bp"], "0")

    def test_sample_limit_keeps_late_peak_and_counts(self):
        days = [f"2024-01-{i:02d}" for i in range(1, 9)]
        rows = [bar(d, "100") for d in days]
        other = [raw(bar(d, "90" if d != days[-1] else "80")) for d in days]
        results = [diagnose_bars(rows, sessions=days, reference=other, all_differences=x) for x in (False, True)]
        groups = [r["findings"]["close_over_ten_bp"] for r in results]
        self.assertEqual([len(g["examples"]) for g in groups], [5, 8])
        self.assertEqual([g["count"] for g in groups], [8, 8])
        self.assertEqual(groups[0]["largest"]["date"], days[-1])
        self.assertEqual(results[0]["coverage"], results[1]["coverage"])

    def test_duplicate_dates_and_malformed_actions_fail_closed(self):
        bars = [bar(d, "10") for d in DAYS]
        for rows in (bars[::-1], [bars[0]] * 2, [dict(bars[0], volume=2)]):
            with self.assertRaises(ValueError):
                diagnose_bars(rows, sessions=DAYS)
        for events in ([dict(date=DAYS[0], ratio="1")], [dict(date=DATES[-1], ratio="2")],
                       [dict(date=DAYS[0], ratio="2")] * 2):
            with self.assertRaises(ValueError):
                diagnose_bars(bars, sessions=DAYS, dividends=[], splits=events)


class DiagnosticReplayTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.base / "archive"
        self.key, self.manifest = capture(self.home, "EODHD", [eodhd(self.base)], END)
        self.scope = dict(symbols=["QQQ"], start=date.fromisoformat(DAYS[0]), through=END)

    def test_diagnose_cli_is_read_only_and_retains_unavailable_actions(self):
        reference, _ = capture(self.home, "Marilux", [marilux(self.base / "prices", ["QQQ"])], END)

        def files():
            return {p: digest(p.read_bytes()) for p in self.home.rglob("*") if p.is_file()}

        before = files()
        result = diagnose_snapshot(self.home, self.key, reference=reference, **self.scope)
        self.assertEqual(result["funds"]["QQQ"]["closes"]["compared"], 2)
        self.assertEqual(result["reference"]["snapshot"], reference)
        self.assertFalse(result["research_authorized"])
        args = ["quantlab", "history", "diagnose", self.key, "--reference", reference,
                "--symbols", "QQQ", "--start", DAYS[0], "--through", DAYS[1]]
        with patch.dict(os.environ, QL_HOME=str(self.home)), patch("sys.argv", args), redirect_stdout(StringIO()) as out:
            main()
        self.assertEqual(out.getvalue().encode(), json_bytes(result))
        single = diagnose_snapshot(self.home, reference, **self.scope)
        self.assertIsNone(single["funds"]["QQQ"]["adjustments"])
        self.assertIsNone(single["funds"]["QQQ"]["closes"])
        self.assertEqual(verify(self.home, self.key), self.manifest)
        self.assertEqual(files(), before)

    def test_snapshot_uses_later_reported_split_in_both_volume_directions(self):
        # Move the split outside a two-session price window, but inside the receipt.
        name = "QQQ-splits.json"
        data = json_bytes([dict(date=DATES[2], split="3/1")])
        (self.base / name).write_bytes(data)
        path = self.base / "receipt.json"
        receipt = json.loads(path.read_bytes())
        receipt["files"][name].update(through=DATES[2], received=DATES[2]+"T22:10:00Z", sha256=digest(data))
        path.write_bytes(json_bytes(receipt))
        key, _ = capture(self.home, "EODHD", [self.base], date.fromisoformat(DATES[2]))
        mar, _ = capture(self.home, "Marilux", [marilux(self.base / "prices", ["QQQ"])], END)
        for left, right, ratio in [(key, mar, "3"), (mar, key, "0.333333333333")]:
            out = diagnose_snapshot(self.home, left, reference=right, **self.scope)
            v = out["funds"]["QQQ"]["volume"]
            self.assertEqual(v["split_events"], {DATES[2]: "3"})
            self.assertEqual(v["eras"][0]["split_hypothesis_ratio"], ratio)
        original = diagnose_snapshot(self.home, key, reference=mar, schema=1, **self.scope)
        self.assertEqual(original["funds"]["QQQ"]["volume"]["eras"][0]["split_hypothesis_ratio"], "1")
        repeat = diagnose_snapshot(self.home, key, reference=self.key, **self.scope)
        self.assertIn("possible_reimport", repeat["funds"]["QQQ"]["limitations"])

    def test_disputed_or_missing_known_split_withholds_the_volume_hypothesis(self):
        mar, _ = capture(self.home, "Marilux", [marilux(self.base / "prices", ["QQQ"])], END)
        for day in DAYS:
            with patch.dict("quantlab.history_events._KNOWN_SPLITS", QQQ={day: Decimal("3")}):
                out = diagnose_snapshot(self.home, self.key, reference=mar, **self.scope)
            fund = out["funds"]["QQQ"]
            self.assertIn("volume_splits_unavailable", fund["limitations"])
            self.assertEqual(fund["volume"]["split_conflicts"][0]["date"], day)
            self.assertIsNone(fund["volume"]["eras"][0]["split_hypothesis_ratio"])
            self.assertEqual(fund["adjustments"]["splits"], 1)

    def test_staged_rows_invalid_absent_and_tampered(self):
        folder = self.base / "stage"
        folder.mkdir()
        name = "QQQ_day_raw_2024-01-02_2024-01-03.zip"
        with ZipFile(folder / name, "w") as z:
            z.writestr(name.replace(".zip", ".csv"), "date,open,high,low,close,volume\n"
                       "2024-01-02,99,99,0,99,5\n2024-01-03,99,99,99,99,5\n")
        key, manifest = stage(self.home, folder, END)
        scope = dict(self.scope, symbols=["QQQ", "BIL"], inventory=key)
        result = diagnose_snapshot(self.home, self.key, **scope)
        self.assertEqual(result["funds"]["QQQ"]["closes"]["compared"], 1)
        self.assertEqual(result["funds"]["BIL"]["coverage"]["reference"]["missing"], 2)
        (self.home / "history" / "objects" / manifest["files"][name]).write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            diagnose_snapshot(self.home, self.key, **scope)

    def test_scope_and_source_boundaries(self):
        for extra in [dict(reference=self.key), dict(inventory="bad", reference="bad"),
                      dict(gld_workbook=self.base / "missing"), dict(through=date(2024, 1, 4)),
                      dict(start=date(2024, 1, 1))]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                diagnose_snapshot(self.home, self.key, **(self.scope | extra))

    def test_sponsor_workbook_preserves_literal_cells_skips_holidays_and_rejects_formula(self):
        path = self.base / "archive.xlsx"

        def write(formula="", address="B2"):
            with ZipFile(path, "w") as z:
                z.writestr("xl/workbook.xml",
                           '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                           '<sheets><sheet name="US GLD Historical Archive" r:id="rId5"/></sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels",
                           '<Relationships><Relationship Id="rId5" Target="worksheets/sheet2.xml"/></Relationships>')
                values = ["Date", "Closing Price", "Daily Share Volume", "02-Jan-2024", "03-Jan-2024", "US Holiday"]
                z.writestr("xl/sharedStrings.xml", "<sst>" + "".join(f"<si>{v}</si>" for v in values) + "</sst>")
                z.writestr("xl/worksheets/sheet2.xml", '<sheet><sheetData>'
                           '<row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="H1" t="s"><v>2</v></c></row>'
                           f'<row><c r="A2" t="s"><v>3</v></c><c r="{address}">{formula}<v>99.00000000000001</v></c>'
                           '<c r="H2"><v>10</v></c></row>'
                           '<row><c r="A3" t="s"><v>4</v></c><c r="B3" t="s"><v>5</v></c><c r="H3" t="s"><v>5</v></c></row>'
                           '</sheetData></sheet>')

        write()
        self.assertEqual(gld_prices(path.read_bytes()), [dict(date=DAYS[0], close="99.00000000000001", volume="10")])
        scope = dict(self.scope, symbols=["GLD"], gld_workbook=path, gld_sha256=digest(path.read_bytes()))
        report = diagnose_snapshot(self.home, self.key, **scope)
        self.assertEqual(report["reference"]["workbook_sha256"], digest(path.read_bytes()))
        self.assertEqual(report["funds"]["GLD"]["coverage"]["reference"]["missing"], 1)
        for options in [dict(formula="<f>1</f>"), dict(formula="<v>123</v>"), dict(address="B3")]:
            write(**options)
            with self.assertRaises(ValueError):
                gld_prices(path.read_bytes())
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            diagnose_snapshot(self.home, self.key, **scope)
