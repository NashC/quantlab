"""Resolve only fully evidenced split arithmetic on the frozen discovery grid."""
import json
import sys
from pathlib import Path

from quantlab.gold_lab import checked
from quantlab.gold_endpoint_review import review
from quantlab.gold_spike_sources import EVIDENCE
from quantlab.historian import require

EXPANDED = "2d46a95b7dbe4203eca060396939a537227e19833f3eaf510d1371b1ebd05911"


def convention(info):
    return (info["route"] == "archive" and info["archive_days"] > 0
            and info["split_count"] == 0 and info["alternative_residual_bp"] is not None
            and abs(info["alternative_residual_bp"]) <= 1)


def clears(row, case, splits):
    legs = row["scenarios"]["endpoint"]
    if (len(legs)!=2 or len(row["flags"])!=2 or row["plan"] != case["plan"] or case["spikes"] or case["basis"]
            or not case["splits"] or any("nav" not in a for a in legs)
            or {flag for a in legs for flag in a["review"]} != {"split review"}):
        return False
    remaining = set(map(tuple, case["splits"]))
    matched = set()
    for side, leg in zip(row["flags"], legs):
        if bool(side) != bool(leg["review"]):
            return False
        for item in side:
            hits = [key for key in remaining if key[:2] == (row["plan"]["market"],item["id"])
                    and item["start"] < key[2] <= item["end"]]
            if item["flags"] != ["split review"] or len(hits) != 1:
                return False
            matched.update(hits)
    for key in remaining:
        kind, info = splits.get(key, (None, {}))
        if (kind != "ratio reflected" or info.get("account_route") != "strict"
                or info.get("comparison") != "aligned" or not 0 < info.get("ratio",0) < float("inf")
                or info["ratio"] == 1):
            return False
    return matched == remaining


def build(folder):
    src = folder/"us-v2.json"
    evidence = folder/"review-verified/evidence.json"
    checked(src, EXPANDED)
    checked(evidence, EVIDENCE)
    data = json.loads(src.read_bytes())
    ev = json.loads(evidence.read_bytes())
    splits = {(m,k,d):(kind,info) for m,k,d,kind,info in ev["splits"]}
    resolved = []
    for row in data["comparisons"]:
        for case in ev["case_evidence"]:
            if not clears(row,case,splits):
                continue
            row["resolved_splits"] = [splits[tuple(key)][1] | {"day":key[2],"id":key[1]}
                                      for key in case["splits"]]
            resolved.append(row["plan"])
            row["original_flags"] = row["flags"]
            row["flags"] = [[],[]]
            for pair in row["scenarios"].values():
                for account in pair:
                    require(set(account["review"]) <= {"split review"}, "Mixed flags")
                    review(account, [])
            break
    require(len(resolved) == 3, "Unexpected split decisions")
    for level in data["screened"]:
        data["screened"][level] = sum(all(a["status"] == "screened" for a in r["scenarios"][level])
                                      for r in data["comparisons"])
    data["resolution"] = dict(source=EXPANDED,evidence=EVIDENCE,split_plans=resolved,
        dividends=[dict(market=m,id=k,start=start,end=end,explained=convention(info),
                        review_required=True,**info) for m,k,start,end,info in ev["basis"]])
    with (folder/"resolved.json").open("x") as stream:
        json.dump(data,stream,sort_keys=True,allow_nan=False)
    print(data["screened"])


if __name__ == "__main__":
    build(Path(sys.argv[1]))
