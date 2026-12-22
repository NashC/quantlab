from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from quantlab import mandate_history as mh


class HistoryTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.rows = [dict(code=k, isin=v, identities=1) for k,v in mh.IDENTITIES.items()]
        self.enterContext(patch.object(mh.catalog, "_read", return_value=({"checkpoint":{}}, self.rows)))
        self.key = mh.build(self.folder, "catalog")

    def lookup(self, code, session, cutoff=None):
        return mh.history(self.folder,self.key,code,session,cutoff or session)["changes"]

    def test_effective_and_publication_boundaries(self):
        self.assertEqual(self.lookup("ERX","2020-03-31"), [])
        self.assertEqual(self.lookup("ERX","2020-04-01","2020-03-27"), [])
        event, = self.lookup("ERX","2020-04-01","2020-03-30")
        self.assertEqual((event["prior"],event["new"]),(3,2))
        self.assertEqual(self.lookup("ERY","2020-04-01")[0]["new"],-2)
        self.assertEqual(self.lookup("SVXY","2018-02-27"),[])
        self.assertEqual(self.lookup("SVXY","2018-02-28")[0]["new"],-.5)
        self.assertEqual(self.lookup("TFI","2025-06-01"),[])
        self.assertIn("ICE", self.lookup("TFI","2025-06-02")[0]["new"])
        self.assertEqual(self.lookup("GCC","2020-12-22"), [])
        self.assertEqual(self.lookup("GCC","2020-12-23")[0]["status"],"hold_identity")
        self.assertEqual(self.lookup("UNKNOWN","2021-01-05"),[])
        with self.assertRaisesRegex(ValueError,"As-of"):
            self.lookup("ERX","2020-03-31","2020-04-01")

    def test_confirmations_do_not_leak(self):
        self.assertEqual([r["status"] for r in self.lookup("GBTC","2024-01-11")],["announced"])
        self.assertEqual([r["status"] for r in self.lookup("GBTC","2024-02-26")],
                         ["announced","confirmed"])
        self.assertEqual(len(self.lookup("RUSL","2022-03-18")),2)
        self.assertEqual(self.lookup("RUSL","2022-03-21")[-1]["new"],"2.46712")

    def test_rebuild_and_integrity(self):
        self.assertEqual(mh.build(self.folder,"catalog"),self.key)
        self.rows[0]["isin"] = "reassigned"
        with self.assertRaisesRegex(ValueError,"directory identity"):
            mh.build(self.folder,"catalog")
        path = self.folder/(self.key+".mandates.sqlite")
        self.assertFalse(path.stat().st_mode & 0o077)
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"checksum"):
            self.lookup("ERX","2020-04-01")

    def test_exposure_combines_confirmation_and_notice(self):
        def priority(folder, key, root, on_fill):
            on_fill("2024-01-10",["GBTC"])
            on_fill("2024-01-11",["GBTC"])
            return dict(runs=["test"],total=2)
        with patch("quantlab.catalog_priority.priority",priority):
            result = mh.exposure(self.folder,self.key,self.folder)
        record, = [r for r in result["changes"] if r["code"]=="GBTC"]
        self.assertEqual((record["earlier"],record["on_or_after"]),(1,1))
