"""Check frozen US action receipts, including events outside exchange sessions."""
from quantlab.gold_lab import checked
from quantlab.historian import require

FEEDS = "57552133f2c7744b33da1074957c75ec939d95b1c69f3349ab5501d6451a8975"
ACTIONS = "db4a76066cdf4682c1dc95b31e1cdd831f6a97885a3ec91ba99171e34bf91ec3"


def inventory(db, history, days):
    folder=history/"canonical-v3"
    for name,digest in (("feeds",FEEDS),("actions",ACTIONS)):
        path=folder/(name+".parquet")
        checked(path,digest)
        db.read_parquet(str(path)).create_view("us_"+name,replace=True)
    db.read_parquet(str(history/"breadth-v14/actions.parquet")).create_view("mapped",replace=True)
    db.execute("""create or replace temp table us_ids as
        select distinct id,code,asset_class,currency from gold where market='US'""")
    n,unique=db.sql("select count(*),count(distinct id) from us_ids").fetchone()
    counts=db.sql("""select count(*),count(distinct id),count(distinct div_id),count(distinct split_id)
        from us_ids join us_feeds using(id,code,asset_class,currency)
        where market='US' and action_rejects=0 and div_id>0 and split_id>0 and div_id<>split_id
          and regexp_full_match(div_hash,'[0-9a-f]{64}') and regexp_full_match(split_hash,'[0-9a-f]{64}')""").fetchone()
    require(n==unique==7098 and counts==(n,n,n,n),"Missing or ambiguous US receipts")
    db.execute("""create or replace temp table us_events as select a.*
        from us_actions a semi join us_ids using(id)
        where ex_date between '2011-01-01' and '2020-12-31'""")
    require(not db.sql("""select 1 from us_events a join us_feeds using(id)
        where kind not in ('split','cash') or kind is null
           or a.receipt is distinct from if(kind='cash',div_id,split_id) limit 1""").fetchone(),
        "US action reference mismatch")
    db.execute("""create or replace temp table us_days as
        select ordinality-1 i,d::date as ex_date from unnest(?) with ordinality t(d,ordinality)""",[days])
    db.execute("""create or replace temp view old_us as select m.* from mapped m semi join us_ids using(id)
                  where ex_date between '2011-01-01' and '2020-12-31'""")
    db.execute("""create or replace temp view new_us as select a.*,d.i from us_events a
                  join us_days d using(ex_date)""")
    require(not db.sql("""(from old_us except all from new_us)
        union all (from new_us except all from old_us) limit 1""").fetchone(),"Session events changed")
    extra=dict(db.sql("""select kind,count(*) from us_events anti join us_days using(ex_date)
                          group by kind""").fetchall())
    require(extra=={"cash":190,"split":1},"Off-session coverage changed")
    return dict(listings=n,dividend_receipts=n,split_receipts=n,off_session=extra,
                events=db.sql("select count(*) from us_events").fetchone()[0],feeds=FEEDS,actions=ACTIONS)
