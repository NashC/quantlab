"""Freeze and replay one P43 bond cost study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_bond_check, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("fees", help="Compare bond costs and passive controls")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--bond-check-sha256" if step == "freeze" else "--sha256", required=True)


FEES = (0, 1, 5, 15, 30)
NAMES = ("monthly", "selective", "agg", "equal", "fixed")


def _prepare(root, key):
    folder = explore_variants._folder(root / "bond-check")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    require(receipt["research_authorized"] is False and source == receipt["result"]["policy"]
            and source["funds"] == list(explore_bond_check.FUNDS) and source["bands"] == [0,20],
            "Unexpected P42 scope")
    policy = dict(schema=1, bond_check_sha256=key, bond_check_plan_sha256=receipt["plan_sha256"],
                  groups=["bonds"], fees=list(FEES), names=list(NAMES), passive="quarterly",
                  cost_basis="assumed_bp_per_dollar_traded", start=2011, end=2025,
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, plan


def decompose(accounts):
    from decimal import Decimal as D, localcontext
    from quantlab.general_gaps import FULL
    from quantlab.friction_gaps import _compare
    require(set(accounts) == set(NAMES) and all(set(c) == set(map(str, FEES)) for c in accounts.values()),
            "Incomplete P43 grid")
    def growth(name, fee):
        return D(accounts[name][fee]["periods"][FULL]["cagr"])
    result = {}
    with localcontext(prec=100):
        for fee in map(str, FEES):
            controls = {}
            for name in NAMES:
                if name == "selective":
                    continue
                diff = _compare(accounts[name][fee], accounts["selective"][fee])
                gross = growth("selective","0") - growth(name,"0")
                saving = ((growth(name,"0") - growth(name,fee))
                          - (growth("selective","0") - growth("selective",fee)))
                require(abs(gross+saving-D(diff["growth"])) < D("1e-45"), "Fee attribution mismatch")
                controls[name] = dict(diff, gross=str(gross), cost_effect=str(saving))
            result[fee] = controls
    return result


def compare(panel, orders, baseline):
    from datetime import date
    import numpy as np
    from quantlab import fee_audit, fee_controls, fee_execution, fee_trades, friction_audit
    accounts, trades = {}, {}
    names = ["BIL", *explore_bond_check.FUNDS]
    days = [r["date"] for r in panel["BIL"]]
    levels = np.array([[float(r["total_index"]) for r in panel[k]] for k in names]).T
    windows = friction_audit.scoring_windows(list(map(date.fromisoformat, days)))
    for name, (schedule, selected) in fee_controls.build(panel, orders).items():
        accounts[name], trades[name] = {}, {}
        targets = {i:np.array([float(schedule[d][k]) for k in names])
                   for i,d in enumerate(days) if d in selected}
        for fee in FEES:
            key = str(fee)
            account, rows = fee_execution.evaluate(panel, schedule, selected, fee)
            if name in ("monthly","selective") and key in baseline["fees"]:
                require(account == baseline["fees"][key][name], "Changed P42 account")
            friction_audit._account(levels, targets, fee, windows, account)
            trades[name][key] = fee_trades.evaluate(rows, fee)
            fee_audit.trades(panel, schedule, selected, fee, trades[name][key])
            accounts[name][key] = account
            del rows
    comparisons = decompose(accounts)
    fee_audit.gaps(accounts, comparisons)
    return dict(accounts=accounts, trades=trades, comparisons=comparisons)


def _evaluate(root, frozen, *, capture=None):
    policy, plan = _prepare(root, frozen["policy"]["bond_check_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P43 policy")
    inputs = {}
    prior = explore_bond_check._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["bond_check_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["bond_check_sha256"], "P42 replay mismatch")
    if capture is not None:
        capture.update(inputs)
    result = compare(inputs['panel'], inputs['orders'], baseline=prior["groups"]["bonds"]["full"])
    return dict(policy=policy, groups=dict(bonds=result))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "fees")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Fee receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P43 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.bond_check_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.fee_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P43 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed fee comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "fees", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
