"""Local registration, historical research, paper observation and exact replay."""

import csv
import json
import os
import subprocess
import sys
import tomllib
from argparse import ArgumentParser
from datetime import UTC, datetime, timedelta
from decimal import Decimal, DecimalException
from importlib.metadata import version
from pathlib import Path
from zipfile import BadZipFile

from quantlab import (
    action_corrections, action_evidence, action_resolution, action_review, eodhd_history, etf_qualification, explore,
    history, history_acquisition, market_study,
    paper, portfolio_study, readiness, reference, release, research, return_reconstruction,
)
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, Stage
from quantlab.dashboard import dashboard
from quantlab.diagnostics import diagnose, render_checks
from quantlab.evaluate import evaluate
from quantlab.fixture import load_fixture
from quantlab.ingest import (
    EXPORT_SETTINGS, FIRST_SIGNAL, LAST_MARK, STARTS, import_development, read_bundle, select_development,
)
from quantlab.records import attempt, complete, list_runs, now, publish, read_json, record, run_path
from quantlab.lineage import ROOT, _completed_receipt, _provenance, _verified_files, matching_replay
from quantlab.report import outputs, render_report
from quantlab.spec import evaluation_settings

FIXTURES = ("accounting-case.toml", "accounting-bars.csv")
STAGE = Stage.EXPLORATORY


def _archive() -> Path:
    location = os.environ.get("QL_HOME")
    if not location:
        raise ValueError("Set QL_HOME to a private archive directory outside the checkout")
    home = Path(location).expanduser().resolve()
    if home == ROOT or ROOT in home.parents:
        raise ValueError("QL_HOME must be outside the checkout")
    return home


def _registered_settings(spec_bytes: bytes):
    spec = tomllib.loads(spec_bytes.decode(), parse_float=Decimal)
    data = spec["data"]
    if any(data[key] != EXPORT_SETTINGS[key] for key in ("provider", "frequency", "session", "timezone", "currency")):
        raise ValueError("Registration must use the design's daily US Eastern regular-session export")
    window = spec["windows"]["development"]
    rule = spec["rule"]
    settings = evaluation_settings(spec, STAGE)
    if (
        window["start_by_symbol"] != STARTS or window["first_signal_session"] != FIRST_SIGNAL
        or window["last_mark_session"] != LAST_MARK or settings.first_fill_session.isoformat() != "2008-01-07"
    ):
        raise ValueError("Registration must use the bounded 2007–2015 development window")
    if (
        str(rule["decision_time_local"]) != "18:00:00" or rule["decision_weekday"] != "Sunday"
        or rule["fill_after_signal_sessions"] != 1 or settings.lookback_sessions != 200
        or settings.experiment != "trend-v1" or data["calendar"] != "XNYS"
        or settings.fee_basis_points_per_leg != 5 or settings.starting_cash_usd != 10000
    ):
        raise ValueError("Registration must use the Sprint 1 trend-v1 accounting and schedule")
    _check_research_commitments(spec)
    return settings


def _check_research_commitments(spec: dict) -> None:
    research = spec.get("research", {})
    if not all(
        isinstance(research.get(key), str) and research[key].strip()
        for key in ("question", "hypothesis", "rival", "decision")
    ):
        raise ValueError("Registration requires a question, hypothesis, rival and intended decision")
    decision = spec.get("decision", {})
    required = {
        "min_spy_loss_relief_pp", "max_spy_growth_cost_pp", "episode_spy_loss_pct",
        "min_spy_episodes", "min_exit_cycles", "min_episodes_with_positive_relief", "min_recoveries",
        "min_mix_loss_relief_pp_exclusive", "max_mix_growth_cost_pp",
        "require_positive_excess_after_removing_best_year", "allow_unresolved_liquidity_warning",
        "archive_if_mix_matches_or_dominates", "archive_if_no_relief_after_qualifying_spy_loss",
    }
    if not required.issubset(decision) or decision.get("evaluation_order") != [
        "invalid", "archive", "insufficient_episodes", "extend_paper", "inconclusive",
    ]:
        raise ValueError("Registration requires the complete ordered decision criteria")
    diagnostics = spec.get("diagnostics", {})
    if not {
        "lookback_stress_sessions", "fee_stress_basis_points_per_leg", "delay_stress_sessions",
        "liquidity_lookback_sessions", "liquidity_warning_pct_of_median_dollar_volume",
        "bootstrap_block_sessions", "bootstrap_draws", "bootstrap_seed", "bootstrap_percentiles",
    }.issubset(diagnostics):
        raise ValueError("Registration requires the planned stress tests, liquidity screen and uncertainty settings")
    if diagnostics["liquidity_lookback_sessions"] != 20 or diagnostics["liquidity_warning_pct_of_median_dollar_volume"] != Decimal("0.1"):
        raise ValueError("Registration must use the Sprint 1 trailing 20-session, 0.1% liquidity screen")


def _owner_prior(prior_bytes: bytes, receipt_time: datetime) -> datetime:
    prior = tomllib.loads(prior_bytes.decode())
    keys = ("owner_prior", "decision_this_could_change", "prior_knowledge_and_trials", "personal_data_access_basis")
    if prior.get("experiment") != "trend-v1" or prior.get("status") != "owner_recorded" or any(
        not isinstance(prior.get(key), str) or not prior[key].strip() for key in keys
    ):
        raise ValueError("Complete the dated owner prior and set status to owner_recorded")
    timestamp = prior.get("recorded_at_utc")
    if isinstance(timestamp, str):
        timestamp = datetime.fromisoformat(timestamp)
    if not isinstance(timestamp, datetime) or timestamp.utcoffset() != timedelta(0) or timestamp > receipt_time:
        raise ValueError("The owner prior requires a UTC timestamp at or before registration")
    return timestamp.astimezone(UTC)


def _register(args, home: Path) -> None:
    with attempt(home, "register", DataKind.MARKET, STAGE) as (run, started):
        spec, prior = args.spec.read_bytes(), args.prior.read_bytes()
        _registered_settings(spec)
        timestamp = _owner_prior(prior, started["recorded_at_utc"])
        provenance = _provenance()
        artifacts = publish(run, {"spec.toml": spec, "owner-prior.toml": prior})
        complete(run, started, artifacts=artifacts, prior_recorded_at_utc=timestamp, provenance=provenance)
    print(f"Registered trend-v1 · registration {run.name}")


def _registration(home: Path, registration_id: str) -> tuple[dict[str, bytes], datetime]:
    registration = run_path(home, registration_id)
    if not (registration / "02-completed.json").is_file():
        raise ValueError("Complete a valid registration before opening a development bundle")
    receipt = _completed_receipt(registration)
    if receipt["operation"] != "register" or receipt["data_kind"] != DataKind.MARKET or receipt["stage"] != STAGE:
        raise ValueError("Development requires a completed owner registration")
    inputs = _verified_files(registration, receipt)
    if set(inputs) != {"spec.toml", "owner-prior.toml"}:
        raise ValueError("Registration must bind the spec and owner prior")
    registered_at = datetime.fromisoformat(receipt["recorded_at_utc"])
    _registered_settings(inputs["spec.toml"])
    if _owner_prior(inputs["owner-prior.toml"], registered_at).isoformat() != receipt["prior_recorded_at_utc"]:
        raise ValueError("Owner prior timestamp does not match its registration receipt")
    return inputs, registered_at


def _prepare(args, home: Path) -> None:
    with attempt(
        home, "prepare-development", DataKind.MARKET, STAGE, registration=args.registration,
    ) as (run, started):
        _registration(home, args.registration)
        provenance = _provenance()
        received = now()
        originals = read_bundle(args.source, received)
        selected, selection = select_development(originals)
        dataset, _, receipt = import_development(selected, received)
        selection.update({
            "preparation_run_id": run.name, "registration": args.registration,
            "input_received_at_utc": received, "retrieved_at_utc": receipt["retrieved_at_utc"],
            "retrieval_time_basis": receipt["retrieval_time_basis"],
        })
        if _provenance() != provenance:
            raise ValueError("Checkout or environment changed during preparation")
        artifacts = publish(run, {
            "selection.json": json_bytes(selection),
            **{f"export/{name}": contents for name, contents in selected.items()},
        })
        complete(run, started, artifacts=artifacts, provenance=provenance,
                 input_received_at_utc=received, snapshot_sha256=dataset.manifest.snapshot_sha256)
    print(f"Prepared 2007–2015 development bundle · preparation {run.name}")


def _prepared_inputs(
    home: Path, preparation_id: str, registration_id: str,
) -> tuple[dict[str, bytes], datetime, str]:
    path = run_path(home, preparation_id)
    receipt = _completed_receipt(path)
    if (
        receipt["operation"] != "prepare-development" or receipt.get("registration") != registration_id
        or receipt["data_kind"] != DataKind.MARKET or receipt["stage"] != STAGE
    ):
        raise ValueError("Use a completed preparation for the same development registration")
    verified = _verified_files(path, receipt)
    if "selection.json" not in verified or any(
        not name.startswith("export/") for name in verified if name != "selection.json"
    ):
        raise ValueError("Preparation must contain bounded exports and a selection receipt")
    received = datetime.fromisoformat(receipt["input_received_at_utc"])
    return verified, received, receipt["snapshot_sha256"]


def _calculate(
    operation: str, inputs: dict[str, bytes], received: datetime, run_id: str, *, expected_snapshot: str | None = None,
):
    if operation == "fixture":
        dataset, schedule, settings, fixture_targets = load_fixture(inputs)
        snapshot = {"availability_basis": "synthetic_fixture"}
    elif operation == "develop":
        settings = _registered_settings(inputs["spec.toml"])
        export_files = {name.removeprefix("export/"): value for name, value in inputs.items() if name.startswith("export/")}
        dataset, schedule, snapshot = import_development(export_files, received)
        if "selection.json" in inputs:
            snapshot["preparation"] = json.loads(inputs["selection.json"])
        fixture_targets = None
    else:
        raise ValueError("Only completed fixture and development runs can be replayed")
    if expected_snapshot is not None and dataset.manifest.snapshot_sha256 != expected_snapshot:
        raise ValueError("Development snapshot differs from the preparation receipt")
    result = evaluate(dataset, schedule, settings, fixture_targets=fixture_targets)
    computed = outputs(result, dataset, schedule, settings, fixture_targets)
    computed["report.md"] = render_report(result, settings, run_id)
    if operation == "develop":
        checks = diagnose(result, dataset, schedule, settings)
        computed["diagnostics.json"] = json_bytes(checks)
        computed["report.md"] += render_checks(checks)
    computed["snapshot.json"] = json_bytes({
        **snapshot, "manifest": dataset.manifest, "stage": result.stage, "data_kind": result.data_kind,
    })
    return result, settings, computed


def _run(args, home: Path) -> None:
    fixture = args.command == "fixture"
    kind = DataKind.SYNTHETIC if fixture else DataKind.MARKET
    clock = now
    if fixture and args.clock:
        fixed = datetime.fromisoformat(args.clock)
        if fixed.utcoffset() != timedelta(0):
            raise ValueError("The fixture clock requires a UTC timestamp")
        clock = lambda: fixed.astimezone(UTC)

    context = {} if fixture else {"registration": args.registration, "preparation": args.prepared}
    with attempt(home, args.command, kind, STAGE, clock=clock, **context) as (run, started):
        provenance = _provenance()
        received = started["recorded_at_utc"]
        expected_snapshot = None
        if fixture:
            inputs = {name: (ROOT / "tests" / "fixtures" / name).read_bytes() for name in FIXTURES}
        else:
            inputs, registered_at = _registration(home, args.registration)
            if args.prepared:
                prepared, received, expected_snapshot = _prepared_inputs(home, args.prepared, args.registration)
                inputs.update(prepared)
            else:
                received = now()
                downloads = read_bundle(args.bundle, received, registered_at=registered_at)
                inputs.update({f"export/{name}": content for name, content in downloads.items()})
        result, settings, computed = _calculate(args.command, inputs, received, run.name, expected_snapshot=expected_snapshot)
        if _provenance() != provenance:
            raise ValueError("Checkout or environment changed during the run")
        computed.update({f"inputs/{name}": contents for name, contents in inputs.items()})
        hashes = publish(run, computed)
        complete(
            run, started, clock=clock, artifacts=hashes, snapshot_sha256=result.snapshot_sha256,
            provenance=provenance, input_received_at_utc=received,
        )
    print(computed["report.md"].decode(), end="")
    print(f"Archived report {run / 'artifacts' / 'report.md'}")


def _replay(args, home: Path) -> None:
    original = run_path(home, args.run)
    receipt = _completed_receipt(original)
    if receipt["operation"] not in {"develop", "fixture", "evaluate", "observe"}:
        raise ValueError("Replay requires a completed historical, paper or fixture run")
    with attempt(
        home, "replay", receipt["data_kind"], receipt["stage"], parent=args.run,
        requested_snapshot_sha256=args.snapshot,
    ) as (run, started):
        if receipt["snapshot_sha256"] != args.snapshot:
            raise ValueError("Snapshot does not match the original receipt")
        current = _provenance()
        for key in ("commit", "code_sha256", "lock_sha256", "python", "uv", "packages"):
            if current[key] != receipt["provenance"][key]:
                raise ValueError(f"Replay requires the recorded {key}")
        archived = _verified_files(original, receipt)
        if receipt["operation"] == "evaluate":
            release.replay_release(home, original, receipt, archived)
        elif receipt["operation"] == "observe":
            paper.replay(home, original, receipt, archived)
        else:
            inputs = {name.removeprefix("inputs/"): content for name, content in archived.items() if name.startswith("inputs/")}
            received = datetime.fromisoformat(receipt["input_received_at_utc"])
            result, settings, computed = _calculate(receipt["operation"], inputs, received, original.name)
            if (
                result.snapshot_sha256 != args.snapshot or result.data_kind != receipt["data_kind"]
                or result.stage != receipt["stage"]
            ):
                raise ValueError("Recomputed snapshot or evidence labels differ from the original receipt")
            if set(archived) - {f"inputs/{name}" for name in inputs} != set(computed):
                raise ValueError("Archived output set differs from the expected output set")
            for name, content in computed.items():
                if content != archived[name]:
                    raise ValueError(f"Replay differs from the original {name}")
        if current != _provenance():
            raise ValueError("Checkout or environment changed during replay")
        complete(run, started, snapshot_sha256=args.snapshot,
                 verified_sha256=receipt["artifacts"])
    print(f"Replayed {original.name} · {receipt['data_kind']} · {receipt['stage']} · matched all archived artifacts")


def _decide(args, home: Path) -> None:
    run = run_path(home, args.run)
    receipt = _completed_receipt(run)
    expected = {"develop": STAGE, "evaluate": Stage.FROZEN_HISTORICAL}
    if receipt["operation"] not in expected or receipt["data_kind"] != DataKind.MARKET or receipt["stage"] != expected[receipt["operation"]]:
        raise ValueError("Owner decisions require a completed market development run")
    if not args.note.strip():
        raise ValueError("Record the reason for your decision")
    replay = matching_replay(home, receipt)
    _verified_files(run, receipt)
    record(run / "03-decision.json", {
        "recorded_at_utc": now(), "run_id": run.name, "snapshot_sha256": receipt["snapshot_sha256"],
        "replay_run_id": replay["run_id"], "report_sha256": replay["verified_sha256"]["report.md"],
        "data_kind": receipt["data_kind"], "stage": receipt["stage"],
        "computed_disposition": receipt.get("disposition"),
        "owner_disposition": args.disposition, "note": args.note,
    })
    print(f"Recorded owner decision for {run.name}")


def _records(args, home: Path) -> None:
    for entry in list_runs(home):
        print(json_bytes(entry).decode(), end="")


def main() -> None:
    parser = ArgumentParser(prog="quantlab", description="Replayable local exploratory investment research")
    parser.add_argument("--version", action="version", version=version("quantlab"))
    commands = parser.add_subparsers(dest="command")
    history.arguments(commands)
    research.arguments(commands)
    explore.arguments(commands)
    action_corrections.arguments(commands)
    etf_qualification.arguments(commands)
    eodhd_history.arguments(commands)
    history_acquisition.arguments(commands)
    action_evidence.arguments(commands)
    action_resolution.arguments(commands)
    readiness.arguments(commands)
    action_review.arguments(commands)
    return_reconstruction.arguments(commands)
    market_study.arguments(commands)
    portfolio_study.arguments(commands)
    reference.arguments(commands)
    view = commands.add_parser("dashboard", help="Write an offline research dashboard (synthetic by default)")
    source = view.add_mutually_exclusive_group()
    source.add_argument("--stress", action="store_true", help="Stress synthetic portfolios and inspect rolling fits")
    source.add_argument("--lab", action="store_true", help="Explore synthetic allocations, risk, macro vintages and statistics")
    source.add_argument("--portfolio", action="store_true", help="Compare two mixes on invented ETF paths")
    source.add_argument("--run", help="Completed development, frozen historical or fixture run UUID")
    source.add_argument("--registry", action="store_true", help="Browse recorded research and owner decisions")
    destination = view.add_mutually_exclusive_group()
    destination.add_argument("--out", type=Path, help="New .html path (default: private temporary file)")
    destination.add_argument("--pages", type=Path, help="New private directory for a linked registry and dashboards")
    register = commands.add_parser("register", help="Bind a dated private owner prior to the research spec")
    register.add_argument("spec", type=Path)
    register.add_argument("--prior", type=Path, required=True)
    fixture = commands.add_parser("fixture", help="Run the invented hand-accounting case")
    fixture.add_argument("--clock", help="Override the UTC clock for synthetic testing")
    prepare = commands.add_parser("prepare-development", help="Select the registered development span from full exports")
    prepare.add_argument("--registration", required=True)
    prepare.add_argument("--source", type=Path, required=True, help="Private directory containing the originals and bundle.toml")
    develop = commands.add_parser("develop", help="Run the owner-only bounded development comparison")
    develop.add_argument("--registration", required=True)
    development_input = develop.add_mutually_exclusive_group(required=True)
    development_input.add_argument("--bundle", type=Path)
    development_input.add_argument("--prepared", help="ID from prepare-development")
    freeze = commands.add_parser("freeze", help="Seal the replayed candidate and 52 paper weekends")
    freeze.add_argument("--spec", required=True, choices=["trend-v1"])
    freeze.add_argument("--dev", required=True)
    freeze.add_argument("--candidate", required=True)
    freeze.add_argument("--planned-release", help="Planned UTC release timestamp, default now")
    evaluate_once = commands.add_parser("evaluate", help="Claim a single frozen historical release")
    evaluate_once.add_argument("--freeze", required=True)
    evaluate_once.add_argument("--bundle", type=Path)
    evaluate_once.add_argument("--release-once", action="store_true")
    evaluate_once.add_argument("--resume", help="Interrupted claimed run ID")
    observe = commands.add_parser("observe", help="Reconcile paper marks and record a timely decision or misses")
    observe.add_argument("--freeze", required=True)
    observe.add_argument("--bundle", type=Path)
    observe.add_argument("--recover", help="Verify and finish an interrupted journaled receipt by run ID")
    observe.add_argument("--through", help="Last included XNYS session (YYYY-MM-DD)")
    observe.add_argument("--reconcile-only", action="store_true")
    observe.add_argument("--close", action="store_true")
    replay = commands.add_parser("replay", help="Verify archived inputs and rebuild a completed result")
    replay.add_argument("--run", required=True)
    replay.add_argument("--snapshot", required=True)
    commands.add_parser("records", help="List completed, failed and interrupted attempts")
    decide = commands.add_parser("decide", help="Record the owner's historical decision after replay")
    decide.add_argument("--run", required=True)
    decide.add_argument("--disposition", choices=("finish", "fix", "stop"), required=True)
    decide.add_argument("--note", required=True)
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return
    handlers = {
        "research": research.run, "explore": explore.run,
        "action-corrections": action_corrections.run, "etf-qualification": etf_qualification.run,
        "eodhd-history": eodhd_history.run,
        "history-acquire": history_acquisition.run, "action-evidence": action_evidence.run,
        "action-resolution": action_resolution.run, "readiness": readiness.run,
        "action-review": action_review.run, "market-study": market_study.run,
        "return-reconstruction": return_reconstruction.run,
        "reference": reference.run, "history": history.run, "portfolio-study": portfolio_study.run,
        "dashboard": dashboard, "register": _register, "fixture": _run, "prepare-development": _prepare, "develop": _run,
        "freeze": release.freeze, "evaluate": release.release, "observe": paper.observe,
        "replay": _replay, "records": _records, "decide": _decide,
    }
    try:
        no_archive = (args.command == "dashboard" and not args.registry and args.run is None
                      or args.command == "eodhd-history" and args.operation in ("plan", "budget")
                      or args.command in ("action-evidence", "explore")
                      or args.command == "history-acquire" and (args.operation == "scan" or
                          args.operation == "plan" and not os.environ.get("QL_HOME") and not args.verification_reason)
                      or args.command == "reference" and args.dataset == "volatility"
                      or args.command == "portfolio-study" and args.operation == "dataset"
                      or args.command == "market-study" and args.operation in ("template", "demo"))
        home = None if no_archive else _archive()
        handlers[args.command](args, home)
    except (BadZipFile, OSError, ValueError, KeyError, TypeError, DecimalException, csv.Error,
            subprocess.CalledProcessError) as exc:
        print(f"quantlab: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
