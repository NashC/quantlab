"""Explicit handoff from read-only qualification to a registered, replayed comparison."""

from datetime import date
from decimal import Context, Decimal, localcontext
from pathlib import Path

from quantlab import market_study, readiness, study_registration
from quantlab.calendar import xnys
from quantlab.codec import digest, json_bytes
from quantlab.history_sources import _json
from quantlab.lineage import _provenance


def _check(value, target):
    value = Decimal(value)
    if not value.is_finite() or not target.is_finite() or abs(value - target) > Decimal("1e-43") * max(1, abs(target)):
        raise ValueError("Independent study summary differs from the ledger")


def _metrics(raw, summary, calendar, cash, fee):
    """Compound net returns instead of marking units. Count entry loss against starting cash."""
    if digest(raw) != summary["ledger_sha256"] or summary["sessions"] != len(calendar):
        raise ValueError("Unexpected ledger identity or session count")
    wealth = peak = cash
    worst = Decimal(0)
    invested = cash * 10000 / (10000 + fee)
    for day, row in zip(calendar, _json(raw), strict=True):
        entry = day == calendar[0]
        if day != row["session"] or row["action"] != ("entry" if entry else "hold"):
            raise ValueError("Unexpected ledger calendar or action")
        net = Decimal(row["net_interval_return"])
        if not net.is_finite() or net <= -1:
            raise ValueError("Invalid net interval return")
        wealth *= 1 + net
        _check(row["gross_interval_return"], Decimal(0) if entry else net)
        _check(row["fees_usd"], cash - invested if entry else Decimal(0))
        _check(row["traded_usd"], invested if entry else Decimal(0))
        _check(row["turnover"], invested / cash if entry else Decimal(0))
        _check(row["wealth_after_fees_usd"], wealth)
        _check(row["wealth_before_fees_usd"], cash if entry else wealth)
        peak = max(peak, wealth)
        loss = 1 - wealth / peak
        _check(row["drawdown"], loss)
        worst = max(worst, loss)
    days = (date.fromisoformat(calendar[-1]) - date.fromisoformat(calendar[0])).days
    growth = ((wealth / cash).ln() * Decimal("365.25") / days).exp() - 1
    _check(summary["max_drawdown"], worst)
    _check(summary["cagr"], growth)
    _check(summary["ending_wealth_usd"], wealth)
    _check(summary["fees_usd"], cash * fee / (10000 + fee))
    _check(summary["turnover"], invested / cash)
    return worst, growth


def cross_check(receipt, files):
    rules = study_registration.protocol()
    start, end = (date.fromisoformat(rules[k]) for k in ("first_session", "last_session"))
    calendar = [s.date().isoformat() for s in xnys(start, end).sessions_in_range(start, end)]
    primary = rules["primary_fee_bp"]
    fees = {primary, rules["sensitivity_fee_bp"]}
    if (receipt["protocol_sha256"] != digest(json_bytes(rules))
            or set(receipt["results"]) != fees
            or digest(files["dashboard"]) != receipt["dashboard_sha256"]):
        raise ValueError("Unexpected study protocol, fee cases or dashboard")
    expected = {f"{fee}/{name}" for fee in fees for name in rules["weights"]}
    if files.keys() != expected | {"dashboard"}:
        raise ValueError("Unexpected study artifacts")
    cash = Decimal(rules["starting_cash_usd"])
    with localcontext(Context(prec=110)):
        measured = {}
        for fee in sorted(fees):
            portfolios = receipt["results"][fee]["portfolios"]
            if portfolios.keys() != rules["weights"].keys():
                raise ValueError("Expected the registered portfolios")
            for name, summary in portfolios.items():
                measured[fee, name] = _metrics(files[f"{fee}/{name}"], summary, calendar, cash, Decimal(fee))
        candidate, passive = (measured[primary, name] for name in rules["primary_comparison"])
        relief, cost = (p - c for p, c in zip(passive, candidate, strict=True))
        decision = receipt["decision"]
        _check(decision["drawdown_relief"], relief)
        _check(decision["growth_cost"], cost)
        # Compare the original full-precision values at the boundary. Compounding
        # serialized returns introduces a small independent rounding error.
        p = receipt["results"][primary]["portfolios"]
        for field, metric in (("drawdown_relief", "max_drawdown"), ("growth_cost", "cagr")):
            exact = Decimal(p["passive"][metric]) - Decimal(p["candidate"][metric])
            if Decimal(decision[field]) != exact:
                raise ValueError("Decision differs from the primary comparison")
        minimum, maximum = Decimal(rules["min_drawdown_relief"]), Decimal(rules["max_growth_cost"])
        drawdown = Decimal(decision["drawdown_relief"]) >= minimum
        growth = Decimal(decision["growth_cost"]) <= maximum
        outcome = "worth_observation" if drawdown and growth else "keep_passive"
        if (decision["drawdown_passed"] is not drawdown or decision["growth_passed"] is not growth
                or Decimal(decision["min_drawdown_relief"]) != minimum
                or Decimal(decision["max_growth_cost"]) != maximum or decision["status"] != outcome):
            raise ValueError("Decision differs from the registered thresholds")
    return dict(ledgers=len(measured), sessions_per_ledger=len(calendar), decision=outcome)


def workflow(home, events=None, *, snapshot=None, release=None, registration=None, study=None, execute=False,
             expected_snapshot=None):
    if study is not None and (execute or any(k is not None for k in (registration, release, snapshot))):
        raise ValueError("Confirm one archived study by ID")
    if execute and (not registration or not events or snapshot is not None or release is not None):
        raise ValueError("Execution requires a registration ID and its evidence")
    if study is not None:
        if events is None:
            raise ValueError("Confirmation requires the original evidence")
        saved = market_study.saved_receipt(home, study)
        if saved["provenance"]["dirty"] is not False:
            raise ValueError("Confirmation requires a clean recorded revision")
        registration = saved["registration_sha256"]
    selected = readiness.assess_treasury(home, snapshot=snapshot, release=release,
                                         registration=registration, events=events)
    if expected_snapshot is not None and selected["pins"].get("snapshot") != expected_snapshot:
        raise ValueError("Selected study does not match the audit snapshot")
    status = selected["status"].upper()
    report = dict(schema=1, purpose="study_workflow", status=status, checks=selected["checks"],
                  pins=selected["pins"], start=selected["first"], through=selected["last"],
                  issues=selected["issues"], next_step=selected["action"])
    if not execute and study is None:
        return report
    if status != "READY":
        raise ValueError("Study registration did not pass readiness")
    if execute:
        revision = _provenance()
        if revision["dirty"]:
            raise ValueError("Execute on a clean checkout for reproducible replay")

        def validate(candidate, artifacts):
            if candidate["provenance"] != revision:
                raise ValueError("Environment changed after preflight")
            cross_check(candidate, artifacts)
            if _provenance() != revision:
                raise ValueError("Environment changed during verification")

        study = market_study.run_study(home, registration, events, verify_before_publish=validate)
    receipt, files = market_study.replay(home, study, events)
    if (receipt["registration_sha256"] != registration or digest(json_bytes(receipt)) != study
            or receipt["release"]["release_sha256"] != selected["pins"]["release"]
            or receipt["provenance"]["dirty"]):
        raise ValueError("Replayed study differs from the selected clean registration")
    verification = cross_check(receipt, files)
    report["pins"].update(study=study, dashboard=receipt["dashboard_sha256"])
    report.update(status="VERIFIED", verification=verification,
                  next_step="Inspect the verified dashboard and record the owner review separately.")
    return report


def arguments(operations):
    check = operations.add_parser("check", help="Read-only preflight for one selected study input")
    selection = check.add_mutually_exclusive_group(required=True)
    for label in ("snapshot", "release", "registration"):
        selection.add_argument("--" + label)
    check.add_argument("--events", type=Path)
    for name, key, help_text in (("execute", "registration", "Run, replay and cross-check one registration"),
                                 ("confirm", "study", "Replay and cross-check an existing study")):
        cmd = operations.add_parser(name, help=help_text)
        cmd.add_argument(key)
        cmd.add_argument("--events", type=Path, required=True)


def run(args, home):
    selection = {k: getattr(args, k, None) for k in ("snapshot", "release", "registration", "study")}
    report = workflow(home, args.events, execute=args.operation == "execute", **selection)
    print(json_bytes(report).decode(), end="")
    if report["status"] == "BLOCKED":
        raise SystemExit(2)
