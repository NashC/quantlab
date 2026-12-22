from collections import defaultdict
import sqlite3
import unittest

from quantlab import security_registry as registry


def item(code="OLD",isin="US0378331005",ordinal=0):
    return dict(code=code,isin=isin,identities=1,review="unreviewed",receipt_hash="a"*64,ordinal=ordinal)


class RegistryTest(unittest.TestCase):
    def test_isin(self):
        self.assertTrue(registry.valid_isin("US0378331005"))
        for s in ("US0378331001","US037833100","us0378331005","",None):
            self.assertFalse(registry.valid_isin(s))

    def test_stability_and_aliases(self):
        rows = [item(),item("NEW",ordinal=1)]
        a,b = list(registry.identities(rows,[],defaultdict(set)))
        self.assertNotEqual(a[1],b[1])
        self.assertEqual(a[2],"quarantine")
        a,b = list(registry.identities(rows,[("OLD","NEW")],defaultdict(set)))
        self.assertEqual(a[1],b[1])
        self.assertNotEqual(a[3],b[3])
        later = item("REBRANDED",ordinal=300)
        self.assertEqual(a[1],next(registry.identities([later],[],defaultdict(set)))[1])

    def test_conflicts(self):
        for entry in (item("GOOL"),item("AAPB"),item("TIER"),item(isin=None)):
            row = next(registry.identities([entry],[],defaultdict(set)))
            self.assertEqual(row[2],"quarantine")
            self.assertTrue(row[1].startswith("pending-"))

    def test_third_listing_blocks_pair(self):
        rows = [item(),item("NEW",ordinal=1),item("OTHER",ordinal=2)]
        values = list(registry.identities(rows,[("OLD","NEW")],defaultdict(set)))
        self.assertEqual(len({r[1] for r in values}),3)
        self.assertTrue(all(r[2]=="quarantine" for r in values))

    def test_asof(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        registry.schema(db)
        db.execute("INSERT INTO securities VALUES('s',NULL,'directory_only')")
        db.execute("""INSERT INTO listings(code,security_id,history_verified) VALUES('OLD','s',0)""")
        db.execute("""INSERT INTO mandates VALUES('OLD','s','2024-01-01','2024-01-04',
                  'source','daily_target','1','2','announced')""")
        self.assertFalse(registry.changes(db,"s","2024-01-04","2024-01-01"))
        self.assertFalse(registry.changes(db,"s","2024-01-03","2024-01-02"))
        self.assertEqual(len(registry.changes(db,"s","2024-01-04","2024-01-02")),1)
        db.execute("UPDATE securities SET identity_status='quarantine'")
        self.assertFalse(registry.changes(db,"s","2024-01-04","2024-01-02"))
        with self.assertRaises(ValueError):
            registry.changes(db,"s","2024-01-03","2024-01-04")
