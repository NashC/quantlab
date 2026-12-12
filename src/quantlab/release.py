"""Freeze one clean candidate and consume the protected period exactly once."""

import fcntl
import json
import tomllib
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from quantlab import records, vintages
from quantlab.calendar import NEW_YORK, xnys
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind, Stage
from quantlab.diagnostics import diagnose, render_checks
from quantlab.evaluate import evaluate
from quantlab.ingest import import_development, import_window, read_bundle
from quantlab.lineage import ROOT, _completed_receipt, _provenance, _verified_files, matching_replay, verified_finish
from quantlab.records import attempt, complete, list_runs, publish, read_json, record, run_path
from quantlab.report import outputs, render_report
from quantlab.spec import evaluation_settings

FROZEN = Stage.FROZEN_HISTORICAL
MARKET = DataKind.MARKET
FAMILY = "trend-v1-2016-2025"


def authority(home):
    # A copied or rolled-back archive cannot itself establish release authority.
    return home.parent / f".{home.name}-{FAMILY}"


def identity(home, freeze_id):
    return dict(path=str(home.resolve()), device=home.stat().st_dev, inode=home.stat().st_ino, freeze=freeze_id)


def opportunities(planned):
    date = planned.astimezone(NEW_YORK).date()
    saturday = date + timedelta(days=(5-date.weekday()) % 7)
    if datetime.combine(saturday, time(8), NEW_YORK) <= planned:
        saturday += timedelta(days=7)
    calendar = xnys(saturday, saturday + timedelta(weeks=52))
    weeks = []
    for i in range(52):
        start = saturday + timedelta(weeks=i)
        end = start + timedelta(days=1)
        weeks.append(dict(
            week=i+1, opens=datetime.combine(start, time(8), NEW_YORK).astimezone(UTC),
            cutoff=datetime.combine(end, time(18), NEW_YORK).astimezone(UTC),
            signal=calendar.date_to_session(start, direction="previous").date(),
            fill=calendar.date_to_session(end, direction="next").date(),
        ))
    return weeks


def development(home, run_id):
    run = run_path(home, run_id)
    receipt = _completed_receipt(run)
    if (receipt["operation"], receipt["data_kind"], receipt["stage"]) != ("develop", MARKET, Stage.EXPLORATORY):
        raise ValueError("Expected market development evidence")
    matching_replay(home, receipt)
    return receipt, _verified_files(run, receipt)


def compare(home, original, candidate, provenance):
    old, _ = development(home, original)
    verified_finish(home, old)
    current, files = development(home, candidate)
    if (original == candidate or current["provenance"] != provenance or provenance["dirty"]
            or current["snapshot_sha256"] != old["snapshot_sha256"]
            or current["registration"] != old["registration"] or "diagnostics.json" not in files):
        raise ValueError("Require a new clean, replayed candidate on the original registration and snapshot")
    for name in ("ledger.csv", "decisions.json", "schedule.json", "metrics.json", "inputs/spec.toml",
                 "inputs/owner-prior.toml"):
        if old["artifacts"][name] != current["artifacts"][name]:
            raise ValueError(f"Candidate changed {name}")
    spec = files["inputs/spec.toml"]
    if (spec != (ROOT / "specs/trend-v1.toml").read_bytes()
            or digest(spec) != "477c8f2c821c646bca180cc051c59e1110eb9c93c1718cb71e23d00090ce4ac8"):
        raise ValueError("The registered spec differs from the candidate")
    return current, spec


def freeze(args, home):
    with attempt(home, "freeze", MARKET, FROZEN, parent=args.dev, candidate=args.candidate) as (run, started):
        provenance = _provenance()
        if provenance["dirty"]:
            raise ValueError("Freeze requires a clean checkout")
        candidate, spec = compare(home, args.dev, args.candidate, provenance)
        planned = datetime.fromisoformat(args.planned_release) if args.planned_release else records.now()
        if planned.utcoffset() != timedelta(0) or planned < started["started_at_utc"]:
            raise ValueError("Expected a current or future UTC release plan")
        plan = dict(family=FAMILY, freeze=run.name, planned_release=planned, schedule=opportunities(planned),
                    spec_sha256=digest(spec), candidate=candidate["run_id"], candidate_hashes=candidate["artifacts"],
                    development_snapshot=candidate["snapshot_sha256"], provenance=provenance)
        files = {"spec.toml": spec, "plan.json": json_bytes(plan)}
        hashes = publish(run, files)
        if provenance != _provenance():
            raise ValueError("Candidate changed during freeze")
        if any(entry["operation"] == "freeze" and entry["status"] == "completed" for entry in list_runs(home)):
            raise ValueError("This family already has a freeze")
        record(authority(home) / "freeze.json", dict(**identity(home, run.name), artifacts=hashes))
        complete(run, started, artifacts=hashes, provenance=provenance)
    print(f"Frozen {run.name} · first opportunity {plan['schedule'][0]['opens']}")


def frozen(home, freeze_id, *, replay=False):
    run = run_path(home, freeze_id)
    receipt = _completed_receipt(run)
    if receipt["operation"] != "freeze" or receipt["stage"] != FROZEN or receipt["data_kind"] != MARKET:
        raise ValueError("Expected a completed freeze")
    files = _verified_files(run, receipt)
    plan = json.loads(files["plan.json"])
    if (plan["freeze"] != freeze_id or plan["family"] != FAMILY or plan["provenance"] != receipt["provenance"]
            or plan["spec_sha256"] != digest(files["spec.toml"])):
        raise ValueError("Freeze lineage mismatch")
    if not replay:
        marker = authority(home) / "freeze.json"
        expected = dict(**identity(home, freeze_id), artifacts=receipt["artifacts"])
        if not marker.exists() or read_json(marker) != expected:
            raise ValueError("Unverified or restored archive is replay-only")
        if _provenance() != plan["provenance"]:
            raise ValueError("Use the clean frozen checkout and environment")
    plan["sealed"] = datetime.fromisoformat(receipt["recorded_at_utc"])
    spec = tomllib.loads(files["spec.toml"].decode(), parse_float=Decimal)
    return plan, spec


def validate_pair(home, plan, spec, batch):
    files = vintages.load(home, batch["objects"])
    received = datetime.fromisoformat(batch["received"])
    published = vintages.check_times(files, received, plan["sealed"])
    window = spec["windows"][FROZEN]
    settings = evaluation_settings(spec, FROZEN)
    dataset, schedule, snapshot = import_window(files, received, window["start_by_symbol"],
                                                settings.last_mark_session, window["first_signal_session"])
    candidate = run_path(home, plan["candidate"])
    receipt = _completed_receipt(candidate)
    if receipt["artifacts"] != plan["candidate_hashes"]:
        raise ValueError("Frozen candidate artifacts changed")
    old = _verified_files(candidate, receipt)
    exports = {k.removeprefix("inputs/export/"): v for k, v in old.items() if k.startswith("inputs/export/")}
    previous, _, _ = import_development(exports, datetime.fromisoformat(receipt["input_received_at_utc"]))
    if previous.manifest.snapshot_sha256 != plan["development_snapshot"]:
        raise ValueError("Frozen candidate snapshot mismatch")
    diff = vintages.overlap(previous, dataset, settings)
    if window["first_signal_session"] not in diff["checked_signals"]:
        raise ValueError("Missing warmed boundary comparison")
    snapshot.update(overlap=diff, published_at_utc=published, manifest=dataset.manifest, stage=FROZEN)
    return dataset, schedule, settings, snapshot


def calculate(home, run, plan, spec, claim):
    if (claim["run_id"] != run.name or claim["freeze"] != plan["freeze"] or claim["family"] != FAMILY
            or claim["freeze_hash"] != digest(json_bytes(plan))):
        raise ValueError("Release claim mismatch")
    dataset, schedule, settings, snapshot = validate_pair(home, plan, spec, claim)
    if claim["snapshot_sha256"] != dataset.manifest.snapshot_sha256:
        raise ValueError("Sealed snapshot mismatch")
    result = evaluate(dataset, schedule, settings)
    computed = outputs(result, dataset, schedule, settings, None)
    info = diagnose(result, dataset, schedule, settings)
    computed["diagnostics.json"] = json_bytes(info)
    computed["snapshot.json"] = json_bytes(snapshot)
    computed["claim.json"] = json_bytes(claim)
    counts = claim["attempts"]
    trials = (f"\nFamily history at claim · {counts['develop']} development attempts, "
              f"{counts['evaluate']} evaluation attempts, one release, five dependent paths. "
              "See records for failed attempts and replays.\n")
    computed["report.md"] = render_report(result, settings, run.name) + render_checks(info) + trials.encode()
    return computed


def finish(home, run, started, plan, spec, claim):
    computed = calculate(home, run, plan, spec, claim)
    if _provenance() != plan["provenance"]:
        raise ValueError("Environment changed during release")
    if (run / "artifacts").exists():
        hashes = {name: digest(body) for name, body in computed.items()}
        _verified_files(run, {"artifacts": hashes})
    else:
        hashes = publish(run, computed)
    complete(run, started, artifacts=hashes, provenance=plan["provenance"],
             snapshot_sha256=claim["snapshot_sha256"], disposition=json.loads(computed["diagnostics.json"])["disposition"])
    print(computed["report.md"].decode())


def release(args, home):
    guard = authority(home) / "claim.json"
    if args.resume:
        if args.bundle or args.release_once:
            raise ValueError("Resume accepts only the freeze and claimed run ID")
        with attempt(home, "resume", MARKET, FROZEN, parent=args.resume) as (retry, event):
            plan, spec = frozen(home, args.freeze)
            claim = read_json(guard)
            if claim["run_id"] != args.resume:
                raise ValueError("Only the claimed run may resume")
            run = run_path(home, args.resume)
            with (run / ".lock").open("rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if (run / "02-completed.json").exists() or read_json(run / "sealed.json") != claim:
                    raise ValueError("Already completed or stale recovery")
                finish(home, run, read_json(run / "01-started.json"), plan, spec, claim)
            complete(retry, event)
        return
    with attempt(home, "evaluate", MARKET, FROZEN, freeze=args.freeze) as (run, started):
        if not args.release_once or not args.bundle:
            raise ValueError("Supply --bundle and explicitly authorize --release-once")
        plan, spec = frozen(home, args.freeze)
        # Serialize sealing as well as claiming. A surviving seal means the
        # period might already have been consumed even without a completion.
        with (authority(home) / "freeze.json").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if guard.exists():
                raise ValueError("Evaluation already claimed by " + read_json(guard)["run_id"])
            history = list(list_runs(home))
            if (any((home / "runs").glob("*/sealed.json"))
                    or any(e["operation"] == "evaluate" and e["status"] == "completed" for e in history)):
                raise ValueError("Release seal or completion exists without its claim. Recovery is replay-only")
            files = read_bundle(args.bundle, records.now())
            batch = dict(objects=vintages.store(home, files), received=records.now().isoformat(),
                         run_id=run.name, freeze=args.freeze, family=FAMILY)
            record(run / "batch.json", batch)
            dataset, _, _, _ = validate_pair(home, plan, spec, batch)
            counts = {op: sum(e["operation"] == op for e in history) for op in ("develop", "evaluate")}
            claim = dict(**batch, attempts=counts, snapshot_sha256=dataset.manifest.snapshot_sha256,
                         claimed_at_utc=records.now().isoformat(), freeze_hash=digest(json_bytes(plan)))
            record(run / "sealed.json", claim)
            record(guard, claim)
        finish(home, run, started, plan, spec, claim)


def verified_claim(plan, original, receipt, archived):
    claim = read_json(original / "sealed.json")
    if (claim["freeze_hash"] != digest(json_bytes(plan)) or claim["snapshot_sha256"] != receipt["snapshot_sha256"]
            or claim["run_id"] != original.name or claim["freeze"] != plan["freeze"]
            or archived["claim.json"] != json_bytes(claim) or receipt["provenance"] != plan["provenance"]
            or json.loads(archived["diagnostics.json"])["disposition"] != receipt["disposition"]
            or receipt["stage"] != FROZEN or receipt["data_kind"] != MARKET):
        raise ValueError("Frozen receipt mismatch")
    return claim


def replay_release(home, original, receipt, archived):
    plan, spec = frozen(home, receipt["freeze"], replay=True)
    claim = verified_claim(plan, original, receipt, archived)
    if calculate(home, original, plan, spec, claim) != archived:
        raise ValueError("Frozen replay differs from the release")
