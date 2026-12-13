"""Invented action decisions exercise immutable publication, scope and replay."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from quantlab import action_corrections as ac
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.history import capture, verify
from quantlab.records import now
from test_history import DAYS, END, eodhd


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.root = self.home / "history"
        self.key, self.manifest = capture(self.home, "EODHD", [eodhd(self.base, symbol="XHB")], END)
        self.path = self.base / "decision.json"
        self.file = self.base / "notice.pdf"
        self.file.write_bytes(b"example of revised issuer terms")
        self.doc = dict(file="notice.pdf", sha256=digest(self.file.read_bytes()), type="issuer",
                        url="https://example.org/notice", locator="page 1")
        self.row = dict(date=DAYS[1], kind="cash", before="1", after=None,
                        status="CORRECTED", reason="Issuer withdrew the payment", sources=[self.doc])

    def prepare(self, *rows, **changes):
        request = dict(schema=1, snapshot_sha256=self.key, symbol="XHB", previous_sha256=None,
                       decided_at_utc=now().isoformat(), changes=list(rows) or [self.row])
        request.update(changes)
        self.path.write_bytes(json_bytes(request))
        return self.path

    def cli(self, *args):
        with patch.dict("os.environ", QL_HOME=str(self.home)), redirect_stdout(StringIO()) as stream, \
                patch("sys.argv", ["quantlab", "action-corrections", *map(str, args)]):
            main()
        return json.loads(stream.getvalue())

    def test_full_chain_preserves_unedited_terms_reopens_and_revalidates(self):
        split = dict(self.row, kind="split", before="2", after="3")
        path = self.prepare(self.row, split)
        scan = self.cli("scan", path)
        self.assertEqual(ac.tips(self.home), {})
        first = self.cli("record", path)
        key = first["correction_sha256"]
        self.assertEqual(first, dict(scan, correction_sha256=digest(json_bytes(scan))))
        self.assertEqual(self.cli("record", path), first)
        self.assertEqual(first["effective_actions"]["dividends"], [])
        self.assertEqual(first["validation"]["status"], "REVIEW")
        self.assertFalse(first["research_authorized"])
        path = self.prepare(dict(self.row, after="1", status="OPEN"), previous_sha256=key)
        next_result = self.cli("record", path)
        tip = next_result["correction_sha256"]
        self.assertEqual(next_result["version"], 2)
        self.assertEqual(next_result["effective_actions"]["splits"][0]["ratio"], "3")
        self.assertEqual(next_result["effective_actions"]["dividends"][0]["amount"], "1")
        self.assertEqual(self.cli("list"), [dict(snapshot_sha256=self.key, symbol="XHB", correction_sha256=tip)])
        with self.assertRaisesRegex(ValueError, "Stale"):
            ac.review(self.home, self.prepare(previous_sha256=key), record=True)
        with self.assertRaisesRegex(ValueError, "Stale"):
            ac.review(self.home, self.prepare(previous_sha256=key))
        self.file.unlink()
        self.assertEqual(first, self.cli("replay", key))
        self.assertEqual(next_result, self.cli("replay", tip))
        self.assertEqual(verify(self.home, self.key), self.manifest)
        (self.root / "action-corrections" / key).write_bytes(b"changed")
        for operation in (lambda: ac.tips(self.home), lambda: ac.replay(self.home, tip)):
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                operation()

    def test_invalid_decisions_and_evidence(self):
        for suffix in ("?api_token=private", "#access_token=secret", "\n", "?signed=1", "\\example"):
            doc = dict(self.doc, url=self.doc["url"] + suffix)
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                ac.review(self.home, self.prepare(dict(self.row, sources=[doc])))
        for change in (dict(before="2"), dict(date="2024-01-06", before=None), dict(after="1.00"),
                       dict(status="OPEN"), dict(status="CONFIRMED"), dict(kind="unknown"), dict(reason=" "),
                       dict(kind="split", before="2", after="1"), dict(sources=[]),
                       dict(sources=[dict(self.doc, type="review")]), dict(sources=[dict(self.doc, file="../x")]),
                       dict(sources=[dict(self.doc, sha256="0" * 64)]), dict(after=1.01), dict(after="NaN")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ac.review(self.home, self.prepare(dict(self.row, **change)), record=True)
        for kwargs in (dict(decided_at_utc="2000-01-01T00:00:00Z"), dict(decided_at_utc="2999-01-01T00:00:00Z"),
                       dict(schema=True), dict(symbol="XSW"), dict(changes=[self.row, self.row])):
            with self.assertRaises(ValueError):
                ac.review(self.home, self.prepare(**kwargs))
        self.assertEqual(ac.tips(self.home), {})

    def test_rejects_provider_reuse_and_checks_evidence_of_superseded_entries(self):
        self.file.write_bytes((self.base / "XHB-div.json").read_bytes())
        self.doc["sha256"] = digest(self.file.read_bytes())
        with self.assertRaisesRegex(ValueError, "reused"):
            ac.review(self.home, self.prepare())
        self.file.write_bytes(b"original")
        sha = self.doc["sha256"] = digest(self.file.read_bytes())
        first = ac.review(self.home, self.prepare(), record=True)
        self.file.write_bytes(b"newer")
        self.doc["sha256"] = digest(self.file.read_bytes())
        revision = self.prepare(dict(self.row, status="CONFIRMED", after="1"), previous_sha256=first["correction_sha256"])
        second = ac.review(self.home, revision, record=True)
        self.assertEqual(second["validation"]["status"], "PASS")
        (self.root / "objects" / sha).unlink()
        with self.assertRaisesRegex(ValueError, "Missing history"):
            ac.replay(self.home, second["correction_sha256"])

    def test_insert_missing_cash_and_refuse_backdating(self):
        added = dict(self.row, date=DAYS[0], before=None, after="0.10")
        result = ac.review(self.home, self.prepare(added), record=True)
        self.assertEqual(result["effective_actions"]["dividends"][0]["amount"], "0.10")
        path = self.prepare(previous_sha256=result["correction_sha256"],
                            decided_at_utc=self.manifest["observed_at_utc"])
        with self.assertRaisesRegex(ValueError, "Decision time"):
            ac.review(self.home, path)
