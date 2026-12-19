"""Freeze and replay one P31 robustness matrix using fixed P30 controls."""

import fcntl
import json
from datetime import datetime, timedelta
from pathlib import Path

from quantlab import dynamic_walk, explore_multi, explore_studio, explore_variants, history_accounts
from quantlab import resilience_stats as stats, resilience_study as study
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def arguments(actions):
    parser = actions.add_parser("resilience", help="Test the sensitivity of P30 decisions and execution")
    steps = parser.add_subparsers(dest="step", required=True)
    for step in ("freeze", "run", "replay"):
        item = steps.add_parser(step)
        item.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT)
        item.add_argument("--dynamic-sha256" if step == "freeze" else "--sha256", required=True)


def _prepare(root, key):
    folder = explore_variants._folder(root / "dynamic")
    receipt = _get(folder, key)
    body = receipt["result"]
    plan = _get(folder, receipt["plan_sha256"])["policy"]
    require(receipt["research_authorized"] is body["research_authorized"] is body["prospective_approved"] is False
            and body["retrospective"] is True and plan["controls"] == dynamic_walk.controls()
            and [x["cost_bp"] for x in body["cases"]] == [5, 15]
            and all(set(x["accounts"]) == set(dynamic_walk.NAMES) for x in body["cases"])
            and len(body["decisions"]) == 216, "Invalid P30 source")
    screens = {}
    panels = {}
    bundle = body["score_screen"]["inputs"]["bundle_sha256"]
    for field, days in (("signal_screen", dynamic_walk.sessions()), ("score_screen", history_accounts.sessions())):
        screen, panels[field] = explore_multi._screen(root, bundle, days=days)
        require(screen["state"] == "READY" and screen == body[field] == plan[field], "Changed P30 screen")
        screens[field] = screen
    policy = dict(schema=1, dynamic_sha256=key, dynamic_plan_sha256=receipt["plan_sha256"],
                  benchmarks=study.design(), primary=list(study.PRIMARY), scenarios=study.SCENARIOS,
                  screens=screens, cash_usd="10000", match="retrospective_mean_earned_weights",
                  delay="one_extra_close_after_common_entry", quarterly="Jan Apr Jul Oct",
                  draws=stats.DRAWS, block_months=stats.BLOCK, seed=stats.SEED,
                  inference="annual_log_gap_paired_circular_blocks_two_sided_Holm_9",
                  retrospective=True, prospective_approved=False, research_authorized=False)
    return policy, panels, body


def _evaluate(root, frozen):
    policy, panels, source = _prepare(root, frozen["policy"]["dynamic_sha256"])
    require(set(frozen) == {"policy", "creator", "frozen_utc"} and frozen["creator"]["dirty"] is False
            and datetime.fromisoformat(frozen["frozen_utc"]).utcoffset() == timedelta(0)
            and json_bytes(policy) == json_bytes(frozen["policy"]), "Changed P31 policy")
    result = study.evaluate(panels["signal_screen"], panels["score_screen"], source)
    return dict(result, dynamic_sha256=policy["dynamic_sha256"], screens=policy["screens"])


def _packet(root, folder, key, creator=None):
    plan = _get(folder, key)
    if creator is not None:
        require(plan["creator"] == creator, "Use the original clean revision")
    return dict(schema=1, plan_sha256=key, result=_evaluate(root, plan), research_authorized=False)


def replay(root, key):
    folder = explore_variants._folder(root / "resilience")
    packet = _packet(root, folder, _get(folder, key)["plan_sha256"])
    require(digest(json_bytes(packet)) == key, "Resilience receipt differs from replay")
    return packet


def process(root, folder, args):
    before = _provenance()
    require(not before["dirty"], "Use a clean P31 checkout")
    if args.step == "freeze":
        policy, _, _ = _prepare(root, args.dynamic_sha256)
        require(_provenance() == before, "Checkout changed during freeze")
        plan = dict(creator=before, frozen_utc=now().isoformat(), policy=policy)
        return dict(state="FROZEN", sha256=_put(folder, plan), settings=len(policy["benchmarks"]),
                    dynamic_sha256=args.dynamic_sha256)
    from quantlab.resilience_report import render
    checking = args.step == "replay"
    packet = replay(root, args.sha256) if checking else _packet(root, folder, args.sha256, before)
    identifier = digest(json_bytes(packet))
    html = render(packet).encode()
    require(_provenance() == before, "Code changed during P31 verification")
    if not checking:
        require(_put(folder, packet) == identifier, "Changed resilience comparison")
    page = folder / (identifier + ".html")
    _replace(page, html)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=identifier,
                plan_sha256=packet["plan_sha256"], results=str(page), report_sha256=digest(html),
                dynamic_sha256=packet["result"]["dynamic_sha256"])


def run(args):
    root = explore_studio.prepare_root(args.out)
    folder = explore_variants._folder(root / "resilience", create=args.step == "freeze")
    with (explore_variants._folder(root / "strategies") / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, folder, args)
    print(json.dumps(dict(output, research_authorized=False, prospective_approved=False), indent=2))
