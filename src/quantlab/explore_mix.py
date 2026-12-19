"""Freeze and replay one P38 multi-strategy portfolios study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_overlays, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("mix", help="Compare multi-strategy portfolios")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--overlays-sha256" if step == "freeze" else "--sha256", required=True)


GROUPS = ("countries","real_assets")
COMPONENTS = ("equal","relative_126","absolute","volatility")
CASES = ("monthly","cost15","delay")


def _prepare(root,key):
    folder = explore_variants._folder(root/"overlays")
    receipt = _get(folder,key)
    plan = _get(folder,receipt["plan_sha256"])
    source = plan["policy"]
    require(source == receipt["result"]["policy"] and receipt["research_authorized"] is False
            and all(source["screens"][g]["state"] == "READY" and g in receipt["result"]["groups"]
                    for g in GROUPS), "Expected both eligible P37 groups")
    return dict(schema=1,overlays_sha256=key,overlays_plan_sha256=receipt["plan_sha256"],
                groups=list(GROUPS),components=list(COMPONENTS),cases=list(CASES),
                allocation="equal_group_and_component_weights", start=2011, end=2025,
                retrospective=True,research_authorized=False,prospective_approved=False),plan


def join(inputs):
    left,right = (inputs[g]["panel"] for g in GROUPS)
    require(len(left)==len(right)==10 and left.keys() & right.keys() == {"BIL"}
            and json_bytes(left["BIL"]) == json_bytes(right["BIL"]), "Overlapping assets or different BIL histories")
    return {**left, **right}


def sensitivity(accounts):
    require(accounts.keys() == {"mix",*COMPONENTS,*("omit_"+n for n in COMPONENTS)}
            and all(set(c)==set(CASES) for c in accounts.values()),"Incomplete mix cases")
    return gaps(accounts)


def gaps(accounts):
    from decimal import Decimal as D, localcontext
    from quantlab.general_gaps import WINDOWS,FULL
    output = {}
    with localcontext(prec=100):
        for case in CASES:
            mix = accounts["mix"][case]["periods"]
            def gap(other):
                ref = accounts[other][case]["periods"]
                def diff(w,k):
                    return D(mix[w][k])-D(ref[w][k])
                return dict(growth=str(diff(FULL,"cagr")),relief=str(-diff(FULL,"max_drawdown")),
                            growth_wins=sum(diff(w,"cagr")>0 for w in WINDOWS),
                            loss_wins=sum(diff(w,"max_drawdown")<0 for w in WINDOWS))
            output[case] = {k:gap(k) for k in accounts if k!="mix"}
    return output


def _evaluate(root,frozen, *, capture=None):
    from quantlab import mix_targets,mix_execution,mix_diversification
    policy,plan = _prepare(root,frozen["policy"]["overlays_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P38 policy")
    inputs = {}
    prior = explore_overlays._evaluate(root,plan,capture=inputs)
    packet = dict(schema=1,plan_sha256=policy["overlays_plan_sha256"],result=prior,research_authorized=False)
    require(digest(json_bytes(packet)) == policy["overlays_sha256"], "P37 replay mismatch")
    panel = join(inputs)
    schedules = mix_targets.build({g:inputs[g]["targets"] for g in GROUPS})
    if capture is not None:
        capture.update(panel=panel, schedules=schedules,
                       signals=join({k:dict(panel=v["signals"]) for k,v in inputs.items()}))
    accounts,returns = mix_execution.evaluate(panel,schedules)
    from quantlab import mix_audit
    diversification = mix_diversification.evaluate(returns)
    mix_audit.verify(panel,inputs,schedules,accounts,diversification)
    return dict(policy=policy,accounts=accounts,sensitivity=sensitivity(accounts),
                diversification=diversification,
                orders_sha256={k:digest(json_bytes(v)) for k,v in schedules.items()})


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "mix")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Mix receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P38 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.overlays_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups=policy["groups"])
    from quantlab.mix_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P38 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed mix comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["accounts"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "mix", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
