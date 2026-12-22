import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from quantlab import quality_snapshot as snap, quality_release as release


class SnapshotTests(unittest.TestCase):
    def test_copy_and_recheck(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"original"
            source.mkdir(mode=0o700)
            path=source/"ledger.db"
            path.write_bytes(b"private")
            path.chmod(0o600)
            raw=snap.json_bytes(dict(schema=1,members=snap.fileset(source)))
            (source/"manifest.json").write_bytes(raw)
            key=snap.digest(raw)
            target=snap.install(source,key,root/"store")
            self.assertEqual(target,snap.install(source,key,root/"store"))
            self.assertEqual((target/path.name).read_bytes(),path.read_bytes())
            with self.assertRaises(ValueError):
                snap.install(source,key,root/"Dropbox"/"store")
            (target/path.name).write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                snap.install(source,key,root/"store")
            (target/path.name).unlink()
            (target/path.name).symlink_to(path)
            with self.assertRaises(ValueError):
                snap.verify(target,key)

    def test_inventory(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"prices").write_bytes(b"abc")
            (root/"token.txt").write_text("excluded")
            (root/"link").symlink_to(root/"prices")
            db=sqlite3.connect(":memory:")
            try:
                out=snap.scan(db,{"research":root})
                self.assertEqual((out["files"],out["bytes"]),(1,3))
                self.assertEqual(db.execute("select sha256 from files").fetchone()[0],snap.digest(b"abc"))
            finally:
                db.close()

    def test_grade(self):
        complete=["matched"]*3
        def classify(states=complete,history=True,independent=True,settled=True,mandate=True):
            return release.classify("issuer_reviewed",states,history,independent,settled,mandate)
        self.assertEqual(classify(),"Gold")
        self.assertEqual(classify(["conflict","missing","missing"]),"Quarantine")
        self.assertEqual(classify(["matched","matched","partial"]),"Bronze")
        self.assertEqual(classify(independent=False),"Bronze")
        self.assertEqual(classify(history=False),"Silver")
        self.assertEqual(classify(settled=False),"Silver")
        self.assertEqual(classify(mandate=False),"Silver")

    def test_partial_event_coverage(self):
        f=dict(checked=1,matched=1,expected=120,conflicts=[],covered_sessions=1,complete=True)
        self.assertEqual(release.field_state(f),"partial")
        f["covered_sessions"]=120
        self.assertEqual(release.field_state(f),"matched")
        f["provisional"]=True
        self.assertEqual(release.field_state(f),"partial")
        f["conflicts"]=["difference"]
        self.assertEqual(release.field_state(f),"conflict")
        self.assertEqual(release.field_state({}),"missing")

    def test_destination_alias(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            synced=root/"dropbox - personal"
            synced.mkdir()
            (root/"alias").symlink_to(synced)
            with self.assertRaises(ValueError):
                snap.destination(root/"alias"/"store")
            (root/".git").mkdir()
            with self.assertRaises(ValueError):
                snap.destination(root/"store")
