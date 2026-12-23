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

    def test_new_identity_coverage_and_chronology(self):
        for day, notice in NOTICES.items():
            if not notice["verified"] or day == runner.dated_additions.EFFECTIVE:
                continue
            self.assertEqual({k for k, v in runner.IDENTITIES.items() if v[0] == day},
                             set(notice["added"]))
            for code in notice["added"]:
                _, _, _, _, _, known, *sources = runner.IDENTITIES[code]
                self.assertLess(known, notice["announced"])
                self.assertGreaterEqual(len(sources), 2)
                with self.assertRaisesRegex(ValueError, "evidence too late"):
                    runner._identity(None, code, known)

    def test_no_backdating_the_post_split_isin(self):
        with duckdb.connect() as db:
            db.execute(world_database.DDL)
            db.execute("""INSERT INTO listings
                (market,code,name,venue,isin,currency,asset_class,addressable) VALUES
                ('US','SMCI','Super Micro Computer Inc','NASDAQ','US86800U3023','USD','Common Stock',true)""")
            db.execute("INSERT INTO receipts(id,kind,market,code) VALUES (1,'splits','US','SMCI')")
            announced = NOTICES["2024-03-18"]["announced"]
            with self.assertRaisesRegex(ValueError, "identifier change"):
                runner._identity(db, "SMCI", announced)
            db.execute("INSERT INTO splits(id,ex_date,terms) VALUES (1,'2024-10-01','10.000000/1.000000')")
            identity = runner._identity(db, "SMCI", announced)
            self.assertEqual(identity["isin"], "US86800U1043")
            self.assertEqual(identity["archive_isin"], "US86800U3023")
            self.assertGreater(identity["split_session"], "2024-04-18")
            db.execute("UPDATE splits SET terms='2.000000/1.000000'")
            with self.assertRaisesRegex(ValueError, "identifier change"):
                runner._identity(db, "SMCI", announced)

    def test_legacy_label_and_duplicate_venue(self):
        with duckdb.connect() as db:
            db.execute(world_database.DDL)
            db.execute("""INSERT INTO listings
                (market,code,name,venue,isin,currency,asset_class,addressable) VALUES
                ('US','APO','Apollo Global Management LLC Class A','NYSE','US03769M1062','USD','Common Stock',true),
                ('US','CRH','CRH PLC','NYSE','IE0001827041','USD','Common Stock',true),
                ('US','CRHCF','CRH plc','PINK','IE0001827041','USD','Common Stock',true)""")
            identity = runner._identity(db, "APO", NOTICES["2024-12-23"]["announced"])
            self.assertEqual(identity["name"], "Apollo Global Management, Inc.")
            self.assertEqual(identity["share_class"], "Common")
            self.assertNotEqual(identity["archive_name"], identity["name"])
            with self.assertRaisesRegex(ValueError, r"ambiguous.*CRH .*CRHCF \(PINK\)"):
                runner._identity(db, "CRH", NOTICES["2025-12-22"]["announced"])

    def test_palantir_exchange_transfer_not_backdated(self):
        with duckdb.connect() as db:
            db.execute(world_database.DDL)
            db.execute("""INSERT INTO listings
                (market,code,name,venue,isin,currency,asset_class,addressable) VALUES
                ('US','PLTR','Palantir Technologies Inc.','NASDAQ','US69608A1088','USD','Common Stock',true)""")
            announced = NOTICES["2024-09-23"]["announced"]
            identity = runner._identity(db, "PLTR", announced)
            self.assertEqual(identity["venue"], "NYSE")
            self.assertEqual(identity["archive_venue"], "NASDAQ")
            self.assertEqual(identity["transfer_session"], "2024-11-26")
            self.assertTrue(all("pltr-20241231" not in x for x in identity["sources"]))
            self.assertIn("pltr-20241231", identity["archive_sources"][0])
            db.execute("UPDATE listings SET venue='PINK'")
            with self.assertRaisesRegex(ValueError, "changed"):
                runner._identity(db, "PLTR", announced)

    def test_expand_energy_aliases_and_warrants_remain_blocked(self):
        with duckdb.connect() as db:
            db.execute(world_database.DDL)
            db.execute("""INSERT INTO listings
                (market,code,name,venue,isin,currency,asset_class,addressable)
                SELECT 'US',unnest(['EXE','CHK','EXEEW','EXEEZ','EXEEL']),
                       'Expand Energy Corporation','NASDAQ','US1651677353','USD','Common Stock',true""")
            with self.assertRaisesRegex(ValueError, "ambiguous.*CHK .*EXE .*EXEEL .*EXEEW .*EXEEZ"):
                runner._identity(db, "EXE", NOTICES["2025-03-24"]["announced"])
