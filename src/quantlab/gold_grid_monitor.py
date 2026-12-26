"""Record repeatable completion checks against a frozen comparison grid."""
import json
import sys
import math
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from quantlab.gold_completion_grid import run
from quantlab.historian import require


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def summarize(grid):
    rows = grid["trials"]
    plans = [digest(row["plan"]) for row in rows]
    require(len(set(plans)) == len(rows) == grid["requested"] == 54, "Incomplete grid")
    require(sum(row["complete"] for row in rows) == grid["completed"], "Completion mismatch")
    blocked = Counter()
    first = Counter()
    for row in rows:
        reasons = row["reasons"]
        require(len(reasons) == len(row["accounts"]) == 2
                and all((reason is None) == (account is not None)
                        for reason, account in zip(reasons, row["accounts"], strict=True))
                and row["complete"] is (not any(reasons)), "Invalid account status")
        require(math.isfinite(row["seconds"]) and 0 <= row["prepare"] <= row["seconds"],
                "Invalid timing")
        blocked.update(r for r in reasons if r)
        if any(reasons):
            first[next(r for r in reasons if r)] += 1
    require(dict(blocked) == grid["blocked_legs"] and dict(first) == grid["first_failure"],
            "Failure totals disagree with accounts")
    return dict(
        release=grid["release"], plans=digest(plans),
        answers=[digest({k:v for k,v in row.items() if k not in ("seconds","prepare")})
                 for row in rows],
        completed=grid["completed"], blocked=grid["blocked_legs"],
        total_seconds=sum(row["seconds"] for row in rows),
        preparation_seconds=sum(row["prepare"] for row in rows),
    )


def record(reference, current, folder):
    before, after = map(summarize, (reference, current))
    require(before["release"] == after["release"] and before["plans"] == after["plans"],
            "Different release or requests")
    changed = [row["plan"] for row,x,y in zip(current["trials"], before["answers"],
                                              after["answers"], strict=True) if x != y]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = folder / f"completion-{stamp}.json"
    with path.open("x") as f:
        json.dump(dict(utc=stamp, reference=before, current=after, changed=changed), f,
                  allow_nan=False, indent=2)
    require(not changed, f"Grid answers changed. Inspect {path}")
    return path


if __name__ == "__main__":
    root, baseline, folder = map(Path, sys.argv[1:])
    print(record(json.loads(baseline.read_bytes()), run(root), folder))
