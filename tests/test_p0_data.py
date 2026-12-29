import unittest
from fractions import Fraction

import duckdb
import pandas as pd
import numpy as np

from quantlab import gold_rebuild as gold
from quantlab.volume_basis import Basis, history_basis


class DataTests(unittest.TestCase):
    def test_split_invariance_and_ex_day(self):
        for n, d in [(1, 10), (10, 1), (3, 2)]:
            b = Basis(
                "2026-02-01",
                [
                    ("2020-06-01", "4/1"),
                    ("2024-05-10", f"{n}/{d}"),
                    ("2026-02-02", "99/1"),
                ],
            )
            self.assertEqual(b.factor("2020-05-29"), Fraction(4 * n, d))
            self.assertEqual(b.shares("2020-05-29", 400 * n // d) * 40, 4000)
            self.assertEqual(b.shares("2020-06-01", 400 * n // d) * 10, 4000)
            frame = pd.DataFrame(dict(id=1, i=[0, 1], volume=400 * n // d))
            actual = gold.normalize(frame, ["2020-05-29", "2020-06-01"], {1: b})
            np.testing.assert_array_equal(actual, [100.0, 400.0])
        for terms in ["0/1", "1/-2", "1/1/1"]:
            with self.assertRaises(ValueError):
                Basis("2020-01-01", [("2019-05-01", terms)])
        with self.assertRaises(ValueError):
            Basis("2020-01-01", [("2019-05-01", "2/1")] * 2)
        with self.assertRaises(ValueError):
            history_basis(
                dict(
                    receipts=[
                        dict(kind="eod", received="2020-01-01"),
                        dict(kind="splits", received="2019-01-01", source_rows=0),
                    ],
                    splits=[],
                )
            )

    def test_verified_dividend_and_rounding(self):
        b = pd.DataFrame(
            dict(
                id=1,
                i=range(3),
                volume=200,
                recovered=False,
                status=[9, 10, 11],
                px=[100.0, 100.485, 100.485],
                adj=[0.0099, 0.0100485, 0.0100],
                ret=[0.0, 0.01485, 0.0],
            )
        )
        self.assertEqual(gold.accepted(b, {(1, 1): 1.0}).tolist(), [True, True, False])
        self.assertFalse(gold.accepted(b, {(1, 1): 0.5})[1])
        b.loc[1, "adj"] = 0.0101
        b.loc[2, "px"] = 100.485 * 0.996
        b.loc[2, "ret"] = -0.004
        self.assertTrue(gold.accepted(b, {})[2])
        self.assertFalse(gold.accepted(b, {(1, 2): None})[2])
        b.loc[2, "ret"] = -0.01
        self.assertFalse(gold.accepted(b, {})[2])

    def test_scope(self):
        with duckdb.connect() as db:
            db.execute(
                """create table records as select *,date '2018-01-03' as fill from (values
            (1,'US','USD','SPY','US78462F1030'),(2,'MX','MXN','SPY','US78462F1030'),
            (3,'US','USD','OLD',null),(4,'US','USD','XYZ',''),(5,'US','USD','XYZ',''),
            (6,'MX','USD','SPY','US78462F1030')) t(id,market,currency,code,isin)"""
            )
            a = db.sql(gold.scoped("records")).order("id").df()
            self.assertEqual(a.isin_lines.tolist(), [1, 1, 0, 0, 0, 1])
            self.assertEqual(a.global_isin_lines.tolist(), [3, 3, 0, 0, 0, 3])
            self.assertEqual(
                db.sql(gold.scoped("records", True))
                .order("id")
                .df()
                .isin_lines.tolist(),
                [1, 1, 1, 0, 0, 1],
            )

    def test_252_session_dividend_window(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        days = pd.bdate_range("2018-01-02", periods=254).strftime("%Y-%m-%d").tolist()
        for cash in [1.0, 2.0]:
            with TemporaryDirectory() as tmp, duckdb.connect() as db:
                folder = Path(tmp)
                b = pd.DataFrame(
                    dict(
                        id=1,
                        i=range(254),
                        volume=200,
                        recovered=False,
                        status=9,
                        px=100.0,
                        adj=100.0,
                        ret=0.0,
                    )
                )
                b.loc[127:, "px"] = 101.5 - cash
                b.loc[127:, "adj"] = 100 * (101.5 - cash) / (100 - cash)
                b.loc[127, ["status", "ret"]] = [10, 0.015]
                a = pd.DataFrame(
                    [
                        dict(
                            id=1,
                            ex_date=days[127],
                            events=1,
                            kind="cash",
                            amount=cash,
                            wrong_unit=False,
                        )
                    ]
                )
                db.from_df(b).write_parquet(str(folder / "bars-0.parquet"))
                db.from_df(a).write_parquet(str(folder / "actions.parquet"))
                rows = gold.build(
                    db,
                    folder,
                    days,
                    [253],
                    {1: Basis("2026-01-01", [("2023-01-01", "2/1")])},
                    folder / "out",
                )
                self.assertFalse(rows.old_exact.item())
                self.assertAlmostEqual(rows.momentum_252.item(), 0.015)
                self.assertAlmostEqual(rows.adv.item(), (101.5 - cash) * 100)
                # A retroactive change in the provider's share unit must leave
                # the entire rebuilt signal row identical except for legacy ADV.
                for shares, terms in [(10, "1/10"), (150, "3/2"), (5000, "50/1")]:
                    b["volume"] = shares
                    db.from_df(b).write_parquet(str(folder / "bars-0.parquet"))
                    changed = gold.build(
                        db, folder, days, [253],
                        {1: Basis("2026-01-01", [("2023-01-01", terms)])},
                    )
                    pd.testing.assert_frame_equal(
                        rows.drop(columns="old_adv"),
                        changed.drop(columns="old_adv"),
                        check_exact=True,
                    )
