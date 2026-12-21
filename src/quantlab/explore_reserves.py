"""Freeze and replay one P53 fixed bill reserve study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_downmatch, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("fixed-reserves", help="Compare five fixed bill targets with monthly risk matching")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--match-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "downside-match")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    p = plan["policy"]
    require(receipt["research_authorized"] is False and p == receipt["result"]["policy"]
            and p["order_cost_bp"] == 5 and p["minimum_bil_pct"] == 20 and p["benchmark"] == "BIL" and p["lookback"] == 126 and p["retrospective"] is True
            and p["lags"] == [0,1,5], "Unexpected P52 source")
    return dict(schema=1, match_sha256=key, match_plan_sha256=receipt["plan_sha256"],
                start=2011, end=2025, order_cost_bp=5, lags=[0,1,5], fixed_pct=[20,30,40,50,60],
                annual_sessions=252, benchmark="BIL", retrospective=True, research_authorized=False,
                prospective_approved=False), plan


def compare(inputs, prior):
    from decimal import Decimal
    from quantlab import (lag_audit, lag_execution, lag_periods, fixed_grid, fixed_audit,
                          realized_bills, semideviation_orders, matched_bills)

    groups = {}
    for name, panel in (("bonds", inputs["panel"]), ("global", inputs["original"]["panel"])):
        grid = fixed_grid.build(panel)
        fixed_audit.verify_grid(panel, grid)
        risky = sorted(panel.keys() - {"BIL"})
        scaled = {day:matched_bills.allocate(risky, Decimal(v))
                  for day,v in prior[name]["reserves"].items()}
        schedules = dict(grid, scaled=scaled, risk=semideviation_orders.build(panel))
        cases = groups[name] = {}
        for lag in lag_execution.LAGS:
            key = str(lag)
            controls = dict(prior[name]["cases"][key])
            controls["20"] = inputs["references"][name][key]
            case = cases[key] = {}
            for label, orders in schedules.items():
                selected = set(orders)
                account, rows = lag_execution.evaluate(panel, orders, selected, lag)
                lag_audit.verify(panel, orders, selected, lag, account, rows=rows)
                if label in ("risk", "scaled", "20"):
                    require(account == controls[label], "Changed P53 reference account")
                realized = realized_bills.measure(panel, rows)
                fixed_audit.verify_risk(panel, rows, realized)
                del rows
                case[label] = dict(account=account, realized=realized)
            base = case["scaled"]["account"]
            for entry in case.values():
                entry["gap"] = lag_periods.compare(base, entry["account"])
                lag_audit.paired(base, entry["account"], entry["gap"])
    return groups


def _evaluate(root, frozen):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["match_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P53 policy")
    inputs = {}
    parent = explore_downmatch._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["match_plan_sha256"], result=parent, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["match_sha256"], "P52 replay mismatch")
    return dict(policy=policy, groups=compare(inputs, parent["groups"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "fixed-reserves")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Fixed reserve receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P53 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.match_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), lags=policy["lags"])
    from quantlab.reserve_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P53 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed reserve result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "fixed-reserves", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
