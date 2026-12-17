"""One immutable P19 trial per freeze. No provider, current database or formal release."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore, explore_inputs, explore_studies, explore_studio, explore_variants, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.strategy_rules import LOOKBACK


def arguments(actions):
    parser = actions.add_parser("strategy", help="Freeze, evaluate or replay an exploratory SPY/BIL rule")
    steps = parser.add_subparsers(dest="step", required=True)
    for command in ("freeze", "run", "replay"):
        sub = steps.add_parser(command)
        sub.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT, help="Existing private P18 library")
        if command == "freeze":
            sub.add_argument("--source-sha256", required=True, help="Independently retained P18 study packet hash")
            sub.add_argument("--rule", choices=sorted(LOOKBACK), required=True)
        else:
            sub.add_argument("--sha256", required=True, help="Frozen plan hash" if command == "run" else "Result hash")


def _panel(root, source):
    # Verify the saved controls, full source mapping, corporate actions and attribution.
    batch = explore_studies.replay(root, explore_variants._folder(root / "studies"), source)
    require("nasdaq" in batch["results"], "Expected the reproduced P18 Nasdaq control")
    pin = batch["studies"]["nasdaq"]["bundle_sha256"]
    data, inputs = explore_inputs.read_bundle(root / "pins" / pin)
    require(inputs["quality_sha256"] == batch["quality_sha256"] and data["checkpoint"] == batch["checkpoint"],
            "Trial checkpoint mismatch")
    selected = [h for h in data["histories"] if h["market"] == "US" and h["code"] in ("SPY", "BIL")]
    days = strategy_walk.sessions()
    report, panel = explore.inspect_panel(dict(data, histories=selected), days)
    explore.describe_inputs(report, inputs)
    require(len(selected) == 2 and report["state"] == "READY" and report["common_sessions"] == days
            and set(panel) == {"SPY", "BIL"}, "SPY/BIL data unavailable or blocked")
    warnings = list(report["limitations"])
    for symbol, item in report["instruments"].items():
        warnings.extend(f"{symbol} · {warning}" for warning in item["warnings"])
    return panel, warnings


def _validate(frozen):
    require(set(frozen) == {"creator", "frozen_utc", "policy"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0),
            "Invalid strategy freeze record")
    plan = frozen["policy"]
    require(json_bytes(plan) == json_bytes(strategy_walk.policy(plan["rule"], plan["source_sha256"])),
            "Frozen strategy differs from this implementation")
    return plan


def _compute(root, frozen):
    plan = _validate(frozen)
    panel, warnings = _panel(root, plan["source_sha256"])
    return dict(strategy_walk.evaluate(panel, plan), warnings=warnings, research_authorized=False)


def replay(root, folder, result_id):
    """Verify a result without publishing HTML or consulting the working archive."""
    receipt = explore_studies._get(folder, result_id)
    key = receipt["plan_sha256"]
    frozen = explore_studies._get(folder, key)
    body = _compute(root, frozen)
    expected = dict(schema=1, plan_sha256=key, research_authorized=False, result=body)
    require(digest(json_bytes(expected)) == result_id, "Strategy result differs from replay")
    return key, body


def _process(root, folder, args):
    get = explore_studies._get
    if args.step == "freeze":
        source = get(explore_variants._folder(root / "studies"), args.source_sha256)
        require(source["research_authorized"] is False and "nasdaq" in source["results"],
                "Use a P18 packet containing the Nasdaq comparison")
        creator = _provenance()
        require(not creator["dirty"], "Freeze a trial from a clean checkout")
        plan = strategy_walk.policy(args.rule, args.source_sha256)
        key = explore_studies._put(folder, dict(policy=plan, creator=creator, frozen_utc=now().isoformat()))
        return dict(state="FROZEN", sha256=key, rule=args.rule, folds=len(plan["folds"]), fills=len(plan["fills"]))

    if args.step == "run":
        key = args.sha256
        frozen = get(folder, key)
        require(_provenance() == frozen["creator"], "Trial requires the clean frozen revision and environment")
        body = _compute(root, frozen)
        require(_provenance() == frozen["creator"], "Trial code changed during evaluation")
        # The same frozen ID yields the same result ID on an identical rerun.
        receipt = dict(schema=1, plan_sha256=key, research_authorized=False, result=body)
        result_id = explore_studies._put(folder, receipt)
        state = "EXPLORATORY"
    else:
        result_id = args.sha256
        key, body = replay(root, folder, result_id)
        state = "REPLAY_VERIFIED"

    from quantlab.strategy_report import render
    page = folder / (result_id + ".html")
    explore_studies._replace(page, render(body).encode())
    return dict(state=state, sha256=result_id, plan_sha256=key, rule=body["rule"],
                summary=body["summary"], results=str(page))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "strategies", create=True)
    with (folder / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(json.dumps(dict(_process(root, folder, args), research_authorized=False), indent=2))
