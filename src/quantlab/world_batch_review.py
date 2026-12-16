"""Publish reproducible private worldwide batch reviews independently of acquisition."""

import argparse
import fcntl
import json
import os
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from quantlab import historian as h, historian_window, world_clean_dataset as clean, world_database
from quantlab import world_quality, world_review_queue as queue, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.records import _sync, record


VERSION = 1
ACQUISITION_BASELINE = 8784
BUNDLE = re.compile(r"[0-9]{12}-[0-9a-f]{64}")
STAGING = re.compile(r"\.review-[a-z0-9_]{8}")
CONTENTS = ("quality.json.gz", "baseline.json.gz", "maintenance.json",
            "review-queue.json", "cleaned-dataset.json", "replay.json")


def private_folder(path):
    h.require(path.resolve() == path and path.is_dir() and path.stat().st_mode & 0o077 == 0,
              "Use a private, direct batch review folder")


def checkpoint_name(checkpoint):
    responses = checkpoint["responses"]
    key = checkpoint["projection_key"]
    h.require(type(responses) is int and 0 <= responses < 10**12 and isinstance(key, str)
              and re.fullmatch("[0-9a-f]{64}", key), "Invalid projection checkpoint")
    return f"{responses:012d}-{key}"


def current(maintenance, now):
    status = historian_window.read_maintenance(maintenance / "status.json")
    if not status or status.get("stage") != "complete" or status.get("database", {}).get("verified") is not True:
        return None
    if not timedelta(0) <= now - datetime.fromisoformat(status["finished"]) < timedelta(minutes=100):
        return None
    quality = world_quality.read_snapshot(maintenance / "batch-quality.json.gz")
    checked = quality["report"]
    checkpoint = checked["checkpoint"]
    database = status["database"]
    if (checked.get("report_version") != world_quality.VERSION or checked.get("projection_verified") is not True
            or database.get("projection_key") != checkpoint["projection_key"]
            or database.get("responses") != checkpoint["responses"]
            or database.get("prefix_sha256") != checkpoint["source_sha256"]
            or status.get("batch_quality", {}).get("checkpoint") != checkpoint):
        return None
    return status, quality


def already_published(path, config):
    private_folder(path)
    manifest = historian_window.read_json(path / "manifest.json")
    h.require(manifest.get("config") == config and checkpoint_name(manifest["checkpoint"]) == path.name
              and set(manifest["files"]) == set(CONTENTS), "Invalid previous batch review manifest")
    for name, expected in manifest["files"].items():
        artifact = path / name
        h.require(not artifact.is_symlink() and artifact.is_file() and artifact.stat().st_mode & 0o077 == 0
                  and digest(artifact.read_bytes()) == expected, "Previous batch review artifact checksum differs")
    # A checksum per file cannot detect a bundle assembled from two valid
    # snapshots. Check the evidence chain before accepting its baseline.
    current = manifest["checkpoint"]
    previous = manifest["baseline"]
    status = historian_window.read_maintenance(path / "maintenance.json")
    review = json.loads((path / "review-queue.json").read_bytes())
    artifact = json.loads((path / "cleaned-dataset.json").read_bytes())
    replay = historian_window.read_json(path / "replay.json")
    body = artifact["body"]
    h.require(manifest.get("research_authorized") is False and status
              and status["batch_quality"]["checkpoint"] == current
              and status["database"]["verified"] is True
              and manifest["restored_prefix"] == (status.get("last_verified") or {}).get("prefix")
              and previous["responses"] < current["responses"]
              and world_quality.read_snapshot(path / "baseline.json.gz")["report"]["checkpoint"] == previous
              and world_quality.read_snapshot(path / "quality.json.gz")["report"]["checkpoint"] == current
              and review["checkpoint"] == current and review["baseline"] == previous
              and body["checkpoint"] == current and body["scope"] == config["scope"]
              and body["research_authorized"] is False and digest(json_bytes(body)) == artifact["sha256"]
              and replay == clean.summary(artifact, "replayed"), "Inconsistent batch review evidence")
    return manifest


def reverse_cleaning(applied, original):
    published = applied["body"]
    source = original["body"]
    h.require(published["checkpoint"] == source["checkpoint"] and published["scope"] == source["scope"],
              "Source reconstruction uses a different scope or checkpoint")
    for scrubbed, raw in zip(published["histories"], source["histories"], strict=True):
        before = scrubbed["prices"] + [item["original"] for item in scrubbed["exclusions"]]
        fields = ("listing", "distributions", "splits", "rejected_rows", "source_findings")
        h.require(sorted(before, key=lambda p: (p["session"], p["receipt"], p["ordinal"])) == raw["prices"]
                  and all(scrubbed[field] == raw[field] for field in fields),
                  "Reversing corrections did not recover the original normalized history")


def publish(root, target, config, quality, baseline, status, database, maintenance):
    report = quality["report"]
    before = baseline["report"]
    h.require(before["checkpoint"]["responses"] < report["checkpoint"]["responses"],
              "Batch projection must extend its baseline")
    world_database.room(root, status["capacity"]["restore_bytes"])
    with TemporaryDirectory(dir=root, prefix=".review-") as staging:
        directory = Path(staging)
        with duckdb.connect(str(database), read_only=True, config=queue.CONFIG) as connection:
            connection.begin()
            review = queue.build(connection, report, config["first_year"], config["last_year"], baseline=before)
        dataset = clean.build(database, report, config["scope"])
        record(directory / "cleaned-dataset.json", dataset)
        replay = clean.replay(database, report, directory / "cleaned-dataset.json")
        reverse_cleaning(replay, clean.build(database, report, config["scope"], apply_rules=False))
        record(directory / "replay.json", clean.summary(replay, "replayed"))
        record(directory / "review-queue.json", review)
        record(directory / "maintenance.json", status)
        for name, snapshot in (("quality.json.gz", quality), ("baseline.json.gz", baseline)):
            world_quality.write_snapshot(directory / name, snapshot["report"], snapshot["index"])
        restored = (status.get("last_verified") or {}).get("prefix")
        manifest = dict(config=config, checkpoint=report["checkpoint"], baseline=before["checkpoint"],
                        projection_lag_receipts=report["projection_lag_receipts"], restored_prefix=restored,
                        restore_status=status["verification"], research_authorized=False,
                        files={name: digest((directory / name).read_bytes()) for name in CONTENTS})
        record(directory / "manifest.json", manifest)
        with (maintenance / "maintenance.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            sealed = current(maintenance, h.now())
            if sealed is None or sealed[1]["report"]["checkpoint"] != manifest["checkpoint"]:
                return None
            os.rename(directory, target)
            _sync(root)
    return manifest


def cycle(maintenance, database, output, seed, initial_baseline, scope, first_year, last_year):
    private_folder(output)
    clean.scope(scope)
    config = dict(version=VERSION, queue=queue.VERSION, dataset=clean.VERSION,
                  rules=world_trade_dates.RULE_VERSION, scope=sorted(scope),
                  first_year=first_year, last_year=last_year)
    root = output / digest(json_bytes(config))
    root.mkdir(mode=0o700, exist_ok=True)
    private_folder(root)
    with (root / "review.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with (maintenance / "maintenance.lock").open("rb") as maintenance_lock:
                fcntl.flock(maintenance_lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                item = current(maintenance, h.now())
        except BlockingIOError:
            return dict(state="busy")
        if item is None:
            return dict(state="waiting_for_projection")
        for staging in root.iterdir():
            if STAGING.fullmatch(staging.name):
                private_folder(staging)
                shutil.rmtree(staging)
        status, quality = item
        checkpoint = quality["report"]["checkpoint"]
        name = checkpoint_name(checkpoint)
        target = root / name
        existing = sorted(p for p in root.iterdir() if BUNDLE.fullmatch(p.name))
        if existing:
            previous = existing[-1]
            manifest = already_published(previous, config)
            if previous == target:
                return dict(state="unchanged", checkpoint=checkpoint["responses"])
            h.require(manifest["checkpoint"]["responses"] < checkpoint["responses"],
                      "Verified projection regressed or forked at an existing checkpoint")
            baseline = world_quality.read_snapshot(previous / "quality.json.gz")
        else:
            private_folder(seed)
            baseline = world_quality.read_snapshot(seed / "batch-quality.json.gz")
            acceptance = historian_window.read_json(seed / "acceptance.json")
            seed_checkpoint = baseline["report"]["checkpoint"]
            h.require(acceptance["state"] == "live_checks_passed"
                      and acceptance["checkpoint"] == seed_checkpoint["responses"] > ACQUISITION_BASELINE
                      and acceptance["queue"]["histories_with_new_receipts"] > 0
                      and baseline["report"].get("projection_verified") is True,
                      "The recurring job needs a passing live acceptance seed")
            h.require(checkpoint == seed_checkpoint or checkpoint["responses"] > seed_checkpoint["responses"],
                      "Verified projection precedes or forks the accepted live seed")
            if checkpoint == seed_checkpoint:
                baseline = world_quality.read_snapshot(initial_baseline)
        try:
            manifest = publish(root, target, config, quality, baseline, status, database, maintenance)
        except BlockingIOError:
            return dict(state="busy")
        except duckdb.IOException as exc:
            if "could not set lock" in str(exc).lower():
                return dict(state="busy")
            raise
        if manifest is None:
            return dict(state="waiting_for_projection")
        return dict(state="published", checkpoint=manifest["checkpoint"]["responses"],
                    baseline=manifest["baseline"]["responses"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("maintenance", "database", "output", "seed"):
        parser.add_argument(f"--{key}", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--address", action="append", required=True)
    parser.add_argument("first_year", type=int)
    parser.add_argument("last_year", type=int)
    args = parser.parse_args()
    try:
        print(json.dumps(cycle(args.maintenance, args.database, args.output, args.seed,
                               args.baseline, args.address, args.first_year, args.last_year)))
    except (ValueError, OSError, TypeError, KeyError, duckdb.Error) as exc:
        parser.exit(2, f"Batch review pending or failed: {exc}\n")


if __name__ == "__main__":
    main()
