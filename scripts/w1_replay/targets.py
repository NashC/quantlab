import duckdb as d,os,json,csv
from pathlib import Path
db=d.connect(config={"threads":3})
with open("targets.csv","x") as out:
 w=csv.writer(out)
 for m,v in db.read_parquet(os.environ['G']+'/gold.parquet').project('market,vintage').distinct().order('market,vintage').fetchall():
  f=Path('breadth-v'+str(v))/('' if m=='US' else m)
  p=Path(os.environ['H'])/f
  dr={int(r['id']):r for r in csv.DictReader(open('inputs/'+str(f)+'/directory.csv'))}
  for key, in db.sql(f"select distinct id from '{p}/bars-*.parquet' where status in (4,5,13) order by id").fetchall():
   r=dr[key];w.writerow([m,key,r['code'],r['currency']])
