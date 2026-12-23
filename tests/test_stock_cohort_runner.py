from contextlib import nullcontext
from datetime import date
from decimal import Decimal
from fractions import Fraction
import json
from unittest import TestCase
from unittest.mock import patch

import duckdb

from quantlab import stock_cohort_runner as runner, world_database
from quantlab.explore import sessions_for
from quantlab.stock_notices import NOTICES


class CohortTests(TestCase):
    def test_frozen_denominator_and_blocked_missing_or_unverified(self):
        with patch.dict(NOTICES, {}, clear=True):
            rows = runner.run()
        self.assertEqual(len(rows), 12)
        self.assertEqual([r["effective"] for r in rows], sorted(set(runner.SESSIONS)))
        self.assertTrue(all(r["state"] == "BLOCKED" and r["reasons"] for r in rows))
        notice = dict(added=[], announced="2025-06-02", verified=False, removed=[], source="https://press.spglobal.com/2025-06-02-test")
        self.assertEqual(runner._screen("2025-06-23", notice)["state"], "BLOCKED")
        notice["verified"] = True
        self.assertEqual(runner._screen("2025-06-23", notice)["state"], "EMPTY")

    def test_incomplete_duplicate_unknown_and_late(self):
        day = "2023-09-18"
        for change in (dict(removed=["ABNB","NWL"]), dict(removed=[]), dict(source="test"), dict(added=["BX"]), dict(added=["ABNB", "BX", "BX"]),
                       dict(added=["ABNB", "BX", "OTHER"]), dict(announced=day)):
            with self.subTest(change=change):
                row = runner._screen(day, dict(NOTICES[day], **change))
                self.assertEqual(row["state"], "BLOCKED")
                self.assertNotIn("prices", row)

    def test_whole_event_with_issuer_and_benchmark_checks(self):
        days = sessions_for(date(2023, 9, 18), date(2023, 10, 17))
        day = days[0]
        with duckdb.connect() as db, patch.object(runner.pilot_projection, "open_panel",
                                                  return_value=nullcontext(db)):
            db.execute(world_database.DDL)
            for i, code in enumerate(("ABNB", "BX", "SPY")):
                _, name, venue, isin, *_ = runner.IDENTITIES[code]
                db.execute("""INSERT INTO listings
                    (market,code,name,venue,isin,currency,asset_class,addressable)
                    VALUES ('US',?,?,?,?,'USD',?,TRUE)""",
                    [code, name or "SPDR", venue, isin, "ETF" if i == 2 else "Common Stock"])
                for j, kind in enumerate(("eod", "splits", "div")):
                    db.execute("""INSERT INTO receipts
                        (id,job,market,code,kind,source_rows,intake_state,issues)
                        VALUES (?,?,'US',?,?,?,?,?)""",
                        [3*i+j, kind+" US "+code, code, kind, 0 if j else 22,
                         "REVIEW" if j else "STORED", '{"empty":1}' if j else "{}"])
                # Large price move into purchase cannot affect the result.
                closes = [30, 10]+[12-i]*20
                db.execute("""INSERT INTO prices
                    (id,session,open_price,low,high,close_price,adjusted_close,volume)
                    SELECT ?,unnest(?::DATE[]),10,9,31,unnest(?),unnest(?),1""",
                    [3*i, days, closes, closes])
            row = runner._screen(day, NOTICES[day])
            self.assertEqual(row["state"], "COMPLETE", row["reasons"])
            json.dumps(row)
            self.assertEqual(row["days"], days)
            self.assertEqual((row["purchase"], row["sale"]), (days[1], days[-1]))
            self.assertEqual(set(row["prices"]), {"ABNB", "BX", "SPY"})
            for label, gross in (("additions", Fraction(23, 20)), ("benchmark", 1)):
                actual = Decimal(row[label]["net_return"])
                expected = gross*Fraction(1999, 2001)-1
                # The 140-step fee bisection leaves up to 2**-140 of capital idle.
                self.assertLess(abs(Fraction(actual)-expected), Fraction(1, 10**40))
            for change in ("INSERT INTO splits(id,ex_date) VALUES (7,'2023-09-20')",
                           "DELETE FROM prices WHERE id=0 AND session='2023-09-21'",
                           "INSERT INTO listings SELECT * FROM listings WHERE code='BX'"):
                db.execute("BEGIN")
                db.execute(change)
                row = runner._screen(day, NOTICES[day])
                self.assertEqual(row["state"], "BLOCKED")
                self.assertNotIn("prices", row)
                db.execute("ROLLBACK")
