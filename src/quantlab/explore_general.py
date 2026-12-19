"""Freeze and replay one P36 momentum generalization study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_inputs, dynamic_walk, history_accounts, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("general", help="Compare momentum across three ETF groups")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        if step == "freeze":
            item.add_argument("--pins", nargs=3, metavar="SHA256", help="Sector, country and real-asset bundles")
        else:
            item.add_argument("--sha256", required=True)


GROUPS = {"sectors":"XLB XLE XLF XLI XLK XLP XLU XLV XLY","countries":"EWA EWC EWG EWJ EWW EWZ EWT EWY EZA","real_assets":"GLD SLV DBC DBA DBB DBO GDX VNQ TIP"}


def addresses(group):
    return sorted("US:"+s for s in [*GROUPS[group].split(),"BIL"])


def _pin(root):
    from quantlab import world_trade_dates as w
    return [explore_inputs.pin(w.DEFAULT_DATABASE, w.DEFAULT_QUALITY, root/"pins",
                               addresses=addresses(k)).name for k in GROUPS]


def _prepare(root, pins):
    screens, panels, checkpoint = screen(root, pins, GROUPS)
    return dict(schema=1, pins=list(pins), groups=GROUPS, screens=screens, checkpoint=checkpoint,
                horizons=[105,126,147], top=4, bill_weight="0.2", fee_bp=5, training_years=3,
                retrospective=True, prospective_approved=False, research_authorized=False), panels


def screen(root, pins, groups):
    from quantlab import explore
    require(len(pins) == len(groups) and all(explore_variants._HASH.fullmatch(k) for k in pins),
            "Unexpected bundle identifiers")
    screens, panels = {}, {}
    checkpoint = None
    for group, pin in zip(groups,pins,strict=True):
        data, inputs = explore_inputs.read_bundle(explore_variants._folder(root/"pins"/pin))
        require(data["scope"] == sorted("US:"+s for s in groups[group].split()+["BIL"]) and inputs["bundle_sha256"] == pin, "Unexpected ETF scope")
        if checkpoint is None:
            checkpoint = data["checkpoint"]
        require(data["checkpoint"] == checkpoint, "Mixed archive checkpoints")
        report, signals = explore.inspect_panel(data, dynamic_walk.sessions())
        blocks = {k:r["blockers"] for k,r in report["instruments"].items() if r["blockers"]}
        warnings = {k:r["warnings"] for k,r in report["instruments"].items() if r["warnings"]}
        if report["state"] == "READY":
            score, panel = explore.inspect_panel(data, history_accounts.sessions())
            require(score["state"] == "READY" and signals.keys() == panel.keys()
                    == set(groups[group].split()+["BIL"]), "Incomplete scoring panel")
            panels[group] = (signals,panel)
        require(bool(blocks) == (group not in panels), "Inconsistent group status")
        screens[group] = dict(inputs=inputs, state=report["state"], blockers=blocks, warnings=warnings)
    return screens, panels, checkpoint


def _evaluate(root, frozen, *, inputs=None):
    from quantlab import general_execution, general_orders, general_gaps
    policy, panels = _prepare(root, frozen["policy"]["pins"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P36 policy")
    groups = {}
    for name,(signals,panel) in panels.items():
        schedules = general_orders.build(signals)
        case = general_execution.evaluate(panel,schedules)
        if inputs is not None:
            inputs[name] = (signals,panel,schedules)
        groups[name] = dict(case,gaps=general_gaps.evaluate(case["accounts"]))
        _audit_gaps(groups[name])
    return dict(policy=policy, groups=groups)


def _audit_gaps(case):
    from decimal import Decimal as D, localcontext
    from quantlab import general_gaps
    base = case["accounts"]["equal"]["periods"]
    with localcontext(prec=120):
        for name, row in case["gaps"].items():
            rule = case["accounts"][name]["periods"]
            for metric, gap, wins, sign in (("cagr","growth_gap","growth_wins",1),
                                            ("max_drawdown","loss_relief","loss_wins",-1)):
                delta = {k:sign*(D(v[metric])-D(base[k][metric])) for k,v in rule.items()}
                require(abs(delta.pop(general_gaps.FULL)-D(row[gap])) < D("1e-45")
                        and sum(v>0 for v in delta.values()) == row[wins], "Changed P36 window counts")


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "general")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Generalization receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P36 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.pins or _pin(root))
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups={k:v["state"] for k,v in policy["screens"].items()})
    from quantlab.general_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P36 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed generalization comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "general", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
