import fcntl
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from quantlab import historian, historian_daily, world_batch_review as worker
from quantlab import world_database, world_monitor, world_quality
from quantlab.records import record
import test_world_clean_dataset


class RecurringTests(unittest.TestCase):
    def setUp(self):
        test_world_clean_dataset.CleanDatasetTests.setUp(self)
        self.enterContext(patch.object(worker, "ACQUISITION_BASELINE", 5))
        self.enterContext(patch.object(historian_daily, "VINTAGE", self.source.stem))
        self.base = self.database.parent.resolve()
        self.maintenance = self.base / "maintenance"
        self.output = self.base / "output"
        self.seed = self.base / "seed"
        for directory in (self.maintenance, self.output, self.seed):
            directory.mkdir(mode=0o700)
        self.initial = self.base / "earliest.json.gz"
        self.lock = self.maintenance / "maintenance.lock"
        self.lock.touch(mode=0o600)
        baseline_db = self.base / "before.duckdb"
        with patch.object(historian, "now", return_value=datetime.fromisoformat("2026-01-02T00:00:00+00:00")):
            world_database.refresh(self.source, baseline_db, limit=6)
            proof = world_database.refresh(self.source, baseline_db, verify=True)
            baseline, index = world_quality.build(baseline_db, self.source, proof=proof)
        world_quality.write_snapshot(self.initial, baseline, index)
        world_quality.write_snapshot(self.seed / "batch-quality.json.gz", self.quality, [])
        record(self.seed / "acceptance.json", dict(state="live_checks_passed",
               checkpoint=self.quality["checkpoint"]["responses"], queue={"histories_with_new_receipts": 1}))
        self.save_current(self.quality)

    def save_current(self, quality, *, stage="complete", when=None):
        path = self.maintenance / "batch-quality.json.gz"
        world_quality.write_snapshot(path, quality, [], replace=True)
        checkpoint = quality["checkpoint"]
        status = dict(stage=stage, finished=(when or historian.now()).isoformat(),
                      vintage=self.source.stem, verification="acquiring", capacity={"restore_bytes": 0},
                      last_verified={"prefix": {"responses": 6, "sha256": "0" * 64}},
                      batch_quality={"checkpoint": checkpoint},
                      database=dict(verified=True, projection_key=checkpoint["projection_key"],
                                    prefix_sha256=checkpoint["source_sha256"], responses=checkpoint["responses"]))
        status["verification_digest"] = world_monitor._seal(status)
        world_monitor.replace_json(self.maintenance / "status.json", status)

    def publish(self):
        return worker.cycle(self.maintenance, self.database, self.output, self.seed, self.initial,
                            ["US:MOCK", "TO:XIU"], 2025, 2025)

    def test_initial_then_idempotent_and_corruption_fails_closed(self):
        expected = self.quality["checkpoint"]["responses"]
        self.assertEqual(self.publish(), dict(state="published", checkpoint=expected, baseline=6))
        self.assertEqual(self.publish(), dict(state="unchanged", checkpoint=expected))
        path, = self.output.glob("*/*/manifest.json")
        manifest = json.loads(path.read_bytes())
        self.assertEqual(manifest["restore_status"], "acquiring")
        self.assertEqual(manifest["restored_prefix"]["responses"], 6)
        self.assertEqual(manifest["checkpoint"]["responses"], expected)
        self.assertFalse(manifest["research_authorized"])
        (path.parent / "review-queue.json").write_text("truncated")
        with self.assertRaisesRegex(ValueError, "checksum differs"):
            self.publish()

    def test_rejects_mixed_evidence_even_with_updated_file_hash(self):
        self.publish()
        path, = self.output.glob("*/*/manifest.json")
        manifest = json.loads(path.read_bytes())
        queue = path.parent / "review-queue.json"
        data = json.loads(queue.read_bytes())
        data["checkpoint"] = manifest["baseline"]
        queue.write_bytes(worker.json_bytes(data))
        manifest["files"][queue.name] = worker.digest(queue.read_bytes())
        path.write_bytes(worker.json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, "Inconsistent batch review"):
            self.publish()

    def test_retry_after_replay_failure_and_coordination_with_maintenance(self):
        with self.lock.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.publish(), dict(state="busy"))
        with patch.object(worker.clean, "replay", side_effect=ValueError("Injected replay failure")):
            with self.assertRaisesRegex(ValueError, "Injected replay failure"):
                self.publish()
        self.assertEqual(list(self.output.glob("*/*/manifest.json")), [])
        self.assertEqual(self.publish()["state"], "published")

    def test_advances_to_new_batch_with_previously_published_baseline(self):
        first = self.publish()
        stamp = "2026-01-02T00:00:00+00:00"
        archive = historian.connection(self.source, create=True)
        self.addCleanup(archive.close)
        payload = json.dumps([dict(Code="BETA", Name="Beta Fund", Exchange="NASDAQ", Currency="USD",
                                   Type="ETF")]).encode()
        with patch.object(historian, "now", return_value=datetime.fromisoformat(stamp) + timedelta(seconds=1)):
            job = "active US"
            historian.save(archive, job, dict(status="ok", job=job, sha256=historian.digest(payload),
                                              reserved=stamp, received=stamp), payload)
            world_database.refresh(self.source, self.database)
            proof = world_database.refresh(self.source, self.database, verify=True)
            next_quality, _ = world_quality.build(self.database, self.source, proof=proof)
        self.save_current(next_quality)
        self.assertEqual(self.publish(), dict(state="published", checkpoint=first["checkpoint"] + 1,
                                              baseline=first["checkpoint"]))

    def test_offline_acceptance_cannot_activate_the_recurring_review(self):
        world_monitor.replace_json(self.seed / "acceptance.json", dict(
            state="offline_preflight", checkpoint=self.quality["checkpoint"]["responses"],
            queue={"histories_with_new_receipts": 1},
        ))
        with self.assertRaisesRegex(ValueError, "passing live acceptance seed"):
            self.publish()
        self.assertEqual(list(self.output.glob("*/*/manifest.json")), [])

    def test_waits_for_completed_fresh_projection(self):
        self.save_current(self.quality, stage="backups")
        self.assertEqual(self.publish(), dict(state="waiting_for_projection"))
        self.save_current(self.quality, when=historian.now() - timedelta(hours=2))
        self.assertEqual(self.publish(), dict(state="waiting_for_projection"))
        self.assertEqual(list(self.output.glob("*/*/manifest.json")), [])

    def test_does_not_publish_if_checkpoint_changes_before_rename(self):
        sealed_current = worker.current(self.maintenance, historian.now())
        with patch.object(worker, "current", side_effect=[sealed_current, None]):
            self.assertEqual(self.publish(), dict(state="waiting_for_projection"))
        self.assertEqual(list(self.output.glob("*/*/manifest.json")), [])


if __name__ == "__main__":
    unittest.main()
