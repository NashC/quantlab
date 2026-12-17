"""P20 exploratory trials linked to a pinned, previously evaluated P19 momentum receipt."""

import fcntl
import json
from pathlib import Path

from quantlab import explore_strategy, explore_studio, explore_variants, robust_cases, robust_matrix, strategy_walk
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.historian import now, require
from quantlab.lineage import _provenance

_RULES = ("momentum", "volatility")


def arguments(actions):
    parser = actions.add_parser("robustness", help="Compare two exploratory SPY rules under fixed stresses")
    steps = parser.add_subparsers(dest="step", required=True)
    for name in ("freeze", "run", "replay"):
        step = steps.add_parser(name)
        step.add_argument("--out", type=Path, default=explore_studio.DEFAULT_ROOT, help="Private P19 library")
        if name == "freeze":
            step.add_argument("--momentum-sha256", required=True, help="Previously retained P19 result ID")
        else:
            step.add_argument("--sha256", required=True, help="Frozen plan ID" if name == "run" else "P20 result ID")


def _settings():
    return dict(schema=1, research_authorized=False, retrospective=True, stress=robust_matrix.STRESS,
                controls=list(robust_matrix.CONTROLS), scenarios={r: robust_cases.cases(r) for r in _RULES})


def _original(folder, key):
    receipt = _get(folder, key)
    plan_id = receipt["plan_sha256"]
    plan = explore_strategy._validate(_get(folder, plan_id))
    require(receipt["research_authorized"] is False and plan["rule"] == "momentum"
            and receipt["result"]["rule"] == "momentum"
            and plan["source_sha256"] == receipt["result"]["source_sha256"],
            "Expected the original P19 momentum trial")
    return plan_id, plan


def freeze(strategies, folder, momentum):
    """Preserve the entire experiment, including its separate P19-compatible volatility plan."""
    creator = _provenance()
    require(not creator["dirty"], "Freeze from a clean checkout")
    _, original = _original(strategies, momentum)
    source = original["source_sha256"]
    stamp = now().isoformat()
    trial = dict(policy=strategy_walk.policy("volatility", source), creator=creator, frozen_utc=stamp)
    planned = dict(settings=_settings(), momentum_sha256=momentum, source_sha256=source,
                   volatility_plan_sha256=_put(strategies, trial), creator=creator, frozen_utc=stamp)
    require(_provenance() == creator, "Revision changed while freezing P20")
    return dict(state="FROZEN", sha256=_put(folder, planned), volatility_plan_sha256=planned["volatility_plan_sha256"])


def _evaluate(root, strategies, plan):
    require(set(plan) == {"settings", "momentum_sha256", "source_sha256", "volatility_plan_sha256",
                          "creator", "frozen_utc"}
            and json_bytes(plan["settings"]) == json_bytes(_settings()) and plan["creator"]["dirty"] is False,
            "Frozen sensitivity settings differ")
    momentum = plan["momentum_sha256"]
    first_id, first = _original(strategies, momentum)
    second_id = plan["volatility_plan_sha256"]
    frozen = _get(strategies, second_id)
    second = explore_strategy._validate(frozen)
    source = plan["source_sha256"]
    require(second["rule"] == "volatility" and first["source_sha256"] == second["source_sha256"] == source
            and frozen["creator"] == plan["creator"] and frozen["frozen_utc"] == plan["frozen_utc"],
            "Trials must share the original data and frozen volatility settings")
    # Replay P18 just once. Both rules must use exactly these same source rows.
    panel, warnings = explore_strategy._panel(root, source)
    results = {}
    for key, policy in ((first_id, first), (second_id, second)):
        rule = policy["rule"]
        body = dict(strategy_walk.evaluate(panel, policy), warnings=warnings, research_authorized=False)
        receipt = dict(schema=1, plan_sha256=key, research_authorized=False, result=body)
        if rule == "momentum":
            require(digest(json_bytes(receipt)) == momentum, "Original P19 result differs from replay")
        else:
            volatility_receipt = receipt
        trials = robust_matrix.compare(panel, body, plan["settings"]["scenarios"][rule])
        results[rule] = dict(trials, trial_sha256=digest(json_bytes(receipt)))

    def common(rule):
        return {row["key"]: row for row in results[rule]["rows"] if row["key"] in ("passive", "monthly")}

    require(common("momentum") == common("volatility"), "Common controls differ between rules")
    output = dict(source_sha256=source, rules=results, warnings=warnings, research_authorized=False)
    return output, volatility_receipt, panel


def replay(root, result_id):
    """Recompute both trial receipts and the complete matrix without writing to the library."""
    packet, volatility, _ = replay_panel(root, result_id)
    return packet, volatility


def replay_panel(root, result_id):
    """Return the identical verified inputs alongside both receipts for linked comparisons."""
    folder = explore_variants._folder(root / "robustness")
    strategies = explore_variants._folder(root / "strategies")
    packet = _get(folder, result_id)
    key = packet["plan_sha256"]
    plan = _get(folder, key)
    rules = packet["result"]["rules"]
    trial = rules["volatility"]["trial_sha256"]
    stored = _get(strategies, trial)
    require(stored["plan_sha256"] == plan["volatility_plan_sha256"]
            and rules["momentum"]["trial_sha256"] == plan["momentum_sha256"]
            and stored["result"]["source_sha256"] == packet["result"]["source_sha256"] == plan["source_sha256"],
            "Robustness packet links differ from the frozen plans")
    body, volatility, panel = _evaluate(root, strategies, plan)
    expected = dict(schema=1, plan_sha256=key, result=body, research_authorized=False)
    require(digest(json_bytes(expected)) == result_id and digest(json_bytes(volatility)) == trial,
            "Robustness results differ from replay")
    return expected, volatility, panel


def process(root, strategies, folder, args):
    if args.step == "freeze":
        return freeze(strategies, folder, args.momentum_sha256)
    checking = args.step == "replay"
    before = _provenance()
    require(not before["dirty"], "Use a clean revision for P20")
    if checking:
        packet, volatility = replay(root, args.sha256)
    else:
        plan = _get(folder, args.sha256)
        require(before == plan["creator"], "Use the clean frozen revision to run P20")
        body, volatility, _ = _evaluate(root, strategies, plan)
        packet = dict(schema=1, plan_sha256=args.sha256, result=body, research_authorized=False)
    body = packet["result"]
    trial = body["rules"]["volatility"]["trial_sha256"]
    from quantlab import robust_report
    page = robust_report.render(body).encode()
    require(_provenance() == before, "Code changed during P20")
    if not checking:
        require(_put(strategies, volatility) == trial, "Volatility receipt changed")
    result_id = args.sha256 if checking else _put(folder, packet)
    output = folder / (result_id + ".html")
    _replace(output, page)
    return dict(state="REPLAY_VERIFIED" if checking else "EXPLORATORY", sha256=result_id,
                plan_sha256=packet["plan_sha256"],
                volatility_sha256=trial, results=str(output), comparisons=sum(len(r["rows"]) for r in body["rules"].values()))


def run(args):
    root = explore_studio.prepare_root(args.out)
    strategies = explore_variants._folder(root / "strategies")
    folder = explore_variants._folder(root / "robustness", create=True)
    # The P19 lock also prevents publication in the middle of a research backup.
    with (strategies / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = process(root, strategies, folder, args)
    print(json.dumps(dict(output, research_authorized=False), indent=2))
