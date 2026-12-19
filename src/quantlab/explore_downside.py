"""Freeze and replay one P32 downside comparison on authenticated P31 paths."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import dynamic_walk, explore_multi, explore_studio, explore_variants, history_accounts
from quantlab import downside_study as study, resilience_study
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("downside", help="Compare historical and resampled losses")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--resilience-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    from quantlab import downside_crises, downside_sample

    folder = explore_variants._folder(root / "resilience")
    receipt = _get(folder, key)
    plan = _get(folder, receipt["plan_sha256"])["policy"]
    body = receipt["result"]
    require(receipt["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and body["screens"] == plan["screens"]
            and plan["benchmarks"] == resilience_study.design()
            and body["accounts"].keys() == plan["benchmarks"].keys()
            and body["dynamic_sha256"] == plan["dynamic_sha256"], "Changed P31 source")
    previous = _get(explore_variants._folder(root / "dynamic"), body["dynamic_sha256"])["result"]
    require(previous["score_screen"] == body["screens"]["score_screen"]
            and previous["cases"][0]["cost_bp"] == 5, "Unmatched monthly 80/20 source")
    controls = dict(body["controls"], spy_80=previous["cases"][0]["accounts"]["spy_80"])
    panels = {}
    bundle = body["screens"]["score_screen"]["inputs"]["bundle_sha256"]
    for field, days in (("signal_screen", dynamic_walk.sessions()), ("score_screen", history_accounts.sessions())):
        screen, panels[field] = explore_multi._screen(root, bundle, days=days)
        require(screen["state"] == "READY" and screen == body["screens"][field], "Changed P31 screen")
    policy = dict(schema=1, resilience_sha256=key, resilience_plan_sha256=receipt["plan_sha256"],
                  dynamic_sha256=body["dynamic_sha256"], screens=body["screens"], benchmarks=plan["benchmarks"],
                  fee_bp=5, mode="monthly", thresholds=[10, 20, 30, 40], windows=downside_crises.WINDOWS,
                  draws=downside_sample.DRAWS, block_sessions=downside_sample.BLOCK, seed=downside_sample.SEED,
                  sampling="entry_once_paired_circular_net_returns", primary=list(resilience_study.PRIMARY),
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, panels, dict(body, controls=controls)


def _evaluate(root, frozen, *, paths=None):
    policy, panels, source = _prepare(root, frozen["policy"]["resilience_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P32 policy")
    result = study.evaluate(panels["signal_screen"], panels["score_screen"], source, paths=paths)
    return dict(result, resilience_sha256=policy["resilience_sha256"], screens=policy["screens"])


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "downside")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Downside receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P32 checkout")
    if args.step == "freeze":
        policy, _, _ = _prepare(root, args.resilience_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), settings=len(policy["benchmarks"]),
                    resilience_sha256=args.resilience_sha256)
    from quantlab.downside_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P32 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed downside comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                resilience_sha256=packet["result"]["resilience_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "downside", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
