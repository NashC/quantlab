"""Run against a frozen US breadth-v14 directory. Session k is the fill."""
from pathlib import Path
import sys
import duckdb

def measure(db):
    db.execute("""
    create temp table day as
      select id,i,case when count(*)=1 and min(px)>0 and min(traded_shares)>=0
      and isfinite(min(px*traded_shares)) then min(px*traded_shares) end as dollars
      from bars semi join ratings using(id) where i<(select max(k) from ratings)
      group by id,i;
    create temp table screen as
      with stats as (
        select id,k,count(dollars) as valid_days,
        case when count(dollars)=60 then median(dollars) end as median_usd
        from (select id,k,unnest(range(k-60,k)) as i from ratings)
        left join day using(id,i) group by id,k)
      select *,case when valid_days<60 then 'incomplete'
        when median_usd>=1000000 then 'liquid' else 'below' end as liquidity
      from ratings join stats using(id,k)""")

def run(root, out):
    db=duckdb.connect(config={'threads':2,'memory_limit':'2GB'})
    db.read_parquet(str(root/'ratings.parquet')).create_view('grades')
    db.read_csv(str(root/'directory.csv'),all_varchar=True).create_view('names')
    from quantlab import volume_basis
    import exchange_calendars as xc
    volume_basis.register(db)
    sessions=xc.get_calendar("XNYS",start="2009-12-01",end="2020-12-31").sessions
    db.execute("create temp table dates as select unnest(?::date[]) as session,generate_subscripts(?,1)-1 i",
               [sessions.strftime("%Y-%m-%d").tolist()]*2)
    db.read_parquet(str(root/'bars-*.parquet')).create_view('provider_bars')
    db.execute("""create temp view bars as select b.id,i,px,volume/divisor as traded_shares
        from provider_bars b join dates using(i) left join split_intervals s on b.id=s.id
        and session>=since::date and session<until_day::date""")
    db.execute("""create temp table ratings as
       select g.id,k,fill::date as fill,grade,code,isin,n.population
       from grades g join names n on g.id::varchar=n.id
       where g.asset_class='ETF' and n.currency='USD' and fill between '2011-01-01' and '2020-12-31'""")
    if db.sql("""select count(*),count(distinct (id,k)),countif(grade='Gold'),count(distinct fill)
              from ratings""").fetchone() != (215383,215383,75716,120):
        raise ValueError('Unexpected frozen panel')
    measure(db)
    out.mkdir(exist_ok=True,parents=True)
    db.sql("select * replace(id::varchar as id) from screen order by fill,id").write_parquet(str(out/'screen.parquet'))
    for group in ('year(fill)','fill',"'all'"):
        t=db.sql(f"""select {group} as period,count(*) as quoted,
          countif(liquidity='incomplete') as incomplete,countif(liquidity='below') as below,
          countif(liquidity='liquid') as liquid,countif(grade='Gold') as gold,
          countif(liquidity='liquid' and grade='Gold') as liquid_gold,
          count(distinct id) filter(liquidity='liquid') as liquid_ids,
          count(distinct id) filter(liquidity='liquid' and grade='Gold') as liquid_gold_ids
          from screen group by all order by 1""")
        if group=="'all'":
            print(t.columns,t.fetchone())
        else:
            t.write_csv(str(out/('annual.csv' if group.startswith('year') else 'monthly.csv')),header=True)

if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
