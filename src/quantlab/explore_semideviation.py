"""Freeze and replay one P51 downside weighting study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_missed, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("downside-weights", help="Compare downside risk weights with equal weights")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--missed-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "missed-resets")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    p = plan["policy"]
    require(receipt["research_authorized"] is False and p == receipt["result"]["policy"]
            and p["order_cost_bp"] == 5 and p["threshold_pct"] == 20 and p["other_decisions_fixed"] is False and p["keep_warmup"] is True
            and p["lags"] == [0,1,5], "Unexpected P50 source")
    return dict(schema=1, missed_sha256=key, missed_plan_sha256=receipt["plan_sha256"],
                start=2011, end=2025, order_cost_bp=5, lags=[0,1,5], lookback=126,
                bil_pct=20, retrospective=True, research_authorized=False,
                prospective_approved=False), plan


def compare(inputs, prior):
    from decimal import Decimal
    from quantlab import (lag_audit, lag_execution, lag_periods, matched_bills,
                          missed_losses, semideviation_orders, semideviation_audit)

    groups = {name: {str(lag): dict(losses=missed_losses.summarize(prior[name][str(lag)]))
                     for lag in lag_execution.LAGS} for name in ("bonds", "global")}
    for name, panel in (("bonds", inputs["panel"]), ("global", inputs["original"]["panel"])):
        orders = semideviation_orders.build(panel)
        semideviation_audit.verify(panel, orders)
        equal = matched_bills.build(orders, fixed=Decimal(".2"))
        semideviation_audit.verify_equal(panel, equal)
        selected = set(orders)
        for lag in lag_execution.LAGS:
            case = groups[name][str(lag)]
            semideviation_audit.verify_losses(prior[name][str(lag)], case["losses"])
            for label, schedule in (("risk", orders), ("equal", equal)):
                account, rows = lag_execution.evaluate(panel, schedule, selected, lag)
                lag_audit.verify(panel, schedule, selected, lag, account, rows=rows)
                case[label] = account
                del rows
            case["gap"] = lag_periods.compare(case["equal"], case["risk"])
            lag_audit.paired(case["equal"], case["risk"], case["gap"])
    return groups


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["missed_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P51 policy")
    inputs = {}
    parent = explore_missed._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["missed_plan_sha256"], result=parent, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["missed_sha256"], "P50 replay mismatch")
    if capture is not None:
        capture.update(inputs)
    return dict(policy=policy, groups=compare(inputs, parent["groups"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "downside-weights")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Downside weighting receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P51 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.missed_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), lags=policy["lags"])
    from quantlab.semideviation_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P51 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed weighting result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "downside-weights", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
