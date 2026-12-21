"""Freeze one P17 input pin, retain completed cases and replay without a live source."""
from copy import deepcopy
import json

from quantlab import batch_plan, explore_inputs, explore_variants as variants
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.records import record


def _key(value):
    require(isinstance(value, str) and variants._HASH.fullmatch(value), "Invalid batch identifier")
    return value


def _save(path, value):
    try:
        record(path, value)
    except FileExistsError:
        require(explore_inputs._read(path, variants._MAX_RECEIPT) == json_bytes(value),
                "Saved batch evidence changed")


def _load(folder, identifier):
    return variants._receipt(folder / (_key(identifier) + ".json"))


def _check(frozen, reports):
    requests = frozen["plan"]["variants"]
    require(len(reports) == len(requests), "Incomplete batch")
    for request, report in zip(requests, reports, strict=True):
        require(report["variant"] == request and report["provenance"] == frozen["provenance"]
                and report["bundle_sha256"] == frozen["bundle_sha256"]
                and report["state"] == reports[0]["state"], "Inconsistent batch inputs")
        if "result" in report:
            require(report["result"]["ledgers"]["benchmark"] == reports[0]["result"]["ledgers"]["benchmark"],
                    "Different benchmark paths")


def run(root, plan, *, database=None, quality=None, bundle=None, handoff_sha256=None,
        expected_checkpoint=None, expected_provenance=None):
    plan = deepcopy(plan)
    settings = batch_plan.validate(plan)
    before = variants._provenance()
    require(expected_provenance is None or expected_provenance == before, "Restart the studio after code changes")
    variants._folder(explore_inputs.private_output(root), create=True)
    pins = variants._folder(root / "pins", create=True)
    if bundle is None:
        require(database is not None and quality is not None and handoff_sha256 is None,
                "Choose a verified archive and quality snapshot")
        pin = explore_inputs.pin(database, quality, pins, addresses=settings[0][1],
                                 expected_checkpoint=expected_checkpoint)
    else:
        require(database is None and quality is None, "Choose one batch source")
        pin = variants._retain(pins, bundle, handoff_sha256)
    dataset, inputs = explore_inputs.read_bundle(pin, handoff_sha256)
    require(pin.name == inputs["bundle_sha256"] and (expected_checkpoint is None
            or json_bytes(dataset["checkpoint"]) == json_bytes(expected_checkpoint)),
            "Archive changed. Reload the ETF list before running.")
    del dataset
    folder = variants._folder(root / "batches", create=True)
    plans = variants._folder(folder / "plans", create=True)
    frozen = dict(schema=1, plan=plan, bundle_sha256=pin.name, handoff_sha256=handoff_sha256,
                  provenance=before, research_authorized=False)
    key = digest(json_bytes(frozen))
    _save(plans / (key + ".json"), frozen)
    # The index is only for resuming this exact plan. Recovery ignores it.
    cache = variants._folder(folder / "cases", create=True)
    reports, ids, marks = [], [], {}
    for index, request in enumerate(plan["variants"]):
        path = cache / f"{key}-{index}.json"
        if path.exists():
            rid = _key(json.loads(explore_inputs._read(path, 1024)))
            report = _load(variants._folder(root / "runs"), rid)
        else:
            report = variants.run(root, request, bundle=pin, handoff_sha256=handoff_sha256,
                                  expected_checkpoint=expected_checkpoint, expected_provenance=before, _benchmark_cache=marks)
            rid = variants.identifier(report)
            _save(path, rid)
        reports.append(report)
        ids.append(rid)
    _check(frozen, reports)
    require(before == variants._provenance(), "Code changed during batch")
    manifest = dict(schema=1, freeze_sha256=key, run_ids=ids, research_authorized=False)
    identifier = digest(json_bytes(manifest))
    _save(folder / (identifier + ".json"), manifest)
    return identifier, plan, reports


def _read(folder, identifier):
    manifest = _load(folder, identifier)
    frozen = _load(variants._folder(folder / "plans"), manifest["freeze_sha256"])
    require(manifest["schema"] == frozen["schema"] == 1
            and manifest["research_authorized"] is frozen["research_authorized"] is False
            and frozen["handoff_sha256"] in (None, _key(frozen["bundle_sha256"])),
            "Invalid batch metadata")
    require(type(manifest["schema"]) is type(frozen["schema"]) is int
            and manifest.keys() == {"schema","freeze_sha256","run_ids","research_authorized"}
            and frozen.keys() == {"schema","plan","bundle_sha256","handoff_sha256","provenance","research_authorized"},
            "Unexpected batch fields")
    settings = batch_plan.validate(frozen["plan"])
    ids = manifest["run_ids"]
    require(isinstance(ids, list) and len(ids) == len(settings), "Incomplete batch receipts")
    return frozen, [_key(rid) for rid in ids]


def reopen(root, identifier):
    folder = variants._folder(variants._folder(root) / "batches")
    frozen, ids = _read(folder, identifier)
    reports = [variants.reopen(root, rid) for rid in ids]
    _check(frozen, reports)
    return identifier, frozen["plan"], reports


def saved(root):
    if not (root / "batches").exists():
        return []
    folder = variants._folder(variants._folder(root) / "batches")
    entries = []
    for path in sorted(folder.glob("*.json")):
        try:
            frozen, _ = _read(folder, path.stem)
            entries.append(dict(id=path.stem, question=frozen["plan"]["question"]))
        except (ValueError, KeyError, TypeError, OSError):
            continue
    return entries
