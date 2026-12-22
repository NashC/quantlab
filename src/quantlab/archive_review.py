"""Rank observed ETF exclusions and compare frozen scans without changing eligibility."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

from quantlab.explore_variants import _folder
from quantlab.historian import require


def _cause(reason):
    text = reason.lower()
    if re.fullmatch(r"\d+ additional issues", text):
        return "truncated evidence"
    if reason in {"Missing listing ISIN", "Duplicate ISIN in US ETF universe",
                  "Unsupported currency or venue", "Unsupported portfolio ticker"}:
        return reason
    coverage = re.fullmatch(r"Insufficient price rows including warm-up \((\d+) of (\d+)\)", reason)
    if coverage:
        observed, expected = map(int, coverage.groups())
        if observed == 0:
            return "no price rows in window"
        if expected - observed == 1:
            return "one price row short including warm-up"
    if text.startswith("insufficient price rows"):
        return "price coverage including warm-up"
    if "reviewed history changed" in text:
        return "stale review"
    if any(s in text for s in ("isin", "listing", "ticker", "currency", "venue")):
        return "listing identity or market"
    if any(s in text for s in ("response", "intake", "source", "incomplete ")):
        return "source completeness"
    if any(s in text for s in ("split", "distribution", "dividend")):
        return "corporate actions"
    if "adjustment convention" in text or "adjusted return gap" in text:
        return "return reconciliation"
    if "sessions starting" in text or "price date" in text:
        return "session calendar"
    if "volume" in text or "price" in text:
        return "price or volume"
    return "other"


def summary(packet, *, include_codes=False):
    groups = defaultdict(list)
    ready, warned = [], 0
    for item in packet["instruments"]:
        if item["state"] == "READY":
            ready.append(item["code"])
            warned += bool(item.get("warnings"))
            continue
        reasons = item["reasons"]
        require(isinstance(reasons, list) and all(isinstance(r, str) and r.strip() for r in reasons),
                "Invalid exclusion evidence")
        causes = {_cause(r) for r in reasons}
        for cause in causes:
            groups[cause].append((item, len(causes) == 1 and cause not in ("other", "truncated evidence")))
    rows = []
    for cause, entries in groups.items():
        # Stable sampling across revisions without favoring early ticker prefixes.
        entries.sort(key=lambda pair: hashlib.sha256(pair[0]["code"].encode()).digest())
        rows.append(dict(cause=cause, affected=len(entries),
                         sole_reported_cause=sum(single for _, single in entries),
                         sample=[dict(code=item["code"], reasons=item["reasons"])
                                 for item, _ in entries[:3]]))
        if include_codes:
            rows[-1]["codes"] = sorted(item["code"] for item, _ in entries)
    rows.sort(key=lambda row: (-row["affected"], row["cause"]))
    return dict(total=len(packet["instruments"]), eligible=len(ready), eligible_with_warnings=warned,
                excluded=len(packet["instruments"])-len(ready), groups=rows)


def review(folder, matrix, baseline=None, *, include_codes=False):
    from quantlab import archive_matrix

    folder = _folder(Path(folder))

    def read(key):
        packet, _ = archive_matrix._load(folder, key)
        require(packet["research_authorized"] is False, "Expected exploratory matrix")
        return packet

    current = read(matrix)
    report = dict(schema=1, research_authorized=False, matrix=matrix, window=current["window"],
                  current=summary(current, include_codes=include_codes))
    if baseline is not None:
        prior = read(baseline)
        require(prior["source"] == current["source"] and prior["days"] == current["days"]
                and prior["window"] == current["window"], "Compare the same source and window")
        require({i["code"] for i in prior["instruments"]} == {i["code"] for i in current["instruments"]},
                "Different ETF universe")
        before, after = set(prior["symbols"]), set(current["symbols"])
        report.update(baseline=baseline, previous=summary(prior, include_codes=include_codes),
                      newly_eligible=sorted(after-before), newly_excluded=sorted(before-after))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Private archive-matrices directory")
    parser.add_argument("matrix", help="Qualification matrix SHA-256")
    parser.add_argument("--baseline", help="Earlier matrix on the same frozen source and dates")
    parser.add_argument("--include-codes", action="store_true", help="List all excluded tickers per cause")
    args = parser.parse_args()
    print(json.dumps(review(args.folder, args.matrix, args.baseline, include_codes=args.include_codes), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
