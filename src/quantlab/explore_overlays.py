"""Freeze and replay one P37 momentum risk controls study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_general, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("overlays", help="Compare momentum filters and risk caps")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--general-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root,key):
    folder = explore_variants._folder(root/"general")
    receipt = _get(folder,key)
    plan = _get(folder,receipt["plan_sha256"])
    source = plan["policy"]
    require(source == receipt["result"]["policy"] and source["fee_bp"] == 5
            and receipt["research_authorized"] is False, "Changed P36 source")
    return dict(schema=1,general_sha256=key,general_plan_sha256=receipt["plan_sha256"],
                screens=source["screens"],horizon=126,volatility_days=63,annual_excess_cap="0.10",
                fee_bp=5,retrospective=True,research_authorized=False,prospective_approved=False),plan


def compare(inputs, prior, *, capture=None):
    from quantlab import overlay_regimes, overlay_attribution, overlay_absolute, overlay_volatility
    from quantlab import chrono_metrics, chrono_audit
    from quantlab.resilience_execution import Engine
    signals,panel,schedules = inputs
    engine = Engine(panel,universe=panel.keys())
    base = schedules["relative_126"]
    filtered = overlay_absolute.build(signals,base)
    winners = {c["year"]:c["winner"] for c in prior["choices"]}
    adaptive = {d:schedules[winners.get(int(d[:4]),"blend")][d] for d in base}
    targets = dict(equal=schedules["equal"],relative_126=base,adaptive=adaptive,absolute=filtered,
                   volatility=overlay_volatility.build(signals,base),combined=overlay_volatility.build(signals,filtered))
    from quantlab import overlay_audit
    overlay_audit.targets(signals,targets)
    accounts = {}
    for name,orders in targets.items():
        rows = engine.ledger(orders,5,"monthly")
        if name == "equal":
            control = rows
        sha = digest(json_bytes(rows))
        if name in prior["accounts"]:
            require(sha == prior["accounts"][name]["ledger_sha256"],"Changed P36 account")
        periods = chrono_metrics.evaluate(rows)
        chrono_audit.periods(rows,periods)
        attribution = overlay_attribution.evaluate(rows)
        chrono_audit.check(attribution["total"],periods["2011–2025"]["total_return"])
        accounts[name] = dict(ledger_sha256=sha,orders_sha256=digest(json_bytes(orders)),periods=periods,
                              attribution=attribution,regimes=overlay_regimes.evaluate(rows,control))
        overlay_audit.account(panel,rows,control,accounts[name])
    if capture is not None:
        capture.update(panel=panel,targets=targets,signals=signals)
    return accounts


def _evaluate(root,frozen, *, capture=None):
    policy,plan = _prepare(root,frozen["policy"]["general_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P37 policy")
    inputs = {}
    prior = explore_general._evaluate(root,plan,inputs=inputs)
    packet = dict(schema=1,plan_sha256=policy["general_plan_sha256"],result=prior,research_authorized=False)
    require(digest(json_bytes(packet)) == policy["general_sha256"], "P36 replay mismatch")
    groups = {}
    for k,v in inputs.items():
        dest = None if capture is None else capture.setdefault(k,{})
        groups[k] = compare(v,prior["groups"][k],capture=dest)
    return dict(policy=policy,groups=groups)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "overlays")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Overlay receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P37 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.general_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), groups={k:v["state"] for k,v in policy["screens"].items()})
    from quantlab.overlay_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P37 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed overlay comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                scored=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "overlays", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
