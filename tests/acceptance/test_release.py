"""Exercise the command boundary in a disposable archive, with invented exports only."""

import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from acceptance import test_sprint1
from quantlab import cli, paper, records, release
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.lineage import ROOT, _provenance


def pair(path, template, received, end=None):
    historical = end is None
    if historical:
        start, end = date(2015, 1, 2), date(2025, 12, 31)
        ex = date(2016, 1, 6)
    else:
        start = end - timedelta(days=364)
        ex = date(2030, 10, 15)
    split = date(2017, 11, 30)
    manifest = template.replace("2007-12-05", str(ex)).replace("adjusted.zip", "adjusted.csv")
    if historical:
        manifest += ('[[actions]]\nsymbol = "BIL"\nsession = 2017-11-30\nkind = "split"\n'
                     'value = "0.5"\nsource = "Invented split"\n')
    (path / "bundle.toml").write_text(f"retrieved_at_utc = {received.isoformat()}\n" + manifest)
    header = "symbol,date,open,high,low,close,volume\n"
    raw, adj = [header], [header]
    for session in xnys(start, end).sessions_in_range(start, end):
        day = session.date()
        for symbol in ("SPY", "BIL"):
            price = 98 if day < ex else 96
            if historical and symbol == "BIL" and day >= split:
                price *= 2
            shares = 500000 if symbol == "BIL" and day < split else 1000000
            raw.append(f"{symbol},{day},{price},{price},{price},{price},1000000\n")
            adj.append(f"{symbol},{day},96,96,96,96,{shares}\n")
    (path / "raw.csv").write_text("".join(raw))
    (path / "adjusted.csv").write_text("".join(adj))


class ReleaseAcceptance(unittest.TestCase):
    def command(self, *args, error=None):
        stream = io.StringIO()
        with patch.object(sys, "argv", ["quantlab", *map(str, args)]), redirect_stdout(stream), redirect_stderr(stream):
            try:
                cli.main()
            except SystemExit as exc:
                self.assertEqual(exc.code, 1, stream.getvalue())
                self.assertIsNotNone(error, stream.getvalue())
                self.assertIn(error, stream.getvalue())
                return
        self.assertIsNone(error, stream.getvalue())
        return stream.getvalue()

    def latest(self, op):
        return [e for e in records.list_runs(self.home) if e["operation"] == op and e["status"] == "completed"][-1]

    def replay(self, entry):
        self.assertIn("matched all", self.command("replay", "--run", entry["run_id"],
                                                 "--snapshot", entry["snapshot_sha256"]))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "archive"
        self.enterContext(patch.dict(os.environ, QL_HOME=str(self.home)))
        # Exercise a clean candidate even when the developer has local edits.
        self.provenance = dict(_provenance(), dirty=False)
        for module in (release, cli, paper):
            self.enterContext(patch.object(module, "_provenance", return_value=self.provenance))

    def development_synthetic(self):
        bundle = self.home.parent / "bundle"
        bundle.mkdir()
        raw, _ = test_sprint1.SprintOneAcceptance.synthetic_exports(bundle)
        (bundle / "raw.csv").write_text(raw)
        template = (bundle / "bundle.toml").read_text()
        prior = self.home.parent / "prior.toml"
        prior.write_text('experiment="trend-v1"\nstatus="owner_recorded"\nrecorded_at_utc=2000-01-01T00:00:00Z\n'
                         'owner_prior="invented"\ndecision_this_could_change="test"\n'
                         'prior_knowledge_and_trials="test"\npersonal_data_access_basis="invented"\n')
        self.command("register", ROOT / "specs/trend-v1.toml", "--prior", prior)
        dev = ("develop", "--registration", self.latest("register")["run_id"], "--bundle", bundle)
        self.command(*dev)
        original = self.latest("develop")
        self.replay(original)
        return bundle, template, dev, original

    def test_dashboard_health_refresh_preserves_replayed_development_run(self):
        _, _, _, original = self.development_synthetic()
        output = self.home.parent / "view.html"
        self.command("dashboard", "--run", original["run_id"], "--out", output)
        page = output.read_text()
        data = page.split('<script type="application/json" id="data">', 1)[1].split("</script>", 1)[0]
        view = json.loads(data)
        self.assertEqual(view["provider"], "Marilux")
        self.assertEqual(view["run"], original["run_id"])
        self.assertEqual(view["replay"], self.latest("replay")["run_id"])
        self.assertEqual(view["metrics"]["snapshot_sha256"], original["snapshot_sha256"])

        # The market adapter normally runs as a standalone script with sibling imports.
        with patch.dict(sys.modules), patch.object(sys, "path", [str(ROOT / "market"), *sys.path]):
            import health
            from test_health import coverage_example

            root = self.home.parent / "market"
            root.mkdir(mode=0o700)
            pinned = health.development(self.home, original["run_id"])
            self.assertEqual(pinned, page)
            health.select(root, pinned)
            self.home.rename(self.home.parent / "offline")
            manifest, status, checked = coverage_example()
            for minute, store in enumerate((manifest, None)):
                now = checked + timedelta(minutes=minute)
                refreshed = health.update(root, store, status, now, "OK").read_text()
                standalone = (root / "health.html").read_text()
                self.assertNotIn(original["run_id"], standalone)
                for html in (standalone, refreshed):
                    self.assertIn("VNQ", html)
                    self.assertIn("Verified local comparison unavailable." if store is None else
                                  health.local(store["batches"][store["investigation"]["latest"]]["completed"]), html)
                self.assertEqual(refreshed.count('id="market-health"'), 1)
                self.assertIn(health.local(now.isoformat()), refreshed)
                self.assertIn(data, refreshed)

    def freeze_synthetic(self):
        bundle, template, dev, original = self.development_synthetic()
        self.command("decide", "--run", original["run_id"], "--disposition", "finish", "--note", "test")
        self.command(*dev)
        candidate = self.latest("develop")
        self.replay(candidate)
        planned = datetime(2031, 1, 1, tzinfo=UTC)
        freeze = ("freeze", "--dev", original["run_id"], "--candidate", candidate["run_id"],
                  "--spec", "trend-v1", "--planned-release", planned.isoformat())
        with patch.object(release, "_provenance", return_value=dict(self.provenance, dirty=True)):
            self.command(*freeze, error="clean checkout")
        self.command(*freeze)
        frozen = self.latest("freeze")["run_id"]
        return bundle, template, planned, frozen

    def test_claim_interruption_stale_restore_and_ordered_paper(self):
        bundle, template, planned, frozen = self.freeze_synthetic()
        stale = self.home.parent / "restored"
        shutil.copytree(self.home, stale)
        evaluate = ("evaluate", "--freeze", frozen, "--bundle", bundle, "--release-once")
        self.command(*evaluate, error="post-freeze")
        claimed = release.authority(self.home) / "claim.json"
        self.assertFalse(claimed.exists())
        pair(bundle, template, planned - timedelta(hours=1))
        with patch.object(records, "now", return_value=planned):
            adj = bundle / "adjusted.csv"
            good = adj.read_bytes()
            adj.write_bytes(good.replace(b",500000\n", b",1000000\n", 1))
            self.command(*evaluate, error="share units")
            self.assertFalse(claimed.exists())
            adj.write_bytes(good)
            with patch.object(release, "calculate", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.command(*evaluate)
            claim = records.read_json(claimed)
            self.assertIn("interrupted", self.command("records"))
            self.command(*evaluate, error="already claimed")
            # An older authority directory can retain the freeze while losing the claim.
            missing = claimed.with_suffix(".saved")
            claimed.rename(missing)
            with patch.object(release, "read_bundle", side_effect=AssertionError("reopened inputs")):
                self.command(*evaluate, error="without its claim")
            missing.rename(claimed)
            self.command("evaluate", "--freeze", frozen, "--resume", claim["run_id"])
            self.command(*evaluate, error="already claimed")
            with patch.dict(os.environ, QL_HOME=str(stale)):
                self.command(*evaluate, error="replay-only")
        result = self.latest("evaluate")
        self.assertEqual(result["run_id"], claim["run_id"])
        self.assertEqual(result["disposition"], "archive")
        self.replay(result)
        self.command("decide", "--run", result["run_id"], "--disposition", "finish", "--note", "rehearsal")
        weeks = release.opportunities(planned)
        self.assertEqual(len(weeks), 52)
        observe = ("observe", "--freeze", frozen, "--bundle", bundle, "--through")
        claimed.write_bytes(json_bytes(dict(claim, snapshot_sha256="0" * 64)))
        self.command("observe", "--freeze", frozen, error="Authoritative claim differs")
        claimed.write_bytes(json_bytes(claim))
        signoff = records.run_path(self.home, result["run_id"]) / "03-decision.json"
        signed = records.read_json(signoff)
        signoff.write_bytes(json_bytes(dict(signed, snapshot_sha256="0" * 64)))
        self.command("observe", "--freeze", frozen, error="finish decision does not match")
        signoff.write_bytes(json_bytes(signed))
        for i, week in enumerate(weeks[:2]):
            at = week["opens"] + timedelta(hours=1)
            pair(bundle, template, at - timedelta(minutes=5), week["signal"])
            with patch.object(records, "now", return_value=at):
                if not i:
                    # Crash after the exclusive pointer is durable but before completion.
                    with patch.object(paper, "complete", side_effect=OSError("injected write failure")):
                        self.command(*observe, week["signal"], error="injected write failure")
                    tail = records.read_json(claimed.parent / "weeks/000001.json")
                    self.command(*observe, week["signal"], error="--recover")
                    self.command("observe", "--freeze", frozen, "--recover", tail["run"])
                    self.command("observe", "--freeze", frozen, "--recover", tail["run"], error="interrupted final")
                    self.assertEqual(self.latest("observe")["snapshot_sha256"], tail["hash"])
                    self.assertIn("injected write failure", self.latest("observe")["failure_before_recovery"]["error"])
                    self.command(*observe, week["signal"], error="No due")
                else:
                    self.command(*observe, week["signal"], "--reconcile-only", "--close")
                    self.command(*observe, week["signal"], error="closed")
        last = self.latest("observe")
        self.replay(last)
        folder = records.run_path(self.home, last["run_id"])
        manifest = folder / "artifacts/manifest.json"
        body = records.read_json(manifest)
        self.assertTrue(body["event"]["state"]["closed"])
        self.assertIsNone(body["event"]["commitment"])
        self.assertEqual(body["event"]["marks"][0]["session"], str(weeks[0]["fill"]))
        self.assertEqual(body["event"]["marks"][0]["gross_return"], "0")
        restored = self.home.parent / "replay"
        shutil.copytree(self.home, restored)
        with patch.dict(os.environ, QL_HOME=str(restored)):
            self.replay(last)
            self.replay(result)
            self.assertIn('"status":"failed"', self.command("records"))
        # Even an altered receipt with matching outer hashes cannot erase a parent.
        body["parents"] = []
        manifest.write_bytes(json_bytes(body))
        last["snapshot_sha256"] = last["artifacts"]["manifest.json"] = digest(manifest.read_bytes())
        (folder / "02-completed.json").write_bytes(json_bytes(last))
        self.command("replay", "--run", last["run_id"], "--snapshot", last["snapshot_sha256"], error="diverged")

    def test_restore_miss_two_vintages_and_quarantined_volume_revision(self):
        bundle, template, planned, frozen = self.freeze_synthetic()
        pair(bundle, template, planned - timedelta(hours=1))
        with patch.object(records, "now", return_value=planned):
            self.command("evaluate", "--freeze", frozen, "--bundle", bundle, "--release-once")
        result = self.latest("evaluate")
        self.assertEqual(result["disposition"], "archive")
        self.replay(result)
        self.command("decide", "--run", result["run_id"], "--disposition", "finish", "--note", "test only")

        def manifest(entry):
            return records.read_json(records.run_path(self.home, entry["run_id"]) / "artifacts/manifest.json")

        # A missing first weekend leaves the series in cash. Never backfill it.
        first, second, third = release.opportunities(planned)[:3]
        observe = ("observe", "--freeze", frozen)
        with patch.object(records, "now", return_value=first["cutoff"]):
            self.command(*observe, error="No due")
        with patch.object(records, "now", return_value=first["cutoff"] + timedelta(seconds=1)):
            self.command(*observe)
        miss = self.latest("observe")
        event = manifest(miss)["event"]
        self.assertEqual(event["missed"], [1])
        self.assertIsNone(event["commitment"])
        self.assertEqual(event["state"]["holding"], "cash")
        self.assertFalse(event["marks"])

        at = second["opens"] + timedelta(hours=1)
        pair(bundle, template, at - timedelta(minutes=5), second["signal"])
        with patch.object(records, "now", return_value=at):
            self.command(*observe, "--bundle", bundle, "--through", second["signal"])
        entry = self.latest("observe")
        original = manifest(entry)
        target = original["event"]["commitment"]
        self.assertEqual((target["week"], target["previous"], target["target"]), (2, "cash", "BIL"))
        self.assertEqual(target["fill"], str(second["fill"]))
        self.assertEqual(original["event"]["missed"], [])

        # A volume-only correction in both files passes unit checks but fails overlap.
        at = third["opens"] + timedelta(hours=1)
        pair(bundle, template, at - timedelta(minutes=5), third["signal"])
        key = f"SPY,{second['signal']},96,96,96,96,"
        for name in ("raw.csv", "adjusted.csv"):
            path = bundle / name
            text = path.read_text()
            self.assertEqual(text.count(key + "1000000\n"), 1)
            path.write_text(text.replace(key + "1000000\n", key + "980000.25\n"))
        close = (*observe, "--bundle", bundle, "--through", third["signal"], "--reconcile-only", "--close")
        with patch.object(records, "now", return_value=at):
            self.command(*close, error=f"Raw overlap revision for SPY on {second['signal']}")
        failure = [e for e in records.list_runs(self.home) if e["operation"] == "observe"][-1]
        self.assertEqual(failure["status"], "failed")
        failed = records.read_json(records.run_path(self.home, failure["run_id"]) / "batch.json")
        self.assertEqual(self.latest("observe")["run_id"], entry["run_id"])
        self.assertEqual(manifest(entry), original)

        # Independent clean fixture. A uniform adjustment rebase must leave returns intact.
        pair(bundle, template, at + timedelta(minutes=5), third["signal"])
        adj = bundle / "adjusted.csv"
        adj.write_text(adj.read_text().replace(",96,96,96,96,", ",48,48,48,48,"))
        with patch.object(records, "now", return_value=at + timedelta(minutes=10)):
            self.command(*close)
        last = self.latest("observe")
        final = manifest(last)
        self.assertEqual(final["parents"], [
            {"run": e["run_id"], "hash": e["snapshot_sha256"]} for e in (miss, entry)])
        self.assertEqual(final["snapshot"]["overlap"]["previous_snapshot"], target["snapshot"])
        self.assertNotEqual(final["snapshot"]["manifest"]["snapshot_sha256"], target["snapshot"])
        self.assertIn(str(second["signal"]), final["snapshot"]["overlap"]["checked_signals"])
        self.assertEqual(Decimal(final["snapshot"]["overlap"]["max_return_difference"]), 0)
        event = final["event"]
        self.assertTrue(event["state"]["closed"])
        self.assertIsNone(event["state"]["pending"])
        self.assertIsNone(event["commitment"])
        self.assertEqual(event["missed"], [])
        marks = event["marks"]
        self.assertEqual(len(marks), 15)  # Five sessions, three portfolios
        self.assertEqual({m["session"] for m in marks if m["commitment"]}, {str(second["fill"])})
        self.assertEqual([m["commitment"] for m in marks if m["commitment"]], [entry["run_id"]] * 3)
        self.assertTrue(all(Decimal(m["gross_return"]) == 0 for m in marks))
        self.assertEqual(sum(Decimal(m["fees"]) > 0 for m in marks), 3)

        # Only a verified paper vintage may supply the secondary feed monitor.
        from collector.paper_reference import publish
        with self.assertRaisesRegex(ValueError, "Only accepted"):
            publish(self.home, result["run_id"])
        with self.assertRaisesRegex(ValueError, "no accepted"):
            publish(self.home, miss["run_id"])
        reference = publish(self.home, entry["run_id"])
        self.assertEqual(reference, publish(self.home, entry["run_id"]))
        self.assertEqual(digest(reference.read_bytes()), reference.stem)
        payload = records.read_json(reference)
        self.assertEqual(payload["days"][-1], str(second["signal"]))
        self.assertFalse(payload["complete_cash"])
        self.assertEqual(set(payload["bars"]), {"SPY", "BIL"})
        self.assertNotIn("event", payload)
        self.assertNotIn("commitment", payload)

        # Move both originals out of reach. Rebuild from a clean copy in a new process.
        with TemporaryDirectory() as tmp:
            restored = Path(tmp).resolve() / "archive"
            shutil.copytree(self.home, restored)
            shutil.copytree(release.authority(self.home), release.authority(restored))
            for path in (bundle, self.home, release.authority(self.home)):
                path.rename(path.with_suffix(".offline"))
            env = dict(os.environ, QL_HOME=str(restored), PYTHONPATH=str(ROOT / "src"))
            check = subprocess.run(
                [sys.executable, "-B", "-m", "quantlab", "replay", "--run", last["run_id"],
                 "--snapshot", last["snapshot_sha256"]], env=env, capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertIn("matched all", check.stdout)
            for name, sha in failed["objects"].items():
                self.assertEqual(digest((restored / "objects" / sha).read_bytes()), sha, name)
            with patch.dict(os.environ, QL_HOME=str(restored)):
                self.assertIn(failure["run_id"], self.command("records"))
                self.command(*observe, error="replay-only")
                self.replay(miss)
                self.replay(entry)
                # An intact latest receipt cannot mask a damaged prior vintage.
                old = restored / "objects" / original["request"]["objects"]["raw.csv"]
                old.write_bytes(b"corruption")
                self.command("replay", "--run", last["run_id"], "--snapshot", last["snapshot_sha256"],
                             error="Content store hash mismatch")
