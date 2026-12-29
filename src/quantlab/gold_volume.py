"""Rejoin missing discovery volumes to original EOD rows and rescore only affected windows."""
import csv
import hashlib
import json
import math
import sqlite3
import zlib
from collections import Counter
from pathlib import Path

import duckdb
from quantlab import volume_basis


def match(row, session, close):
    if row.get("date") != session:
        return None, "date"
    raw = row.get("close")
    if type(raw) not in (int, float) or not math.isfinite(raw) or not math.isfinite(close):
        return None, "close"
    if raw <= 0 or close <= 0 or abs(raw-close) > max(math.ulp(raw), math.ulp(close)):
        return None, "close"
    v = row.get("volume")
    if type(v) not in (int, float) or not math.isfinite(v) or v < 0 or int(v) != v:
        return None, "volume"
    return int(v), "exact" if raw == close else "one_ulp"


def recover(db, archive, prefix, out):
    lost = db.sql("""select b.id,b.i,b.px,c.session,d.ordinal,l.code
        from bars b join cal c using(i) join directory l using(id)
        left join daily d on b.id=d.id and d.session=c.session and b.px=d.close_price
        where unmatched order by b.id,b.i""").fetchall()
    if len(lost) != db.sql("select count(*) from bars where unmatched").fetchone()[0]:
        raise ValueError("Missing or duplicated calendar/directory mapping")
    last = None
    results = Counter()
    seen = set()
    with (out/'volume_evidence.csv').open('x',newline='') as f:
        w = csv.writer(f)
        w.writerow(['id','i','code','session','ordinal','canonical','source','volume','match','sha256'])
        for rid,i,px,session,ordinal,code in lost:
            if (rid,i) in seen or session.isoformat() > '2020-12-31':
                raise ValueError("Unexpected source session")
            seen.add((rid,i))
            if last != rid:
                job,blob,digest = archive.execute(
                    'select job,original_zlib,sha256 from responses where rowid=? and rowid<=?',
                    (rid,prefix)).fetchone()
                raw = zlib.decompress(blob)
                if job != 'eod US '+code or hashlib.sha256(raw).hexdigest()!=digest:
                    raise ValueError(f"Receipt mismatch {rid}")
                data = json.loads(raw)
                counts = Counter(v['date'] for v in data if v['date'] <= '2020-12-31')
                last = rid
            day = session.isoformat()
            row = {}
            if ordinal is None or not 0 <= ordinal < len(data) or counts[day]!=1:
                v,reason = None,'source_key'
            elif data[ordinal]['date'] != day:
                v,reason = None,'date'
            else:
                row = data[ordinal]
                v,reason = match(row,day,px)
            results[reason]+=1
            w.writerow([rid,i,code,day,ordinal,px,row.get('close'),v,reason,digest])
    return dict(results)


def build(root: Path, out: Path, db: Path, prefix: int, history: Path):
    panel = history/'breadth-v14'
    with duckdb.connect(config={'threads':2,'memory_limit':'1GB'}) as con:
        for name, path in [('bars',panel/'bars-*'),('daily',history/'canonical-v3/daily-*'),
                           ('ratings',panel/'ratings')]:
            con.read_parquet(str(path)+'.parquet').create_view(name)
        con.read_csv(str(panel/'directory.csv'),all_varchar=True).create_view('names')
        con.sql('select id::bigint id, code from names').create_view('directory')
        con.read_csv(str(root/'STOCK_VOLUME_DAYS.csv')).create_view('cal')
        archive = sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)
        try:
            stats = recover(con,archive,prefix,out)
        finally:
            archive.close()
        con.read_csv(str(out/'volume_evidence.csv'),all_varchar=True).create_view('evidence')
        volume_basis.register(con)
        con.execute("""create temp table changed as
            with touched as (select distinct r.id,r.k from ratings r join evidence e
                on r.id=e.id::bigint and e.i::int between r.k-252 and r.k-1
                where e.volume::double>0 and r.fill<'2021-01-01' and r.clean and r.identity_ok
                and r.exact and not r.peer and not r.liquid),
            repaired as (select b.id,b.i,b.px,coalesce(b.volume,e.volume::double)/s.divisor vol
                from bars b join cal c using(i) left join split_intervals s on s.id=b.id
                and c.session>=s.since::date and c.session<s.until_day::date
                left join evidence e on b.id=e.id::bigint and b.i=e.i::int
                where b.id in (select id from touched))
            select t.id,t.k,avg(b.px*b.vol) filter(where b.i>=t.k-63) adv,
                max(b.px) filter(where b.i=t.k-1) prior_close
            from touched t join repaired b on b.id=t.id and b.i between t.k-252 and t.k-1
            group by t.id,t.k having count(*)=252 and count(distinct b.i)=252
                and count(*) filter(where b.vol>0 and b.px>0 and isfinite(b.vol*b.px))=252""")
        con.sql("""select r.id,n.code,r.asset_class,r.population,cast(r.fill as date) fill,
                   r.grade prior_grade,r.member,c.adv,c.prior_close from changed c
                   join ratings r using(id,k) join names n on r.id=n.id::bigint
                   order by r.id,r.k""").write_csv(str(out/'volume_signal_delta.csv'),header=True)
        return {**stats, 'matched_rows':stats.get('exact',0)+stats.get('one_ulp',0),
                'positive_rows':con.sql('select count(*) from evidence where volume::double>0').fetchone()[0],
                'eligible_windows':con.sql('select count(*) from changed').fetchone()[0]}
