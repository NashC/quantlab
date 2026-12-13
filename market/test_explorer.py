"""Synthetic full-path page publication and browser fixtures."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import duckdb
import explorer
import historian


def page():
    days = [(date(2024, 4, 1) + timedelta(days=i)).isoformat() for i in range(18)]
    base = dict(ticker="AAA.US", first=days[0], last=days[-1], intake="REVIEW",
                status="BLOCKED", blockers=["</script><img src=bad>"], warnings=["Review"],
                prices=[[d, str(90+i), str(85+i), 100] for i,d in enumerate(days) if i!=2],
                missing=[days[2]], excluded=[days[2]], flags=[[days[3],"return gap","2.3",""]],
                cash=[[days[1],"0.25","0.125","USD",days[4],None,None]], splits=[[days[4],"2/1"]],
                receipt="b"*64, snapshot="a"*64, captured=days[-1], volume="example",
                endpoints=[], comparisons=[dict(other="c"*64, overlap=3, raw_changes=0,
                    adjusted_changes=1, first_difference=days[1],
                    dividends=dict(window=[days[0],days[-1]],changed_dates=[days[4]]),
                    splits=dict(window=None,changed_dates=[]))])
    second = dict(base, ticker="BBB.US", status="REFERENCE_CANDIDATE", blockers=[], warnings=[],
                  first=days[0], last=days[0], prices=[[days[0],"1","1",2]], missing=[],
                  excluded=[], flags=[], cash=[], splits=[], comparisons=[])
    return explorer.render([base, second])


class ExplorerTests(unittest.TestCase):
    def test_safe_embedding(self):
        html = page()
        self.assertIn(r"\u003c/script>", html)
        self.assertNotIn("<img src=bad>", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("@DIGEST@", html)
        self.assertNotIn("innerHTML", html)

    def test_publication(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        dest = work / "private.html"
        dbfile = work / "store.duckdb"
        with duckdb.connect(str(dbfile)) as db:
            for table, schema in historian.SCHEMA.items():
                db.execute(f"CREATE TABLE {table} ({schema})")
            db.execute("""INSERT INTO prices VALUES
                ('x','AAA.US','2000-01-03',1,1,1,1.0000000000000001,1,2),
                ('y','AAA.US','2000-01-03',1,1,1,444,1,2)""")
            db.execute("INSERT INTO splits VALUES ('y','AAA.US','2000-01-03','2/1','2')")
        inspection = dict(snapshot="x", status="BLOCKED", blockers=["Verify"], warnings=[],
                          research_authorized=False, missing_dates=[], comparisons=[], gap_ranges=[])
        self.enterContext(patch.object(explorer,"screen",return_value=dict(funds={"AAA.US":inspection})))
        fund = dict(evidence={}, status="REVIEW", validation={"flags":[]},
                    coverage=dict(expected_first="2000-01-03",expected_last="2000-01-03",missing_sessions=0))
        names = [f"AAA-{kind}.json" for kind in ("eod","div","splits")]
        source = dict(volume_basis="test",files={key:key for key in names+["receipt.json"]})
        manifest = dict(sources=[source], funds={"AAA":fund})
        meta = dict(first="2000-01-03",through="2000-01-03",rows=1,received="2000-01-04")
        receipt = dict(files={name:meta for name in names}, completed="2000-01-05")
        self.enterContext(patch.object(explorer,"read",side_effect=[manifest,receipt]))
        before = dbfile.read_bytes()
        self.assertFalse(explorer.publish(dbfile,dest)["research_authorized"])
        self.assertEqual(dbfile.read_bytes(),before)
        self.assertEqual(dest.stat().st_mode & 0o777,0o600)
        raw = dest.read_text().split('id="data">')[1].split("</script>")[0]
        item, = json.loads(raw)
        self.assertEqual(item["prices"],[["2000-01-03","1.0000000000000001","1",2]])
        self.assertEqual(item["splits"],[])
        with self.assertRaisesRegex(ValueError,"fresh"):
            explorer.publish(dbfile,dest)
        inspection["research_authorized"] = True
        with self.assertRaisesRegex(ValueError,"approval"):
            explorer.publish(dbfile,work / "fail.html")
        self.assertFalse((work / "fail.html").exists())
        with self.assertRaisesRegex(ValueError,"private"):
            explorer.publish(dbfile,explorer.HERE / "private.html")
