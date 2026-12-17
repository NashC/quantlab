"""Offline P21 exercises only. No activation, live input or order interface."""

import json
from pathlib import Path

from quantlab import explore_inputs, explore_studies, explore_variants, observation_plan
from quantlab.codec import digest, json_bytes
from quantlab.historian import require
from quantlab.strategy_rules import LOOKBACK


def arguments(actions):
    parser = actions.add_parser("observation", help="Rehearse paper observation with synthetic inputs only")
    steps = parser.add_subparsers(dest="step", required=True)
    for command in ("rehearse", "replay", "drill"):
        sub = steps.add_parser(command)
        sub.add_argument("--out", type=Path, required=True, help="Private rehearsal directory outside Git")
        if command == "rehearse":
            sub.add_argument("--rule", choices=sorted(LOOKBACK), required=True)
        else:
            sub.add_argument("--sha256", required=True, help="Retained rehearsal result SHA-256")


def _key(obj):
    return digest(json_bytes(obj))


def _review(plan, case, delivered):
    from quantlab import observation_account, observation_audit, observation_decisions, observation_inputs

    # Rebuild every decision twice. One pass physically omits all future deliveries.
    cutoff = plan["review_utc"]
    index = observation_inputs.validate(plan["sessions"], delivered)
    decisions = observation_decisions.decisions(plan, index, cutoff)
    require(len(decisions) == len(plan["slots"]), "Unaccounted decision opportunities")
    previous = _key(plan)
    chain = []
    for n, slot in enumerate(plan["slots"]):
        at = slot["cutoff_utc"]
        known = {day: [r for r in rows if r["received_utc"] <= at] for day, rows in index.items()}
        prefix = observation_decisions.decisions(plan, known, at)
        require(json_bytes(prefix) == json_bytes(decisions[:n + 1]), "Later evidence changed a decision")
        previous = _key(dict(case=case, previous=previous, decision=decisions[n]))
        chain.append(previous)
    account = observation_account.reconcile(plan, index, decisions, cutoff)
    observation_audit.verify(plan, delivered, decisions, account)
    orders = [d for d in decisions if d["status"] == "ORDER"]
    require([(f["fill_date"], f["spy_weight"]) for f in account["fills"]] ==
            [(d["fill_date"], d["spy_weight"]) for d in orders], "Unmatched paper orders")
    # A diagnostic failure must remain visible at the horizon, even after prices resume.
    pending = [f["fill_date"] for f in account["fills"] if f["status"] == "PENDING"]
    horizon = observation_inputs.snapshot(index, plan["sessions"], cutoff)
    result = "UNRESOLVED" if pending or horizon["missing"] else (
        "REVIEW_REQUIRED" if horizon["revisions"] or len(orders) < len(decisions) else "RECONCILED")
    return dict(decisions=decisions, chain=chain, account=account, review=result, pending=pending,
                timely=len(orders), missed=sum(d["status"] == "MISSED" for d in decisions),
                paused=sum(d["status"] == "PAUSED" for d in decisions))


def _compute(plan, inputs):
    require(json_bytes(plan) == json_bytes(observation_plan.policy(plan["rule"])), "Changed rehearsal plan")
    require(set(inputs) == set(observation_plan.CASES), "Missing rehearsal case")
    results = {}
    for case in observation_plan.CASES:
        deliveries = inputs[case]
        require(json_bytes(deliveries) == json_bytes(observation_plan.deliveries(plan, case)),
                "Only the sealed synthetic deliveries are allowed")
        results[case] = _review(plan, case, deliveries)
    return dict(schema=1, plan_sha256=_key(plan), deliveries_sha256=_key(inputs), cases=results,
                mode=plan["mode"], rule=plan["rule"], review_utc=plan["review_utc"],
                research_authorized=False, prospective_approved=False, trading_enabled=False)


def rehearse(folder, rule):
    plan = observation_plan.policy(rule)
    explore_studies._put(folder, plan)
    inputs = {case: observation_plan.deliveries(plan, case) for case in observation_plan.CASES}
    explore_studies._put(folder, inputs)
    body = _compute(plan, inputs)
    return explore_studies._put(folder, body), body


def documents(folder, key):
    """Return only the three authenticated objects. Never follow a supplied file path."""
    def get(sha):
        require(isinstance(sha, str), "Expected a rehearsal digest")
        value = explore_studies._get(folder, sha)
        require(isinstance(value, dict) and _key(value) == sha, "Invalid rehearsal record")
        return value

    body = get(key)
    plan = get(body.get("plan_sha256"))
    inputs = get(body.get("deliveries_sha256"))
    require(isinstance(plan.get("rule"), str), "Missing frozen rule")
    return body, plan, inputs


def replay(folder, key):
    _, plan, inputs = documents(folder, key)
    rebuilt = _compute(plan, inputs)
    require(_key(rebuilt) == key, "Rehearsal differs from replay")
    return rebuilt


def run(args):
    from quantlab.observation_report import render

    root = explore_inputs.private_output(args.out)
    require(not any((p / ".git").exists() for p in (root.resolve(), *root.resolve().parents)),
            "Store rehearsal files outside Git")
    folder = explore_variants._folder(root, create=args.step == "rehearse")
    if args.step == "drill":
        from quantlab.observation_recovery import drill
        proof = drill(folder, args.sha256)
        key = explore_studies._put(folder, proof)
        print(json.dumps(dict(proof, proof=str(folder / (key + ".json"))), indent=2))
        return
    if args.step == "rehearse":
        key, body = rehearse(folder, args.rule)
    else:
        key = args.sha256
        body = replay(folder, key)
    page = folder / (key + ".html")
    explore_studies._replace(page, render(body).encode())
    print(json.dumps(dict(state="REPLAY_VERIFIED" if args.step == "replay" else body["mode"],
                          sha256=key, rule=body["rule"], results=str(page),
                          outcomes={k: v["review"] for k, v in body["cases"].items()},
                          research_authorized=False, prospective_approved=False, trading_enabled=False), indent=2))
