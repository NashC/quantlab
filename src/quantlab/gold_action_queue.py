"""Join dated exceptions to the review queue without clearing execution holds."""
from collections import Counter, defaultdict
import json
from quantlab.gold_quarter_lab import BATCH, checked, require


def triage(folder, windows):
    path = folder/"batch.json"
    checked(path,BATCH)
    batch = json.loads(path.read_bytes())
    require(batch["execution_authorized"] is False)
    groups = defaultdict(set)
    for group in ("dividends","basis","exits","other"):
        for r in batch[group]:
            require(r["day"] <= "2020-12-31")
            groups[r["id"],r["code"],r["day"]].add(group)
    def classify(key):
        labels = groups.get(key,set())
        if not labels:
            return "Unclassified"
        if len(labels)>1:
            return "Multiple reviews"
        return {"dividends":"Cash","basis":"Price basis","exits":"Exit","other":"Other"}[next(iter(labels))]
    counts = Counter(classify(k) for k in groups)
    totals = Counter()
    for x in windows:
        for day,code,key,n in x["isolated"]:
            totals[key,code,day] += n
    queue = [[code,day,key,classify((key,code,day)),n] for (key,code,day),n in totals.most_common()]
    return dict(counts=dict(sorted(counts.items())),queue=queue,total=len(groups))


def isolated(folder, data, days):
    by_key = Counter()
    for group in data["windows"]:
        for day,code,key,n in group["isolated"]:
            by_key[key,code,day] += n
    from quantlab.gold_etf_events import DIGEST, inspect
    path = folder/"etf-events.json"
    rows = {}
    if path.exists():
        checked(path,DIGEST)
        ref=json.loads(path.read_bytes())
        require(ref["snapshot"]==data["snapshot"] and ref["batch"]==data["batch"])
        rows={(r[0],r[1]):r for r in ref["rows"]}
        require(len(rows)==len(ref["rows"]) and set(rows)=={(k,days.index(d)) for k,c,d in by_key})
    queue, evidence=[],[]
    for (k,c,d),n in by_key.most_common():
        record=inspect(rows[k,days.index(d)],c,d) if rows else dict(reason="Unclassified")
        queue.append([c,d,k,record["reason"],n])
        evidence.append(dict(record,key=k,code=c,day=d,windows=n))
    return dict(queue=queue,counts=dict(Counter(r[3] for r in queue)),total=len(queue),evidence=evidence)
