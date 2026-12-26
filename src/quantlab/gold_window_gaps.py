"""Count strict windows affected by missing observations, without imputing returns."""
from collections import Counter
from quantlab.gold_event_expansion import require


def window_gaps(data, count=10, fund="SPY"):
    quarters = data["quarters"]
    require(1 <= count <= 10 and fund in data["funds"])
    rows = []
    for rule in sorted(quarters[0]["picks"]):
        gaps = []
        for i, quarter in enumerate(quarters):
            selected = quarter["picks"][rule][:count]
            require(len(selected) == count)
            held = selected + [[data["funds"][fund], fund]]
            known = set()
            for key, code in held:
                values = quarter["tape"][key]
                for j, day in enumerate(quarter["days"]):
                    if values[j] is None:
                        known.add((day, code, key))
            boundary = set()
            if i+1 < len(quarters):
                for key, code in selected:
                    if quarter["tape"][key][len(quarter["days"])] is None:
                        boundary.add((quarters[i+1]["days"][0], code, key))
            gaps.append((known, boundary))
        first, sole, affected = Counter(), Counter(), Counter()
        total = ready = 0
        for start in range(len(gaps)):
            missing = set()
            for known, boundary in gaps[start:]:
                total += 1
                missing.update(known)
                if missing:
                    first[min(missing)[0]] += 1
                    affected.update(sorted({(code,key) for day,code,key in missing}))
                    if len(missing) == 1:
                        sole[next(iter(missing))] += 1
                else:
                    ready += 1
                missing.update(boundary)
        require(ready+sum(first.values()) == total)
        rows.append(dict(rule=rule, total=total, ready=ready,
                         isolated=[[*key,n] for key,n in sole.most_common()],
                         affected=[[*key,n] for key,n in affected.most_common()]))
    return rows
