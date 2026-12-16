"""Pin a replayed worldwide export and read it without access to the live writer."""

import errno
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab import world_clean_dataset as clean, world_quality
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
    require(dataset["sha256"] == digest(json_bytes(body)), "Dataset checksum mismatch")
    require(body["scope"] == [f"{h['market']}:{h['code']}" for h in body["histories"]],
            "Dataset scope mismatch")
    clean.scope(body["scope"])
    return dict(schema=1, research_authorized=False, checkpoint=body["checkpoint"], scope=body["scope"],
                dataset_sha256=digest(json_bytes(dataset)), quality_sha256=quality_sha256)


def load(bundle):
    """The directory name pins both files, including their original byte encodings."""
    require(not bundle.is_symlink() and bundle.is_dir() and bundle.stat().st_mode & 0o077 == 0,
            "Use a private bundle directory")
    raw = _read(bundle / "manifest.json", 64 << 10)
    require(digest(raw) == bundle.name, "Bundle identity mismatch")
    manifest = json.loads(raw)
    data = _read(bundle / "dataset.json", clean.MAX_ARTIFACT_BYTES)
    require(digest(data) == manifest["dataset_sha256"], "Pinned dataset changed")
    quality_path = bundle / "quality.json.gz"
    quality_hash = digest(_read(quality_path, clean.MAX_ARTIFACT_BYTES))
    require(quality_hash == manifest["quality_sha256"], "Pinned quality snapshot changed")
    report = world_quality.read_snapshot(quality_path)["report"]
    dataset = json.loads(data)
    require(json_bytes(_manifest(dataset, report, quality_hash)) == raw, "Invalid bundle manifest")
    return dataset["body"]


def pin(database, quality_path, output, *, addresses=None, dataset_path=None):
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
