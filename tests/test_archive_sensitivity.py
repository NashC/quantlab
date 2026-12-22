from unittest import TestCase
from unittest.mock import patch

import duckdb
import numpy as np

from quantlab import archive_sensitivity as audit, archive_engine, rotation_dates


class SensitivityTests(TestCase):
    def test_cash_and_split_do_not_double_count(self):
        closes = np.array([[100.], [98.], [49.]])
        adjusted = np.array([[95.], [98.], [98.]])
        cash = np.array([[0.], [5.], [0.]])
        split = np.array([[1.], [1.], [2.]])
        base = np.array([[.03], [0.]])
        backward, vendor = audit._paths(closes, adjusted, cash, split, base)
        np.testing.assert_allclose(backward, [[98/95-1], [0.]])
        np.testing.assert_allclose(backward, vendor)
        with self.assertRaisesRegex(ValueError, "Economic returns"):
            audit._paths(closes, adjusted, cash, split, base+.00001)
        cash[2] = 1
        with self.assertRaisesRegex(ValueError, "overlapping"):
            audit._paths(closes, adjusted, cash, split, base)

    def test_extract_refuses_duplicate_or_shifted_rows(self):
        db = self.enterContext(duckdb.connect())
        db.execute("""
            CREATE TABLE receipts(id int, market varchar, code varchar);
            INSERT INTO receipts VALUES (1,'US','AAA');
            CREATE TABLE prices(id int, session date, close_price double, adjusted_close double);
            INSERT INTO prices VALUES (1,'2024-01-02',100,95),(1,'2024-01-03',98,98);
            CREATE TABLE distributions(id int, ex_date date, original_amount double, currency varchar);
            INSERT INTO distributions VALUES (1,'2024-01-03',5,'USD');
            CREATE TABLE splits(id int, ex_date date, terms varchar);
            CREATE TABLE listings(code varchar, name varchar, market varchar, addressable boolean);
            INSERT INTO listings VALUES ('AAA','Example','US',true);
        """)
        args = (db, ["2024-01-02","2024-01-03"], ["AAA"], np.array([[.03]]))
        result = audit._extract(*args)
        self.assertEqual(result[2:4], (1, 0))
        self.assertEqual(result[4][0]["date"], "2024-01-03")
        db.execute("INSERT INTO distributions SELECT * FROM distributions")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit._extract(*args)
        db.execute("DELETE FROM distributions; UPDATE prices SET session='2024-01-03'")
        with self.assertRaisesRegex(ValueError, "calendar"):
            audit._extract(*args)

    def test_checkpoint_mismatch_prevents_extraction(self):
        quality = dict(report_version=audit.world_quality.VERSION, research_authorized=False,
                       checkpoint=dict(receipt_lineage_sha256="original"))
        with patch.object(audit.dates, "verified_checkpoint", return_value=dict(responses=1)), \
                patch.object(audit.world_quality, "receipt_lineage", return_value=("other", None)), \
                patch.object(audit, "_extract") as extract:
            with self.assertRaisesRegex(ValueError, "Mismatched source"):
                audit._verified(None, quality, {}, [], None)
            extract.assert_not_called()

    def test_prior_close_and_attribution(self):
        spec = dict(start_year=2025, end_year=2025, lookback=63, top_n=1, fee_bp=10, frequency="monthly")
        days = rotation_dates.sessions(spec)
        entry = days.index(rotation_dates.entry(spec))
        symbols = ["AAA","BBB","CCC"]
        base = np.zeros((len(days)-1, 3))
        base[entry-1, 1] = .5  # fill-close information must not enter the first ranking
        base[entry, 1] = .02
        alt = base.copy()
        alt[entry-2, 1] = .03
        warnings = [dict(code=s, state="READY", warnings=["Empty div response"] if s=="BBB" else [])
                    for s in symbols]
        original = archive_engine.run(days, symbols, base, spec)
        results = audit.compare(days, dict(settings=spec, symbols=symbols), base, original,
                                dict(test=alt, identical=base), warnings,
                                dict(AAA="Vietnam Fund", BBB="Test ETN", CCC="ETF"))
        self.assertEqual(results["exclusions"]["explicit_etn_name"]["review_names"], {"BBB": "Test ETN"})
        self.assertEqual(audit._name_flags({"A": "Exchange-Traded Notes", "B": None, "C": "ETNA"}),
                         {"A"})
        self.assertEqual(results["alternatives"]["identical"]["ranking"]["changed_fills"], 0)
        test = results["alternatives"]["test"]
        self.assertEqual(test["ranking"]["changes"][0],
                         dict(date=days[entry], added=["BBB"], removed=["AAA"]))
        self.assertAlmostEqual(test["ending_dollars_from_marks"], 0)
        self.assertAlmostEqual(test["ending_dollars_from_reselection"],
                               test["change"]["strategy"]["ending_wealth"])
        removals = results["exclusions"]["empty_dividends"]
        self.assertEqual(removals["individual_removals"][0]["code"], "BBB")
        self.assertEqual(removals["individual_removals"][0]["slots"], removals["excluded_original_slots"])
