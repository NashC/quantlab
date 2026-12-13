"""Offline command surface for exploratory historical studies."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab import research_dataset, research_workflow as workflow, warehouse_pin
from quantlab.codec import digest, json_bytes
from quantlab.history import _writer
from quantlab.history_coverage import STARTS
from quantlab.history_sources import _read, _unique
from quantlab.lineage import ROOT
from quantlab.records import _sync


def export(home, key, output, python):
    output = output.expanduser().absolute()
    folder = output.parent.resolve(strict=True)
    if output.suffix != ".parquet" or any(folder.is_relative_to(p) for p in (ROOT, home.resolve())):
        raise ValueError("Choose a new private .parquet path outside the checkout and archive")
    report, values = workflow.verify(home, key)
    rows = [dict(dataset_sha256=key, symbol=s, **row) for s, series in sorted(values["panel"].items())
            for row in series]
    with TemporaryDirectory(dir=folder) as tmp:
        target = Path(tmp) / "panel.parquet"
        subprocess.run([python, "-I", "-B", ROOT / "market/research_export.py", target],
                       input=json_bytes(rows), check=True)
        target.chmod(0o600)
        with target.open("rb") as f:
            sha = digest(f.read())
            os.fsync(f.fileno())
        with _writer(home, "research"):
            research_dataset.check_current(home, report)
            os.link(target, folder / output.name)
            _sync(folder)
    return dict(dataset_sha256=key, rows=len(rows), parquet_sha256=sha)


def arguments(commands):
    actions = commands.add_parser("research", help="Build and study retrospective ETF panels").add_subparsers(
        dest="operation", required=True)
    for name in ("pin", "check", "build"):
        p = actions.add_parser(name)
        p.add_argument("--symbols", nargs="+", choices=sorted(STARTS), required=True)
        p.add_argument("--start", required=True)
        p.add_argument("--through", required=True)
        p.add_argument("--profile", choices=("buy_and_hold", "periodic"), required=True)
        if name == "pin":
            p.add_argument("--warehouse", type=Path, required=True)
            p.add_argument("--market-python", type=Path, required=True)
            continue
        p.add_argument("--snapshot", required=True)
        source = p.add_mutually_exclusive_group(required=True)
        source.add_argument("--reference", action="append")
        source.add_argument("--warehouse-pin", type=Path)
        p.add_argument("--events", required=True, type=Path)
        p.add_argument("--reference-splits", action="store_true",
                       help="Permit one unflagged full-window EODHD split record if issuer coverage is partial")
        if name == "build":
            p.add_argument("--approval", type=Path, required=True)
    for name in ("verify", "export", "template", "run", "replay"):
        p = actions.add_parser(name)
        p.add_argument("id", metavar={"run": "REGISTRATION", "replay": "STUDY"}.get(name, "DATASET"))
        if name == "template":
            p.add_argument("--config", required=True, type=Path)
        if name == "export":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--market-python", type=Path, default=Path(sys.executable))
        if name == "replay":
            p.add_argument("--ledger", help="primary/NAME or reference/NAME")
    actions.add_parser("register").add_argument("--plan", type=Path, required=True)


def run(args, home):
    op = args.operation
    if op == "pin":
        result = warehouse_pin.create(home, args.warehouse, args.market_python,
                                      args.symbols, args.start, args.through, args.profile)
    elif op in ("check", "build"):
        inputs = dict(snapshot=args.snapshot, references=args.reference, symbols=args.symbols,
                      start=args.start, through=args.through, profile=args.profile,
                      reference_splits=args.reference_splits)
        if args.warehouse_pin:
            record = json.loads(_read(args.warehouse_pin), object_pairs_hook=_unique)
            selection = record["pin"]["selection"]
            if not isinstance(selection, dict):
                raise ValueError("Expected a mapping of symbols to warehouse snapshots")
            inputs.update(warehouse=record, references=warehouse_pin.reference_ids(selection, args.symbols))
        if op == "check":
            report, _, _ = research_dataset.assemble(home, args.events, **inputs)
            result = dict(report=report, status=report["status"],
                          approval_template=workflow.approval_template(report) if report["status"] == "PASS" else None)
        else:
            result = workflow.build(home, args.events, _read(args.approval), **inputs)
    elif op == "verify":
        report, _ = workflow.verify(home, args.id)
        result = dict(dataset_sha256=args.id, report=report)
    elif op == "export":
        result = export(home, args.id, args.out, args.market_python)
    elif op == "template":
        result = workflow.plan_template(args.id, json.loads(_read(args.config), object_pairs_hook=_unique))
    elif op == "register":
        result = workflow.register(home, _read(args.plan))
    else:
        result = workflow.execute(home, args.id, replay=op == "replay", ledger=getattr(args, "ledger", None))
    print(json_bytes(result).decode(), end="")
    if isinstance(result, dict) and result.get("status") in ("BLOCKED", "REVIEW"):
        raise SystemExit(2)
