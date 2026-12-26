"""Render a local, aggregate-only discovery dashboard from frozen reports."""
import csv
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

import duckdb

from quantlab.gold_lab import checked
from quantlab.gold_reviewed import PARENT

SCAN = "4e64264ae33030309b02360a8bfdaf4d9f51544f2260f4fba7db59d851096fa1"


def coverage(db):
    return db.sql("""
        with per_listing as (
            select market, asset_class, id, count(*) as rows_seen,
                   countif(cash_flag='') as clean,
                   count(distinct date_trunc('month',fill)) filter(where cash_flag='') as months,
                   count(distinct date_trunc('month',fill)) filter(
                       where cash_flag='' and year(fill)>=2016) as recent
            from gold where year(fill) between 2011 and 2020 group by all
        )
        select market, asset_class, count(*), sum(rows_seen), sum(clean),
               countif(recent=60), countif(months=120), countif(clean>0)
        from per_listing group by all order by 1,2
    """).fetchall()


def sector_check(db, days):
    """Check prior marks separately from actual fills, without screening on fills."""
    codes = "SPY XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
    months = {f"{y}-{m:02d}": set() for y in range(2016, 2021) for m in range(1,13)}
    traded = Counter()
    identities = {}
    for ticker_id,code,k,signal,fill,px,prior,price in db.execute("""
        select g.id,g.code,g.k,g.signal,g.fill,g.px,p.px,t.px from gold g
        left join tape p on p.id=g.id and p.i=g.k-1
        left join tape t on t.id=g.id and t.i=g.k
        where market='US' and asset_class='ETF' and currency='USD'
          and cash_flag='' and year(fill) between 2016 and 2020
          and code in (select unnest(?))
    """,[codes]).fetchall():
        month = str(fill)[:7]
        if (identities.setdefault(code,ticker_id)!=ticker_id or not 1<=k<len(days) or str(signal)!=days[k-1] or str(fill)!=days[k] or prior!=px
                or code in months[month]):
            raise ValueError('Sector identity, dates or prior price mismatch')
        months[month].add(code)
        if price and math.isfinite(price) and price>0:
            traded[month]+=1
    return [[month,len(names),traded[month],sorted(set(codes)-names)]
            for month,names in months.items()]


def build(root, trials, verified):
    manifest = root/'execution.json'
    checked(manifest, PARENT)
    checked(trials, SCAN)
    checked(root/'gold.parquet', json.loads(manifest.read_bytes())['signals'])
    with duckdb.connect(config={'threads': 2}) as db:
        db.read_parquet(str(root/'gold.parquet')).create_view('gold')
        rows = coverage(db)
        us = json.loads(manifest.read_bytes())['markets']['US']
        checked(root/'US.parquet',us['sha256'])
        db.read_parquet(str(root/'US.parquet')).create_view('tape')
        sectors = sector_check(db,us['days'])
    with trials.open() as f:
        scan = Counter((r['market'], r['asset'], r['status']) for r in csv.DictReader(f))
    from hashlib import sha256
    current = '70170e8386c5061968ee6fe6b4d49e7c7d084088240ed9b22fa8d873eac54030'
    paths = "1393befefcf4e3455247eae6345cbbff73ee8e60085489547cb629ed9e319bf0"
    guided = "a17bdc90236ee1ec9f80d74aa92629cebecd227805492f5c15216177a3668b4a"
    latest = "1ed946c7608bd4a3e1ed9291b80c6b3b2924d4e10805faf0808c3075b7bae8d4"
    digest = sha256((verified/'summary.json').read_bytes()).hexdigest()
    if digest not in (paths,guided,latest,current,'e206fb5f444601fed2fde171201543fd4f469afbe49b0bf9e2a1b1045613e032'):
        raise ValueError('Unreviewed evidence')
    pilot = None
    if digest in (paths,guided,latest,current):
        path = verified.parent/'issuer_trials.csv'
        checked(path,'c118ade496411e17babdec4c77e549543922a18129b2050fe785f9d708e8ca45' if digest==paths else '1f610fb162023f2d0e2f8b701e2cbb74ffc139b30b35497f07e475abff55ccd6' if digest==guided else '08c09bc9c6d1124d9c6858f6b47aaae748e84f8c96f2c8c728780d7cdf188e25' if digest==latest else '0aa875d7b2cf0819b836e7b959b2c89c323e5d81aa3c2c3a3f45a4e9972bac71')
        with trials.open() as original, path.open() as updated:
            pairs = list(zip(csv.DictReader(original),csv.DictReader(updated),strict=True))
        keys=("market","asset","currency","year","frequency","rule","min_eligible")
        if any(a[k]!=b[k] for a,b in pairs for k in keys):
            raise ValueError("Unmatched trial controls")
        pilot = dict(completed=sum(b['status']=='complete' for a,b in pairs),
                     recovered=sum(a['status']=='mark' and b['status']=='complete' for a,b in pairs),
                     distinct=len({(a['market'],a['id'],a['day']) for a,b in pairs if a['status']=='mark'}))
    summary = json.loads((verified/'summary.json').read_bytes())
    if summary['parent'] != PARENT:
        raise ValueError('Evidence does not match discovery')
    events = []
    for market in ['US','TO','LSE','XETRA']:
        path = verified/f'{market}-events.csv'
        checked(path, summary['outputs'][path.name])
        with path.open() as f:
            data = list(csv.DictReader(f))
        counts = Counter(x['status'] for x in data)
        if counts != summary['markets'][market]['events']:
            raise ValueError('Event totals changed')
        events.append([market,len(data),counts['matched'],counts['needs evidence'],
                       sum(int(x['windows']) for x in data if x['status']=='matched')])
    queue=verified/'issuer-queue.csv'
    checked(queue,summary['outputs'][queue.name])
    with queue.open() as f:
        leads=sorted([[r['market'],r['code'],int(r['events']),int(r['listing_months']),
                       int(r['entry_closes'])] for r in csv.DictReader(f)],key=lambda row:-row[-1])
    gaps=[]
    if digest==paths:
        file=verified.parent/'issuer-continuous-5.csv'
        checked(file,'de44e31ef917fe623fc9ce8730d48d214a286c98f0ada45fa7b7d75330f3b83b')
        with file.open() as f:
            counts=Counter((r["market"],r["code"],r["day"],r["id"]) for r in csv.DictReader(f)
                           if r["status"]=="mark")
        gaps=[[*k[:3],n] for k,n in counts.most_common()]
    return dict(leads=leads,gaps=gaps,rows=rows, pilot=pilot, sectors=sectors, scan=[[*key,n] for key,n in scan.items()], events=events,
                generated=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
                snapshot=PARENT[:12], evidence=summary['evidence'][:12])


if __name__ == '__main__':
    root, trials, verified, output, inventory = map(Path, sys.argv[1:])
    checked(inventory, '9521bd7b3fc8f96107e28bd0cf9463edf169435004174bc50cdf11b5eb95e0c3')
    info = json.loads(inventory.read_bytes())
    if sum(info['jobs'].values()) != info['checkpoint']['responses']:
        raise ValueError('Receipt total mismatch')
    data = json.dumps(dict(build(root,trials,verified), inventory=info)).replace('<',r'\u003c')
    template = Path(__file__).with_suffix('.html').read_text()
    output.write_text(template.replace('/*DATA*/',data))


def research_summary(folder):
    """Report isolated sensitivity and separate basket counts without promotion."""
    for name,digest in (
        ("long.json","a73e79046f556cb60ac0956d7606b6af45d2595a921b1108fa3afa7309c64892"),
        ("gap-review.csv","a91653b381383b92193b0d3c0cfca433771cfd4eca9b7da55eade45bd7d3fdac"),
        ("cash-gap-scenario.csv","ff01eaf522e75a540d54aade8bce574185bb9a9bd6354d5c2c366b52e2f2270b"),
        ("../issuer-continuous-5.csv","de44e31ef917fe623fc9ce8730d48d214a286c98f0ada45fa7b7d75330f3b83b")):
        checked(folder/name,digest)
    with (folder/"gap-review.csv").open() as stream:
        rows=list(csv.DictReader(stream))
    by_status=Counter(r["status"] for r in rows)
    hits=Counter()
    for row in rows:
        hits[row["status"]]+=int(row["paths"])
    with (folder/"../issuer-continuous-5.csv").open() as f, (folder/"cash-gap-scenario.csv").open() as g:
        pairs=list(zip(csv.DictReader(f),csv.DictReader(g),strict=True))
    if any(x[k]!=y[k] for x,y in pairs for k in ("market","asset","currency","year","frequency","rule","min_eligible")):
        raise ValueError("Different gap trial settings")
    long=json.loads((folder/"long.json").read_bytes())["rows"]
    studies=[]
    for years in (5,10):
        attempts=[x for x in long if x["plan"]["end"]-x["plan"]["start"]+1==years]
        complete=[x for x in attempts if not x["reason"]]
        studies.append([years,len(attempts),len(complete),len({x["plan"]["symbols"] for x in complete})])
    return dict(groups=[[k,n,hits[k]] for k,n in by_status.items()],studies=studies,
                additional=sum(x["status"]=="mark" and y["status"]=="complete" for x,y in pairs))
