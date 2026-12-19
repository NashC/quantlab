"""Freeze and replay one P35 chronological comparison on authenticated P34 paths."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_blend, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("chrono", help="Compare trailing three-year selections and fixed rules")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--blend-sha256" if step == "freeze" else "--sha256", required=True)


HORIZONS = (105, 126, 147)


def _prepare(root, key):
    folder = explore_variants._folder(root / "blend")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    require(receipt["research_authorized"] is source["prospective_approved"] is False
            and source["horizons"] == list(HORIZONS) and source == receipt["result"]["policy"],
            "Unexpected P34 policy")
    return dict(schema=1, blend_sha256=key, blend_plan_sha256=receipt["plan_sha256"],
                horizons=list(HORIZONS), start=2011, end=2025, training_years=3, initial="blend",
                selection="prior_calendar_net_growth_shortest_tie", execution=source["execution"],
                retrospective=True, prospective_approved=False, research_authorized=False), plan


def compare(inputs, prior):
    from quantlab import chrono_audit, chrono_select, chrono_orders, chrono_metrics, blend_execution
    from quantlab.resilience_execution import Engine

    engine = Engine(inputs["panel"])
    schedules = inputs["schedules"]
    names = [f"relative_{n}" for n in HORIZONS]
    cases = {}
    for case, (cost, mode) in blend_execution.CASES.items():
        ledgers, results, balances = {}, {}, {}
        for name in [*names, "blend", "equal"]:
            rows = engine.ledger(schedules[name], cost, mode)
            sha = digest(json_bytes(rows))
            require(sha == prior[name][case]["ledger_sha256"], "Changed P34 ledger")
            if name in names:
                balances[name] = {int(r["date"][:4]):float(r["wealth_usd"]) for r in rows}
                ledgers[name] = [dict(date=r["date"], net_return=r["net_return"]) for r in rows]
            results[name] = dict(ledger_sha256=sha, periods=chrono_metrics.evaluate(rows))
            chrono_audit.periods(rows, results[name]["periods"])
        choices = chrono_select.choose(ledgers)
        orders = chrono_orders.build(schedules, choices)
        rows = engine.ledger(orders, cost, mode)
        results["adaptive"] = dict(ledger_sha256=digest(json_bytes(rows)), periods=chrono_metrics.evaluate(rows))
        chrono_audit.periods(rows, results["adaptive"]["periods"])
        chrono_audit.verify(inputs["panel"], schedules, balances, choices, rows, case)
        cases[case] = dict(accounts=results, choices=choices, orders_sha256=digest(json_bytes(orders)))
    return cases


def _evaluate(root, frozen):
    policy, plan = _prepare(root, frozen["policy"]["blend_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P35 policy")
    inputs = {}
    prior = explore_blend._evaluate(root, plan, inputs=inputs)
    packet = dict(schema=1, plan_sha256=policy["blend_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["blend_sha256"], "P34 replay mismatch")
    return dict(policy=policy, cases=compare(inputs, prior["accounts"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "chrono")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Chronological receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P35 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.blend_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), settings=len(policy["horizons"]),
                    blend_sha256=args.blend_sha256)
    from quantlab.chrono_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P35 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed chronological comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                blend_sha256=packet["result"]["policy"]["blend_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "chrono", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
