"""Freeze and replay one P40 trading friction study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_matched, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("friction", help="Compare monthly and quarterly trading costs")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--matched-sha256" if step == "freeze" else "--sha256", required=True)


NAMES = ("mix", "bills", "fixed")
FEES = (5, 15, 30)
MODES = ("monthly", "quarterly")


def _prepare(root, key):
    folder = explore_variants._folder(root / "matched")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    groups = sorted(receipt["result"]["groups"])
    require(receipt["research_authorized"] is False and source == receipt["result"]["policy"]
            and set(groups) == {"original", *(g for g,s in source["screens"].items() if s["state"] == "READY")},
            "Unexpected P39 scope")
    policy = dict(schema=1, matched_sha256=key, matched_plan_sha256=receipt["plan_sha256"],
                  groups=groups, screens=source["screens"], names=list(NAMES), fees=list(FEES),
                  modes=list(MODES), start=2011, end=2025, retrospective=True,
                  prospective_approved=False, research_authorized=False)
    return policy, plan


def advantages(accounts):
    """Measure the mix against each control at exactly the tested prices."""
    from decimal import Decimal, localcontext
    from quantlab.general_gaps import FULL
    cases = [m+str(fee) for m in MODES for fee in FEES]
    require(set(accounts) == set(NAMES) and all(set(a) == set(cases) for a in accounts.values()),
            "Incomplete execution grid")
    result = {}
    with localcontext(prec=100):
        for case in cases:
            mix = accounts["mix"][case]["periods"][FULL]
            result[case] = {}
            for name in NAMES[1:]:
                ref = accounts[name][case]["periods"][FULL]
                result[case][name] = dict(
                    growth=str(Decimal(mix["cagr"])-Decimal(ref["cagr"])),
                    relief=str(Decimal(ref["max_drawdown"])-Decimal(mix["max_drawdown"])))
    return result


def _evaluate(root, frozen, *, capture=None):
    from quantlab import friction_execution, friction_audit, friction_gaps
    policy, plan = _prepare(root, frozen["policy"]["matched_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P40 policy")
    inputs = {}
    prior = explore_matched._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["matched_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["matched_sha256"], "P39 replay mismatch")
    groups = {}
    for group in policy["groups"]:
        panel = inputs[group]["panel"]
        schedules = {n:inputs[group]["schedules"][n] for n in NAMES}
        if capture is not None:
            capture[group] = dict(panel=panel, orders=schedules["mix"], signals=inputs[group]["signals"])
        accounts = friction_execution.evaluate(panel, schedules)
        for name in NAMES:
            for case, previous in (("monthly5","monthly"), ("monthly15","cost15")):
                require(accounts[name][case] == prior["groups"][group]["accounts"][name][previous],
                        "Changed P39 account")
        friction_audit.verify(panel, schedules, accounts)
        groups[group] = dict(accounts=accounts, gaps=friction_gaps.evaluate(accounts),
                             advantages=advantages(accounts))
        friction_audit.comparisons(groups[group])
    return dict(policy=policy, groups=groups)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "friction")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Friction receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P40 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.matched_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.friction_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P40 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed friction comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "friction", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
