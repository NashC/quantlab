"""Freeze and replay one P47 execution delay study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_quote_plan, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("execution-delay", help="Stress seven portfolios with delayed execution")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--quote-plan-sha256" if step == "freeze" else "--sha256", required=True)


LAGS = (0, 1, 5)
PAIRS = {"bonds": ("selective", "monthly"), "global": ("global_selective", "global_monthly")}


def _prepare(root, key):
    folder = explore_variants._folder(root / "quote-plan")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    require(receipt["research_authorized"] is False and plan["policy"] == receipt["result"]["policy"]
            and plan["policy"]["order_cost_bp"] == 5, "Unexpected P45 source")
    return dict(schema=1, quote_plan_sha256=key, quote_plan_plan_sha256=receipt["plan_sha256"],
                start=2011, end=2025, order_cost_bp=5, lags=list(LAGS), hold_decisions_fixed=True,
                retrospective=True, research_authorized=False, prospective_approved=False), plan


def schedules(inputs):
    from quantlab import fee_controls
    panel = inputs["panel"]
    for name, (orders, selected) in fee_controls.build(panel, inputs["orders"]).items():
        yield name, panel, orders, selected, inputs["bond_accounts"][name]["5"]
    original = inputs["original"]
    for band, name in (("0","global_monthly"), ("20","global_selective")):
        case = inputs["original_cases"][band]
        yield name, original["panel"], original["orders"], set(case["fills"]), case["accounts"]["5"]


def compare(inputs):
    from quantlab import lag_execution, lag_audit, lag_periods
    from quantlab.quote_plan_report import NAMES
    accounts, changes = {}, {}
    for name, panel, orders, selected, expected in schedules(inputs):
        cases = accounts[name] = {}
        for lag in LAGS:
            account, rows = lag_execution.evaluate(panel, orders, selected, lag)
            require(lag != 0 or account == expected, "Baseline ledger changed")
            lag_audit.verify(panel, orders, selected, lag, account, rows=rows)
            del rows
            cases[str(lag)] = account
        changes[name] = {k: lag_periods.compare(cases["0"], v) for k,v in cases.items() if k != "0"}
    require(accounts.keys() == NAMES.keys(), "Unexpected delay portfolios")
    edges = {group: {str(i): lag_periods.compare(accounts[monthly][str(i)], accounts[rule][str(i)])
                     for i in LAGS} for group,(rule,monthly) in PAIRS.items()}
    for name, differences in changes.items():
        for k, gap in differences.items():
            lag_audit.paired(accounts[name]["0"], accounts[name][k], gap)
    for group, (rule, monthly) in PAIRS.items():
        for k, gap in edges[group].items():
            lag_audit.paired(accounts[monthly][k], accounts[rule][k], gap)
    return dict(accounts=accounts, changes=changes, edges=edges)


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan = _prepare(root, source["quote_plan_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P47 policy")
    inputs = {}
    parent = explore_quote_plan._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["quote_plan_plan_sha256"], result=parent, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["quote_plan_sha256"], "P45 replay mismatch")
    if capture is not None:
        capture.update(inputs)
    return dict(policy=policy, **compare(inputs))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "execution-delay")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Execution delay receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P47 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.quote_plan_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), lags=policy["lags"])
    from quantlab.lag_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P47 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed delay comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                portfolios=sorted(packet["result"]["accounts"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "execution-delay", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
