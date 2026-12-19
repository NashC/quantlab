"""Freeze and replay one P33 block sensitivity comparison on authenticated P32 paths."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import explore_downside, explore_studio, explore_variants
from quantlab import resilience_study
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("tails", help="Compare downside sensitivity across block lengths")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--downside-sha256" if step == "freeze" else "--sha256", required=True)


BLOCKS = (63, 126, 252)


def _prepare(root, key):
    folder = explore_variants._folder(root / "downside")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])
    source = plan["policy"]
    require(source["benchmarks"] == resilience_study.design() and source["block_sessions"] == 126
            and source["seed"] == 3201 and source["draws"] == 2000
            and receipt["research_authorized"] is source["prospective_approved"] is False,
            "Unexpected P32 source")
    policy = dict(schema=1, downside_sha256=key, downside_plan_sha256=receipt["plan_sha256"],
                  benchmarks=source["benchmarks"], blocks=list(BLOCKS), seed=3201, draws=2000,
                  threshold=30, tail_count=100, retrospective=True, prospective_approved=False,
                  research_authorized=False)
    return policy, plan


def scenarios(paths, original, *, audit=True):
    from quantlab import tail_sampling, tail_severity, tail_pairs

    require((tail_sampling.BLOCKS, tail_sampling.SEED, tail_sampling.DRAWS) == (BLOCKS, 3201, 2000),
            "Changed P33 sampling design")
    design = resilience_study.design()
    names = set(design) | {"matched_"+k for k in design} | {"equal","spy_80","bills_40"}
    require(paths.keys() == original.keys() == names, "Incomplete P32 paths")
    results = {}
    for block in BLOCKS:
        draws = tail_sampling.simulate(paths, block)
        require(draws.keys() == names, "Missing P33 draws")
        scores = {k: tail_severity.summarize(v) for k, v in draws.items()}
        if block == 126:
            require(all({k: scores[name][k] for k in ("median","p95","frequencies")} == original[name]
                        for name in names), "P32 sample differs")
        pairs = {k: {c: tail_pairs.compare(draws[k], draws[c]) for c in (baseline, "matched_"+k)}
                 for k, baseline in design.items()}
        if audit:
            from quantlab import tail_audit
            tail_audit.verify(paths, block, draws, scores, pairs)
        results[str(block)] = dict(accounts=scores, pairs=pairs)
    return results


def _evaluate(root, frozen):
    policy, plan = _prepare(root, frozen["policy"]["downside_sha256"])
    require(set(frozen) == {"policy","creator","frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P33 policy")
    paths = {}
    prior = explore_downside._evaluate(root, plan, paths=paths)
    packet = dict(schema=1, plan_sha256=policy["downside_plan_sha256"], result=prior, research_authorized=False)
    require(digest(json_bytes(packet)) == policy["downside_sha256"], "P32 replay mismatch")
    return dict(policy=policy, scenarios=scenarios(paths, prior["samples"]))


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "tails")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Tail receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P33 checkout")
    if args.step == "freeze":
        policy, _ = _prepare(root, args.downside_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), settings=len(policy["benchmarks"]),
                    downside_sha256=args.downside_sha256)
    from quantlab.tail_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P33 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed tail comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                downside_sha256=packet["result"]["policy"]["downside_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "tails", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
