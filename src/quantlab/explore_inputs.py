"""Pin a replayed worldwide export and read it without access to the live writer."""

import errno
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab import world_clean_dataset as clean, world_database, world_handoff, world_quality, world_trade_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.lineage import ROOT
from quantlab.records import _sync, record


def private_output(path):
    require(not path.resolve().is_relative_to(ROOT), "Keep exploratory files outside the checkout")
    return path


def _read(path, limit):
    require(not path.is_symlink() and path.is_file() and path.stat().st_mode & 0o077 == 0,
            f"Expected a private regular file for {path.name}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, f"Oversize {path.name}")
    return data


def _manifest(dataset, quality, quality_sha256):
    body = dataset["body"]
    require(type(body["dataset_version"]) is int and body["dataset_version"] == 2,
            "An exploratory run requires dataset v2")
    require(body["research_authorized"] is False and quality["research_authorized"] is False
            and body["trading_date_rules_enabled"] is True
            and body["adjusted_close_convention"] == "source_as_delivered",
            "Expected a cleaned, exploratory-only dataset")
    require(quality["projection_verified"] is True and quality["report_version"] == world_quality.VERSION
            and body["checkpoint"] == quality["checkpoint"], "Incompatible quality checkpoint")
    checkpoint = body["checkpoint"]
    versions = ((checkpoint["schema"], world_database.SCHEMA),
                (checkpoint["screen_version"], world_database.SCREEN_VERSION),
                (body["all_zero_bar_rule_version"], world_database.ALL_ZERO_BAR_RULE_VERSION),
                (body["trading_date_rule_version"], world_trade_dates.RULE_VERSION))
    require(all(type(n) is int and n == expected for n, expected in versions),
            "Unsupported projection, screening or cleaning version")
    require(dataset["sha256"] == digest(json_bytes(body)), "Dataset checksum mismatch")
    require(body["scope"] == [f"{h['market']}:{h['code']}" for h in body["histories"]],
            "Dataset scope mismatch")
    clean.scope(body["scope"])
    return dict(schema=1, research_authorized=False, checkpoint=body["checkpoint"], scope=body["scope"],
                dataset_sha256=digest(json_bytes(dataset)), quality_sha256=quality_sha256)


def read_bundle(bundle, handoff_sha256=None):
    """Use an independent digest for a D5 delivery or the original local pin name."""
    require(not bundle.is_symlink() and bundle.is_dir() and bundle.stat().st_mode & 0o077 == 0,
            "Use a private bundle directory")
    raw = _read(bundle / "manifest.json", 64 << 10)
    expected = bundle.name if handoff_sha256 is None else handoff_sha256
    require(digest(raw) == expected, "Bundle identity mismatch. D5 deliveries require --handoff-sha256")
    manifest = json.loads(raw)
    if handoff_sha256 is None:
        dataset_name, quality_name = "dataset.json", "quality.json.gz"
        dataset_hash, quality_hash = manifest["dataset_sha256"], manifest["quality_sha256"]
    else:
        dataset_name, quality_name = "cleaned-dataset.json", "batch-quality.json.gz"
        dataset_hash, quality_hash = (manifest["files"][name] for name in (dataset_name, quality_name))

    data = _read(bundle / dataset_name, clean.MAX_ARTIFACT_BYTES)
    require(digest(data) == dataset_hash, "Pinned dataset changed")
    quality_path = bundle / quality_name
    require(digest(_read(quality_path, clean.MAX_ARTIFACT_BYTES)) == quality_hash,
            "Pinned quality snapshot changed")
    report = world_quality.read_snapshot(quality_path)["report"]
    dataset = json.loads(data)
    require(json_bytes(dataset) == data, "Expected canonical dataset bytes")
    local = _manifest(dataset, report, quality_hash)
    if handoff_sha256 is None:
        require(json_bytes(local) == raw, "Invalid bundle manifest")
    else:
        world_handoff.verify(bundle, expected)
    inputs = dict(bundle_sha256=expected, dataset_sha256=dataset_hash, quality_sha256=quality_hash,
                  input_format="d5_handoff" if handoff_sha256 is not None else "local_pin",
                  database_state=report["database_state"], projection_lag_receipts=report["projection_lag_receipts"])
    return dataset["body"], inputs


def load(bundle):
    return read_bundle(bundle)[0]


def pin(database, quality_path, output, *, addresses=None, dataset_path=None, expected_checkpoint=None):
    """Verify the producer's complete row and receipt mapping before publishing."""
    require(bool(addresses) != (dataset_path is not None), "Specify addresses or an existing export")
    private_output(output).mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output, prefix=".pin-") as temporary:
        stage = Path(temporary)
        snapshot = stage / "quality.json.gz"
        quality_bytes = _read(quality_path, clean.MAX_ARTIFACT_BYTES)
        with snapshot.open("xb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(quality_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        report = world_quality.read_snapshot(snapshot)["report"]
        if expected_checkpoint is not None:
            require(json_bytes(report["checkpoint"]) == json_bytes(expected_checkpoint),
                    "Archive changed. Reload the ETF list before running.")
        artifact = stage / "dataset.json"
        if dataset_path is not None:
            raw = _read(dataset_path, clean.MAX_ARTIFACT_BYTES)
            dataset = json.loads(raw)
            require(raw == json_bytes(dataset), "Expected canonical dataset bytes")
        else:
            dataset = clean.build(database, report, addresses)
        manifest = _manifest(dataset, report, digest(quality_bytes))
        record(artifact, dataset)
        # A checksum alone cannot establish that these are the checkpoint's rows.
        clean.replay(database, report, artifact)
        record(stage / "manifest.json", manifest)
        bundle = output / digest(json_bytes(manifest))
        try:
            stage.rename(bundle)
        except OSError as exc:
            if exc.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                raise
            load(bundle)
        _sync(output)
    return bundle
