"""Read-only handoffs for the two portfolio questions. Never import a card as authority."""

import json
import re
from decimal import Decimal, localcontext

from quantlab import study_registration as rules
from quantlab.codec import digest, json_bytes

ROUTES = {"Q1": "treasury", "Q2": "fixed_spy_bil"}
ACTIONS = {
    "MISSING": "Generate a combined evidence review and check its fingerprint.",
    "BLOCKED": "Resolve the recorded findings and refresh the evidence review.",
    "OWNER_REVIEW": "Review the exact evidence and rights before approving a release.",
    "APPROVED": "Record the prior and previous trials before owner registration.",
    "REGISTERED": "Await the owner's separate decision to run this registration.",
    "REPLAY_FAILED": "Preserve the original receipt and investigate the failed replay.",
    "REVIEW": "Resolve differences between price paths before drawing conclusions.",
    "COMPLETE": "Read the verified comparison and record the owner decision separately.",
}


def q2_config():
    return dict(schema=1, starting_cash_usd="10000", fee_bp="5", slippage_bp="0", benchmark="spy80",
                rolling_sessions=252, stress=[], portfolios={
                    name: dict(frequency="buy_and_hold", weights=weights) for name, weights in (
                        ("spy40", {"SPY": "0.4", "BIL": "0.6"}),
                        ("spy60", {"SPY": "0.6", "BIL": "0.4"}),
                        ("spy80", {"SPY": "0.8", "BIL": "0.2"}),
                        ("spy100", {"SPY": "1"}))})


def scope(question):
    return dict(symbols=list(rules.SYMBOLS) if question == "Q1" else ["BIL", "SPY"],
                start=rules.FIRST, through=rules.LAST, profile="buy_and_hold",
                convention="adjusted" if question == "Q1" else "reconstructed")


def comparison_gap(rows, candidate, baseline):
    with localcontext(prec=110):
        return tuple(Decimal(rows[baseline][metric]) - Decimal(rows[candidate][metric])
                     for metric in ("max_drawdown", "cagr"))


def q2_direction_changes(result):
    primary, reference = (comparison_gap(result[path], "spy60", "spy80")
                          for path in ("summary", "reference"))
    return [metric for metric, a, b in zip(("drawdown relief", "growth cost"), primary, reference, strict=True)
            if a.compare(0) != b.compare(0)]


def _q2_status(result):
    if result["status"] not in ("COMPLETE", "REVIEW"):
        raise ValueError("Unknown SPY/BIL receipt status")
    return "REVIEW" if result["status"] == "REVIEW" or q2_direction_changes(result) else "COMPLETE"


def _card(question, status, *, revision, pins, issues=(), result=None, synthetic=False, window=None):
    body = dict(schema=1, question=question, workflow=ROUTES[question], scope=scope(question),
                status=status, next_step=ACTIONS[status], pins=pins, revision=revision,
                issues=list(issues), result=result, synthetic=synthetic, research_authorized=False)
    if window:
        body["scope"].update(start=window[0], through=window[1])
    body = json.loads(json_bytes(body))
    body["fingerprint"] = digest(json_bytes(body))
    validate_card(body)
    return body


def validate_card(card):
    """Catch accidental mutation between adapters and renderers. Only archive replay verifies evidence."""
    body = card.copy()
    fingerprint = body.pop("fingerprint")
    q, status, pins = body["question"], body["status"], body["pins"]
    expected = scope(q)
    if body["synthetic"] is True:
        expected.update({k: body["scope"][k] for k in ("start", "through")})
    required = set() if status == "MISSING" else {"snapshot", "review", "qualification"}
    if status in ("APPROVED", "REGISTERED", "COMPLETE", "REVIEW", "REPLAY_FAILED"):
        required.add("release")
    if status in ("REGISTERED", "COMPLETE", "REVIEW", "REPLAY_FAILED"):
        required.add("registration")
    if status in ("COMPLETE", "REVIEW", "REPLAY_FAILED"):
        required.add("study")
    if (fingerprint != digest(json_bytes(body)) or body["schema"] != 1 or body["workflow"] != ROUTES[q]
            or expected != body["scope"] or body["research_authorized"] is not False
            or type(body["synthetic"]) is not bool or body["next_step"] != ACTIONS[status]
            or not body["revision"] or set(pins) != required
            or any(not re.fullmatch("[a-f0-9]{64}", v) for v in pins.values())
            or (body["result"] is not None) != (status in ("COMPLETE", "REVIEW"))
            or (status == "REVIEW" and q != "Q2")):
        raise ValueError("Changed or inconsistent study handoff")
    result = body["result"]
    if result is not None:
        if (digest(json_bytes(result)) != pins["study"] or result["registration_sha256"] != pins["registration"]
                or (q == "Q1" and result["release"]["release_sha256"] != pins["release"])
                or (q == "Q2" and (result["dataset_sha256"] != pins["release"] or _q2_status(result) != status))):
            raise ValueError("Result differs from the selected study")


def _review(home, bundle, events, extra_events):
    """Verify the producer's completion marker and reproduce all checks, including additional holds."""
    from quantlab import study_review
    from quantlab.history_sources import _read, _unique
    from quantlab.records import now

    names = ("Q1.json", "Q2.json", "Study-review.html", "provenance.json", "review.json")
    files = {name: _read(bundle / name) for name in names}
    if _read(bundle / "SHA256SUMS") != study_review.checksums(files):
        raise ValueError("Incomplete or changed evidence bundle")
    q1 = json.loads(files["Q1.json"], object_pairs_hook=_unique)
    checkout, observed = q1["checkout"], q1["reviewed_at_utc"]
    saved = json.loads(files["review.json"], object_pairs_hook=_unique)
    if (checkout["dirty"] is not False or rules._timestamp(observed) > now()
            or saved["schema"] != 2 or saved["purpose"] != "study_evidence_review"
            or saved["protocol_sha256"] != digest(json_bytes(rules.protocol()))):
        raise ValueError("Use a dated study review from a clean checkout with the current protocol")
    inputs = saved["fixed_spy_bil"]["inputs"]
    cash = saved["cash"] or {}
    reference, = inputs["references"]
    report = study_review.review(home, snapshot=inputs["snapshot"], reference=reference, events=events,
                                 extra_events=extra_events, paired_inventory=cash.get("paired_inventory"),
                                 dividend_inventory=cash.get("dividend_inventory"),
                                 reference_splits=inputs["reference_splits"])
    if files != study_review.bundle_files(report, checkout, observed):
        raise ValueError("The evidence bundle differs from replay. Refresh the scoped reports.")
    details = {}
    for q, name in ROUTES.items():
        route = report["routes"][name]
        problems = [item["reason"] + (" · " + ", ".join(item["dates"]) if item["dates"] else "")
                    for item in route["findings"]] + route["review_holds"]
        pins = dict(snapshot=inputs["snapshot"], review=digest(files["review.json"]),
                    qualification=route["qualification_sha256"])
        details[q] = (route["status"], pins, problems)
    return details


def _approved(home, events, q, pins):
    from quantlab import research_workflow as general, study_workflow

    if q == "Q1":
        key = "registration" if "registration" in pins else "release"
        verified = study_workflow.workflow(home, events, expected_snapshot=pins["snapshot"], **{key: pins[key]})
        if (verified["checks"]["approval"] != "Verified"
                or any(verified["pins"].get(k) != v for k, v in pins.items() if k not in ("study", "review"))):
            raise ValueError("Treasury release or registration differs from the review")
    else:
        if "registration" in pins:
            reg = pins["registration"]
            saved = general._read(home, reg, general._PLAN)
            receipt, report, _, config = general._registration(
                home, general._object(home, saved["plan_sha256"]), current=True)
            general._match(home, reg, receipt, {})
            if (receipt["dataset_sha256"] != pins["release"] or config != q2_config()
                    or receipt["provenance"]["dirty"] is not False):
                raise ValueError("Expected the exact Q2 registration on a clean revision")
        else:
            report, _ = general.verify(home, pins["release"])
        if digest(json_bytes(report)) != pins["qualification"] or report["inputs"]["snapshot"] != pins["snapshot"]:
            raise ValueError("SPY/BIL release differs from the review")


def _replay(home, events, q, pins):
    from quantlab import market_study, research_workflow, study_workflow

    study = pins["study"]
    if q == "Q1":
        result = market_study.saved_receipt(home, study)
    else:
        result = research_workflow._read(home, study, research_workflow._RESULT)
    if result["registration_sha256"] != pins["registration"]:
        raise ValueError("Unexpected registration for this study")
    if q == "Q1":
        checked = study_workflow.workflow(home, events, study=study, expected_snapshot=pins["snapshot"])
        if (checked["status"] != "VERIFIED" or checked["verification"]["ledgers"] != 8
                or checked["pins"]["release"] != pins["release"]):
            raise ValueError("Incomplete Treasury verification")
        return "COMPLETE", result
    replay = research_workflow.execute(home, study, replay=True)
    if (replay.pop("study_sha256") != study or json_bytes(result) != json_bytes(replay)
            or len(result["ledgers"]) != 8 or result["status"] not in ("COMPLETE", "REVIEW")):
        raise ValueError("Incomplete SPY/BIL verification")
    return _q2_status(result), result


def cards(home, *, bundle=None, events=None, extra_events=(), selections=None):
    """Select explicit IDs. No path here creates a registration, executes a new study or publishes evidence."""
    from quantlab.lineage import _provenance

    selections = {} if selections is None else selections
    revision = _provenance()
    if revision["dirty"]:
        raise ValueError("Use a clean checkout for workspace verification")
    if bundle is None:
        if selections or extra_events or events is not None:
            raise ValueError("A pinned review is required for selected evidence")
        return [_card(q, "MISSING", revision=revision["commit"], pins={}) for q in ROUTES]
    if events is None or selections.keys() - ROUTES.keys():
        raise ValueError("Supply issuer evidence and select only Q1 or Q2")
    details = _review(home, bundle, events, extra_events)
    output = []
    for q, (status, pins, issues) in details.items():
        selected = selections.get(q, {})
        result = None
        if selected:
            if (status != "OWNER_REVIEW" or set(selected) not in (
                    {"release"}, {"release", "registration"}, {"release", "registration", "study"})
                    or any(not re.fullmatch("[a-f0-9]{64}", v) for v in selected.values())):
                raise ValueError("Select an eligible release, its registration and then its study in order")
            pins.update(selected)
            _approved(home, events, q, pins)
            status = "REGISTERED" if "registration" in pins else "APPROVED"
            if "study" in pins:
                try:
                    status, result = _replay(home, events, q, pins)
                    if status == "REVIEW":
                        changes = q2_direction_changes(result)
                        if changes:
                            issues = ["Price paths disagree on " + " and ".join(changes) + " versus 80% SPY."]
                except (ArithmeticError, KeyError, IndexError, OSError, TypeError, ValueError):
                    status, result = "REPLAY_FAILED", None
                    issues = ["Recheck the selected study ID, original environment and saved ledger hashes."]
        output.append(_card(q, status, revision=revision["commit"], pins=pins, issues=issues, result=result))
    if _provenance() != revision:
        raise ValueError("Revision or environment changed during verification")
    return output
