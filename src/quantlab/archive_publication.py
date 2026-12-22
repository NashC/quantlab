"""Bind explanatory evidence to the exploratory ETF matrix, never a formal approval."""
from collections import Counter
import math

from quantlab import archive_action_review, archive_hygiene
from quantlab.archive_review import _cause
from quantlab.codec import json_bytes
from quantlab.historian import require

POLICY = "us-etf-exploration-v1"


def grade(row):
    if row["state"] == "READY":
        return "C"
    invalid = {"Missing listing ISIN", "Unsupported currency or venue", "Unsupported portfolio ticker",
               "no price rows in window", "price coverage including warm-up", "source completeness"}
    return "F" if any(_cause(r) in invalid for r in row["reasons"]) else "D"


def enrich(source, packet, values):
    days, rows = packet["days"], packet["instruments"]
    codes = {r["code"] for r in rows}
    ready = set(packet["symbols"])
    checkpoint = packet["source"]["checkpoint"]
    hygiene = archive_hygiene.audit(source, days)
    require(json_bytes(hygiene["checkpoint"]) == json_bytes(checkpoint)
            and hygiene["summary"]["listings"] == len(rows) == len(codes)
            and hygiene["findings"].keys() <= codes, "Mismatched calendar audit")
    actions = archive_action_review.audit(source, days, packet, values)
    impact = actions["impact_bp"]
    require(actions["summary"]["checked"] == len(ready) and impact.keys() == ready
            and actions["findings"].keys() <= codes
            and all(math.isfinite(x) for x in impact.values()), "Mismatched action audit")
    for row in rows:
        code = row["code"]
        row.update(grade=grade(row), hygiene=hygiene["findings"].get(code, []),
                   action_review=actions["findings"].get(code, []), impact_bp=impact.get(code))
    eligible = [r for r in rows if r["grade"] == "C"]
    require({r["code"] for r in eligible} == ready, "Mismatched exploratory grades")
    packet["publication"] = dict(
        policy=POLICY, research_authorized=False, vintage=checkpoint.get("vintage"),
        responses=checkpoint["responses"], first=days[0], last=days[-1], sessions=len(days),
        grades=dict(Counter(r["grade"] for r in rows)),
        confidence=dict(Counter(r.get("confidence", "unknown") for r in eligible)),
        mandate_caveats=sum(bool(r.get("mandate_caveat")) for r in eligible),
        warnings=sum(bool(r.get("warnings")) for r in eligible),
        hygiene=hygiene["summary"], actions=actions["summary"])
