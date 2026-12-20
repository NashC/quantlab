"""Freeze and replay one P50 missed reset study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_influence, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("missed-resets", help="Recalculate decisions following a missed reset")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--influence-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "reset-influence")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    p = plan["policy"]
    require(receipt["research_authorized"] is False and p == receipt["result"]["policy"]
            and p["order_cost_bp"] == 5 and p["threshold_pct"] == 20 and p["other_decisions_fixed"] is True and p["keep_warmup"] is True
            and p["lags"] == [0,1,5], "Unexpected P49 source")
    return dict(schema=1, influence_sha256=key, influence_plan_sha256=receipt["plan_sha256"],
                start=2011, end=2025, threshold_pct=20, order_cost_bp=5, lags=[0,1,5],
                other_decisions_fixed=False, next_review="monthly", keep_warmup=True, retrospective=True,
                research_authorized=False, prospective_approved=False), plan


def compare(inputs, prior):
    from quantlab import (explore_delay, lag_audit, lag_execution, missed_orders,
                           missed_paths, missed_metrics, missed_audit)
    from quantlab.general_gaps import FULL
    from quantlab.mix_audit import check

    schedules = {n:(panel, orders) for n,panel,orders,_,_ in explore_delay.schedules(inputs)}
    groups = {}
    for group,(rule,_) in explore_delay.PAIRS.items():
        panel, orders = schedules[rule]
        cases = groups[group] = {}
        for lag in explore_delay.LAGS:
            k = str(lag)
            case = prior[group][k]
            source = inputs["feedback"][group]["cases"][k]
            require(source["account"] == case["baseline"] and source["monthly"] == case["monthly"],
                    "Changed P49 controls")
            selected = set(source["decisions"])
            scenarios = missed_orders.build(panel, orders, selected, lag)
            paths = missed_paths.evaluate(panel, orders, scenarios, lag)
            missed_audit.verify(panel, orders, scenarios, lag, paths)
            stats = missed_metrics.summarize(selected, scenarios, paths, case)
            # Recompute the extremes and the previously identified February event
            # with full decimal ledgers, including fees and the warmup.
            checks = {}
            for day in sorted({stats["low"],stats["high"],"2022-02-01"} & scenarios.keys()):
                account, rows = lag_execution.evaluate(panel, orders, scenarios[day], lag)
                lag_audit.verify(panel, orders, scenarios[day], lag, account, rows=rows)
                for field in ("cagr","max_drawdown"):
                    check(paths[day][field],account["periods"][FULL][field])
                checks[day] = account["ledger_sha256"]
                del rows
            cases[k] = dict(selected=sorted(selected), scenarios={d:sorted(v) for d,v in scenarios.items()},
                            paths=paths, stats=stats, checks=checks,
                            control={key:case[key] for key in ("baseline","monthly","omissions")})
    return groups


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["influence_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P50 policy")
    inputs = {}
    parent = explore_influence._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["influence_plan_sha256"], result=parent, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["influence_sha256"], "P49 replay mismatch")
    if capture is not None:
        capture.update(inputs)
    return dict(policy=policy, groups=compare(inputs, parent["groups"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "missed-resets")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Missed reset receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P50 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.influence_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), lags=policy["lags"])
    from quantlab.missed_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P50 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed missed reset result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "missed-resets", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
