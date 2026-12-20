"""Freeze and replay one P48 delayed threshold study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_delay, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("threshold-feedback", help="Recalculate threshold decisions after delayed fills")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--delay-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "execution-delay")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    p = plan["policy"]
    require(receipt["research_authorized"] is False and p == receipt["result"]["policy"]
            and p["order_cost_bp"] == 5 and p["hold_decisions_fixed"] is True
            and p["lags"] == [0,1,5], "Unexpected P47 source")
    return dict(schema=1, delay_sha256=key, delay_plan_sha256=receipt["plan_sha256"],
                start=2011, end=2025, threshold_pct=20, order_cost_bp=5, lags=[0,1,5],
                decision_basis="previous_close", retrospective=True,
                research_authorized=False, prospective_approved=False), plan


def compare(inputs, prior):
    from quantlab import feedback_orders, feedback_audit, feedback_effects, lag_execution, lag_audit
    schedules = {n:(panel, orders, selected) for n,panel,orders,selected,_ in explore_delay.schedules(inputs)}
    groups = {}
    for group,(rule,monthly) in explore_delay.PAIRS.items():
        panel, orders, frozen = schedules[rule]
        cases = {}
        for lag in explore_delay.LAGS:
            key = str(lag)
            selected = feedback_orders.build(panel, orders, lag)
            require(lag or selected == frozen, "Zero-delay decisions changed")
            account, rows = lag_execution.evaluate(panel, orders, selected, lag)
            feedback_audit.verify(panel, orders, selected, lag, rows)
            lag_audit.verify(panel, orders, selected, lag, account, rows=rows)
            del rows
            fixed, control = prior[rule][key], prior[monthly][key]
            require(selected != frozen or account == fixed, "Unchanged decisions changed the ledger")
            effects = feedback_effects.compare(frozen, selected, fixed, account, control)
            cases[key] = dict(decisions=sorted(selected), account=account, fixed=fixed,
                              monthly=control, effects=effects)
        groups[group] = dict(frozen=sorted(frozen), cases=cases)
    return groups


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["delay_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P48 policy")
    inputs = {}
    parent = explore_delay._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["delay_plan_sha256"], result=parent, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["delay_sha256"], "P47 replay mismatch")
    if capture is not None:
        capture.update(inputs)
    return dict(policy=policy, groups=compare(inputs, parent["accounts"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "threshold-feedback")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Threshold feedback receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P48 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.delay_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), lags=policy["lags"])
    from quantlab.feedback_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P48 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed feedback result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "threshold-feedback", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
