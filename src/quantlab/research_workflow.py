"""Publish owner-reviewed close panels, register studies and verify deterministic replays."""

import json
from decimal import Context, Decimal, localcontext

from quantlab import research_dataset, research_engine, research_policy
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob, _store, _writer
from quantlab.history_sources import _unique
from quantlab.lineage import _provenance
from quantlab.records import now
from quantlab.study_registration import _timestamp

_DATASET = "research_close_release"
_PLAN = "research_portfolio_registration"
_RESULT = "research_portfolio_result"


def _read(home, key, purpose):
    receipt = json.loads(_blob(home / "history" / "research", key))
    if receipt.get("purpose") != purpose or receipt.get("schema") != 1:
        raise ValueError("Expected a schema 1 " + purpose)
    return receipt


def _object(home, key):
    return _blob(home / "history" / "objects", key)


def _match(home, key, receipt, files):
    if digest(json_bytes(receipt)) != key or _read(home, key, receipt["purpose"]) != receipt:
        raise ValueError("Research receipt differs from replay")
    for data in files.values():
        if _object(home, digest(data)) != data:
            raise ValueError("Research artifact differs from replay")


def _publish(home, receipt, files, report):
    key = digest(json_bytes(receipt))
    with _writer(home, "research") as folder:
        research_dataset.check_current(home, report)
        try:
            _store(folder, receipt, [files])
        except FileExistsError:
            _match(home, key, receipt, files)
    return key


def _decision(raw, template, decision, earliest):
    owner = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(owner, dict) or owner.keys() != template.keys()
            or type(owner["schema"]) is not int or owner["schema"] != 1
            or owner["decision"] != decision):
        raise ValueError(f"Expected an explicit owner decision to {decision} using the complete template")
    when = _timestamp(owner["recorded_at_utc"])
    if not _timestamp(earliest) <= when <= now():
        raise ValueError("Decision must follow the inputs and cannot be in the future")
    return owner


def approval_template(report):
    return dict(schema=1, decision="draft", qualification_sha256=digest(json_bytes(report)),
                recorded_at_utc="", evidence_and_rights_review="")


def _release(report, approval):
    if report["status"] != "PASS" or report["blockers"]:
        raise ValueError("Blocked research qualification")
    template = approval_template(report)
    owner = _decision(approval, template, "approve", report["latest_input_utc"])
    if (owner["qualification_sha256"] != template["qualification_sha256"]
            or not isinstance(owner["evidence_and_rights_review"], str)
            or not owner["evidence_and_rights_review"].strip()):
        raise ValueError("Approve the exact report and document review of evidence and rights")
    return dict(schema=1, purpose=_DATASET, qualification_sha256=template["qualification_sha256"],
                approval_sha256=digest(approval), approved_at_utc=owner["recorded_at_utc"],
                inputs=report["inputs"], artifacts=report["artifacts"])


def build(home, events, approval, **inputs):
    report, _, files = research_dataset.assemble(home, events, **inputs)
    receipt = _release(report, approval)
    files.update(qualification=json_bytes(report), approval=approval)
    key = _publish(home, receipt, files, report)
    return dict(dataset_sha256=key, **receipt)


def verify(home, key, *, current=True):
    receipt = _read(home, key, _DATASET)
    report = json.loads(_object(home, receipt["qualification_sha256"]))
    approval = _object(home, receipt["approval_sha256"])
    values = research_dataset.rebuild(home, report)
    _match(home, key, _release(report, approval), {})
    if current:
        research_dataset.check_current(home, report)
    return report, values


def plan_template(key, config):
    return dict(schema=1, decision="draft", dataset_sha256=key, recorded_at_utc="",
                research_question="", prior_and_previous_trials="", config=config)


def _registration(home, raw, *, current):
    plan = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(plan, dict):
        raise ValueError("Expected a research plan object")
    key = plan["dataset_sha256"]
    release = _read(home, key, _DATASET)
    owner = _decision(raw, plan_template(key, {}), "register", release["approved_at_utc"])
    for field in ("research_question", "prior_and_previous_trials"):
        if not isinstance(owner[field], str) or not owner[field].strip():
            raise ValueError("Record the question, prior and previous trials")
    config = owner["config"]
    research_engine.validate_config(config, release["inputs"]["symbols"])
    if release["inputs"]["profile"] == "buy_and_hold" and any(
            p["frequency"] != "buy_and_hold" for p in config["portfolios"].values()):
        raise ValueError("Rebalancing requires a periodic qualification")
    report, values = verify(home, key, current=current)
    dates = {r["date"] for r in next(iter(values["panel"].values()))}
    for window in config["stress"]:
        if not {window["start"], window["through"]} <= dates:
            raise ValueError("Stress window is outside the approved sessions")
    receipt = dict(schema=1, purpose=_PLAN, dataset_sha256=key, plan_sha256=digest(raw),
                   recorded_at_utc=owner["recorded_at_utc"], config_sha256=digest(json_bytes(config)),
                   provenance=_provenance())
    return receipt, report, values, config


def register(home, raw):
    receipt, report, _, _ = _registration(home, raw, current=True)
    key = _publish(home, receipt, {"plan": raw}, report)
    return dict(registration_sha256=key, **receipt)


def _impact(primary, alternative, limit, starting_cash):
    """Compare both realized ledgers under one registered mandate, including trade side changes."""
    results = {}
    with localcontext(Context(prec=65)):
        for name, main in primary["summary"].items():
            alt = alternative["summary"][name]
            gaps = {k: (Decimal(main[k]) - Decimal(alt[k])) * 10000 for k in
                    ("total_return", "cagr", "max_drawdown", "annualized_volatility", "excess_return")
                    if main[k] is not None}
            ranking_changed = Decimal(main["excess_return"]).compare(0) != Decimal(alt["excess_return"]).compare(0)
            changed, worst = [], Decimal(0)
            path = {k: dict(date=None, gap_bp=Decimal(0)) for k in ("net_return", "drawdown", "wealth_usd")}
            for x, y in zip(primary["ledgers"][name], alternative["ledgers"][name], strict=True):
                if x["date"] != y["date"] or x["action"] != y["action"]:
                    raise ValueError("Misaligned portfolio comparisons")
                for field, peak in path.items():
                    gap = (Decimal(x[field]) - Decimal(y[field])) * 10000
                    if field == "wealth_usd":
                        gap /= Decimal(starting_cash)
                    if abs(gap) > abs(peak["gap_bp"]):
                        peak.update(date=x["date"], gap_bp=gap)
                for s, sleeve in x["sleeves"].items():
                    a = Decimal(sleeve["trade_usd"])
                    b = Decimal(y["sleeves"][s]["trade_usd"])
                    worst = max(worst, abs(a - b))
                    if a.compare(0) != b.compare(0):
                        changed.append(dict(date=x["date"], symbol=s))
            all_gaps = [*gaps.values(), *(p["gap_bp"] for p in path.values())]
            review = ranking_changed or bool(changed) or any(abs(v) > Decimal(limit) for v in all_gaps)
            results[name] = dict(gaps_bp=gaps, worst_sessions=path, trade_direction_changes=changed,
                                 largest_trade_gap_usd=worst,
                                 benchmark_ranking_changed=ranking_changed, review=review)
    return results


def execute(home, key, *, replay=False, ledger=None):
    if not replay and ledger is not None:
        raise ValueError("Choose a ledger only on replay")
    study = _read(home, key, _RESULT) if replay else None
    registration = study["registration_sha256"] if replay else key
    prior = _read(home, registration, _PLAN)
    raw = _object(home, prior["plan_sha256"])
    receipt, report, values, config = _registration(home, raw, current=not replay)
    _match(home, registration, receipt, {})
    primary = research_engine.simulate(values["panel"], config)
    alternative = research_engine.simulate(research_policy.reference_panel(**values), config)
    impact = _impact(primary, alternative, report["policy"]["limit_bp"], config["starting_cash_usd"])
    files = {side + "/" + k: json_bytes(rows) for side, output in
             (("primary", primary), ("reference", alternative)) for k, rows in output["ledgers"].items()}
    if _provenance() != receipt["provenance"]:
        raise ValueError("Study environment changed during execution")
    result = dict(schema=1, purpose=_RESULT, registration_sha256=registration,
                  dataset_sha256=receipt["dataset_sha256"], summary=primary["summary"],
                  reference=alternative["summary"], sensitivity=impact,
                  status="REVIEW" if any(v["review"] for v in impact.values()) else "COMPLETE",
                  ledgers={name: digest(data) for name, data in files.items()})
    result = json.loads(json_bytes(result))
    if replay:
        _match(home, key, result, files)
    else:
        key = _publish(home, result, files, report)
    if ledger is not None:
        if ledger not in files:
            raise ValueError("Choose primary/NAME or reference/NAME on replay")
        return json.loads(files[ledger])
    return dict(study_sha256=key, **result)
