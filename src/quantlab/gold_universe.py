"""Versioned retrospective signal membership. Venue calendars follow Worker 3 revision 47c295a."""
import pandas as pd
from quantlab import gold_rebuild, volume_basis
import exchange_calendars as xc

PANELS = {18: "TO XETRA", 22: "AS AU SW", 23: "F LSE MC", 25: "NEO",
          26: "MX HE JSE BK KAR KLSE CO BR MU", 27: "OL KO KQ", 28: "PA SA RO PSE PR"}
CAL = dict(zip("US TO XETRA AS AU SW F LSE MC NEO MX HE JSE BK KAR KLSE CO BR MU OL KO KQ PA SA RO PSE PR".split(),
               "XNYS XTSE XETR XAMS XASX XSWX XFRA XLON XMAD XTSE XMEX XHEL XJSE XBKK XKAR XKLS XCSE XBRU XFRA XOSL XKRX XKRX XPAR BVMF XBSE XPHS XPRA".split(), strict=True))


def read_csv(db, path, name):
    db.read_csv(str(path), all_varchar=True, header=True).create_view(name, replace=True)


def load(db, root, *, allow_missing_isin=False):
    us = root / "breadth-v14"
    db.read_parquet(str(us / "ratings.parquet")).create_view("ratings")
    read_csv(db, us / "directory.csv", "us_directory")
    read_csv(db, root / "breadth-v28/CASH_WINDOW_REVIEW.csv", "cash_review")
    db.execute("""create table signals as select 'US' as market, r.id::bigint as id,d.code,d.isin,
        r.asset_class,r.population,d.currency,r.fill::date as fill,r.member as us_member,14 as vintage
        from ratings r join us_directory d using(id) where grade='Gold'""")
    for vintage, markets in PANELS.items():
        for market in markets.split():
            folder = root / f"breadth-v{vintage}" / market
            read_csv(db, folder / "directory.csv", "directory")
            db.read_parquet(str(folder / "signals.parquet")).create_view("panel", replace=True)
            if ("basis_version" not in db.sql("from panel").columns or
                    db.sql("from panel where basis_version is distinct from 'as-traded-v1' limit 1").fetchone()):
                raise ValueError(f"Rebuild {market} with as-traded shares or use the frozen W1 replay")
            before = db.sql("select count(*) from signals").fetchone()[0]
            db.execute("""insert into signals select ?,p.id,p.code,d.isin,p.asset_class,d.population,
                p.currency,p.fill::date,null,? from panel p join directory d using(id,code,asset_class,currency)
                where p.tier='Gold'""", [market, vintage])
            if db.sql("select count(*) from signals").fetchone()[0] != before + db.sql(
                "select count(*) from panel where tier='Gold'").fetchone()[0]:
                raise ValueError(f"{market} directory mismatch")
    calendars = []
    for market, name in CAL.items():
        sessions = xc.get_calendar(name, start="2009-12-01", end="2020-12-31").sessions.tz_localize(None)
        calendars.append(pd.DataFrame(dict(market=market, fill=sessions, signal=sessions.to_series().shift().values,
                                           k=range(len(sessions)))))
    db.register("sessions", pd.concat(calendars))
    db.execute("""create temp table dated_lines as
        select s.*, c.signal::date as signal,c.k,coalesce(w.finding,'') as cash_flag
        from signals s left join sessions c using(market,fill)
        left join cash_review w using(market,code,isin,fill)""")
    db.execute("create table gold as " + gold_rebuild.scoped("dated_lines", allow_missing_isin))
    if db.sql("""select count(*) from gold where signal is null or signal>=fill or k<252
        or year(fill) not between 2011 and 2020 or code is null or currency is null""").fetchone()[0]:
        raise ValueError("Invalid monthly signal")
    if db.sql("select count(*)-count(distinct (market,id,fill)) from gold").fetchone()[0]:
        raise ValueError("Duplicate listing")
    read_csv(db, root / "breadth-v28/CALENDAR_SCENARIO.csv", "experimental")
    if db.sql("""select count(*) from experimental e semi join gold g
                 on e.isin=g.isin and e.month=strftime(g.fill,'%Y-%m')
                 where not e.existing::boolean""").fetchone()[0]:
        raise ValueError("Unverified calendar candidate overlaps Gold")
    for name, included in (("PARIS_REMOVALS", False), ("FRESH_SIGNALS", True)):
        read_csv(db, root / f"breadth-v28/{name}.csv", "delta")
        if db.sql(f"""select count(*) from delta {'anti' if included else 'semi'} join gold
                      using(market,id,code,isin,fill)""").fetchone()[0]:
            raise ValueError(f"Unreconciled {name}")



def features(db, root):
    """Compute trailing returns on strict local sessions. Missing and invalid days break the chain."""
    db.execute("""create table factors(market varchar,id bigint,k int,px double,adv double,
                momentum_63 double,momentum_126 double,momentum_252 double,volatility_63 double)""")
    basis = volume_basis.frozen()
    for market, vintage in db.sql("select distinct market,vintage from gold order by market").fetchall():
        source = root / f"breadth-v{vintage}"
        if market != "US":
            source /= market
        db.execute("""create or replace temp table scope as
                      select id,k from gold where market=?""", [market])
        days = xc.get_calendar(CAL[market], start="2009-12-01", end="2020-12-31").sessions.strftime("%Y-%m-%d").tolist()
        fills = [r[0] for r in db.sql("select distinct k from scope").fetchall()]
        frame = gold_rebuild.build(db, source, days, fills, basis)
        db.register("measured", frame)
        db.execute("""insert into factors select ?,id,k,px,adv,momentum_63,momentum_126,
                   momentum_252,volatility_63 from measured semi join scope using(id,k)
                   where adv>0 and isfinite(adv)""", [market])
        missing = db.execute("""select count(*) from scope anti join
                 (select * from factors where market=?) using(id,k)""", [market]).fetchone()[0]
        print(market, "missing strict paths", missing, flush=True)
    db.execute("""create table eligible as select * from gold join factors using(market,id,k)""")
