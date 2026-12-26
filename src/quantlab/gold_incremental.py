"""Incremental qualification of fixed-rank windows after reviewed holding updates."""
from collections import defaultdict
from quantlab.gold_quarter_lab import require


class QualificationIndex:
    """Index missing cells once. Rebuild on changed ranks, trading dates or raw tape."""

    def __init__(self, data):
        self.release = (data["snapshot"], data["batch"])
        self.dependencies = defaultdict(set)
        self.missing = {}
        self.active = set()
        self.ready = set()
        self.interior = set()
        for group in data["windows"]:
            rule = group["rule"]
            periods = []
            for index,q in enumerate(data["quarters"]):
                held = q["picks"][rule][:10]
                require(len(held)==10)
                gaps, boundary = set(), set()
                for key,_ in held + [[data["funds"]["SPY"],"SPY"]]:
                    for j,day in enumerate(q["days"]):
                        if q["tape"][key][j] is None:
                            gaps.add((key,day))
                            if 0 < j < len(q["days"])-1:
                                self.interior.add((key,day))
                if index+1 < len(data["quarters"]):
                    for key,_ in held:
                        if q["tape"][key][-1] is None:
                            boundary.add((key,data["quarters"][index+1]["days"][0]))
                periods.append((gaps,boundary))
            for first in range(len(periods)):
                missing=set()
                for last,(gaps,boundary) in enumerate(periods[first:],first):
                    missing.update(gaps)
                    window=(rule,first,last)
                    self.missing[window]=frozenset(missing)
                    if not missing:
                        self.ready.add(window)
                    for cell in missing:
                        self.dependencies[cell].add(window)
                    missing.update(boundary)
            require(sum(w[0]==rule for w in self.ready)==group["ready"])

    def update(self, release, approved):
        """Replace the reviewed set, including revocations. Never modify the source."""
        approved=set(approved)
        require(self.release==release and approved<=self.interior)
        changed=approved ^ self.active
        affected=set().union(*(self.dependencies[key] for key in changed))
        for window in affected:
            if self.missing[window]<=approved:
                self.ready.add(window)
            else:
                self.ready.discard(window)
        self.active=approved
        return len(affected)

    def remaining(self):
        """Each blocked comparison belongs to one exact set of outstanding cells."""
        from collections import Counter
        groups = Counter(cells-self.active for cells in self.missing.values())
        ready = groups.pop(frozenset(),0)
        require(ready == len(self.ready))
        ranked = sorted(groups.items(),key=lambda pair:(-pair[1],sorted(pair[0])))
        return dict(ready=ready, blocked=sum(groups.values()),
                    singles=sum(n for cells,n in ranked if len(cells)==1),
                    pairs=sum(n for cells,n in ranked if len(cells)==2),
                    rows=[dict(cells=sorted(cells),windows=n,interior=cells<=self.interior)
                          for cells,n in ranked if len(cells)<=2])
