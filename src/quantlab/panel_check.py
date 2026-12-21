"""Score-free rehearsal of a P54 batch against one immutable ETF bundle."""
from copy import deepcopy
from quantlab import batch_plan, explore, explore_inputs, explore_variants
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def check(plan, bundle, handoff_sha256=None):
    settings = batch_plan.validate(plan)
    _, addresses, days = settings[0]
    data, inputs = explore_inputs.read_bundle(bundle, handoff_sha256)
    require(set(addresses) <= set(data["scope"]), "Requested funds outside the pinned source")
    histories = [h for h in data["histories"] if f"{h['market']}:{h['code']}" in addresses]
    require(len(histories) == len(addresses), "Incomplete panel")
    report, panel = explore.inspect_panel(dict(data, histories=histories, scope=addresses), days)
    require(report["state"] == "BLOCKED" or len(panel) == len(addresses), "Incomplete reconstruction")
    explore.describe_inputs(report, inputs)
    report.update(plan=deepcopy(plan), plan_sha256=digest(json_bytes(plan)),
                  expected_variants=len(settings), addresses=addresses)
    return report


def verify_handoff(evidence, result):
    """Reject different settings or inputs, even if the ticker list is unchanged."""
    identifier, plan, reports = result
    require(evidence["state"] == "READY" and evidence["research_authorized"] is False
            and digest(json_bytes(plan)) == evidence["plan_sha256"]
            and plan == evidence["plan"] and len(reports) == evidence["expected_variants"],
            "Different plan or blocked preflight")
    settings = batch_plan.validate(plan)
    _, addresses, days = settings[0]
    require(evidence["addresses"] == addresses and evidence["expected_sessions"] == len(days)
            and evidence["common_sessions"] == days, "Changed preflight scope")
    for request, report in zip(plan["variants"], reports, strict=True):
        require(report["variant"] == request and report["state"] == "EXPLORATORY"
                and report["research_authorized"] is False
                and all(report[field] == evidence[field] for field in (
                    "bundle_sha256","checkpoint","quality_sha256","dataset_sha256",
                    "instruments","common_sessions","start","through")),
                "Changed inputs after preflight")
    runs = [explore_variants.identifier(r) for r in reports]
    pin = evidence["bundle_sha256"]
    frozen = dict(schema=1, plan=plan, bundle_sha256=pin,
                  handoff_sha256=pin if evidence["input_format"] == "d5_handoff" else None,
                  provenance=reports[0]["provenance"], research_authorized=False)
    manifest = dict(schema=1, freeze_sha256=digest(json_bytes(frozen)), run_ids=runs,
                    research_authorized=False)
    require(digest(json_bytes(manifest)) == identifier and
            all(r["provenance"] == frozen["provenance"] for r in reports), "Different batch identity")
    return dict(batch=identifier, preflight_sha256=digest(json_bytes(evidence)),
                runs=runs, research_authorized=False)
