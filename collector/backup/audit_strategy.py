"""Recover a P19–P57 result by its original digest from one verified research snapshot."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from audit_exploration import _checkpoint, _restore_size, b
from audit_studies import paths
from quantlab import explore_inputs, explore_strategy, explore_variants, strategy_report
from quantlab.codec import digest, json_bytes
from quantlab.historian import now, require
from quantlab.lineage import _provenance
from quantlab.records import record


def _key(value):
    require(isinstance(value, str) and explore_variants._HASH.fullmatch(value), "Invalid recovery digest")
    return value


def _fetch(snapshot, key, folder="strategies"):
    # The plans and results are in the research snapshot but outside the protected
    # P18 directory. Authenticate each one before following the next pointer.
    require(folder in {"strategies", "robustness", "forecasts", "diagnostics", "transfers", "allocations", "annual", "multi", "equity", "history", "dynamic", "resilience", "downside", "tails", "blend", "chrono", "general", "overlays", "mix", "matched", "friction", "bands", "bond-check", "fees", "liquidity", "quote-plan", "quote-pilot", "execution-delay", "threshold-feedback", "reset-influence", "missed-resets", "downside-weights", "downside-match", "fixed-reserves", "momentum-transfer", "exposure-match"}, "Unknown trial directory")
    path = b.LAB / "history/exploration-p17" / folder / (_key(key) + ".json")
    size = _restore_size(snapshot, [path], {str(path.relative_to(b.HOME)): key})
    require(0 < size <= 64 << 20, "Unexpected strategy file size")
    raw = b.restic("research", "dump", snapshot, str(path))
    require(len(raw) == size and digest(raw) == key, "Recovered strategy file checksum mismatch")
    value = json.loads(raw)
    require(json_bytes(value) == raw, "Noncanonical strategy file")
    return value


def _trial_files(snapshot, result_id, files):
    receipt = _fetch(snapshot, result_id)
    plan = _key(receipt["plan_sha256"])
    frozen = _fetch(snapshot, plan)
    packet = _key(frozen["policy"]["source_sha256"])
    require(receipt["result"]["source_sha256"] == packet, "Strategy and plan name different sources")
    files[("strategies", result_id)] = receipt
    files[("strategies", plan)] = frozen
    return packet, plan, frozen


def _comparison_files(snapshot, result_id, files):
    result = _fetch(snapshot, result_id, "robustness")
    plan_id = _key(result["plan_sha256"])
    plan = _fetch(snapshot, plan_id, "robustness")
    files[("robustness", result_id)] = result
    files[("robustness", plan_id)] = plan
    packet = _key(plan["source_sha256"])
    rules = result["result"]["rules"]
    require(set(rules) == {"momentum", "volatility"} and result["result"]["source_sha256"] == packet
            and rules["momentum"]["trial_sha256"] == plan["momentum_sha256"],
            "Unexpected comparison links")
    for rule, group in rules.items():
        source, key, frozen = _trial_files(snapshot, _key(group["trial_sha256"]), files)
        require(source == packet and frozen["policy"]["rule"] == rule
                and (rule != "volatility" or key == plan["volatility_plan_sha256"]),
                "Trial differs from comparison plan")
    require(len(files) == 6, "Expected three distinct results and three distinct plans")
    return packet, plan_id, plan


def _forecast_files(snapshot, result_id, files):
    receipt = _fetch(snapshot, result_id, "forecasts")
    key = _key(receipt["plan_sha256"])
    plan = _fetch(snapshot, key, "forecasts")
    body, policy = receipt["result"], plan["policy"]
    pin = _key(policy["robustness_sha256"])
    require(body["robustness_sha256"] == pin and body["volatility_sha256"] == policy["volatility_sha256"]
            and body["source_sha256"] == policy["original"]["source_sha256"],
            "Forecast and plan name different inputs")
    packet, _, _ = _comparison_files(snapshot, pin, files)
    vol = files["robustness", pin]["result"]["rules"]["volatility"]
    require(packet == body["source_sha256"] and vol["trial_sha256"] == body["volatility_sha256"],
            "Forecast differs from the restored comparison")
    files["forecasts", key] = plan
    files["forecasts", result_id] = receipt
    require(len(files) == 8, "Expected four distinct results and four distinct plans")
    return packet, key, plan


def _diagnostic_files(snapshot, result_id, files):
    receipt = _fetch(snapshot, result_id, "diagnostics")
    key = _key(receipt["plan_sha256"])
    plan = _fetch(snapshot, key, "diagnostics")
    policy = plan["policy"]
    pin = _key(policy["forecast_sha256"])
    require(receipt["result"]["forecast_sha256"] == pin, "Diagnostic result names a different forecast")
    packet, forecast_plan, _ = _forecast_files(snapshot, pin, files)
    require(policy["forecast_plan_sha256"] == forecast_plan, "Diagnostic forecast plan mismatch")
    files["diagnostics", key] = plan
    files["diagnostics", result_id] = receipt
    require(len(files) == 10, "Expected five distinct results and five distinct plans")
    return packet, key, plan


def _transfer_files(snapshot, result_id, files):
    receipt = _fetch(snapshot, result_id, "transfers")
    key = _key(receipt["plan_sha256"])
    plan = _fetch(snapshot, key, "transfers")
    policy, body = plan["policy"], receipt["result"]
    require(all(policy[k] == body[k] for k in ("forecast_sha256", "source_sha256", "transfers", "bundles"))
            and policy["transfers"] == ["QQQ", "GLD", "EFA"]
            and set(body["bundles"]) == set(policy["transfers"]), "Transfer inputs differ from the plan")
    packet, forecast_plan, _ = _forecast_files(snapshot, _key(policy["forecast_sha256"]), files)
    require(packet == body["source_sha256"] and forecast_plan == policy["forecast_plan_sha256"],
            "Transfer and restored forecast disagree")
    files["transfers", key] = plan
    files["transfers", result_id] = receipt
    require(len(files) == 10, "Expected five distinct results and five distinct plans")
    return packet, key, plan


def _transfer_proof(root, key):
    from quantlab import explore_transfer, transfer_report

    packet = explore_transfer.replay(root, key)
    body = packet["result"]
    results = body["results"]
    require(set(results) == {"SPY", "QQQ", "GLD", "EFA"}, "Incomplete transfer set")
    ledgers = {}
    for symbol, result in results.items():
        group = {f'{row["key"]}_{5 + int(row["slippage_bp"])}bp': _key(row["ledger_sha256"])
                 for row in result["accounts"]}
        require(len(result["predictions"]) == 108 and len(result["accuracy"]["windows"]) == 107
                and len(result["accounts"]) == 6 and set(group) == {
                    f"{k}_{bp}bp" for k in ("baseline", "ewma", "passive") for bp in (5, 15)},
                "Incomplete transfer evidence")
        ledgers[symbol] = group
    return dict(forecast_sha256=body["forecast_sha256"], bundles=body["bundles"], ledger_sha256=ledgers,
                comparison_sha256={k: digest(json_bytes(v)) for k, v in results.items()},
                forecasts_per_symbol=108, completed_windows_per_symbol=107, passed=body["passed"],
                report_sha256=digest(transfer_report.render(packet).encode()),
                retrospective=True, prospective_approved=False)


def _allocation_files(snapshot, result_id, files):
    receipt = _fetch(snapshot, result_id, "allocations")
    key = _key(receipt["plan_sha256"])
    plan = _fetch(snapshot, key, "allocations")
    policy, body = plan["policy"], receipt["result"]
    require(all(policy[k] == body[k] for k in ("transfer_sha256", "source_sha256", "fixed_percent"))
            and policy["fixed_percent"] == list(range(0, 81, 10)), "Allocation plan or inputs differ")
    packet, parent, transfer = _transfer_files(snapshot, _key(policy["transfer_sha256"]), files)
    require(parent == policy["transfer_plan_sha256"] and packet == policy["source_sha256"]
            and transfer["policy"]["forecast_sha256"] == policy["forecast_sha256"],
            "Allocation links differ from restored P24")
    files["allocations", key] = plan
    files["allocations", result_id] = receipt
    require(len(files) == 12, "Expected six distinct results and six distinct plans")
    return packet, key, plan


def _allocation_proof(root, key):
    from quantlab import allocation_report, explore_allocations

    packet = explore_allocations.replay(root, key)
    body = packet["result"]
    results = body["results"]
    require(set(results) == {"SPY", "QQQ", "GLD", "EFA"}, "Incomplete allocation universe")
    expected = {"passive", "baseline", "ewma"} | {f"fixed_{w}" for w in range(0, 81, 10)}
    ledgers, comparisons = {}, {}
    for symbol, cases in results.items():
        require([case["cost_bp"] for case in cases] == [5, 15], "Incomplete allocation costs")
        for case in cases:
            label = f'{symbol}_{case["cost_bp"]}bp'
            accounts, analysis = case["accounts"], case["analysis"]
            require(set(accounts) == expected and len(analysis["windows"]) == 73,
                    "Incomplete allocation evidence")
            ledgers[label] = {k: _key(row["ledger_sha256"]) for k, row in accounts.items()}
            comparisons[label] = digest(json_bytes(case))
    return dict(transfer_sha256=body["transfer_sha256"], ledger_sha256=ledgers,
                comparison_sha256=comparisons, rolling_windows_per_case=73,
                report_sha256=digest(allocation_report.render(packet).encode()),
                retrospective=True, prospective_approved=False)


def _annual_files(snapshot, result_id, files):
    receipt = _fetch(snapshot, result_id, "annual")
    key = _key(receipt["plan_sha256"])
    plan = _fetch(snapshot, key, "annual")
    policy, body = plan["policy"], receipt["result"]
    require(all(policy[k] == body[k] for k in ("allocation_sha256", "source_sha256")),
            "Annual plan or inputs differ")
    packet, parent, allocation = _allocation_files(snapshot, _key(policy["allocation_sha256"]), files)
    require(parent == policy["allocation_plan_sha256"] and packet == policy["source_sha256"]
            and allocation["policy"]["transfer_sha256"] == policy["transfer_sha256"],
            "Annual links differ from restored P25")
    files["annual", key] = plan
    files["annual", result_id] = receipt
    require(len(files) == 14, "Expected seven distinct results and seven distinct plans")
    return packet, key, plan


def _annual_proof(root, key):
    from quantlab import annual_report, explore_annual

    packet = explore_annual.replay(root, key)
    body = packet["result"]
    results = body["results"]
    require(set(results) == {"SPY", "QQQ", "GLD", "EFA"}, "Incomplete annual universe")
    ledgers, comparisons, decisions = {}, {}, {}
    for symbol, study in results.items():
        require([d["year"] for d in study["choices"]] == list(range(2020, 2026))
                and [c["cost_bp"] for c in study["cases"]] == [5, 15], "Missing annual choices or costs")
        decisions[symbol] = digest(json_bytes(study["choices"]))
        for case in study["cases"]:
            label = f'{symbol}_{case["cost_bp"]}bp'
            accounts = case["accounts"]
            require(set(accounts) == {"annual", "initial", "ewma", "passive"}
                    and [d["year"] for d in case["years"]] == list(range(2020, 2026)),
                    "Incomplete annual evidence")
            ledgers[label] = {k: _key(row["ledger_sha256"]) for k, row in accounts.items()}
            comparisons[label] = digest(json_bytes(case))
    return dict(allocation_sha256=body["allocation_sha256"], ledger_sha256=ledgers,
                comparison_sha256=comparisons, choices_sha256=decisions,
                report_sha256=digest(annual_report.render(packet).encode()),
                retrospective=True, prospective_approved=False)


def _saved_report(snapshot, key, expected, folder):
    # Presentation can change between revisions. Never open archived HTML.
    path = b.LAB / "history/exploration-p17" / folder / (key + ".html")
    size = _restore_size(snapshot, [path], {str(path.relative_to(b.HOME)): _key(expected)})
    require(0 < size <= 8 << 20, "Unexpected saved report size")
    raw = b.restic("research", "dump", snapshot, str(path))
    require(len(raw) == size and digest(raw) == expected, "Saved report checksum mismatch")
    return expected


def _diagnostic_proof(root, key):
    from quantlab import diagnostic_report, explore_diagnostics

    packet = explore_diagnostics.replay(root, key)
    body = packet["result"]
    pairs = body["pairs"]
    require([p["cost_bp"] for p in pairs] == [5, 15]
            and body["mae"]["observations"] == 107
            and all(len(p["concentration"]["months"]) == p["growth"]["observations"] == 108
                    for p in pairs), "Missing diagnostic evidence")
    return dict(forecast_sha256=body["forecast_sha256"], completed_windows=107,
                mae_sha256=digest(json_bytes(body["mae"])), calendar_months=108,
                comparison_sha256={str(p["cost_bp"]): digest(json_bytes(p)) for p in pairs},
                ledger_sha256={str(p["cost_bp"]): p["ledger_sha256"] for p in pairs},
                report_sha256=digest(diagnostic_report.render(packet).encode()),
                retrospective=True, post_hoc=True, prospective_approved=False)


def _forecast_proof(root, key):
    from quantlab import explore_forecast, forecast_report

    packet = explore_forecast.replay(root, key)
    body = packet["result"]
    ledgers = {f'{row["key"]}_{5 + int(row["slippage_bp"])}bp': row["ledger_sha256"]
               for row in body["accounts"]}
    require(len(ledgers) == 6, "Missing forecast ledgers")
    return dict(robustness_sha256=body["robustness_sha256"], volatility_sha256=body["volatility_sha256"],
                predictions_sha256=digest(json_bytes(body["predictions"])),
                accuracy_sha256=digest(json_bytes(body["accuracy"])), ledger_sha256=ledgers,
                report_sha256=digest(forecast_report.render(packet).encode()),
                decisions=len(body["predictions"]), completed_windows=body["accuracy"]["completed_count"],
                scored_returns=sum(w["return_count"] for w in body["accuracy"]["windows"]),
                excluded_fill=body["accuracy"]["excluded_fill_date"], retrospective=True,
                prospective_approved=False, review=body["review"])


def _comparison_proof(root, key):
    from quantlab import explore_robustness, robust_report

    packet, volatility = explore_robustness.replay(root, key)
    body = packet["result"]
    ledgers = {name: {r["key"]: r["ledger_sha256"] for r in group["rows"]}
               for name, group in body["rules"].items()}
    return dict(comparisons=sum(map(len, ledgers.values())), ledger_sha256=ledgers,
                trial_sha256={k: group["trial_sha256"] for k, group in body["rules"].items()},
                report_sha256=digest(robust_report.render(body).encode()),
                volatility_report_sha256=digest(strategy_report.render(volatility["result"]).encode()),
                folds=len(volatility["result"]["folds"]), sessions=len(volatility["result"]["ledgers"]["strategy"]))


def _multi_restore(checkpoint, key, saved_report, *, equity=False, history=False, dynamic=False, resilience=False, downside=False, tails=False, blend=False, chrono=False):
    """Recover the pin and all receipt pairs needed by the selected study."""
    from quantlab import explore_multi, multi_report

    snapshot = checkpoint["snapshot"]
    folder = "chrono" if chrono else "blend" if blend else "tails" if tails else "downside" if downside else "resilience" if resilience else "dynamic" if dynamic else "history" if history else "equity" if equity else "multi"
    result = _fetch(snapshot, key, folder)
    plan_key = _key(result["plan_sha256"])
    plan = _fetch(snapshot, plan_key, folder)
    receipts = {(folder, key): result, (folder, plan_key): plan}
    if downside or tails or blend or chrono:
        from quantlab import explore_downside, downside_report, downside_study, resilience_study

        replay, render = explore_downside.replay, downside_report.render
        base = result
        policy = plan["policy"]
        if tails or blend or chrono:
            if chrono:
                from quantlab import explore_chrono, chrono_report
                replay, render = explore_chrono.replay, chrono_report.render
                blend_key = _key(policy["blend_sha256"])
                base = _fetch(snapshot, blend_key, "blend")
                blend_plan = _key(base["plan_sha256"])
                require(blend_plan == policy["blend_plan_sha256"] and policy == result["result"]["policy"],
                        "P35 source mismatch")
                receipts["blend", blend_key] = base
                receipts["blend", blend_plan] = _fetch(snapshot, blend_plan, "blend")
                policy = receipts["blend", blend_plan]["policy"]
            elif blend:
                from quantlab import explore_blend, blend_report, blend_execution
                replay, render = explore_blend.replay, blend_report.render
            else:
                from quantlab import explore_tails, tail_report
                replay, render = explore_tails.replay, tail_report.render
            require(base["result"]["policy"] == policy, "Downside policy mismatch")
            source_key = _key(policy["downside_sha256"])
            base = _fetch(snapshot, source_key, "downside")
            source_plan = _key(base["plan_sha256"])
            require(source_plan == policy["downside_plan_sha256"],
                    "Downside source mismatch")
            receipts["downside", source_key] = base
            receipts["downside", source_plan] = _fetch(snapshot, source_plan, "downside")
            policy = receipts["downside", source_plan]["policy"]
        parent = _key(policy["resilience_sha256"])
        previous = _fetch(snapshot, parent, "resilience")
        prior = _key(previous["plan_sha256"])
        previous_plan = _fetch(snapshot, prior, "resilience")
        dynamic_key = _key(policy["dynamic_sha256"])
        dynamic_result = _fetch(snapshot, dynamic_key, "dynamic")
        dynamic_plan = _key(dynamic_result["plan_sha256"])
        original = _fetch(snapshot, dynamic_plan, "dynamic")
        screens = policy["screens"]
        screen = screens["score_screen"]
        require(parent == base["result"]["resilience_sha256"]
                and prior == policy["resilience_plan_sha256"]
                and dynamic_key == previous["result"]["dynamic_sha256"] == previous_plan["policy"]["dynamic_sha256"]
                and dynamic_plan == previous_plan["policy"]["dynamic_plan_sha256"]
                and screens == base["result"]["screens"] == previous["result"]["screens"] == previous_plan["policy"]["screens"]
                and all(screens[k] == dynamic_result["result"][k] == original["policy"][k]
                        for k in ("signal_screen", "score_screen")), "P32 source mismatch")
        receipts["resilience", parent] = previous
        receipts["resilience", prior] = previous_plan
        receipts["dynamic", dynamic_key] = dynamic_result
        receipts["dynamic", dynamic_plan] = original
    elif resilience:
        from quantlab import explore_resilience, resilience_report, resilience_study

        replay, render = explore_resilience.replay, resilience_report.render
        dynamic_key = _key(plan["policy"]["dynamic_sha256"])
        previous = _fetch(snapshot, dynamic_key, "dynamic")
        previous_key = _key(previous["plan_sha256"])
        previous_plan = _fetch(snapshot, previous_key, "dynamic")
        screens = plan["policy"]["screens"]
        screen = screens["score_screen"]
        require(previous_key == plan["policy"]["dynamic_plan_sha256"]
                and dynamic_key == result["result"]["dynamic_sha256"]
                and screens == result["result"]["screens"]
                and all(screens[k] == previous["result"][k] == previous_plan["policy"][k]
                        for k in ("signal_screen", "score_screen"))
                and screens["signal_screen"]["inputs"] == screen["inputs"], "P31 differs from its restored P30 source")
        receipts["dynamic", dynamic_key] = previous
        receipts["dynamic", previous_key] = previous_plan
    elif dynamic:
        from quantlab import dynamic_report, dynamic_walk, explore_dynamic

        replay, render = explore_dynamic.replay, dynamic_report.render
        history_key = _key(plan["policy"]["history_sha256"])
        previous = _fetch(snapshot, history_key, "history")
        previous_key = _key(previous["plan_sha256"])
        previous_plan = _fetch(snapshot, previous_key, "history")
        screen = previous_plan["policy"]["screen"]
        require(previous_key == plan["policy"]["history_plan_sha256"]
                and history_key == result["result"]["history_sha256"]
                and screen == previous["result"]["screen"] == result["result"]["score_screen"]
                and screen == plan["policy"]["score_screen"]
                and screen["inputs"] == plan["policy"]["signal_screen"]["inputs"],
                "P30 differs from its restored P29 source")
        receipts["history", history_key] = previous
        receipts["history", previous_key] = previous_plan
    elif equity or history:
        if history:
            from quantlab import explore_history, history_report

            replay, render = explore_history.replay, history_report.render
            equity_key = _key(plan["policy"]["equity_sha256"])
            equity_result = _fetch(snapshot, equity_key, "equity")
            equity_plan_key = _key(equity_result["plan_sha256"])
            equity_plan = _fetch(snapshot, equity_plan_key, "equity")
            require(equity_plan_key == plan["policy"]["equity_plan_sha256"]
                    and equity_key == result["result"]["equity_sha256"]
                    and plan["policy"]["screen"] == result["result"]["screen"]
                    and result["result"]["screen"]["state"] == "READY"
                    and result["result"]["screen"]["inputs"] == equity_result["result"]["screen"]["inputs"]
                    and result["result"]["targets"] == plan["policy"]["targets"] == equity_result["result"]["targets"],
                    "P29 differs from its restored P28 source")
            receipts["equity", equity_key] = equity_result
            receipts["equity", equity_plan_key] = equity_plan
        else:
            from quantlab import equity_report, explore_equity

            replay, render = explore_equity.replay, equity_report.render
            equity_result, equity_plan = result, plan
        policy = equity_plan["policy"]
        parent_key = _key(policy["multi_sha256"])
        parent = _fetch(snapshot, parent_key, "multi")
        parent_plan = _key(parent["plan_sha256"])
        original = _fetch(snapshot, parent_plan, "multi")
        screen = original["policy"]["screen"]
        require(parent_plan == policy["multi_plan_sha256"] and parent_key == equity_result["result"]["multi_sha256"]
                and parent["result"]["screen"] == screen and screen["inputs"]["bundle_sha256"] == policy["bundle_sha256"]
                and policy["targets"] == equity_result["result"]["targets"]
                and screen == equity_result["result"]["screen"], "P28 differs from its restored P27 source")
        receipts["multi", parent_key] = parent
        receipts["multi", parent_plan] = original
    else:
        replay, render = explore_multi.replay, multi_report.render
        screen = plan["policy"]["screen"]
        require(screen == result["result"]["screen"], "Different P27 screen")
    require(screen["state"] == "READY", "Blocked P27 screen")
    inputs = screen["inputs"]
    bundle = _key(inputs["bundle_sha256"])
    source = b.LAB / "history/exploration-p17/pins" / bundle
    files = {"manifest.json": bundle, "dataset.json": _key(inputs["dataset_sha256"]),
             "quality.json.gz": _key(inputs["quality_sha256"])}
    expected = {str((source / name).relative_to(b.HOME)): sha for name, sha in files.items()}
    size = _restore_size(snapshot, [source], expected)
    require(0 < size <= 3 * (96 << 20) and shutil.disk_usage(b.BASE).free > size + b.GIB,
            "Invalid P27 restore size or disk margin")
    with TemporaryDirectory(dir=b.BASE, prefix="multi-restore-") as temp:
        b.restic("research", "restore", snapshot, "--verify", "--target", temp, "--include", str(source))
        home = Path(temp) / b.HOME.relative_to("/")
        pin = home / source.relative_to(b.HOME)
        require(pin.resolve() == pin and b.manifest(home, [pin]) == expected, "P27 bundle changed")
        root = pin.parent.parent
        inventory = {str((pin / name).relative_to(root)): sha for name, sha in files.items()}
        for (directory, identifier), packet in receipts.items():
            relative = f"{directory}/{identifier}.json"
            record(root / relative, packet)
            inventory[relative] = identifier
        verified = replay(root, key)
        require(b.manifest(root, [root]) == inventory and digest(json_bytes(verified)) == key,
                "P27 replay or restored files changed")
        body = verified["result"]
        if chrono:
            cases = body["cases"]
            require(set(cases) == {"monthly","cost15","delay"} and all(
                set(c["accounts"]) == set(chrono_report.LABELS)
                and [r["year"] for r in c["choices"]] == list(range(2011,2026))
                for c in cases.values()), "Incomplete P35 evidence")
            ledgers = {k:{n:_key(a["ledger_sha256"]) for n,a in c["accounts"].items()}
                       for k,c in cases.items()}
            details = dict(blend_sha256=blend_key,
                           choices_sha256=digest(json_bytes({k:c["choices"] for k,c in cases.items()})))
        elif blend:
            accounts = body["accounts"]
            require(accounts.keys() == body["orders_sha256"].keys() == set(blend_execution.ACCOUNTS)
                    and all(row.keys() == blend_execution.CASES.keys() for row in accounts.values()),
                    "Incomplete P34 evidence")
            ledgers = {k: {c:_key(a["ledger_sha256"]) for c,a in row.items()} for k,row in accounts.items()}
            details = dict(downside_sha256=source_key, sensitivity_sha256=digest(json_bytes(body["sensitivity"])))
        elif downside or tails:
            if tails:
                scenarios = body["scenarios"]
                require(set(scenarios) == {"63","126","252"} and all(
                    row["accounts"].keys() == base["result"]["accounts"].keys()
                    and row["pairs"].keys() == resilience_study.design().keys()
                    and all(set(row["pairs"][k]) == {v, "matched_"+k} for k,v in resilience_study.design().items())
                    for row in scenarios.values()), "Incomplete P33 evidence")
                body = base["result"]
            rules = set(resilience_study.design())
            names = rules | {"matched_" + k for k in rules} | set(downside_study.CONTROLS)
            require(body["accounts"].keys() == body["samples"].keys() == names
                    and body["attribution"].keys() == rules, "Incomplete P32 evidence")
            ledgers = {k: _key(a["summary"]["ledger_sha256"]) for k, a in body["accounts"].items()}
            details = dict(resilience_sha256=parent, dynamic_sha256=dynamic_key,
                           samples_sha256=digest(json_bytes(body["samples"])))
            if tails:
                details.update(downside_sha256=source_key, scenarios_sha256=digest(json_bytes(scenarios)))
        elif resilience:
            design = resilience_study.design()
            accounts = body["accounts"]
            require(accounts.keys() == design.keys() == body["statistics"].keys()
                    and set(body["controls"]) == set(design.values())
                    and all(set(a["cases"]) == set(resilience_study.SCENARIOS) | {"matched"}
                            for a in accounts.values()), "Incomplete P31 evidence")
            ledgers = {name: {case: _key(row["ledger_sha256"]) for case, row in a["cases"].items()}
                       for name, a in accounts.items()}
            ledgers["controls"] = {k: _key(v["ledger_sha256"]) for k, v in body["controls"].items()}
            details = dict(dynamic_sha256=dynamic_key, statistics_sha256=digest(json_bytes(body["statistics"])))
        else:
            ledgers = {str(c["cost_bp"]): {k: _key(v["ledger_sha256"]) for k, v in c["accounts"].items()}
                       for c in body["cases"]}
            require([c["cost_bp"] for c in body["cases"]] == [5, 15], "Incomplete cost cases")
            if dynamic:
                require(len(body["decisions"]) == 216 and all(set(d) == set(dynamic_walk.NAMES) for d in ledgers.values()),
                        "Incomplete P30 evidence")
                details = dict(history_sha256=history_key, decisions_sha256=digest(json_bytes(body["decisions"])))
            elif equity or history:
                expected_keys = {"equal", "passive"} | {f"{s}_{i}" for s in ("spy", "broad") for i in range(40, 81, 10)}
                require(set(body["targets"]) == expected_keys and all(set(d) == expected_keys for d in ledgers.values()),
                        "Incomplete P28 evidence")
                details = dict(targets_sha256=digest(json_bytes(body["targets"])), multi_sha256=parent_key)
                if history:
                    details["equity_sha256"] = equity_key
            else:
                require(len(body["decisions"]) == 72
                        and all(set(d) == {"equal", "inverse", "parity", "benchmark", "passive"} for d in ledgers.values()),
                        "Incomplete P27 evidence")
                details = dict(decisions_sha256=digest(json_bytes(body["decisions"])))
        proof = dict(state="RESTORE_VERIFIED", snapshot=snapshot, snapshot_restored=checkpoint["restored"],
                     files=len(inventory), inventory_sha256=digest(json_bytes(inventory)), result_sha256=key,
                     plan_sha256=plan_key, bundle_sha256=bundle, original_revision=plan["creator"]["commit"],
                     ledger_sha256=ledgers,
                     report_sha256=digest(render(verified).encode()),
                     retrospective=True, prospective_approved=False, **details)
        if saved_report is not None:
            proof["saved_report_sha256"] = _saved_report(snapshot, key, saved_report, folder)
    require(_checkpoint() == checkpoint, "Research snapshot changed during verification")
    return proof


def _general_restore(checkpoint, key, saved_report, *, overlays=False, reserves=False, downmatch=False, weights=False, missed=False, influence=False, feedback=False, execution_delay=False, quote_pilot=False, quote_plan=False, liquidity=False, fees=False, bond_check=False, bands=False, friction=False, matched=False, mix=False):
    from quantlab import explore_general, general_report

    snapshot = checkpoint["snapshot"]
    folder = "fixed-reserves" if reserves else "downside-match" if downmatch else "downside-weights" if weights else "missed-resets" if missed else "reset-influence" if influence else "threshold-feedback" if feedback else "execution-delay" if execution_delay else "quote-pilot" if quote_pilot else "quote-plan" if quote_plan else "liquidity" if liquidity else "fees" if fees else "bond-check" if bond_check else "bands" if bands else "friction" if friction else "matched" if matched else "mix" if mix else "overlays" if overlays else "general"
    packet = _fetch(snapshot, key, folder)
    plan_key = _key(packet["plan_sha256"])
    plan = _fetch(snapshot, plan_key, folder)
    policy = plan["policy"]
    require(policy == packet["result"]["policy"], "Different source policy")
    receipts = {(folder,key):packet,(folder,plan_key):plan}
    replay, render = explore_general.replay, general_report.render
    extra = []
    if reserves:
        downmatch = True
        match_key = _key(policy["match_sha256"])
        match_packet = _fetch(snapshot, match_key, "downside-match")
        match_plan = _key(match_packet["plan_sha256"])
        require(match_plan == policy["match_plan_sha256"], "Different P53 parent")
        match_frozen = _fetch(snapshot, match_plan, "downside-match")
        require(match_frozen["policy"] == match_packet["result"]["policy"], "Different P53 inputs")
        receipts["downside-match", match_key] = match_packet
        receipts["downside-match", match_plan] = match_frozen
        policy = match_frozen["policy"]
    if downmatch:
        weights = True
        weights_key = _key(policy["weights_sha256"])
        weights_packet = _fetch(snapshot, weights_key, "downside-weights")
        weights_plan = _key(weights_packet["plan_sha256"])
        require(weights_plan == policy["weights_plan_sha256"], "Different P52 parent")
        weights_frozen = _fetch(snapshot, weights_plan, "downside-weights")
        require(weights_frozen["policy"] == weights_packet["result"]["policy"], "Different P52 inputs")
        receipts["downside-weights", weights_key] = weights_packet
        receipts["downside-weights", weights_plan] = weights_frozen
        policy = weights_frozen["policy"]
    if weights:
        missed = True
        missed_key = _key(policy["missed_sha256"])
        missed_packet = _fetch(snapshot, missed_key, "missed-resets")
        missed_plan = _key(missed_packet["plan_sha256"])
        require(missed_plan == policy["missed_plan_sha256"], "Different P51 parent")
        missed_frozen = _fetch(snapshot, missed_plan, "missed-resets")
        require(missed_frozen["policy"] == missed_packet["result"]["policy"], "Different P51 inputs")
        receipts["missed-resets", missed_key] = missed_packet
        receipts["missed-resets", missed_plan] = missed_frozen
        policy = missed_frozen["policy"]
    if missed:
        influence = True
        influence_key = _key(policy["influence_sha256"])
        influence_packet = _fetch(snapshot, influence_key, "reset-influence")
        influence_plan = _key(influence_packet["plan_sha256"])
        require(influence_plan == policy["influence_plan_sha256"], "Different P50 parent")
        influence_frozen = _fetch(snapshot, influence_plan, "reset-influence")
        require(influence_frozen["policy"] == influence_packet["result"]["policy"], "Different P50 inputs")
        receipts["reset-influence", influence_key] = influence_packet
        receipts["reset-influence", influence_plan] = influence_frozen
        policy = influence_frozen["policy"]
    if influence:
        feedback = True
        feedback_key = _key(policy["feedback_sha256"])
        feedback_packet = _fetch(snapshot, feedback_key, "threshold-feedback")
        feedback_plan = _key(feedback_packet["plan_sha256"])
        require(feedback_plan == policy["feedback_plan_sha256"], "Different P49 parent")
        feedback_frozen = _fetch(snapshot, feedback_plan, "threshold-feedback")
        require(feedback_frozen["policy"] == feedback_packet["result"]["policy"], "Different P49 inputs")
        receipts["threshold-feedback", feedback_key] = feedback_packet
        receipts["threshold-feedback", feedback_plan] = feedback_frozen
        policy = feedback_frozen["policy"]
    if feedback:
        execution_delay = True
        delay_key = _key(policy["delay_sha256"])
        delay_packet = _fetch(snapshot, delay_key, "execution-delay")
        delay_plan = _key(delay_packet["plan_sha256"])
        require(delay_plan == policy["delay_plan_sha256"], "Different P48 parent")
        delay_frozen = _fetch(snapshot, delay_plan, "execution-delay")
        require(delay_frozen["policy"] == delay_packet["result"]["policy"], "Different P48 inputs")
        receipts["execution-delay", delay_key] = delay_packet
        receipts["execution-delay", delay_plan] = delay_frozen
        policy = delay_frozen["policy"]
    if quote_pilot or execution_delay:
        quote_plan = True
        plan_receipt = _key(policy["quote_plan_sha256"])
        previous = _fetch(snapshot, plan_receipt, "quote-plan")
        prior = _key(previous["plan_sha256"])
        frozen = _fetch(snapshot, prior, "quote-plan")
        if execution_delay:
            require(prior == policy["quote_plan_plan_sha256"], "Different P47 parent")
        require(previous["result"]["policy"] == frozen["policy"], "Different P46 inputs")
        receipts["quote-plan", plan_receipt] = previous
        receipts["quote-plan", prior] = frozen
        if quote_pilot and packet["pages_sha256"] is not None:
            pages = _key(packet["pages_sha256"])
            receipts[folder, pages] = _fetch(snapshot, pages, folder)
        policy = frozen["policy"]
    if quote_plan:
        liquidity_key = _key(policy["liquidity_sha256"])
        from quantlab import explore_quote_plan, quote_plan_report
        replay, render = explore_quote_plan.replay, quote_plan_report.render
        parent = _key(policy["liquidity_sha256"])
        previous = _fetch(snapshot, parent, "liquidity")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["liquidity_plan_sha256"], "Different P45 parent")
        frozen = _fetch(snapshot, prior, "liquidity")
        require(previous["result"]["policy"] == frozen["policy"], "Different P45 inputs")
        receipts["liquidity", parent] = previous
        receipts["liquidity", prior] = frozen
        if policy["quotes_sha256"] is not None:
            evidence = _key(policy["quotes_sha256"])
            receipts["quote-plan", evidence] = _fetch(snapshot, evidence, "quote-plan")
        policy = frozen["policy"]
    if liquidity or quote_plan:
        from quantlab import explore_liquidity, liquidity_report
        if liquidity:
            replay, render = explore_liquidity.replay, liquidity_report.render
        parent = _key(policy["fees_sha256"])
        previous = _fetch(snapshot, parent, "fees")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["fees_plan_sha256"], "Different P44 parent")
        frozen = _fetch(snapshot, prior, "fees")
        require(previous["result"]["policy"] == frozen["policy"], "Different P44 inputs")
        receipts["fees", parent] = previous
        receipts["fees", prior] = frozen
        if policy["quotes_sha256"] is not None:
            evidence = _key(policy["quotes_sha256"])
            receipts["liquidity", evidence] = _fetch(snapshot, evidence, "liquidity")
        policy = frozen["policy"]
    if fees or liquidity or quote_plan:
        from quantlab import explore_fees, fee_report
        if fees:
            replay, render = explore_fees.replay, fee_report.render
        parent = _key(policy["bond_check_sha256"])
        previous = _fetch(snapshot, parent, "bond-check")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["bond_check_plan_sha256"], "Different P43 parent")
        frozen = _fetch(snapshot, prior, "bond-check")
        require(previous["result"]["policy"] == frozen["policy"], "Different P43 inputs")
        receipts["bond-check", parent] = previous
        receipts["bond-check", prior] = frozen
        policy = frozen["policy"]
    if bond_check or fees or liquidity or quote_plan:
        from quantlab import explore_bond_check, bond_report
        if bond_check:
            replay, render = explore_bond_check.replay, bond_report.render
        parent = _key(policy["bands_sha256"])
        previous = _fetch(snapshot, parent, "bands")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["bands_plan_sha256"], "Different P42 parent")
        frozen = _fetch(snapshot, prior, "bands")
        require(previous["result"]["policy"] == frozen["policy"]
                and frozen["policy"]["screens"]["bonds"]["state"] == "READY", "Different P42 inputs")
        receipts["bands", parent] = previous
        receipts["bands", prior] = frozen
        policy = frozen["policy"]
    if bands or bond_check or fees or liquidity or quote_plan:
        from quantlab import explore_bands, band_report
        if bands:
            replay, render = explore_bands.replay, band_report.render
        parent = _key(policy["friction_sha256"])
        previous = _fetch(snapshot, parent, "friction")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["friction_plan_sha256"], "Different P41 parent")
        frozen = _fetch(snapshot, prior, "friction")
        require(previous["result"]["policy"] == frozen["policy"]
                and frozen["policy"]["screens"] == policy["screens"], "Different P41 inputs")
        receipts["friction", parent] = previous
        receipts["friction", prior] = frozen
        policy = frozen["policy"]
    if friction or bands or bond_check or fees or liquidity or quote_plan:
        from quantlab import explore_friction, friction_report
        if friction:
            replay, render = explore_friction.replay, friction_report.render
        parent = _key(policy["matched_sha256"])
        previous = _fetch(snapshot, parent, "matched")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["matched_plan_sha256"], "Different P40 parent")
        frozen = _fetch(snapshot, prior, "matched")
        require(previous["result"]["policy"] == frozen["policy"]
                and frozen["policy"]["screens"] == policy["screens"], "Different P40 inputs")
        receipts["matched", parent] = previous
        receipts["matched", prior] = frozen
        policy = frozen["policy"]
    if matched or friction or bands or bond_check or fees or liquidity or quote_plan:
        from quantlab import explore_matched, matched_report
        if matched:
            replay, render = explore_matched.replay, matched_report.render
        parent = _key(policy["mix_sha256"])
        previous = _fetch(snapshot, parent, "mix")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["mix_plan_sha256"], "Different P39 parent")
        frozen = _fetch(snapshot, prior, "mix")
        require(previous["result"]["policy"] == frozen["policy"], "Different P39 inputs")
        receipts["mix", parent] = previous
        receipts["mix", prior] = frozen
        extra = [(pin, policy["screens"][group]["inputs"])
                 for group, pin in zip(explore_matched.GROUPS, policy["pins"], strict=True)]
        policy = frozen["policy"]
    if mix or matched or friction or bands or bond_check or fees or liquidity or quote_plan:
        from quantlab import explore_mix, mix_report
        if mix:
            replay, render = explore_mix.replay, mix_report.render
        parent = _key(policy["overlays_sha256"])
        previous = _fetch(snapshot,parent,"overlays")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["overlays_plan_sha256"], "Different P38 parent")
        frozen = _fetch(snapshot,prior,"overlays")
        require(previous["result"]["policy"] == frozen["policy"], "Different P38 inputs")
        receipts["overlays",parent] = previous
        receipts["overlays",prior] = frozen
        policy = frozen["policy"]
    if overlays or mix or matched or friction or bands or bond_check or fees or liquidity or quote_plan:
        if overlays:
            from quantlab import explore_overlays, overlay_report
            replay, render = explore_overlays.replay, overlay_report.render
        parent = _key(policy["general_sha256"])
        previous = _fetch(snapshot,parent,"general")
        prior = _key(previous["plan_sha256"])
        require(prior == policy["general_plan_sha256"], "Different P37 parent")
        frozen = _fetch(snapshot,prior,"general")
        require(previous["result"]["policy"] == frozen["policy"]
                and frozen["policy"]["screens"] == policy["screens"], "Different P37 screens")
        receipts["general",parent] = previous
        receipts["general",prior] = frozen
        policy = frozen["policy"]
    require(len(policy["pins"]) == len(set(policy["pins"])) == 3, "Different P36 sources")
    library = b.LAB / "history/exploration-p17"
    inventory, folders = {}, []
    sources = [(pin, policy["screens"][group]["inputs"])
               for group, pin in zip(explore_general.GROUPS, policy["pins"], strict=True)] + extra
    pins = [pin for pin, _ in sources]
    require(len(pins) == len(set(pins)), "Repeated recovery bundle")
    for pin, inputs in sources:
        require(_key(pin) == inputs["bundle_sha256"], "Different P36 bundle")
        folders.append(library / "pins" / pin)
        for file, sha in (("manifest.json",pin), ("dataset.json",inputs["dataset_sha256"]),
                          ("quality.json.gz",inputs["quality_sha256"])):
            inventory[f"pins/{pin}/{file}"] = _key(sha)
    expected = {str((library / k).relative_to(b.HOME)):v for k,v in inventory.items()}
    size = _restore_size(snapshot, folders, expected)
    require(0 < size <= len(inventory)*(96 << 20) and shutil.disk_usage(b.BASE).free > size+b.GIB,
            "Invalid P36 restore size or disk margin")
    with TemporaryDirectory(dir=b.BASE, prefix="general-restore-") as temp:
        args = [arg for path in folders for arg in ("--include",str(path))]
        b.restic("research","restore",snapshot,"--verify","--target",temp,*args)
        root = Path(temp)/library.relative_to("/")
        require(root.resolve() == root and b.manifest(root,[root]) == inventory, "Changed P36 pins")
        for (directory,identifier), value in receipts.items():
            path = f"{directory}/{identifier}.json"
            record(root/path,value)
            inventory[path] = identifier
        if execution_delay:
            from quantlab import explore_delay, lag_report
            # P47 replay itself recomputes and authenticates the full P45 receipt.
            rebuilt = receipts["quote-plan", plan_receipt]
            replay, render = explore_delay.replay, lag_report.render
            if feedback:
                from quantlab import explore_feedback, feedback_report
                replay, render = explore_feedback.replay, feedback_report.render
                if influence:
                    from quantlab import explore_influence, influence_report
                    replay, render = explore_influence.replay, influence_report.render
                    if missed:
                        from quantlab import explore_missed, missed_report
                        replay, render = explore_missed.replay, missed_report.render
        if weights:
            from quantlab import explore_semideviation, semideviation_report
            replay, render = explore_semideviation.replay, semideviation_report.render
        if downmatch:
            from quantlab import explore_downmatch, downmatch_report
            replay, render = explore_downmatch.replay, downmatch_report.render
        if reserves:
            from quantlab import explore_reserves, reserve_report
            replay, render = explore_reserves.replay, reserve_report.render
        if quote_pilot:
            from quantlab import explore_quote_pilot, quote_pilot_report
            rebuilt = explore_quote_plan.replay(root, plan_receipt)
            require(digest(json_bytes(rebuilt)) == plan_receipt, "Changed P45 parent")
            replay, render = explore_quote_pilot.replay, quote_pilot_report.render
        verified = replay(root,key)
        require(digest(json_bytes(verified)) == key and b.manifest(root,[root]) == inventory,
                "Changed P36 replay")
        if quote_plan:
            csv_data = explore_quote_plan.export((rebuilt if quote_pilot or execution_delay else verified)["result"]["targets"])
            csv_hash = digest(csv_data)
            path = library / "quote-plan" / (csv_hash + ".csv")
            size = _restore_size(snapshot, [path], {str(path.relative_to(b.HOME)): csv_hash})
            require(size == len(csv_data) and b.restic("research", "dump", snapshot, str(path)) == csv_data,
                    "Different P45 quote request CSV")
            ledgers = {n:_key(row["ledger_sha256"]) for n,row in
                       receipts["liquidity", liquidity_key]["result"]["groups"]["bonds"]["activity"].items()}
            cases = next(v["result"]["groups"]["original"]["cases"] for (d,_),v in receipts.items()
                         if d == "bands" and "result" in v)
            for name, band in (("global_monthly","0"), ("global_selective","20")):
                ledgers[name] = _key(cases[band]["accounts"]["5"]["ledger_sha256"])
        elif liquidity:
            ledgers = {n:_key(row["ledger_sha256"]) for n,row in
                       verified["result"]["groups"]["bonds"]["activity"].items()}
        elif fees:
            accounts = verified["result"]["groups"]["bonds"]["accounts"]
            ledgers = {n:{fee:_key(row["ledger_sha256"]) for fee,row in cases.items()}
                       for n,cases in accounts.items()}
        elif bond_check:
            group = verified["result"]["groups"]["bonds"]
            ledgers = {name:{fee:{rule:_key(row[rule]["ledger_sha256"]) for rule in ("monthly","selective")}
                             for fee,row in case["fees"].items()}
                       for name,case in {"full":group["full"], **group["omissions"]}.items()}
        elif bands:
            ledgers = {g:{band:{fee:_key(a["ledger_sha256"]) for fee,a in case["accounts"].items()}
                          for band,case in row["cases"].items()}
                       for g,row in verified["result"]["groups"].items()}
        elif matched or friction:
            ledgers = {g:{n:{c:_key(a["ledger_sha256"]) for c,a in cases.items()}
                          for n,cases in row["accounts"].items()}
                       for g,row in verified["result"]["groups"].items()}
        elif mix:
            accounts = verified["result"]["accounts"]
            require(accounts.keys() == mix_report.NAMES.keys() and all(
                set(row) == set(explore_mix.CASES) for row in accounts.values()), "Incomplete P38 replay")
            ledgers = {k:{c:_key(a["ledger_sha256"]) for c,a in row.items()} for k,row in accounts.items()}
        else:
            groups = verified["result"]["groups"]
            ledgers = {g:{n:_key(a["ledger_sha256"]) for n,a in (row if overlays else row["accounts"]).items()}
                       for g,row in groups.items()}
        proof = dict(state="RESTORE_VERIFIED", snapshot=snapshot, snapshot_restored=checkpoint["restored"],
                     files=len(inventory), inventory_sha256=digest(json_bytes(inventory)), result_sha256=key,
                     plan_sha256=plan_key, original_revision=plan["creator"]["commit"], ledger_sha256=ledgers,
                     report_sha256=digest(render(verified).encode()), retrospective=True,
                     prospective_approved=False, pins=pins)
        if quote_plan:
            proof["quote_plan_sha256"] = csv_hash
        if execution_delay:
            paths = {n:{lag:_key(a["ledger_sha256"]) for lag,a in cases.items()}
                     for n,cases in (delay_packet if feedback else verified)["result"]["accounts"].items()}
            require(len(paths) == 7 and paths.keys() == ledgers.keys()
                    and all(c.keys() == {"0","1","5"} and c["0"] == ledgers[n] for n,c in paths.items()),
                    "Changed P47 baseline")
            proof.update(parent_sha256=plan_receipt, paths_sha256=paths)
        if feedback:
            revised = {}
            for group, (rule, monthly) in explore_delay.PAIRS.items():
                cases = (feedback_packet if influence else verified)["result"]["groups"][group]["cases"]
                require(cases.keys() == {"0","1","5"} and all(
                    c["fixed"]["ledger_sha256"] == paths[rule][k]
                    and c["monthly"]["ledger_sha256"] == paths[monthly][k]
                    for k,c in cases.items()), "Changed P48 controls")
                revised[group] = {k:_key(c["account"]["ledger_sha256"]) for k,c in cases.items()}
                require(revised[group]["0"] == paths[rule]["0"], "Changed P48 baseline")
            proof.update(parent_sha256=delay_key, feedback_sha256=revised)
        if influence:
            omissions = episodes = 0
            for group, cases in (influence_packet if missed else verified)["result"]["groups"].items():
                for lag, case in cases.items():
                    require(case["baseline"]["ledger_sha256"] == revised[group][lag], "Changed P49 baseline")
                    omissions += len(case["omissions"])
                    episodes += len(case["episodes"])
            proof.update(parent_sha256=feedback_key, omissions=omissions, episodes=episodes)
        if missed:
            scenarios = sum(len(case["paths"]) for cases in (missed_packet if weights else verified)["result"]["groups"].values()
                            for case in cases.values())
            require(scenarios == omissions, "Changed P50 scenarios")
            proof.update(parent_sha256=influence_key, scenarios=scenarios)
        if weights:
            ledgers = {f"{group}/{lag}/{label}": _key(case[label]["ledger_sha256"])
                       for group, cases in (weights_packet if downmatch else verified)["result"]["groups"].items()
                       for lag, case in cases.items() for label in ("equal", "risk")}
            require(len(ledgers) == 12, "Incomplete P51 comparisons")
            proof.update(parent_sha256=missed_key, weighting_ledgers=ledgers)
        if downmatch:
            scaled = {}
            for group, basket in (match_packet if reserves else verified)["result"]["groups"].items():
                for lag, case in basket["cases"].items():
                    require(case["risk"]["ledger_sha256"] == ledgers[f"{group}/{lag}/risk"],
                            "Different P52 reference account")
                    scaled[f"{group}/{lag}"] = _key(case["scaled"]["ledger_sha256"])
            require(len(scaled) == 6, "Incomplete P52 accounts")
            proof.update(parent_sha256=weights_key, scaled_ledgers=scaled)
        if reserves:
            paths53 = {}
            for group, cases in verified["result"]["groups"].items():
                for lag, grid in cases.items():
                    prefix = f"{group}/{lag}"
                    for label, entry in grid.items():
                        paths53[f"{prefix}/{label}"] = _key(entry["account"]["ledger_sha256"])
                    require(paths53[prefix+"/scaled"] == scaled[prefix]
                            and paths53[prefix+"/risk"] == ledgers[prefix+"/risk"]
                            and paths53[prefix+"/20"] == ledgers[prefix+"/equal"],
                            "Changed P53 control")
            require(len(paths53) == 42, "Incomplete P53 accounts")
            proof.update(parent_sha256=match_key, reserve_ledgers=paths53)
        if quote_pilot:
            proof.update(parent_sha256=plan_receipt, pages_sha256=packet["pages_sha256"])
        if saved_report is not None:
            proof["saved_report_sha256"] = _saved_report(snapshot,key,saved_report,folder)
    require(_checkpoint() == checkpoint, "Research snapshot changed during verification")
    return proof


def _momentum_files(snapshot, key, files):
    directory = "momentum-transfer"
    receipt = _fetch(snapshot, key, directory)
    plan = _key(receipt["plan_sha256"])
    frozen = _fetch(snapshot, plan, directory)
    files[(directory, key)] = receipt
    files[(directory, plan)] = frozen
    packet, _, _ = _trial_files(snapshot, _key(frozen["policy"]["momentum_sha256"]), files)
    return packet, plan, frozen


def _exposure_files(snapshot, key, files):
    directory = "exposure-match"
    receipt = _fetch(snapshot, key, directory)
    plan = _key(receipt["plan_sha256"])
    frozen = _fetch(snapshot, plan, directory)
    files[(directory, key)] = receipt
    files[(directory, plan)] = frozen
    packet, _, _ = _momentum_files(snapshot, _key(frozen["policy"]["transfer_sha256"]), files)
    return packet, plan, frozen


def restore(key, *, exposure=False, momentum=False, robustness=False, forecast=False, diagnostics=False, transfer=False,
            allocations=False, annual=False, multi=False, equity=False, history=False, dynamic=False, resilience=False, downside=False, tails=False, blend=False, chrono=False, general=False, overlays=False, reserves=False, downmatch=False, weights=False, missed=False, influence=False, feedback=False, execution_delay=False, quote_pilot=False, quote_plan=False, liquidity=False, fees=False, bond_check=False, bands=False, friction=False, matched=False, mix=False, saved_report=None):
    require(sum((exposure, momentum, robustness, forecast, diagnostics, transfer, allocations, annual, multi, equity, history, dynamic, resilience, downside, tails, blend, chrono, general, overlays, mix, matched, friction, bands, bond_check, fees, liquidity, quote_plan, quote_pilot, execution_delay, feedback, influence, missed, weights, downmatch, reserves)) <= 1, "Choose a single result type")
    if saved_report is not None:
        require(exposure or momentum or diagnostics or transfer or allocations or annual or multi or equity or history or dynamic or resilience or downside or tails or blend or chrono or general or overlays or mix or matched or friction or bands or bond_check or fees or liquidity or quote_plan or quote_pilot or execution_delay or feedback or influence or missed or weights or downmatch or reserves,
                "Saved page checks require P23 through P53 or P56–P57")
        _key(saved_report)
    _key(key)
    checkpoint = _checkpoint()
    b.inventory("research", checkpoint)
    if general or overlays or mix or matched or friction or bands or bond_check or fees or liquidity or quote_plan or quote_pilot or execution_delay or feedback or influence or missed or weights or downmatch or reserves:
        return _general_restore(checkpoint, key, saved_report, overlays=overlays, mix=mix, matched=matched, friction=friction, bands=bands, bond_check=bond_check, fees=fees, liquidity=liquidity, quote_plan=quote_plan, quote_pilot=quote_pilot, execution_delay=execution_delay, feedback=feedback, influence=influence, missed=missed, weights=weights, downmatch=downmatch, reserves=reserves)
    if multi or equity or history or dynamic or resilience or downside or tails or blend or chrono:
        return _multi_restore(checkpoint, key, saved_report, equity=equity, history=history, dynamic=dynamic,
                              resilience=resilience, downside=downside, tails=tails, blend=blend, chrono=chrono)
    snapshot = checkpoint["snapshot"]
    files = {}
    collect = next((fn for active, fn in ((exposure, _exposure_files), (momentum, _momentum_files), (annual, _annual_files), (allocations, _allocation_files),
                                           (transfer, _transfer_files),
                                           (diagnostics, _diagnostic_files),
                                           (forecast, _forecast_files), (robustness, _comparison_files))
                    if active), _trial_files)
    packet, plan, frozen = collect(snapshot, key, files)
    package = b.LAB / "recovery" / ("p18-" + packet)
    prefix = str(package.relative_to(b.HOME)) + "/"
    protected = {k: h for k, h in checkpoint["authority"].items() if k.startswith(prefix)}
    require(protected.get(prefix + "studies/" + packet + ".json") == packet,
            "Missing protected source packet in the same snapshot")
    size = _restore_size(snapshot, [package], protected)
    require(shutil.disk_usage(b.BASE).free > size + sum(len(json_bytes(v)) for v in files.values()) + b.GIB,
            "Insufficient restore space")
    with TemporaryDirectory(dir=b.BASE, prefix="strategy-restore-") as target:
        b.restic("research", "restore", snapshot, "--verify", "--target", target, "--include", str(package))
        home = Path(target) / b.HOME.relative_to("/")
        root = home / package.relative_to(b.HOME)
        require(root.resolve() == root and b.manifest(home, [root]) == protected,
                "Source files differ from the protected inventory")
        require(set(protected) == {prefix + str(p) for p in paths(root, packet)}, "Unexpected source files")
        inventory = {str(Path(k).relative_to(prefix)): h for k, h in protected.items()}
        for (directory, sha), value in files.items():
            relative = f"{directory}/{sha}.json"
            record(root / relative, value)
            inventory[relative] = sha
        if exposure or momentum:
            if exposure:
                from quantlab import explore_exposure as study, exposure_report as page
                folder = "exposure-match"
            else:
                from quantlab import explore_momentum as study, momentum_report as page
                folder = "momentum-transfer"
            restored = study.replay(root, key)
            html = digest(page.render(restored).encode())
            details = dict(report_sha256=html, symbols=sorted(restored["result"]["groups"]))
            if saved_report is not None:
                require(html == saved_report, "Restored momentum report changed")
                details["saved_report_sha256"] = _saved_report(snapshot, key, saved_report, folder)
        elif annual or allocations or transfer or diagnostics:
            if annual:
                folder, verify = "annual", _annual_proof
            elif allocations:
                folder, verify = "allocations", _allocation_proof
            elif transfer:
                folder, verify = "transfers", _transfer_proof
            else:
                folder, verify = "diagnostics", _diagnostic_proof
            details = verify(root, key)
            if saved_report is not None:
                details["saved_report_sha256"] = _saved_report(snapshot, key, saved_report, folder)
        elif forecast:
            details = _forecast_proof(root, key)
        elif robustness:
            details = _comparison_proof(root, key)
        else:
            plan_id, result = explore_strategy.replay(root, root / "strategies", key)
            require(plan_id == plan, "Restored strategy plan changed")
            details = dict(rule=result["rule"], decisions=len(result["decisions"]), folds=len(result["folds"]),
                           sessions=len(result["ledgers"]["strategy"]),
                           report_sha256=digest(strategy_report.render(result).encode()),
                           ledger_sha256={k: digest(json_bytes(v)) for k, v in result["ledgers"].items()})
        require(b.manifest(root, [root]) == inventory, "Restored inputs changed during replay")
    require(_checkpoint() == checkpoint, "Research snapshot changed during verification")
    return dict(state="RESTORE_VERIFIED", snapshot=snapshot, snapshot_restored=checkpoint["restored"],
                files=len(inventory), inventory_sha256=digest(json_bytes(inventory)), result_sha256=key,
                plan_sha256=plan, packet_sha256=packet, original_revision=frozen["creator"]["commit"], **details)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", required=True, help="Original result SHA-256")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fixed-reserves", action="store_true", help="Verify P53 and its controls")
    mode.add_argument("--downside-match", action="store_true", help="Verify P52 and its P51 parent")
    mode.add_argument("--downside-weights", action="store_true", help="Verify P51 and its P50 parent")
    mode.add_argument("--missed-resets", action="store_true", help="Verify P50 and the P49 comparison")
    mode.add_argument("--reset-influence", action="store_true", help="Verify P49 and all P48 paths")
    mode.add_argument("--threshold-feedback", action="store_true", help="Verify six P48 paths and P47 controls")
    mode.add_argument("--execution-delay", action="store_true", help="Verify P47 and its P45 parent")
    mode.add_argument("--quote-pilot", action="store_true", help="Verify P46 including P45 and optional pages")
    mode.add_argument("--quote-plan", action="store_true", help="Verify P45 including its request CSV")
    mode.add_argument("--liquidity", action="store_true", help="Verify P44 including optional private quotes")
    mode.add_argument("--fees", action="store_true", help="Verify P43 with P36–P42 inputs")
    mode.add_argument("--bond-check", action="store_true", help="Verify P42 with P36–P41 inputs")
    mode.add_argument("--bands", action="store_true", help="Verify P41 with P36–P40 inputs")
    mode.add_argument("--friction", action="store_true", help="Verify P40 with P36–P39 inputs")
    mode.add_argument("--matched", action="store_true", help="Verify P39 and restored P36–P38 sources")
    mode.add_argument("--mix", action="store_true", help="Verify P38 with restored P37 and P36 inputs")
    mode.add_argument("--overlays", action="store_true", help="Verify P37 with restored P36 inputs")
    mode.add_argument("--general", action="store_true", help="Reproduce all P36 screens and eligible groups")
    mode.add_argument("--chrono", action="store_true", help="Reproduce P35 and P34 from the same snapshot")
    mode.add_argument("--blend", action="store_true", help="Reproduce P34 and P32 from the same snapshot")
    mode.add_argument("--tails", action="store_true", help="Reproduce P33 and P32 from the same snapshot")
    mode.add_argument("--downside", action="store_true", help="Rebuild P32 from P31 and P30")
    mode.add_argument("--resilience", action="store_true", help="Rebuild P31 from restored P30 receipts and pin")
    mode.add_argument("--dynamic", action="store_true", help="Rebuild P30 and its matched P29 controls")
    mode.add_argument("--history", action="store_true", help="Verify P29 including both prior studies and the pin")
    mode.add_argument("--equity", action="store_true", help="Verify P28 including its P27 source and pin")
    mode.add_argument("--multi", action="store_true", help="Verify P27 from its own twelve-ETF pin")
    mode.add_argument("--annual", action="store_true", help="Verify P26 and the complete P25 chain")
    mode.add_argument("--allocations", action="store_true", help="Verify P25 and the complete P24 chain")
    mode.add_argument("--transfer", action="store_true", help="Verify P24, P22 and their complete P18 sources")
    mode.add_argument("--diagnostics", action="store_true", help="Verify P23 and all linked P22 inputs")
    parser.add_argument("--saved-report-sha256", help="Also verify archived P23 through P53 or P56–P57 HTML against its retained digest")
    mode.add_argument("--exposure-match", action="store_true", help="Verify the P57 exposure attribution")
    mode.add_argument("--momentum-transfer", action="store_true", help="Verify the P56 momentum study")
    mode.add_argument("--forecast", action="store_true", help="Verify P22, its P20 comparison and both trials")
    mode.add_argument("--robustness", action="store_true", help="Verify a P20 result and both linked trials")
    parser.add_argument("--out", type=Path, required=True, help="New private proof file outside the library")
    args = parser.parse_args()
    out = explore_inputs.private_output(args.out)
    require(not out.resolve().is_relative_to(b.LAB) and not out.exists() and not out.is_symlink()
            and not any((p / ".git").exists() for p in out.resolve().parents),
            "Choose a new proof path outside Git and the library")
    before = _provenance()
    require(not before["dirty"], "Use a clean verifier checkout")
    proof = restore(args.sha256, exposure=args.exposure_match, momentum=args.momentum_transfer, robustness=args.robustness, forecast=args.forecast,
                    diagnostics=args.diagnostics, transfer=args.transfer, allocations=args.allocations,
                    annual=args.annual, multi=args.multi, equity=args.equity, history=args.history, dynamic=args.dynamic,
                    resilience=args.resilience, downside=args.downside, tails=args.tails, blend=args.blend, chrono=args.chrono, general=args.general, overlays=args.overlays, mix=args.mix, matched=args.matched, friction=args.friction, bands=args.bands, bond_check=args.bond_check, fees=args.fees, liquidity=args.liquidity, quote_plan=args.quote_plan, quote_pilot=args.quote_pilot, execution_delay=args.execution_delay, feedback=args.threshold_feedback, influence=args.reset_influence, missed=args.missed_resets, weights=args.downside_weights, downmatch=args.downside_match, reserves=args.fixed_reserves, saved_report=args.saved_report_sha256)
    require(_provenance() == before, "Verifier changed during recovery")
    record(out, dict(proof, checked_utc=now().isoformat(), verifier=before, research_authorized=False))
    count = ("72 attribution accounts" if args.exposure_match else
             "24 momentum accounts" if args.momentum_transfer else
             "42 reserve paths" if args.fixed_reserves else
             "6 scaled paths" if args.downside_match else
             "12 weighting paths" if args.downside_weights else
             "missed resets" if args.missed_resets else
             "reset influence" if args.reset_influence else
             "6 feedback paths" if args.threshold_feedback else
             "21 delayed paths" if args.execution_delay else
             "54 pilot targets" if args.quote_pilot else
             "7 quote profiles" if args.quote_plan else
             "5 liquidity profiles" if args.liquidity else
             "5 portfolios, 25 paths" if args.fees else
             "10 baskets, 60 paths" if args.bond_check else
             f'{len(proof["ledger_sha256"])} matched baskets' if args.matched or args.friction or args.bands else
             "9 portfolios, 27 scenarios" if args.mix else
             f'3 groups, {len(proof["ledger_sha256"])} scored' if args.general or args.overlays else
             "18 paths, 45 selections" if args.chrono else
             "8 portfolios, 24 scenarios" if args.blend else
             "21 accounts, 54 comparisons" if args.tails else
             "12 ETFs, 21 accounts, 2000 draws" if args.downside else
             "12 ETFs, 9 settings, 56 accounts" if args.resilience else
             "12 ETFs, 216 decisions, 22 accounts" if args.dynamic else
             "12 ETFs, 24 accounts" if args.equity or args.history else
             "12 ETFs, 72 decisions, 10 ledgers" if args.multi else
             "4 ETFs, 24 decisions, 32 ledgers" if args.annual else
             "4 ETFs, 96 ledgers" if args.allocations else "4 ETFs, 24 ledgers" if args.transfer else
             f'{proof["completed_windows"]} completed windows' if args.forecast or args.diagnostics
             else f'{proof["sessions"]} sessions per account')
    print(proof["state"], proof["files"], "files,", count)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, b.Failure) as exc:
        sys.exit(f"Strategy recovery failed ({exc})")
