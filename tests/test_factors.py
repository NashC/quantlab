"""Synthetic checks for daily factor parsing and excess-return regressions."""

import io
import json
import unittest
from math import sqrt
from zipfile import ZIP_DEFLATED, ZipFile

from quantlab.factors import exposures, parse

THREE = b",Mkt-RF,SMB,HML,RF\r\n20240102, 1.5, -1, 0.00, 0.01\r\n"
FIVE = b",Mkt-RF,SMB,HML,RMW,CMA,RF\n20240102,1.5,-1,0,1,2,0.01\n"
NAME = "F-F_Research_Data_Factors_daily.csv"
DAYS = ["2024-01-" + d for d in ("02", "03", "04", "05", "08", "09", "10", "11")]


def archive(data, name=NAME, extra=False):
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as z:
        z.writestr(name, data)
        if extra:
            z.writestr("extra", b"extra")
    return output.getvalue()


def sample(five=False):
    # Eight orthogonal +/-1 sign columns including the intercept.
    def sign(i, k):
        return 1 if (i & k).bit_count() % 2 == 0 else -1

    names = ["Mkt-RF", "SMB", "HML"] + (["RMW", "CMA"] if five else [])
    rows, returns = [], {}
    for i, day in enumerate(DAYS):
        values = {k: sign(i, j) * .01 for j, k in enumerate(names, 1)}
        rf = .0001 * i
        rows.append({"date": day, "RF": rf, **values})
        returns[day] = rf + .001 + .002 * sign(i, 6) + sum(
            beta * values[name] for beta, name in zip((1, -.5, 0, 2, .75), names)
        )
    return rows, returns


class ImportTests(unittest.TestCase):
    def test_daily_files_use_percent_for_every_column(self):
        raw = (b"This file was created with the synthetic CRSP database.\r\n"
               b"The Tbill return is the simple daily rate\r\nTBill data.\r\n\r\n"
               + THREE + b"\r\nCopyright 2000 Eugene F. Fama and Kenneth R. French\r\n")
        self.assertEqual(parse(archive(raw)), [{
            "date": "2024-01-02", "Mkt-RF": .015, "SMB": -.01, "HML": 0, "RF": .0001,
        }])
        self.assertEqual(parse(FIVE), parse(archive(FIVE, "F-F_Research_Data_5_Factors_2x3_daily.csv")))
        self.assertEqual(parse(FIVE)[0]["CMA"], .02)

    def test_model_dates_and_weekly_rows_with_one_daily_pair(self):
        sparse = THREE + b"".join(f"202401{d:02},1,2,3,4\n".encode() for d in (3, 10, 17, 24, 31))
        for data in (THREE.replace(b"20240102", b"20240106"), FIVE.replace(b"20240102", b"19630628"),
                     THREE.replace(b"20240102", b"19260630"), sparse):
            with self.assertRaises(ValueError):
                parse(data)
        self.assertEqual(parse(THREE.replace(b"20240102", b"19260703"))[0]["date"], "1926-07-03")

    def test_archive_shape_and_compression_limits(self):
        for data in (archive(THREE, "../" + NAME), archive(THREE, extra=True), archive(FIVE),
                     archive(THREE)[:25], archive(THREE + b" " * (4 * 1024**2))):
            with self.assertRaises(ValueError):
                parse(data)

    def test_invalid_percentages_dates_sections_and_frequency(self):
        for value in (b"-99.99", b"-999.00", b"NaN", b"", b"inf", b"1%", b"1e-3"):
            with self.assertRaises(ValueError):
                parse(THREE.replace(b"1.5", value))
        for data in (THREE.replace(b"20240102", b"202401"), THREE.replace(b"20240102", b"19000102"), THREE.replace(b"0102", b"0230"),
                     THREE + THREE.splitlines()[1], THREE + b"20240101,1,2,3,4",
                     THREE + b"unrecognized data", THREE.replace(b"HML", b"SMB"),
                     THREE.replace(b"1.5,", b""), THREE.splitlines()[0],
                     THREE + b"".join(f"202401{d:02},1,2,3,4\n".encode() for d in (9, 16, 23, 30))):
            with self.assertRaises(ValueError):
                parse(data)


class ExposureTests(unittest.TestCase):
    def test_hand_computed_orthogonal_regression(self):
        for five in (False, True):
            rows, returns = sample(five)
            result = exposures(rows[::-1], returns)
            json.dumps(result, allow_nan=False)
            self.assertEqual(result["model"], "FF5" if five else "FF3")
            self.assertEqual(result["observations"], 8)
            self.assertEqual((result["start"], result["end"]), (DAYS[0], DAYS[-1]))
            df = 2 if five else 4
            self.assertEqual(result["residual_df"], df)
            self.assertAlmostEqual(result["alpha_daily"], .001)
            expected = {"Mkt-RF": 1, "SMB": -.5, "HML": 0}
            if five:
                expected.update(RMW=2, CMA=.75)
            self.assertEqual(expected.keys(), result["betas"].keys())
            for key, value in expected.items():
                self.assertAlmostEqual(result["betas"][key], value)
            explained = sum(x ** 2 for x in expected.values()) * .01**2
            self.assertAlmostEqual(result["r_squared"], explained / (explained + .002**2))
            self.assertAlmostEqual(result["residual_std_daily"], .002 * sqrt(8 / df))
            self.assertAlmostEqual(result["adjusted_r_squared"], 1 - (.002**2 * 7 / df) / (explained + .002**2))
            self.assertAlmostEqual(result["condition_number"], 100)

    def test_constant_excess_and_window_selection(self):
        rows, _ = sample()
        result = exposures(rows, {r["date"]: r["RF"] for r in rows[1:]})
        self.assertIsNone(result["r_squared"])
        self.assertIsNone(result["adjusted_r_squared"])
        self.assertEqual(result["observations"], 7)
        self.assertEqual(result["residual_std_daily"], 0)
        rounded = {r["date"]: r["RF"] + .001 for r in rows}
        self.assertIsNone(exposures(rows, rounded)["r_squared"])

    def test_missing_dates_mixed_schema_and_bad_values(self):
        rows, returns = sample()
        partial = rows[:2] + rows[3:]
        sparse = {r["date"]: returns[r["date"]] for r in partial}
        for factors, total in ((rows, sparse), (partial, returns), (partial, sparse),
                               (rows + rows[:1], returns), (rows, returns | {"2024-01-06": .01}),
                               (rows, dict(list(returns.items())[:4])),
                               (rows[:-1] + sample(True)[0][-1:], returns)):
            with self.assertRaises(ValueError):
                exposures(factors, total)
        for v in (True, "0.1", None, float("nan"), float("inf"), -1.1, 2.5):
            with self.assertRaises(ValueError):
                exposures(rows, returns | {DAYS[0]: v})
            with self.assertRaises(ValueError):
                exposures([rows[0] | {"HML": v}, *rows[1:]], returns)

    def test_singular_and_nearly_singular_design(self):
        rows, returns = sample()
        for change in (0, 1e-12):
            bad = [r | {"SMB": r["HML"] + (change if i == 0 else 0)} for i, r in enumerate(rows)]
            with self.assertRaisesRegex(ValueError, "conditioned"):
                exposures(bad, returns)
