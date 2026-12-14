"""Read-only study data tiers. No approvals, registration, publication or portfolio scoring."""

import argparse
import json
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path

from quantlab import close_uncertainty, readiness, research_dataset, study_registration, warehouse_pin
from quantlab.close_uncertainty import _drawdown_width, _pair, _summary, widths
from quantlab.codec import digest, json_bytes
from quantlab.history import _blob
from quantlab.history_compare import _window
from quantlab.history_sources import _read, _unique
from quantlab.research_policy import _closes
from quantlab.study_registration import FIRST, LAST, SYMBOLS


def _raw_panel(panel, symbols, days):
    """Limit preliminary work to complete observed raw closes on one source at a time."""
    reasons = {s: [] for s in symbols}
    seen, series = {}, {}
    for symbol in symbols:
        try:
            if len(panel.get(symbol, [])) != len(days):
                raise ValueError("Raw close count differs from the XNYS window")
            closes = _closes(panel[symbol])
            if list(closes) != days:
                raise ValueError("Raw closes do not cover the exact XNYS window")
        except (KeyError, TypeError, ValueError) as exc:
            reasons[symbol].append(str(exc))
            continue
        series[symbol] = closes
        seen.setdefault(tuple(closes.values()), []).append(symbol)
    for group in seen.values():
        if len(group) > 1:
            for symbol in group:
                reasons[symbol].append("Repeated raw closes across " + ", ".join(group))
                del series[symbol]
    return dict(status="BLOCKED" if any(reasons.values()) else "EXPLORATORY",
                usable_symbols=sorted(series), blockers={s: r for s, r in reasons.items() if r}), series


def _exposure(days, primary, reference, rows, profile):
    """Distinguish price changes at cash reinvestment from interim marks, when supported."""
    if primary is None or reference is None:
        return None
    changes = [d for d in days if primary[d] != reference[d]]
    result = dict(different_closes=len(changes), endpoint_disputes=[d for d in changes if d in (days[0], days[-1])],
                  conditional_hold=None)
    # Do not infer zero distributions from absent action records. Rebalancing
    # can change units on non-cash dates, so hold bounds never apply there.
    if profile == "buy_and_hold" and rows is not None:
        cash = {row["date"]: Fraction(row["cash"]) for row in rows[1:]}
        splits = {row["date"]: Fraction(row["split"]) for row in rows[1:]}
        ratios = list(widths(days, primary, reference, cash))
        result["conditional_hold"] = dict(
            assumptions="Identical split terms and ex-date cash reinvested at either raw close",
            disputed_reinvestments=[d for d in changes if cash.get(d, 0) > 0],
            single_fund_drawdown_change_bound_bp=_drawdown_width(days, primary, reference, cash, splits),
            **_summary(days, ratios))
    return result


def _budget(bounds, limit):
    # An upper bound above the budget cannot establish the size of an actual error.
    def screen(field):
        bound = bounds[field]
        return dict(upper_bound_bp=bound, status=(
            "WITHIN_BUDGET" if Fraction(bound) <= Fraction(limit) else "INCONCLUSIVE"))

    return dict(screening_budget_bp=limit, terminal_relative=screen("terminal_relative_bp"),
                drawdown_change=screen("drawdown_change_bound_bp"))


def _staged_bounds(home, events, report, inventory, paired_inventory):
    inputs = report["inputs"]
    comparison = close_uncertainty.investigate(
        home, inputs["snapshot"], inputs["references"][0], inventory, events, paired_inventory)
    if comparison["qualification_sha256"] != digest(json_bytes(report)):
        raise ValueError("Qualification changed during the staged comparison")
    funds = {}
    for symbol, detail in comparison["funds"].items():
        funds[symbol] = dict(different_closes=detail["different_closes"],
                             cash_comparison=detail["cash_comparison"],
                             issuer_split_sessions=detail["issuer_split_sessions"],
                             issuer_split_gaps=detail["issuer_split_gaps"],
                             single_fund_drawdown_change_bound_bp=detail["single_fund_drawdown_change_bound_bp"],
                             terminal_sensitive_dates=detail["terminal_sensitive_dates"],
                             provisional_cash=detail["provisional_cash"],
                             assumed_eodhd_splits=detail["assumed_eodhd_splits"],
                             omitted_cash_scenario_bp=detail["staged_missing_cash_if_omitted_bp"],
                             adjustment_exceptions=detail["marilux_adjustments"]["backward_exceptions_above_one_bp"])
    return dict(dividend_inventory=inventory, diagnostic_sha256=digest(json_bytes(comparison)),
                assumptions=comparison["assumptions"],
                scope="Price-only uncertainty for fixed long-only holdings. Cash and split errors excluded.",
                funds=funds, conditional_screen=_budget(comparison["long_only_hold_bound"],
                                                        report["policy"]["limit_bp"]))


def assess(home, events, *, snapshot, references=None, symbols=SYMBOLS, start=FIRST, through=LAST,
           profile="buy_and_hold", reference_splits=False, paired_inventory=None, inventory=None, warehouse=None):
    """Replay a research check. Never accept a user-supplied PASS or mix a staged pair into it."""
    if (references is None) == (warehouse is None):
        raise ValueError("Choose explicit references or one warehouse pin")
    if warehouse is not None:
        if inventory is not None:
            raise ValueError("Staged cash diagnostics require a direct reference")
        references = warehouse_pin.reference_ids(warehouse["pin"]["selection"], symbols)
    report, values, _ = research_dataset.assemble(
        home, events, snapshot=snapshot, references=references, symbols=symbols,
        start=start, through=through, profile=profile, reference_splits=reference_splits, warehouse=warehouse)
    inputs = report["inputs"]
    symbols = inputs["symbols"]
    _, days = _window(symbols, date.fromisoformat(start), date.fromisoformat(through), through)
    primary, left = _raw_panel(values["panel"], symbols, days)
    reference, right = _raw_panel(values["reference"], symbols, days)
    exploratory = dict(scope="Raw close diagnostics only", snapshot=primary, reference=reference)
    exposure = {}
    for s in symbols:
        # Only the independent chain check can establish usable terms for the calculation.
        rows = values["panel"][s] if report["sensitivity"][s]["economic"] is not None else None
        exposure[s] = _exposure(days, left.get(s), right.get(s), rows, profile)

    treasury_scope = (symbols, start, through, profile) == (SYMBOLS, FIRST, LAST, "buy_and_hold")
    if inventory is not None and not (paired_inventory and treasury_scope and reference_splits):
        raise ValueError("Cash diagnostics require the Treasury scope, --reference-splits and --paired-inventory")
    staged = None
    if paired_inventory is not None:
        if symbols != SYMBOLS or len(inputs["references"]) != 1:
            raise ValueError("Staged pair diagnostics require SPY, IEF and BIL and one reference")
        manifest = json.loads(_blob(home / "history" / "snapshots", inputs["references"][0]))
        pair = _pair(home, paired_inventory, manifest, days)
        raw, paths = _raw_panel(pair, symbols, days)
        staged = dict(inventory=paired_inventory, qualification="UNQUALIFIED", raw=raw, tier=raw["status"],
                      exposure={s: _exposure(days, paths.get(s), right.get(s), None, profile) for s in symbols})
        if inventory is not None:
            if raw["blockers"] or reference["blockers"]:
                raise ValueError("Resolve the staged or reference raw closes before screening bounds")
            staged.update(_staged_bounds(home, events, report, inventory, paired_inventory))

    treasury = None
    if treasury_scope:
        treasury = readiness.assess_treasury(home, snapshot=snapshot, events=events)
        if treasury["pins"].get("evidence") != report["evidence"]["evidence.json"]:
            raise ValueError("Issuer evidence changed during study preflight")
        treasury["protocol_sha256"] = digest(json_bytes(study_registration.protocol()))

    qualified = report["status"] == "PASS" and not report["blockers"]
    if qualified and (len(left) != len(symbols) or len(right) != len(symbols)):
        raise ValueError("Research and raw session checks disagree")
    research_dataset.check_current(home, report)
    return dict(schema=2, purpose="study_data_acceptance", inputs=inputs, sessions=len(days),
                snapshot_tier="RESEARCH_QUALIFIED" if qualified else primary["status"],
                research_authorized=False, production_authorized=False, exploratory=exploratory,
                research=dict(status=report["status"], qualification_sha256=digest(json_bytes(report)),
                              policy=report["policy"], blockers=report["blockers"], warnings=report["warnings"],
                              sensitivity=report["sensitivity"], exposure=exposure,
                              issuer_sha256=report["evidence"]["evidence.json"],
                              reference_by_symbol=report["reference_by_symbol"]),
                production=dict(status="UNSUPPORTED", reason="No point-in-time or live execution qualification"),
                staged=staged, treasury_preflight=treasury)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home() / ".quantlab")
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--snapshot", required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--reference", dest="references", action="append")
    source.add_argument("--warehouse-pin", type=Path)
    parser.add_argument("--symbols", nargs="+", default=SYMBOLS)
    parser.add_argument("--start", default=FIRST)
    parser.add_argument("--through", default=LAST)
    parser.add_argument("--profile", choices=("buy_and_hold", "periodic"), default="buy_and_hold")
    parser.add_argument("--reference-splits", action="store_true")
    parser.add_argument("--paired-inventory")
    parser.add_argument("--inventory", help="Add the separate dividend inventory for Treasury price bounds")
    args = vars(parser.parse_args())
    pin = args.pop("warehouse_pin")
    try:
        if pin is not None:
            args["warehouse"] = json.loads(_read(pin), object_pairs_hook=_unique)
        result = assess(**args)
    except (OSError, ArithmeticError, ValueError, TypeError, KeyError, IndexError) as exc:
        parser.exit(1, f"Study acceptance failed · {exc}\n")
    print(json_bytes(result).decode(), end="")
    treasury = result["treasury_preflight"]
    if (result["staged"] or result["snapshot_tier"] != "RESEARCH_QUALIFIED"
            or (treasury and treasury["checks"]["qualification"] != "Passed")):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
