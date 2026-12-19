"""Freeze and replay one P34 momentum blend comparison on authenticated P32 paths."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_downside, explore_studio, explore_variants
from quantlab import dynamic_walk, resilience_grid
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("blend", help="Compare momentum horizons and blended targets")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--downside-sha256" if step == "freeze" else "--sha256", required=True)


HORIZONS = (105, 126, 147)


def _prepare(root, key):
    folder = explore_variants._folder(root / "downside")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    require(receipt["research_authorized"] is source["prospective_approved"] is False
            and source["fee_bp"] == 5 and source["mode"] == "monthly", "Unexpected P32 policy")
    policy = dict(schema=1, downside_sha256=key, downside_plan_sha256=receipt["plan_sha256"],
                  horizons=list(HORIZONS), blend="equal_target_votes", control="equal",
                  execution={"monthly":[5,0], "delay":[5,1], "cost15":[15,0]},
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, plan


def _evaluate(root, frozen, *, inputs=None):
    from decimal import Decimal
    from quantlab import blend_orders, blend_execution, blend_sensitivity

    policy, plan = _prepare(root, frozen["policy"]["downside_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P34 policy")
    prior = explore_downside._evaluate(root, plan)
    packet = dict(schema=1, plan_sha256=policy["downside_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["downside_sha256"], "P32 replay mismatch")
    _, panels, _ = explore_downside._prepare(root, prior["resilience_sha256"])
    grid = resilience_grid.orders(panels["signal_screen"], dynamic_walk.sessions())
    schedules = blend_orders.build(grid)
    for n in HORIZONS:
        schedules[f"relative_{n}"] = grid[f"relative_{n}"]
    fixed = {k: Decimal(v) for k,v in dynamic_walk.controls()["equal"].items()}
    schedules["equal"] = dict.fromkeys(schedules["blend"], fixed)
    accounts = blend_execution.evaluate(panels["score_screen"], schedules, prior["accounts"])
    from quantlab import blend_audit
    blend_audit.verify(panels["score_screen"], schedules, accounts)
    if inputs is not None:
        inputs.update(panel=panels["score_screen"], schedules=schedules)
    return dict(policy=policy, accounts=accounts, sensitivity=blend_sensitivity.evaluate(accounts),
                orders_sha256={k:digest(json_bytes(v)) for k,v in schedules.items()})


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "blend")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Blend receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P34 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.downside_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), settings=len(policy["horizons"]),
                    downside_sha256=args.downside_sha256)
    from quantlab.blend_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P34 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed blend comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                downside_sha256=packet["result"]["policy"]["downside_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "blend", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
