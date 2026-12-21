"""Freeze and replay one P56 momentum transfer study."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_strategy, explore_transfer, explore_studio, explore_variants

from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("momentum-transfer", help="Transfer the frozen P19 momentum rule across four ETFs")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--momentum-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "strategies")
    trial = _get(folder, key)
    p = explore_strategy._validate(_get(folder, trial["plan_sha256"]))
    require(p["rule"] == trial["result"]["rule"] == "momentum" and p["lookback"] == 252
            and trial["research_authorized"] is False, "Expected P19 momentum")
    source = p["source_sha256"]
    studies = explore_variants._folder(root / "studies")
    packet = _get(studies, source)
    ready = _get(studies, packet["readiness_sha256"])
    bundles = {k: ready["studies"][v]["bundle_sha256"] for k, v in explore_transfer.STUDIES.items()}
    require(set(packet["results"]) == set(explore_transfer.STUDIES.values())
            and len(set(bundles.values())) == 3 and all(explore_variants._HASH.fullmatch(h)
                                                       for h in bundles.values()), "Expected three P18 bundles")
    return dict(schema=1, momentum_sha256=key, momentum_plan_sha256=trial["plan_sha256"],
                source_sha256=source, readiness_sha256=packet["readiness_sha256"], bundles=bundles,
                quality_sha256=ready["quality_sha256"], checkpoint=ready["checkpoint"],
                symbols=["SPY", *explore_transfer.STUDIES], reserve="BIL", lookback=252,
                threshold="0", cap="0.8", costs_bp=[5, 15], starting_cash_usd="10000",
                fills=p["fills"], folds=p["folds"], terminal_sale=False,
                controls=["buy_and_hold_80_20", "monthly_80_20"], retrospective=True,
                research_authorized=False, prospective_approved=False)


def _evaluate(root, frozen):
    from quantlab import momentum_cases, momentum_verify, momentum_report

    source = frozen["policy"]
    policy = _prepare(root, source["momentum_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(source), "Changed P56 policy")
    _, original = explore_strategy.replay(root, explore_variants._folder(root / "strategies"),
                                         policy["momentum_sha256"])
    full, warnings = explore_transfer._panels(root, policy)
    groups, targets = {}, {}
    for symbol in policy["symbols"]:
        panel = {name: full[name] for name in (symbol, "BIL")}
        orders, accounts = momentum_cases.evaluate(panel, symbol)
        momentum_verify.verify(panel, symbol, orders, accounts)
        if symbol == "SPY":
            for k in ("strategy", "benchmark"):
                require(json_bytes(accounts["5"][k]) == json_bytes(original["ledgers"][k]),
                        "Different P19 control")
        targets[symbol] = {day: str(weight) for day, weight in orders.items()}
        groups[symbol] = momentum_report.summarize(symbol, accounts)
        momentum_verify.verify_summary(symbol, accounts, groups[symbol])
    return dict(policy=policy, groups=groups, targets=targets, warnings=warnings)


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "momentum-transfer")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Momentum transfer receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P56 checkout")
    if args.step == "freeze":
        policy = _prepare(root, args.momentum_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), symbols=policy["symbols"])
    from quantlab.momentum_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P56 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed transfer result")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                groups=sorted(packet["result"]["groups"]))


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "momentum-transfer", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
