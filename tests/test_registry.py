"""Private dashboard index using invented archive events only."""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fixtures.registry_archive import make_archive, replay
from quantlab.cli import main
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, Stage
from quantlab.dashboard import archived, render, render_registry
from quantlab.dashboard.demo import demo_files
from quantlab.records import attempt, complete, now, publish, read_json, record, run_path


class RegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = demo_files()

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.home = self.directory / "archive"

    def cli(self, *args):
        with (patch.dict(os.environ, QL_HOME=str(self.home)),
              patch.object(sys, "argv", ["quantlab", "dashboard", "--registry", *args]),
              redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
            main()

    def test_private_cli_preserves_archive_and_requires_an_exclusive_destination(self):
        run = make_archive(self.home, self.demo)
        decision = read_json(run / "03-decision.json")
        receipt = read_json(run / "02-completed.json")
        later = replay(self.home, run, receipt["snapshot_sha256"], receipt["artifacts"])

        def hashes():
            return {p: digest(p.read_bytes()) for p in self.home.rglob("*") if p.is_file()}

        before = hashes()
        out = self.directory / "registry.html"
        self.cli("--out", str(out))
        self.assertEqual(out.stat().st_mode & 0o777, 0o600)
        page = out.read_text()
        for text in ("Archived", "Synthetic screen", "Stop", later.name, decision["replay_run_id"],
                     decision["report_sha256"], "--run " + run.name, "80/20 mix"):
            self.assertIn(text, page)
        self.assertNotIn("<script", page)
        self.assertNotIn("Invented private report.", page)
        self.assertNotIn(decision["note"], page)
        view = archived(self.home, run.name)
        self.assertEqual(view["ownerDecision"]["replay_run_id"], decision["replay_run_id"])
        self.assertEqual(view["replay"], later.name)
        self.assertNotIn(decision["note"], render(view))
        for args in (("--run", run.name), ("--out", str(out)), ("--out", str(self.home / "index.html"))):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.cli(*args)
        self.assertEqual(hashes(), before)

    def test_linked_pages_are_private_and_never_replace_a_folder(self):
        run = make_archive(self.home, self.demo)
        folder = self.directory / "views"
        self.cli("--pages", str(folder))
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual({p.name for p in folder.iterdir()}, {"index.html", run.name + ".html"})
        self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600 for p in folder.iterdir()))
        self.assertIn(f'href="{run.name}.html"', (folder / "index.html").read_text())
        self.assertIn('"linkedRegistry":true', (folder / (run.name + ".html")).read_text())
        for dest in (folder, self.home / "views"):
            with self.assertRaises(SystemExit):
                self.cli("--pages", str(dest))
        (run / "artifacts" / "report.md").write_bytes(b"damaged")
        with self.assertRaises(SystemExit):
            self.cli("--pages", str(self.directory / "broken"))
        self.assertFalse((self.directory / "broken").exists())

    def test_incomplete_restore_and_mismatched_replay_origin_fail_closed(self):
        run = make_archive(self.home, self.demo)
        decision = read_json(run / "03-decision.json")
        cited = run_path(self.home, decision["replay_run_id"])
        start = cited / "01-started.json"
        old = start.read_bytes()
        for field in ("parent", "requested_snapshot_sha256"):
            start.write_bytes(json_bytes({**json.loads(old), field: "wrong"}))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "start event"):
                render_registry(self.home)
        start.write_bytes(old)
        for name in ("01-started.json", "02-completed.json"):
            path = run / name
            saved = path.read_bytes()
            path.unlink()
            with self.subTest(file=name), self.assertRaises(ValueError):
                render_registry(self.home)
            path.write_bytes(saved)
        with self.assertRaisesRegex(ValueError, "runs directory"):
            render_registry(self.directory / "wrong-archive")

    def test_lost_attempt_cannot_be_replaced_by_later_development(self):
        make_archive(self.home, self.demo, developments=1)
        with self.assertRaises(RuntimeError):
            with attempt(self.home, "develop", DataKind.MARKET, Stage.EXPLORATORY):
                raise RuntimeError("Invented later attempt")
        with self.assertRaisesRegex(ValueError, "Fewer journal attempts"):
            render_registry(self.home)

    def test_pending_or_failed_releases_do_not_open_outcome_files(self):
        identity = (DataKind.MARKET, Stage.FROZEN_HISTORICAL)
        with attempt(self.home, "evaluate", *identity) as (run, started):
            # No published files. Opening even one would fail.
            complete(run, started, artifacts={"report.md": "a" * 64}, snapshot_sha256="0" * 64)
        with self.assertRaises(ValueError):
            with attempt(self.home, "evaluate", *identity):
                raise ValueError("Private failure")
        with attempt(self.home, "fixture", DataKind.SYNTHETIC, Stage.EXPLORATORY) as (fixture, start):
            complete(fixture, start)
        page = render_registry(self.home)
        with patch("quantlab.dashboard._verified_files", side_effect=AssertionError("Opened pending files")):
            with self.assertRaisesRegex(ValueError, "Frozen replay changed"):
                archived(self.home, run.name, registry=True)
        self.assertIn("Frozen attempts · 2", page)
        self.assertIn("awaiting replay · 1", page)
        for text in (run.name, "Private failure", fixture.name, "<article"):
            self.assertNotIn(text, page)

    def test_conflicting_frozen_releases_and_relabelled_events_fail_closed(self):
        with attempt(self.home, "evaluate", DataKind.MARKET, Stage.FROZEN_HISTORICAL) as (run, start):
            complete(run, start)
        path = run / "02-completed.json"
        original = read_json(path)
        path.write_bytes(json_bytes(dict(original, operation="develop", stage="exploratory")))
        with self.assertRaisesRegex(ValueError, "start event"):
            render_registry(self.home)
        path.write_bytes(json_bytes(original))
        with attempt(self.home, "evaluate", DataKind.MARKET, Stage.FROZEN_HISTORICAL) as (other, start):
            complete(other, start)
        with self.assertRaisesRegex(ValueError, "Conflicting completed"):
            render_registry(self.home)

    def test_legacy_development_decision_without_computed_disposition(self):
        identity = dict(data_kind=DataKind.MARKET, stage=Stage.EXPLORATORY)
        metrics = dict(json.loads(self.demo["metrics.json"]), **identity)
        snapshot = metrics["snapshot_sha256"]
        files = {
            "metrics.json": json_bytes(metrics),
            "ledger.csv": self.demo["ledger.csv"].replace(b"synthetic,exploratory,", b"market,exploratory,"),
            "report.md": b"Invented development report.",
        }
        with attempt(self.home, "develop", **identity) as (run, started):
            hashes = publish(run, files)
            complete(run, started, artifacts=hashes, provenance=dict(commit="abc"), snapshot_sha256=snapshot)
        with attempt(self.home, "replay", **identity, parent=run.name,
                     requested_snapshot_sha256=snapshot) as (verified, started):
            complete(verified, started, snapshot_sha256=snapshot, verified_sha256=hashes)
        before = archived(self.home, run.name)
        record(run / "03-decision.json", dict(
            **identity, run_id=run.name, snapshot_sha256=snapshot, replay_run_id=verified.name,
            report_sha256=hashes["report.md"], owner_disposition="finish", recorded_at_utc=now(),
            note="Owner-only text",
        ))
        page = render_registry(self.home)
        self.assertIn("Development attempts · 1", page)
        self.assertIn("Finish", page)
        self.assertNotIn("Owner-only text", page)
        self.assertEqual(before, archived(self.home, run.name))
        with attempt(self.home, "develop", **identity) as (second, started):
            complete(second, started, artifacts=publish(second, files), provenance=dict(commit="def"),
                     snapshot_sha256=snapshot)
        repeated = render_registry(self.home)
        self.assertEqual(repeated.count("Same snapshot as 1 other run"), 2)
        self.assertIn("Distinct input snapshots · 1", repeated)
        self.assertIn("Revision def", repeated)

    def test_mismatched_decision_or_seal_stops_publication(self):
        run = make_archive(self.home, self.demo)
        path = run / "03-decision.json"
        original = read_json(path)
        for key, value in (("report_sha256", "0" * 64), ("owner_disposition", "unknown"),
                           ("stage", "exploratory"), ("snapshot_sha256", "0" * 64),
                           ("computed_disposition", "extend_paper"), ("note", "  "),
                           ("recorded_at_utc", "2000-01-01T00:00:00+00:00")):
            path.write_bytes(json_bytes({**original, key: value}))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Owner decision"):
                render_registry(self.home)
        path.write_bytes(json_bytes(original))
        seal = run / "sealed.json"
        seal.write_bytes(json_bytes(dict(read_json(seal), freeze_hash="0" * 64)))
        out = self.directory / "index.html"
        with self.assertRaises(SystemExit):
            self.cli("--out", str(out))
        self.assertFalse(out.exists())

    def test_later_valid_replay_cannot_substitute_for_a_broken_decision_replay(self):
        run = make_archive(self.home, self.demo)
        receipt = read_json(run / "02-completed.json")
        replay(self.home, run, receipt["snapshot_sha256"], receipt["artifacts"])
        decision = read_json(run / "03-decision.json")
        path = run_path(self.home, decision["replay_run_id"]) / "02-completed.json"
        path.write_bytes(json_bytes(dict(read_json(path), verified_sha256={})))
        with self.assertRaisesRegex(ValueError, "Owner decision"):
            render_registry(self.home)
