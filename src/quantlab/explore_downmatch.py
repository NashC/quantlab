"""Freeze and replay one P52 downside risk matching study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_semideviation, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("downside-match", help="Compare downside weights with risk-scaled equal weights")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--weights-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "downside-weights")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    p = plan["policy"]
    require(receipt["research_authorized"] is False and p == receipt["result"]["policy"]
            and p["order_cost_bp"] == 5 and p["bil_pct"] == 20 and p["lookback"] == 126 and p["retrospective"] is True
            and p["lags"] == [0,1,5], "Unexpected P51 source")
    return dict(schema=1, weights_sha256=key, weights_plan_sha256=receipt["plan_sha256"],
                start=2011, end=2025, order_cost_bp=5, lags=[0,1,5], lookback=126,
                minimum_bil_pct=20, benchmark="BIL", retrospective=True, research_authorized=False,
                prospective_approved=False), plan


def compare(inputs, prior):
    from quantlab import (lag_audit, lag_execution, lag_periods, downmatch_orders,
                          downmatch_audit, downmatch_metrics, semideviation_orders)

    groups = {}
    for name, panel in (("bonds", inputs["panel"]), ("global", inputs["original"]["panel"])):
        orders = semideviation_orders.build(panel)
        matched, stats = downmatch_orders.build(panel, orders)
        downmatch_audit.verify(panel, orders, matched, stats)
        cases = {}
        groups[name] = dict(cases=cases, stats=stats, reserves={d:str(row["BIL"]) for d,row in matched.items()},
                            summary=downmatch_metrics.summarize(matched, stats))
        downmatch_audit.verify_summary(matched, stats, groups[name]["summary"])
        selected = set(orders)
        for lag in lag_execution.LAGS:
            risk = prior[name][str(lag)]["risk"]
            account, rows = lag_execution.evaluate(panel, matched, selected, lag)
            lag_audit.verify(panel, matched, selected, lag, account, rows=rows)
            del rows
            gap = lag_periods.compare(account, risk)
            lag_audit.paired(account, risk, gap)
            cases[str(lag)] = dict(risk=risk, scaled=account, gap=gap)
    return groups


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["weights_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P52 policy")
    inputs = {}
    parent = explore_semideviation._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["weights_plan_sha256"], result=parent, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["weights_sha256"], "P51 replay mismatch")
    if capture is not None:
        capture.update(inputs, references={g: {k:c["equal"] for k,c in cases.items()}
                                          for g,cases in parent["groups"].items()})
    return dict(policy=policy, groups=compare(inputs, parent["groups"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "downside-match")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Downside matching receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P52 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.weights_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), lags=policy["lags"])
    from quantlab.downmatch_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P52 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed weighting result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "downside-match", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
