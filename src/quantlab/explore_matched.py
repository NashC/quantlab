"""Freeze and replay one P39 matched benchmark study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_mix, explore_general, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("matched", help="Compare reserve and risk controls")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--mix-sha256" if step == "freeze" else "--sha256", required=True)
        if step == "freeze":
            item.add_argument("--pins", nargs=2, required=True, help="Bond and equity style bundles")


GROUPS = {"bonds": "AGG TLT LQD TIP HYG MBB SHY BIV BSV",
          "styles": "IVE IVW IJJ IJK IJS IJT RSP DVY SDY"}
NAMES = ("mix", "equal", "fixed", "bills", "risk")


def _prepare(root, key, pins):
    folder = explore_variants._folder(root / "mix")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    require(receipt["research_authorized"] is False and plan["policy"] == receipt["result"]["policy"],
            "Unexpected P38 receipt")
    screens, panels, checkpoint = explore_general.screen(root, pins, GROUPS)
    policy = dict(schema=1, mix_sha256=key, mix_plan_sha256=receipt["plan_sha256"],
                  screens=screens, pins=list(pins), groups=GROUPS, checkpoint=checkpoint,
                  cases=list(explore_mix.CASES), names=list(NAMES), fixed_bil="0.30",
                  risk_sessions=63, max_risky="0.8", start=2011, end=2025,
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, plan, panels


def transfer(signals, *, risky_count=9):
    from decimal import Context, localcontext, ROUND_DOWN
    from quantlab import general_orders, overlay_absolute, overlay_volatility, mix_targets
    orders = general_orders.build(signals, risky_count=risky_count)
    base, equal = orders["relative_126"], orders["equal"]
    components = (equal, base, overlay_absolute.build(signals, base, risky_count=risky_count),
                  overlay_volatility.build(signals, base))
    mix = {}
    with localcontext(Context(prec=50)):
        for day in base:
            row = {k: (sum(c[day][k] for c in components)/4).quantize(mix_targets.UNIT, rounding=ROUND_DOWN)
                   for k in sorted(signals) if k != "BIL"}
            row["BIL"] = 1 - sum(row.values())
            mix[day] = row
    return mix, equal


def compare(signals, panel, mix, equal, *, capture=None):
    from decimal import Decimal
    from quantlab import matched_execution, matched_bills, matched_risk
    risk, stats = matched_risk.build(signals, mix)
    schedules = dict(mix=mix, equal=equal, bills=matched_bills.build(mix),
                     fixed=matched_bills.build(mix, fixed=Decimal(".30")), risk=risk)
    accounts = matched_execution.evaluate(panel, schedules)
    from quantlab import matched_audit
    matched_audit.verify(signals, panel, schedules, accounts, stats)
    if capture is not None:
        capture.update(panel=panel, schedules=schedules, signals=signals)
    return dict(accounts=accounts, risk=stats, gaps=explore_mix.gaps(accounts),
                orders_sha256={k:digest(json_bytes(v)) for k,v in schedules.items()})


def _evaluate(root, frozen, *, capture=None):
    source = frozen["policy"]
    policy, plan, panels = _prepare(root, source["mix_sha256"], source["pins"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P39 policy")
    inputs = {}
    prior = explore_mix._evaluate(root, plan, capture=inputs)
    packet = dict(schema=1, plan_sha256=policy["mix_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["mix_sha256"], "P38 replay mismatch")
    orders = inputs["schedules"]
    def destination(group):
        return None if capture is None else capture.setdefault(group, {})
    original = compare(inputs["signals"], inputs["panel"], orders["mix"], orders["equal"],
                       capture=destination("original"))
    for name in ("mix", "equal"):
        require(original["accounts"][name] == prior["accounts"][name], "Changed P38 trades")
    groups = {"original": original}
    for group, (signals, panel) in panels.items():
        groups[group] = compare(signals, panel, *transfer(signals), capture=destination(group))
    return dict(policy=policy, groups=groups)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "matched")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Matched receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P39 checkout")
    if args.step == "freeze":
        policy, _, _ = _prepare(root, args.mix_sha256, args.pins)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.matched_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P39 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed matched comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "matched", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
