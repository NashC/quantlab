"""Measure catalog review coverage using replayed, deduplicated strategy selections."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from quantlab import archive_catalog, archive_engine, archive_matrix, rotation_dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_studio import DEFAULT_ROOT
from quantlab.explore_variants import _folder
from quantlab.historian import require


def selections(days, symbols, values, volume, spec, *, on_fill=None):
    first = days.index(rotation_dates.entry(spec))
    minimum = spec.get("min_dollar_volume", 0)
    picks = Counter()
    for i in range(first, len(days)):
        if days[i][:7] == days[i-1][:7] or (
                spec["frequency"] == "quarterly" and days[i][5:7] not in ("01","04","07","10")):
            continue
        eligible = np.arange(len(symbols))
        if minimum:
            recent = volume[i-1-archive_engine._LIQUIDITY_WINDOW:i-1]
            eligible = np.flatnonzero(recent.mean(axis=0, dtype=np.float64) >= minimum)
        k = spec["top_n"]
        if 0 < k < len(eligible):
            window = values[i-1-spec["lookback"]:i-1]
            scores = archive_engine._scores(window if len(eligible)==len(symbols) else window[:,eligible],
                                            spec.get("ranking","momentum"))
            eligible = eligible[np.argsort(-scores.round(12), kind="stable")[:k]]
        selected = [symbols[j] for j in eligible]
        picks.update(selected)
        if on_fill is not None:
            on_fill(days[i], selected)
    return picks


def priority(folder, key, root, *, on_fill=None):
    meta, rows = archive_catalog._read(folder, key)
    by_code = {r["code"]: r for r in rows}
    require(len(by_code)==len(rows), "Ambiguous catalog symbols")
    runs = _folder(root/"archive-runs")
    matrices = _folder(root/"archive-matrices")
    used, duplicates, other = {}, [], []
    counts = Counter()
    strategies = {}
    for path in sorted(runs.glob("*.json")):
        saved = archive_matrix._get(runs, path.stem)
        plan = saved["plan"]
        symbols, spec = plan["symbols"], plan["settings"]
        packet = archive_matrix._get(matrices, plan["matrix"])
        if packet["source"] != dict(checkpoint=meta["checkpoint"], pin=None):
            other.append(path.stem)
            continue
        packet, values, volume = archive_matrix._load(matrices, plan["matrix"], symbols, with_volume=True)
        require(packet["creator"] == saved["creator"] and saved["creator"]["dirty"] is False and
                packet["research_authorized"] is False and saved["research_authorized"] is False and
                all(spec[k] == v for k,v in packet["window"].items()), "Invalid saved run")
        result = archive_engine.run(packet["days"], symbols, values, spec, dollar_volume=volume)
        require(digest(json_bytes(dict(saved, result=result)))==path.stem, "Replay mismatch")
        identity = digest(json_bytes([packet["blob"], symbols, spec]))
        if identity in used:
            duplicates.append(path.stem)
            continue
        used[identity] = path.stem
        picks = selections(packet["days"], symbols, values, volume, spec, on_fill=on_fill)
        if spec["top_n"]:
            require(picks.total()==result["fills"]*spec["top_n"], "Selection count mismatch")
        counts.update(picks)
        method = spec.get("ranking","momentum") if spec["top_n"] else "equal"
        strategies.setdefault(method, Counter()).update(picks)
    require(counts and counts.keys() <= by_code.keys(), "Missing selections or catalog identities")
    def coverage(group):
        reviewed = {s:n for s,n in group.items() if by_code[s]["review"]=="issuer_review"}
        return dict(total=group.total(), reviewed=sum(reviewed.values()),
                    reviewed_with_objective=sum(n for s,n in reviewed.items()
                                                if by_code[s].get("objective") is not None),
                    instruments=len(group), reviewed_instruments=len(reviewed))

    ranked = [dict(code=s, slots=counts[s], review=by_code[s]["review"])
              for s in sorted(counts, key=lambda s: (-counts[s],s))]
    return dict(catalog=key, runs=list(used.values()), duplicates=duplicates, other_sources=other,
                **coverage(counts), by_strategy={k:coverage(v) for k,v in strategies.items()},
                ranking=ranked, research_authorized=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog")
    parser.add_argument("--folder", type=Path, default=DEFAULT_ROOT/"instrument-catalogs")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    print(json.dumps(priority(args.folder, args.catalog, args.root), sort_keys=True, indent=2))
