"""Score-free qualification of the exact strategy pair on the full warm-up calendar."""

from quantlab import explore, explore_inputs, strategy_walk, studio_rules
from quantlab.historian import require


def qualify(bundle, spec, handoff_sha256=None):
    """Authenticate the entire bundle, then assess only the requested US ETF pair."""
    if "symbols" in spec:
        from quantlab import rotation_rules
        symbols = set(rotation_rules.validate(spec)["symbols"]) | {"BIL"}
    else:
        settings = studio_rules.validate(spec)
        symbols = {settings["symbol"], settings["reserve"]}
    addresses = sorted(f"US:{symbol}" for symbol in symbols)
    data, inputs = explore_inputs.read_bundle(bundle, handoff_sha256)
    if "symbols" in spec:
        from quantlab import rotation_dates
        days = rotation_dates.sessions(spec)
    else:
        days = strategy_walk.sessions()
    histories = [h for h in data["histories"] if h["market"] == "US" and h["code"] in symbols]
    present = {h["code"] for h in histories}
    require(len(present) == len(histories), "Duplicate strategy instrument")
    report, panel = explore.inspect_panel(dict(data, histories=histories), days)
    explore.describe_inputs(report, inputs)
    reasons = [f"{address}: missing from pinned dataset"
               for address in addresses if address not in report["instruments"]]
    for address, item in report["instruments"].items():
        reasons.extend(f"{address}: {reason}" for reason in item["blockers"])
    if present != symbols:
        report["common_sessions"] = []
    if not reasons and (report["state"] != "READY" or report["common_sessions"] != days
                        or panel.keys() != symbols
                        or any([r["date"] for r in rows] != days for rows in panel.values())):
        reasons.append("Incomplete reconstructed strategy calendar")
    report.update(addresses=addresses, blockers=reasons)
    if reasons:
        report["state"] = "BLOCKED"
        return report, {}
    return report, panel
