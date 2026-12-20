"""Freeze and replay one P49 reset influence study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_feedback, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("reset-influence", help="Measure sensitivity to individual portfolio resets")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--feedback-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "threshold-feedback")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    p = plan["policy"]
    require(receipt["research_authorized"] is False and p == receipt["result"]["policy"]
            and p["order_cost_bp"] == 5 and p["threshold_pct"] == 20 and p["decision_basis"] == "previous_close"
            and p["lags"] == [0,1,5], "Unexpected P48 source")
    return dict(schema=1, feedback_sha256=key, feedback_plan_sha256=receipt["plan_sha256"],
                start=2011, end=2025, threshold_pct=20, order_cost_bp=5, lags=[0,1,5],
                other_decisions_fixed=True, keep_warmup=True, retrospective=True,
                research_authorized=False, prospective_approved=False), plan


def compare(inputs, prior):
    from quantlab import (explore_delay, lag_audit, lag_execution, reset_attribution,
                           reset_episodes, reset_omit, reset_audit)
    from quantlab.general_gaps import FULL
    from quantlab.mix_audit import check
    schedules = {n:(panel, orders, selected) for n,panel,orders,selected,_ in explore_delay.schedules(inputs)}
    groups = {}
    for group,(rule,_) in explore_delay.PAIRS.items():
        panel, orders, frozen = schedules[rule]
        require(sorted(frozen) == prior[group]["frozen"], "Changed original decisions")
        cases = groups[group] = {}
        for lag in explore_delay.LAGS:
            case = prior[group]["cases"][str(lag)]
            selected = set(case["decisions"])
            baseline = case["account"]
            omitted = reset_omit.evaluate(panel, orders, selected, lag, baseline)
            require(omitted.keys() == {d for d in selected if d >= "2011"}, "Incomplete omission study")
            reset_audit.verify(panel, orders, selected, lag, omitted)
            # Independently replay both growth extremes using the full decimal engine.
            ranked = sorted(omitted, key=lambda d:(float(omitted[d]["cagr"]),d))
            for day in (ranked[0], ranked[-1]):
                account, rows = lag_execution.evaluate(panel, orders, selected-{day}, lag)
                lag_audit.verify(panel, orders, selected-{day}, lag, account, rows=rows)
                for field in ("cagr","max_drawdown"):
                    check(omitted[day][field], account["periods"][FULL][field])
                del rows
            episodes = reset_episodes.build(frozen, selected)
            if episodes:
                original, revised = lag_execution.evaluate(panel, orders, selected, lag)
                require(original == baseline, "Changed P48 baseline")
                for episode in episodes:
                    dates = set(episode["reverted"])
                    restored, rows = lag_execution.evaluate(panel, orders, dates, lag)
                    lag_audit.verify(panel, orders, dates, lag, restored, rows=rows)
                    require(dates != frozen or restored == case["fixed"], "Changed P47 counterfactual")
                    episode["account"] = restored
                    episode["attribution"] = reset_attribution.compare(revised, rows)
                    reset_audit.attribution(baseline, episode)
                    del rows
                del revised
            cases[str(lag)] = dict(baseline=baseline, monthly=case["monthly"],
                                   omissions=omitted, episodes=episodes)
    return groups


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["feedback_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P49 policy")
    inputs = {}
    parent = explore_feedback._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["feedback_plan_sha256"], result=parent, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["feedback_sha256"], "P48 replay mismatch")
    if capture is not None:
        capture.update(inputs, feedback=parent["groups"])
    return dict(policy=policy, groups=compare(inputs, parent["groups"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "reset-influence")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Reset influence receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P49 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.feedback_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), lags=policy["lags"])
    from quantlab.influence_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P49 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed influence result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "reset-influence", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
