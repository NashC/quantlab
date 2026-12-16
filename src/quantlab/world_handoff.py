"""Pin a private clean export and regenerate both files from a restored archive."""
import argparse
from contextlib import closing
import json
import sqlite3
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from quantlab import historian, world_clean_dataset as clean, world_database as world, world_quality as quality
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.records import record


def private(path):
    require(not path.is_symlink() and path.is_file() and not path.stat().st_mode & 0o077,
            "Expected private regular file")
    return path.read_bytes()


def pin(source, database, addresses, folder):
    """Use a fixed SQLite snapshot. Publish the manifest last, never overwrite."""
    require(not folder.exists() and not folder.is_symlink(), "Handoff directory already exists")
    require(not source.is_symlink() and source.is_file() and not source.stat().st_mode & 0o077
            and not source.resolve().is_relative_to(historian.HOME.resolve()),
            "Pin from a separate private archive snapshot")
    proof = world.refresh(source, database, verify=True)
    return _publish(source, database, addresses, folder, proof)


def _publish(source, database, addresses, folder, proof):
    require(proof["caught_up"], "Use the exact archive snapshot for this projection")
    report, index = quality.build(database, source, proof=proof)
    require(report["database_state"] == "caught_up", "Source or projection advanced during verification")
    artifact = clean.build(database, report, addresses)
    body = artifact["body"]
    folder.mkdir(mode=0o700)
    snapshot = folder / "batch-quality.json.gz"
    dataset = folder / "cleaned-dataset.json"
    quality.write_snapshot(snapshot, report, index)
    record(dataset, artifact)
    clean.replay(database, quality.read_snapshot(snapshot)["report"], dataset)
    manifest = dict(handoff_version=1, checkpoint=body["checkpoint"], scope=body["scope"],
                    dataset_version=body["dataset_version"], report_version=report["report_version"],
                    trading_date_rules_sha256=body["trading_date_rules_sha256"],
                    all_zero_bar_rule_version=body["all_zero_bar_rule_version"],
                    research_authorized=False, body_sha256=artifact["sha256"],
                    files={p.name: digest(private(p)) for p in (dataset, snapshot)})
    record(folder / "manifest.json", manifest)
    return digest(json_bytes(manifest))


def verify(folder, expected):
    """Check the independent pin and cross-check the dataset and quality snapshot."""
    require(not folder.is_symlink() and not folder.stat().st_mode & 0o077, "Expected private bundle")
    raw = private(folder / "manifest.json")
    require(digest(raw) == expected, "Handoff manifest checksum mismatch")
    manifest = json.loads(raw)
    require(manifest["handoff_version"] == 1 and manifest["research_authorized"] is False,
            "Unsupported handoff")
    for name in ("batch-quality.json.gz", "cleaned-dataset.json"):
        require(digest(private(folder / name)) == manifest["files"][name], "Handoff file checksum mismatch")
    report = quality.read_snapshot(folder / "batch-quality.json.gz")["report"]
    artifact = json.loads(private(folder / "cleaned-dataset.json"))
    body = artifact["body"]
    require(report["checkpoint"] == manifest["checkpoint"] == body["checkpoint"]
            and report["projection_verified"] is True and report["database_state"] == "caught_up"
            and report["report_version"] == manifest["report_version"] == quality.VERSION
            and body["dataset_version"] == manifest["dataset_version"] == clean.VERSION
            and body["scope"] == manifest["scope"]
            and body["trading_date_rules_sha256"] == manifest["trading_date_rules_sha256"]
            and body["all_zero_bar_rule_version"] == manifest["all_zero_bar_rule_version"]
            and body["research_authorized"] is False and report["research_authorized"] is False
            and digest(json_bytes(body)) == artifact["sha256"] == manifest["body_sha256"],
            "Handoff evidence is inconsistent")
    return manifest


def rebuild(source, folder, expected):
    """Independently regenerate a pin. Archive transport provenance is checked by the caller."""
    manifest = verify(folder, expected)
    require(source.stem == manifest["checkpoint"]["vintage"] and not source.is_symlink()
            and source.is_file() and not source.stat().st_mode & 0o077
            and not source.resolve().is_relative_to(historian.HOME.resolve()),
            "Use a private restored archive outside the live tree")
    with closing(historian.connection(source.absolute())) as db:
        count = db.execute("SELECT count(*) FROM responses").fetchone()[0]
        require(count == manifest["checkpoint"]["responses"], "Restore the exact pinned receipt count")
    with TemporaryDirectory(dir=source.parent) as temporary:
        work = Path(temporary)
        db = work / "recovered.duckdb"
        world.refresh(source, db)
        actual = pin(source, db, manifest["scope"], work / "handoff")
        require(actual == expected, "Recovered handoff differs from the pin")
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--bundle", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--database", type=Path)
    mode.add_argument("--rebuild", metavar="MANIFEST_SHA256")
    mode.add_argument("--verify", metavar="MANIFEST_SHA256")
    parser.add_argument("--address", action="append")
    args = parser.parse_args()
    try:
        if args.verify is not None:
            if args.address or args.source or not re.fullmatch("[a-f0-9]{64}", args.verify):
                parser.error("Use only the trusted manifest digest and bundle for verification")
            verify(args.bundle, args.verify)
            state, checksum = "verified_local_files", args.verify
        elif args.source is None:
            parser.error("Pin and rebuild require --source")
        elif args.database:
            if not args.address:
                parser.error("Pinning requires --address")
            checksum = pin(args.source, args.database, args.address, args.bundle)
            state = "pinned"
        else:
            if args.address or not re.fullmatch("[a-f0-9]{64}", args.rebuild):
                parser.error("Use only the trusted manifest digest for rebuild")
            checksum = rebuild(args.source, args.bundle, args.rebuild)
            state = "rebuilt"
        print(json.dumps(dict(state=state, manifest_sha256=checksum, research_authorized=False)))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, duckdb.Error) as exc:
        parser.exit(1, f"Handoff failed ({exc})\n")


if __name__ == "__main__":
    main()
