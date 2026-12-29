"""Run against immutable 565752 archive. Input is market, id, code, currency."""
import csv, hashlib, json, sqlite3, sys, zlib
from datetime import date
db=sqlite3.connect('file:archive/2026-12-13.sqlite?mode=ro&immutable=1',uri=True)
if db.execute('select count(*) from responses').fetchone()!=(565752,):
    raise ValueError('wrong checkpoint')
for market,key,code,unit in csv.reader(sys.stdin):
    if db.execute("select job from responses where rowid=?",(int(key),)).fetchone()!=(f'eod {market} {code}',):
        raise ValueError('listing mismatch')
    events=[]
    for kind in ('div','splits'):
        (sha,n,blob),=db.execute('select sha256,rows,original_zlib from responses where job=?',(f'{kind} {market} {code}',))
        raw=zlib.decompress(blob)
        if hashlib.sha256(raw).hexdigest()!=sha:
            raise ValueError('receipt hash')
        items=json.loads(raw)
        if len(items)!=n:
            raise ValueError('row count')
        for row in items:
            try:
                d=row['date']
                if date.fromisoformat(d).isoformat()!=d:
                    raise ValueError
            except (KeyError,ValueError,TypeError):
                events.append(None)
                continue
            if d<='2020-12-31':
                events.append([d,kind,row.get('unadjustedValue' if kind=='div' else 'split'),row.get('currency')])
    print(json.dumps([market,int(key),unit,events],allow_nan=False))
