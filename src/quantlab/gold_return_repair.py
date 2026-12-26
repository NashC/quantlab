"""Isolated interior return reconstruction. No synthetic prices or trade permission."""
from quantlab.gold_lab import checked
from quantlab.historian import require

ACTIONS = {"SW":"f88d7f7d77c294ddcad1620c30c9afd7bfc8fa9547a002e6063a50191571858a",
           "LSE":"c78ac358a7d306aa107c4bc4cde18d390206bda08cdebf7c001588c805725862"}


def reconstruct(db, days):
    require(days and days[-1] <= "2020-12-31" and all(a<b for a,b in zip(days,days[1:])),
            "Invalid discovery calendar")
    db.execute("""create or replace temp table dates as
        select ordinality-1 i, d::date as day from unnest(?) with ordinality t(d,ordinality)""",[days])
    # Require raw and adjusted ratios to agree on BOTH sides, with no action
    # between adjacent strict observations. Reject extreme moves even if ratios agree.
    return db.sql("""with duplicates as (
        select id,i from raw group by id,i having count(*)>1
    ), candidates as (
        select b.id,b.i,prev.px as prior,b.px,nxt.px as following,nxt.ret,
            lagbar.adj as adj_prior,b.adj,leadbar.adj as adj_next
        from raw b
        join strict_marks prev on prev.id=b.id and prev.i=b.i-1
        join strict_marks nxt on nxt.id=b.id and nxt.i=b.i+1
        join raw lagbar on lagbar.id=b.id and lagbar.i=b.i-1 and lagbar.px=prev.px
        join raw leadbar on leadbar.id=b.id and leadbar.i=b.i+1 and leadbar.px=nxt.px
        join dates d1 on d1.i=b.i-1 join dates d2 on d2.i=b.i+1
        anti join duplicates dup on dup.id=b.id and dup.i between b.i-1 and b.i+1
        anti join actions a on a.id=b.id and (a.ex_date is null or (a.ex_date::date>d1.day and a.ex_date::date<=d2.day))
        anti join strict_marks t on t.id=b.id and t.i=b.i
        where b.status=3 and b.ret is null and b.px>0 and b.volume>0
          and isfinite(b.px*b.volume) and not b.recovered and not b.unmatched
          and lagbar.status=9 and leadbar.status=9 and b.adj>0 and lagbar.adj>0 and leadbar.adj>0
          and d2.day<='2020-12-31'
        qualify count(*) over(partition by b.id,b.i)=1)
        select id,i,px/prior-1 from candidates
        where abs(px/prior-1)<0.20 and abs(following/px-1)<0.20
          and abs(px/prior-adj/adj_prior)<=0.0001
          and abs(following/px-adj_next/adj)<=0.0001
          and abs(following/px-1-ret)<1e-10 order by id,i""").fetchall()


def repair(db, root, history, market, scope):
    folder = history/("breadth-v22" if market=="SW" else "breadth-v23")/market
    checked(folder/"all_actions.parquet", ACTIONS[market])
    checked(root/(market+".parquet"),scope["sha256"])
    for view, path in [("raw",folder/"bars-*.parquet"),("actions",folder/"all_actions.parquet"),
                       ("strict_marks",root/(market+".parquet"))]:
        db.read_parquet(str(path),union_by_name=True).create_view(view,replace=True)
    rows = reconstruct(db,scope["days"])
    result = {(k,i):r for k,i,r in rows}
    require(len(result)==len(rows),"Duplicate reconstructed price")
    return result
