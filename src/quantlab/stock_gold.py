"""US discovery coverage for monthly price signals, separate from formal research grades."""
from quantlab import volume_basis
from pathlib import Path
import sys
import duckdb
import pandas as pd
import numpy as np
from quantlab.stock_panel import calendar
from quantlab.stock_history import DEFAULT_DATABASE


def stage(root,out,market="US",sessions=None):
    days,_=calendar() if sessions is None else sessions
    with duckdb.connect(config={"threads":2,"memory_limit":"1600MB"}) as db:
        db.execute("set preserve_insertion_order=false")
        db.execute(f"attach '{DEFAULT_DATABASE}' as archive (read_only)")
        db.register("cal",pd.DataFrame({"session":days,"i":np.arange(len(days))}))
        for name,path in [("m","master-v1/listings"),("f","canonical-v3/feeds"),
                          ("d","canonical-v3/daily-*"),("a","canonical-v3/actions")]:
            db.read_parquet(str(root/(path+".parquet"))).create_view(name)
        db.execute("""create temp table ids as select f.id,f.code,f.asset_class,m.population,
            m.identity_status,m.reason,m.venue,m.currency,m.isin from f join m on f.market=m.market
            and f.code=m.code and f.id=m.eod_id where f.market=? and f.asset_class in ('ETF','Common Stock')""",[market])
        ids=db.sql("from ids order by id").df()
        if ids.id.duplicated().any():
            raise ValueError("Duplicate directory")
        ids.to_csv(out/"directory.csv",index=False)
        db.sql("""select a.*,i from a join ids using(id) join cal on ex_date=session
               order by id,i""").write_parquet(str(out/"actions.parquet"))
        db.execute("""create temp table daily as select id,i,ordinal,session,close_price px,
            adjusted_close adj,status,recovered,economic ret from d join ids using(id)
            join cal using(session) where session between '2009-12-01' and '2020-12-31'""")
        print(db.sql("select count(*),count(distinct id) from daily").fetchall(),flush=True)
        db.execute("""create temp table quotes as select p.id,p.ordinal,p.session,p.close_price,p.volume
            from archive.prices p join ids using(id) where session between '2009-12-01' and '2020-12-31'""")
        for start in range(0,len(ids),1800):
            lo,hi=ids.id.iloc[start:start+1800].iloc[[0,-1]]
            db.sql(f"""select d.* exclude(ordinal,session),p.volume::double as volume,p.ordinal is null as unmatched
                from daily d left join quotes p on d.id=p.id and d.ordinal=p.ordinal
                and d.session=p.session and d.px=p.close_price and p.id between {lo} and {hi}
                where d.id between {lo} and {hi} order by d.id,d.i""").write_parquet(str(out/f"bars-{start}.parquet"))


def windows(root,out,sessions=None):
    days,fills=calendar() if sessions is None else sessions
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"stocks-v3/bars-*.parquet")).create_view("frozen")
        from quantlab.gold_rebuild import accepted, events
        basis=volume_basis.frozen()
        actions=events(db,out/"actions.parquet",days.strftime("%Y-%m-%d").tolist())
        for number,part in enumerate(sorted(out.glob("bars-*.parquet"))):
            b=db.read_parquet(str(part)).order("id,i").df()
            if b.empty:
                continue
            if sessions is None and b.unmatched.any():
                db.register("lost",b.loc[b.unmatched,["id","i","px"]])
                match=db.sql("select * from lost join frozen using(id,i,px)").df()
                index=pd.MultiIndex.from_frame(b[["id","i"]])
                idx=index.get_indexer(pd.MultiIndex.from_frame(match[["id","i"]]))
                b.loc[idx,"volume"]=match.volume.to_numpy()
            ids,j=np.unique(b.id,return_inverse=True)
            k=b.i.to_numpy()
            if b.duplicated(["id","i"]).any():
                raise ValueError("Repeated bar")
            shape=len(ids),len(days)
            px=np.full(shape,np.nan)
            dv=np.full(shape,np.nan)
            px[j,k]=b.px
            dv[j,k]=b.px*volume_basis.traded(b,days,basis)
            valid=b.status.isin([9,10,11])&~b.recovered&np.isfinite(b.ret)&b.ret.gt(-1)
            strict=accepted(b,actions)
            def counts(mask):
                z=np.zeros(shape,dtype=np.int16)
                z[j,k]=mask
                return np.pad(z.cumsum(axis=1,dtype=np.int16),((0,0),(1,0)))
            good=counts(valid)
            exact=counts(strict)
            trades=counts((dv[j,k]>0)&np.isfinite(dv[j,k]))
            rows=[]
            for i in fills:
                r=np.flatnonzero(np.isfinite(px[:,i-1])&(px[:,i-1]>0))
                if not len(r):
                    continue
                paths=px[r,i-63:i]
                ok=np.isfinite(paths).all(axis=1)&(paths.min(axis=1)>0)&((np.diff(paths)!=0).sum(axis=1)>=9)
                # Fingerprints shortlist peers. Exact paths are checked in peers().
                key=np.zeros(len(r),dtype=np.uint64)
                key[ok]=pd.util.hash_pandas_object(pd.DataFrame(paths[ok]),index=False).to_numpy()
                rows.append(pd.DataFrame(dict(id=ids[r],k=i,px=px[r,i-1],adv=dv[r,i-63:i].mean(axis=1),
                    clean=good[r,i]-good[r,i-252]==252,exact=exact[r,i]-exact[r,i-252]==252,
                    traded=trades[r,i]-trades[r,i-63]==63,liquid=trades[r,i]-trades[r,i-252]==252,
                    fingerprint=key)))
            if rows:
                duckdb.from_df(pd.concat(rows)).write_parquet(str(out/f"window-{number}.parquet"))
            print(number,flush=True)


def peers(out):
    with duckdb.connect(config={"threads":2,"memory_limit":"1600MB"}) as db:
        for table,pattern in [("w","window-*"),("b","bars-*"),("a","actions")]:
            db.read_parquet(str(out/(pattern+".parquet"))).create_view(table)
        db.execute("""create temp table candidates as
            select id,k,fingerprint from w where fingerprint<>0
            qualify count(*) over(partition by k,fingerprint)>1""")
        db.execute("set preserve_insertion_order=false")
        db.execute("create temp table matched (left_id bigint,right_id bigint,k int)")
        for start in range(0,db.sql("select max(k) from w").fetchone()[0]+1,180):
            db.execute(f"""insert into matched with paths as (
            select c.id,c.k,c.fingerprint,list(px order by i) as path from candidates c
            join b on c.id=b.id and b.i between c.k-63 and c.k-1
            where c.k between {start} and {start+179} and b.i between {start-63} and {start+178}
            group by all having count(*)=63 and count(distinct px)>=10)
            select x.id as left_id,y.id as right_id,x.k from paths x join paths y
            on x.k=y.k and x.fingerprint=y.fingerprint and x.id<y.id and x.path=y.path""")
        db.sql("from matched order by k,left_id,right_id").write_parquet(str(out/"pairs.parquet"))
        db.execute("""create temp table cash as select id,i,sum(amount) amount from a group by all
            having sum(events)=1 and bool_and(kind='cash' and amount>0 and not wrong_unit)""")
        diff=db.sql("""with observations as (
            select left_id,right_id,m.k,c.i,c.amount as ca,coalesce(d.amount,0) as cb
            from matched m join cash c on c.id=m.left_id and c.i between m.k-63 and m.k-1
            left join cash d on d.id=m.right_id and d.i=c.i
            union all
            select left_id,right_id,m.k,c.i,0,c.amount
            from matched m join cash c on c.id=m.right_id and c.i between m.k-63 and m.k-1
            anti join cash d on d.id=m.left_id and d.i=c.i)
            select left_id,right_id,i,ca,cb,min(k) first_seen from observations
            group by all order by left_id,right_id,i""").df()
        diff.to_csv(out/"cash.csv",index=False)
        print(len(diff),db.sql("select count(*),count(distinct (left_id,right_id)) from matched").fetchall())


def grade(clean,traded,exact,liquid,identity,peer):
    usable=clean&traded&identity
    return np.where(usable&exact&liquid&~peer,"Gold",np.where(usable,"Silver","Bronze"))


def classify(root,out):
    days,fills=calendar()
    ids=pd.read_csv(out/"directory.csv",keep_default_na=False)
    with duckdb.connect(config={"threads":2}) as db:
        db.register("dir_us",ids)
        db.register("dates",pd.DataFrame({"k":fills,"fill":days[fills]}))
        for name,path in [("w",out/"window-*.parquet"),("pairs",out/"pairs.parquet"),
                          ("m",root/"breadth-v1/membership.parquet")]:
            db.read_parquet(str(path)).create_view(name)
        x=db.sql("""with hits as (select left_id as id,k from pairs union select right_id,k from pairs),
            hist as (select w.*,dates.fill, max(if(h.id is null,null,w.k)) over
                (partition by w.id order by w.k rows unbounded preceding) as seen
                from w join dates using(k) left join hits h using(id,k))
            select h.id,h.k,h.fill,h.clean,h.traded,h.exact,h.liquid,
            coalesce(h.k-h.seen<252,false) as peer, d.asset_class,d.population,
            (d.identity_status in ('directory_only','alias_evidence','issuer_reviewed') or coalesce(m.added,false)) as identity_ok,
            coalesce(m.added,false) as sec_added,m.id is not null as member,
            (h.clean and h.traded and h.px>=5 and h.adv>=5000000 and d.currency='USD'
             and d.venue in ('NYSE','NASDAQ') and d.asset_class='Common Stock'
             and (d.identity_status<>'quarantine' or coalesce(m.added,false))) as rebuilt
            from hist h join dir_us d using(id) left join m on m.id=h.id and m.fill=h.fill""").df()
        if (len(x)!=db.sql("select count(*) from w").fetchone()[0] or
            x.member.sum()!=db.sql("select count(*) from m").fetchone()[0] or
            x.duplicated(["id","k"]).any()):
            raise ValueError("Different historical membership")
        # Old membership used restated volume. Preserve its evidence separately.
        x["prior_member"]=x.member
        x["member"]=x.rebuilt
        x["basis_version"]="as-traded-v1"
        x["grade"]=grade(x.clean,x.traded,x.exact,x.liquid,x.identity_ok,x.peer)
        x["year"]=x["fill"].dt.year
        x["reason"]=np.select([~x.clean,~x.traded,~x.identity_ok,x.peer,~x.exact,~x.liquid],
                              ["return window","trading window","identity","peer","convention or price","older volume"],default="passed")
        db.register("rated",x)
        db.sql("from rated order by id,k").write_parquet(str(out/"ratings.parquet"))
        db.sql("""select year,asset_class,population,member,grade,reason,count(*) as months,
            count(distinct id) as listings,sum(sec_added) as sec_months from rated
            group by all order by all""").df().to_csv(out/"US_SIGNAL_GRADES.csv",index=False)
        print(x.groupby(["asset_class","grade"]).size())
        print(x[x.member].groupby(["grade","reason"]).size())


def diagnose(out):
    ids=pd.read_csv(out/"directory.csv").set_index("id")
    x=pd.read_csv(out/"cash.csv")
    x["both"]=x.ca.gt(0)&x.cb.gt(0)
    x["one"]=~x.both
    x["ratio"]=x.ca.div(x.cb.where(x.both)).where(x.both)
    x["different"]=x.both&x.ca.sub(x.cb).abs().gt(.00001)
    x["same"]=x.both&~x.different
    y=x.groupby(["left_id","right_id"]).agg(shared=("both","sum"),same=("same","sum"),
        one_side=("one","sum"),different=("different","sum"),median_ratio=("ratio","median"),
        low=("ratio","min"),high=("ratio","max")).reset_index()
    y["scale"]=(y.different.ge(3)&y.high.le(y.low*1.02)&
                 (y.median_ratio.lt(.8)|y.median_ratio.gt(1.25)))
    y["mixed"]=y.same.ge(3)&y.one_side.ge(3)
    for field in ["left","right"]:
        y[field]=y[field+"_id"].map(ids.code)
    y.sort_values(["scale","mixed","different","one_side"],ascending=False).to_csv(
        out/"US_CASH_PEERS.csv",index=False)
    print(y[["scale","mixed","one_side","different"]].sum())


def signal_members(db,ratings):
    """Common discovery inputs. Only the tested Cash5 sensitivity admits these Silver rows."""
    rated=db.read_parquet(str(ratings/"ratings.parquet")).filter("member").project("id,k,fill,grade").df()
    test=db.read_parquet(str(ratings/"cash5.parquet")).df().assign(test=True)
    rated=rated.merge(test,on=["id","k"],how="left",validate="one_to_one")
    if rated.test.count()!=len(test) or not rated.loc[rated.test.eq(True),"grade"].eq("Silver").all():
        raise ValueError("Invalid cash eligibility")
    rated["within5"]=rated.grade.eq("Gold")|rated.test.eq(True)
    return rated
