from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quantlab.archive_exits import register
from quantlab.lifecycle_qualification import decision, settlement_state, source


class TestLifecycle(unittest.TestCase):
    def setUp(self):
        self.events = {e.code:dict(e._asdict(), linkage="matched") for e in register()}

    def test_notice_cutoff(self):
        notices = [("2023-04-18","2023-06-08","call","notice")]
        for prior in ("2023-04-17","2023-04-18"):
            self.assertEqual(decision(prior,"2023-04-19",notices),
                             decision(prior,"2023-04-19",[]))
        self.assertEqual(decision("2023-05-31","2023-06-01",notices)[:2],
                         ("excluded","announced_call"))
        self.assertEqual(decision("2023-06-07","2023-06-08",notices)[:2],
                         ("excluded","call"))
        with self.assertRaises(ValueError):
            decision("2023-06-01","2023-06-01",notices)

    def test_known_cash_only(self):
        event = self.events["NIB"]
        self.assertEqual(settlement_state(event,"2023-04-15"),("unknown",None))
        self.assertEqual(settlement_state(event,"2023-06-13"),("pending",None))
        self.assertEqual(settlement_state(event,"2023-06-14"),("unit_cash","35.6096"))
        for changes in (dict(terms_known="2023-06-15"),dict(usd=""),dict(terms_source=""),
                        dict(linkage="identifier_conflict")):
            self.assertIsNone(settlement_state(dict(event,**changes),"2023-06-14")[1])

    def test_no_guessed_merger_or_distribution(self):
        self.assertEqual(settlement_state(self.events["SLY"],"2025-01-01"),
                         ("successor_review",None))
        self.assertEqual(settlement_state(self.events["JHME"],"2025-01-01"),
                         ("unpriced",None))

    def test_reject_tampering(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for suffix,content in ((".sqlite",b"changed"),(".json",b'{"sqlite_sha256":"stale"}')):
                path = folder/("input"+suffix)
                path.write_bytes(content)
                path.chmod(0o600)
            with self.assertRaisesRegex(ValueError,"Changed SQLite file"):
                source(folder,"input")
