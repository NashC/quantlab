import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import zlib

import duckdb

from quantlab import april_gap_review as gaps
from quantlab.codec import digest


class GapTests(TestCase):
    def test_positive_symbol_evidence_only(self):
        raw = (b"Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\r\n"
               b"20230406|AAA|0|0|10|Q,N\r\n20230406|BBB|0|0|0|Q\r\n2\r\n")
        with patch.object(gaps, "PIN", digest(raw)):
            self.assertEqual(gaps.finra(raw), {"AAA"})
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                gaps.finra(raw+b"x")
        for bad in (raw.replace(b"20230406", b"20230405"), raw[:-3]+b"3"):
            with patch.object(gaps, "PIN", digest(bad)), self.assertRaises(ValueError):
                gaps.finra(bad)

    def test_exact_single_session_even_with_duplicate_and_holiday(self):
        with duckdb.connect() as db:
            db.execute("""
              CREATE TABLE receipts AS SELECT * FROM (VALUES
                (1,'AAA','US','eod','a'),(2,'BBB','US','eod','b'),(3,'CCC','US','eod','c'))
                t(id,code,market,kind,sha256);
              CREATE TABLE prices AS SELECT id, d::DATE AS session, 10 AS close_price, 1 AS volume
                FROM (VALUES (1,'2023-04-05'),(1,'2023-04-10'),(1,'2023-04-10'),
                    (2,'2023-04-05'),(2,'2023-04-05'),(2,'2023-04-07'),
                    (3,'2023-04-05'),(3,'2023-04-06'),(3,'2023-04-10')) t(id,d)
            """)
            days = ["2023-04-05", "2023-04-06", "2023-04-10"]
            self.assertEqual(gaps.cohort(db, days, ["AAA","BBB","CCC"]), [("AAA",1,"a",1,3)])
            db.execute("INSERT INTO receipts VALUES (4,'AAA','US','eod','new')")
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                gaps.cohort(db, days, ["AAA"])
            with self.assertRaisesRegex(ValueError, "holiday"):
                gaps.cohort(db, days[:2], ["AAA"])

    def test_retry_requires_original_and_verified_neighbors(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.assertEqual(gaps.retry(root, "AAA", "first"), "unavailable")
        job = "eod US AAA"
        (root/"AAA.intent").write_text(json.dumps(dict(job=job,original="first",plan="p",day="2026-12-22")))
        (root/"AAA.intent").chmod(0o600)
        for days, expected in ((["2023-04-05","2023-04-10"],"gap_repeated"),
                               (["2023-04-05","2023-04-06","2023-04-10"],"row_returned_review")):
            raw = json.dumps([dict(date=d) for d in days]).encode()
            meta = dict(job=job,sha256=digest(raw),status="ok",reserved="2026-12-22T00:00:00Z")
            encoded = base64.b64encode(zlib.compress(raw)).decode()
            (root/"AAA.json").write_text(json.dumps(dict(meta=meta,zlib=encoded,plan="p")))
            (root/"AAA.json").chmod(0o600)
            self.assertEqual(gaps.retry(root,"AAA","first"),expected)
            with self.assertRaisesRegex(ValueError,"Different"):
                gaps.retry(root,"AAA","second")
