"""P17 comparisons. Freeze inputs once, then replay exclusively from the private run store."""

import errno
import json
import os
import re
from copy import deepcopy
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab import explore, explore_inputs, research_engine, world_clean_dataset as clean
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.lineage import _provenance
from quantlab.records import _sync, record

_FIELDS = {"name", "start", "through", "benchmark", "portfolio", "starting_cash_usd", "fee_bp"}
_MAX_RECEIPT = 128 << 20
_HASH = re.compile("[a-f0-9]{64}")


def _date(value):
    require(isinstance(value, str) and re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
            "Choose dates in YYYY-MM-DD format")
    day = date.fromisoformat(value)
    require(1900 <= day.year <= 2100, "Choose dates between 1900 and 2100")
    return day


def _configuration(request):
    require(isinstance(request, dict) and request.keys() == _FIELDS, "Invalid comparison fields")
    name = request["name"]
    require(isinstance(name, str) and name.strip() and name.isprintable() and len(name) <= 100,
            "Enter a comparison name of 1 to 100 characters")
    portfolios = {}
    symbols = set()
    with localcontext(prec=50):
        for key in ("benchmark", "portfolio"):
            spec = request[key]
            require(isinstance(spec, dict) and spec.keys() == {"weights", "frequency"}
                    and isinstance(spec["weights"], dict) and isinstance(spec["frequency"], str),
                    f"Invalid {key} settings")
            weights = {}
            for ticker, value in spec["weights"].items():
                require(isinstance(ticker, str) and isinstance(value, str)
                        and re.fullmatch(r"(?:[0-9]{1,3}|[0-9]{0,3}\.[0-9]{1,8})", value),
                        f"Enter {key} percentages with up to eight decimal places")
                weight = Decimal(value)
                require(weight <= 100, "Each percentage must be between 0 and 100")
                if weight:
                    weights[ticker] = format((weight / 100).normalize(), "f")
            require(sum(map(Decimal, weights.values())) == 1, f"The {key} weights must total exactly 100%")
            portfolios[key] = dict(weights=weights, frequency=spec["frequency"])
            symbols.update(spec["weights"])
    clean.scope([f"US:{s}" for s in symbols])
    addresses = sorted({f"US:{s}" for spec in portfolios.values() for s in spec["weights"]})
    config = dict(schema=1, benchmark="benchmark", portfolios=portfolios, rolling_sessions=252, stress=[],
                  starting_cash_usd=request["starting_cash_usd"], fee_bp=request["fee_bp"], slippage_bp="0")
    research_engine.validate_config(config, [s.removeprefix("US:") for s in addresses])
    sessions = explore.sessions_for(_date(request["start"]), _date(request["through"]))
    return config, addresses, sessions


def _folder(path, *, create=False):
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not path.is_symlink() and path.is_dir() and not path.stat().st_mode & 0o077,
            "Use a private directory for saved comparisons")
    return path


def _retain(pins, bundle, handoff_sha256):
    """Copy only the three verified R1 files. Never refer to a mutable external location on replay."""
    inputs = explore_inputs.read_bundle(bundle, handoff_sha256)[1]
    dest = pins / inputs["bundle_sha256"]
    if dest.exists():
        return dest
    files = ("manifest.json", "dataset.json", "quality.json.gz") if handoff_sha256 is None else (
        "manifest.json", "cleaned-dataset.json", "batch-quality.json.gz")
    with TemporaryDirectory(dir=pins) as temporary:
        stage = Path(temporary) / dest.name
        stage.mkdir(mode=0o700)
        for name in files:
            raw = explore_inputs._read(bundle / name, clean.MAX_ARTIFACT_BYTES)
            with (stage / name).open("xb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        explore_inputs.read_bundle(stage, handoff_sha256)
        _sync(stage)
        try:
            stage.rename(dest)
        except OSError as exc:
            if exc.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                raise
        _sync(pins)
    return dest


def _evaluate(pin, handoff_sha256, request, settings, provenance, expected_checkpoint=None, *, _benchmark_cache=None):
    config, addresses, sessions = settings
    dataset, inputs = explore_inputs.read_bundle(pin, handoff_sha256)
    if expected_checkpoint is not None:
        require(json_bytes(dataset["checkpoint"]) == json_bytes(expected_checkpoint),
                "Archive changed. Reload the ETF list before running.")
    missing = sorted(set(addresses) - set(dataset["scope"]))
    require(not missing, "Outside this pinned dataset: " + ", ".join(missing))
    histories = [h for h in dataset["histories"] if f"{h['market']}:{h['code']}" in addresses]
    report, panel = explore.inspect_panel(dict(dataset, histories=histories, scope=addresses), sessions)
    explore.describe_inputs(report, inputs)
    report.update(variant=request, config=config, provenance=provenance)
    if panel:
        options = {} if _benchmark_cache is None else {"_benchmark_cache": _benchmark_cache}
        result = research_engine.simulate(panel, config, **options)
        report.update(state="EXPLORATORY", result=result, result_sha256=digest(json_bytes(result)))
    return report


def identifier(report):
    return digest(json_bytes(report))


def run(root: Path, request: dict, *, database=None, quality=None, bundle=None, handoff_sha256=None,
        expected_checkpoint=None, expected_provenance=None, _benchmark_cache=None):
    """Pin a single verified source and save one immutable scored or blocked comparison."""
    request = deepcopy(request)
    settings = _configuration(request)
    selected = set(request["benchmark"]["weights"]) | set(request["portfolio"]["weights"])
    require(len(selected) == len(settings[1]), "Remove funds with zero weight in both portfolios")
    provenance = _provenance()
    if expected_provenance is not None:
        require(expected_provenance == provenance, "QuantLab changed. Restart the studio before running.")
    _folder(explore_inputs.private_output(root), create=True)
    pins = _folder(root / "pins", create=True)
    if bundle is None:
        require(database is not None and quality is not None and handoff_sha256 is None,
                "Choose a verified database with its quality snapshot or one pinned bundle")
        pin = explore_inputs.pin(database, quality, pins, addresses=settings[1],
                                 expected_checkpoint=expected_checkpoint)
    else:
        require(database is None and quality is None, "Choose a single data source")
        pin = _retain(pins, bundle, handoff_sha256)
    report = _evaluate(pin, handoff_sha256, request, settings, provenance, expected_checkpoint, _benchmark_cache=_benchmark_cache)
    require(_provenance() == provenance, "QuantLab changed during this run. Restart the studio and retry.")
    raw = json_bytes(report)
    require(len(raw) <= _MAX_RECEIPT, "Comparison too large to save. Shorten the window or reduce the holdings")
    path = _folder(root / "runs", create=True) / (digest(raw) + ".json")
    try:
        record(path, report)
    except FileExistsError:
        require(explore_inputs._read(path, _MAX_RECEIPT) == raw, "Saved comparison changed")
    return report


def _receipt(path):
    raw = explore_inputs._read(path, _MAX_RECEIPT)
    require(digest(raw) == path.stem, "Saved comparison checksum mismatch")
    return json.loads(raw)


def reopen(root: Path, identifier: str):
    """Rebuild all diagnostics, settings and ledgers. Preserve the original creation provenance."""
    require(isinstance(identifier, str) and _HASH.fullmatch(identifier), "Invalid comparison identifier")
    _folder(root)
    receipt = _receipt(_folder(root / "runs") / (identifier + ".json"))
    pin = receipt["bundle_sha256"]
    require(isinstance(pin, str) and _HASH.fullmatch(pin), "Invalid pinned input identifier")
    handoff = pin if receipt["input_format"] == "d5_handoff" else None
    request, provenance = receipt["variant"], receipt["provenance"]
    del receipt  # Release the original ledgers before rebuilding them.
    report = _evaluate(_folder(root / "pins") / pin, handoff, request, _configuration(request), provenance)
    require(digest(json_bytes(report)) == identifier, "Saved comparison differs from the replay")
    return report


def saved(root: Path):
    """List intact receipt labels only. Showing any score requires an independent reopen."""
    if not root.exists():
        return []
    folder = _folder(root) / "runs"
    if not folder.exists():
        return []
    entries = []
    for path in _folder(folder).glob("*.json"):
        if not _HASH.fullmatch(path.stem):
            continue
        try:
            report = _receipt(path)
            item = dict(id=path.stem, name=report["variant"]["name"], start=report["start"],
                        through=report["through"], state=report["state"])
            entries.append((path.stat().st_mtime_ns, item))
        except (ValueError, OSError, KeyError, TypeError):
            # One missing or damaged receipt must not disable recovery of other comparisons.
            continue
    return [item for _, item in sorted(entries, key=lambda entry: entry[0], reverse=True)]
