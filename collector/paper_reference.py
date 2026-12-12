"""Owner-side export of a completed paper observation to the offline quality monitor."""
import argparse
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from collector import collect
from quantlab import ingest, lineage, records, release, vintages
from quantlab.codec import digest, json_bytes


def publish(home, run_id):
    run = records.run_path(home, run_id)
    receipt = lineage._completed_receipt(run)
    if (receipt["operation"], receipt["stage"], receipt["data_kind"]) != (
            "observe", "prospective_paper", "market"):
        raise ValueError("Only accepted paper observations are eligible")
    manifest = (run / "artifacts/manifest.json").read_bytes()
    sha = digest(manifest)
    pointer = {"run": run_id, "hash": sha}
    if (receipt["artifacts"] != {"manifest.json": sha} or receipt["snapshot_sha256"] != sha
            or not any(records.read_json(p) == pointer for p in (release.authority(home) / "weeks").glob("*.json"))):
        raise ValueError("Paper journal mismatch")
    data = json.loads(manifest)
    request = data["request"]
    if request["run"] != run_id or not request["objects"]:
        raise ValueError("This receipt has no accepted observation pair")
    end = date.fromisoformat(request["through"])
    start = end - timedelta(days=364)
    if end.year < 2026:
        raise ValueError("Expected a prospective window")
    files = vintages.load(home, request["objects"])
    dataset, _, details = ingest.import_window(files, datetime.fromisoformat(request["received"]),
                                              {s: start for s in collect.SYMBOLS}, end, end)
    if dataset.manifest.snapshot_sha256 != data["snapshot"]["manifest"]["snapshot_sha256"]:
        raise ValueError("Paper vintage does not reproduce")
    bars = {s: {} for s in collect.SYMBOLS}
    cash = {s: {} for s in collect.SYMBOLS}
    for row in dataset.bars:
        if row.session.year >= 2026:
            bars[row.symbol][str(row.session)] = dict(open=row.raw_open, high=row.raw_high, low=row.raw_low,
                close=row.raw_close, volume=row.raw_volume_shares, adjusted_close=row.adjusted_close)
    for sample in details["actions"]:
        if sample["kind"] == "distribution" and sample["session"].year >= 2026:
            cash[sample["symbol"]][str(sample["session"])] = sample["value"]
    days = sorted(bars["SPY"])
    if len(days) < 200:
        raise ValueError("Need 200 common prospective sessions")
    body = json_bytes(dict(days=days, bars=bars, cash=cash, complete_cash=False,
                           paper_manifest=sha, received=request["received"]))
    folder = home / "providers/eodhd/references"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (digest(body) + ".json")
    if not path.exists():
        collect.write(path, body)
    if path.read_bytes() != body:
        raise ValueError("Reference was altered")
    return path


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    publish(Path(os.environ["QL_HOME"]).expanduser().resolve(), args.run)
    print("Verified paper reference saved. The next successful collector backup will compare it.")
