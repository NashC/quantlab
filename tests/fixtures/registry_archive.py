"""Invented frozen event chain for dashboard tests. Never invokes a release."""

import json

from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, Stage
from quantlab.records import attempt, complete, now, publish, record
from quantlab.release import FAMILY, frozen


def replay(home, run, snapshot, hashes):
    with attempt(home, "replay", DataKind.MARKET, Stage.FROZEN_HISTORICAL,
                 parent=run.name, requested_snapshot_sha256=snapshot) as (path, started):
        complete(path, started, snapshot_sha256=snapshot, verified_sha256=hashes)
    return path


def make_archive(home, demo, *, developments=0):
    identity = dict(data_kind=DataKind.MARKET, stage=Stage.FROZEN_HISTORICAL)
    metrics = dict(json.loads(demo["metrics.json"]), **identity)
    snapshot = metrics["snapshot_sha256"]
    info = dict(json.loads(demo["diagnostics.json"]), **identity,
                disposition="archive", screen="archive", reasons=["Synthetic screen"])
    provenance = dict(commit="a" * 40)
    with attempt(home, "freeze", **identity) as (freeze, started):
        spec = b'experiment = "trend-v1"\n'
        plan = dict(freeze=freeze.name, family=FAMILY, provenance=provenance, spec_sha256=digest(spec))
        files = {"plan.json": json_bytes(plan), "spec.toml": spec}
        complete(freeze, started, artifacts=publish(freeze, files), provenance=provenance)
    plan, _ = frozen(home, freeze.name, replay=True)
    with attempt(home, "evaluate", **identity, freeze=freeze.name) as (run, started):
        claim = dict(freeze=freeze.name, run_id=run.name, family=FAMILY, snapshot_sha256=snapshot,
                     freeze_hash=digest(json_bytes(plan)), claimed_at_utc=now(),
                     attempts=dict(develop=developments, evaluate=1))
        record(run / "sealed.json", claim)
        files = {
            "metrics.json": json_bytes(metrics),
            "diagnostics.json": json_bytes(info),
            "ledger.csv": demo["ledger.csv"].replace(b"synthetic,exploratory,", b"market,frozen_historical,"),
            "claim.json": json_bytes(claim),
            "report.md": b"Invented private report.",
        }
        hashes = publish(run, files)
        complete(run, started, artifacts=hashes, provenance=provenance,
                 snapshot_sha256=snapshot, disposition="archive")
    verified = replay(home, run, snapshot, hashes)
    record(run / "03-decision.json", dict(
        **identity, run_id=run.name, snapshot_sha256=snapshot, replay_run_id=verified.name,
        report_sha256=hashes["report.md"], computed_disposition="archive", owner_disposition="stop",
        recorded_at_utc=now(), note="Private note for synthetic test only.",
    ))
    return run
