"""Count strict windows affected by missing observations, without imputing returns."""
from collections import Counter
from math import isfinite
from quantlab.gold_event_expansion import require


def window_gaps(data, count=10, fund="SPY"):
    quarters = data["quarters"]
    require(quarters and type(count) is int and 1 <= count <= 10 and fund in data["funds"])
    previous = ""
    for quarter in quarters:
        for day in quarter["days"]:
            require(previous < day <= "2020-12-31")
            previous = day
        require(quarter["days"] and quarter["picks"].keys() == quarters[0]["picks"].keys())
    rows = []
    for rule in sorted(quarters[0]["picks"]):
        gaps = []
        for i, quarter in enumerate(quarters):
            selected = quarter["picks"][rule][:count]
            require(len(selected) == count == len({item[0] for item in selected}))
            held = selected + [[data["funds"][fund], fund]]
            known = set()
            for key, code in held:
                values = quarter["tape"][key]
                n = len(quarter["days"])
                require(len(values) == n + int(i+1 < len(quarters)))
                require(all(v is None or (type(v) in (float, int) and isfinite(v) and v > -1)
                            for v in values))
                if i and key in quarters[i-1]["tape"]:
                    require(quarters[i-1]["tape"][key][-1] == values[0])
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
        single = []
        for start in range(len(gaps)):
            missing = set()
            for end,(known,boundary) in enumerate(gaps[start:],start):
                total += 1
                missing.update(known)
                if missing:
                    first[min(missing)[0]] += 1
                    affected.update(sorted({(code,key) for day,code,key in missing}))
                    if len(missing) == 1:
                        gap = next(iter(missing))
                        sole[gap] += 1
                        single.append([start,end,*gap])
                else:
                    ready += 1
                missing.update(boundary)
        require(ready+sum(first.values()) == total)
        rows.append(dict(rule=rule, single=single, total=total, ready=ready,
                         isolated=[[*key,n] for key,n in sole.most_common()],
                         affected=[[*key,n] for key,n in affected.most_common()]))
    return rows
