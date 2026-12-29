"""Recheck frozen US 252-session windows and prioritize evidence, without upgrading grades."""
from datetime import date

import numpy as np
import pandas as pd

from quantlab.calendar import xnys


def grade(clean, traded, exact, liquid, identity, peer):
    usable = clean & traded & identity
    return np.where(usable & exact & liquid & ~peer, "Gold", np.where(usable, "Silver", "Bronze"))


def rebuild(bars, windows, days, *, actions=None, basis=None):
    if bars.duplicated(["id", "i"]).any():
        raise ValueError("Duplicate daily observation")
    ids, j = np.unique(bars.id, return_inverse=True)
    i = bars.i.to_numpy()
    r = np.searchsorted(ids, windows.id)
    k = windows.k.to_numpy()
    if i.min() < 0 or i.max() >= len(days) or k.min() < 252 or k.max() >= len(days):
        raise ValueError("Session outside discovery")
    if not np.array_equal(ids[r], windows.id) or not np.array_equal(days[k], windows["fill"]):
        raise ValueError("Unmatched receipt or fill")
    grid = np.zeros((len(ids), len(days)+1), dtype=np.int32)

    def count(mask, length=252):
        grid.fill(0)
        grid[j, i+1] = mask
        grid.cumsum(axis=1, out=grid)
        return grid[r, k] - grid[r, k-length]

    valid = bars.status.isin([9, 10]) & ~bars.recovered & np.isfinite(bars.ret) & (bars.ret > -1)
    strict = valid & (bars.status == 9) & (bars.px > 0) & (bars.adj > 0) & np.isfinite(bars.px) & np.isfinite(bars.adj)
    if actions is not None:
        from quantlab.gold_rebuild import accepted
        strict = accepted(bars, actions)
        valid = bars.status.isin([9,10,11]) & ~bars.recovered & np.isfinite(bars.ret) & (bars.ret > -1)
    traded = (bars.volume > 0) & (bars.px > 0) & np.isfinite(bars.px * bars.volume)
    if basis is not None:
        from quantlab.volume_basis import traded as raw
        volume = raw(bars, days, basis)
        traded = (volume > 0) & (bars.px > 0) & np.isfinite(bars.px * volume)
    exact = count(strict)
    for key, values in {"clean": count(valid) == 252, "exact": exact == 252,
                        "traded": count(traded, 63) == 63, "liquid": count(traded) == 252}.items():
        if not np.array_equal(values, windows[key]):
            raise ValueError(f"Daily reconstruction differs for {key}")
    # A fill sees only bars strictly before its index.
    return bars.loc[~strict, ["id", "i", "status"]].assign(session=days[i[~strict]])


def build(db, root):
    us = root / "breadth-v14"
    start, end = date(2009, 12, 1), date(2020, 12, 31)
    days = xnys(start, end).sessions_in_range(start, end).tz_localize(None)
    w = db.read_parquet(str(us / "ratings.parquet")).df()
    if w.duplicated(["id", "k"]).any() or not np.array_equal(
        grade(w.clean, w.traded, w.exact, w.liquid, w.identity_ok, w.peer), w.grade
    ):
        raise ValueError("Inconsistent US grades")
    db.execute("create table exceptions(id bigint, i int, status int, session date)")
    from quantlab.gold_rebuild import events
    actions = events(db, us/"actions.parquet", days.strftime("%Y-%m-%d").tolist()) if "basis_version" in w else None
    from quantlab.volume_basis import frozen
    basis = frozen() if actions is not None else None
    groups = w.groupby("id").indices
    seen = set()
    for file in sorted(us.glob("bars-*.parquet")):
        bars = db.read_parquet(str(file)).order("id,i").df()
        ids = set(bars.id.unique()) & groups.keys()
        if not ids:
            continue
        if ids & seen:
            raise ValueError("Repeated US receipt")
        seen.update(ids)
        part = w.iloc[np.concatenate([groups[x] for x in ids])]
        bad = rebuild(bars, part, days, actions=actions, basis=basis)
        db.register("bad", bad)
        db.execute("""insert into exceptions select * from bad where id in
            (select id from ratings where grade='Silver' and not exact)""")
    if seen != groups.keys():
        raise ValueError("Missing US receipts")
    db.read_parquet(str(us / "pairs.parquet")).create_view("pairs")
    db.read_parquet(str(us / "cash5.parquet")).create_view("sensitivity")
    db.execute("""
        create table silver as
        select r.id,d.code,d.isin,r.k,r.fill::date as fill,r.asset_class,r.member,r.peer,r.exact,r.liquid,
               s.id is not null as cash5,r.reason
        from ratings r join us_directory d using(id) left join sensitivity s using(id,k) where r.grade='Silver';
        create table peer_review as
        with links as (select left_id as id,right_id as other,k from pairs union all
                       select right_id,left_id,k from pairs)
        select s.id,s.code,s.fill,s.k,s.member,s.exact,p.other,d.code as other_code,
               max(p.k) as last_match_k
        from silver s join links p on s.id=p.id and p.k between s.k-251 and s.k
        join us_directory d on d.id=p.other group by all;
        create table blockers as
        select s.*,e.session,e.status,count(*) over(partition by s.id,s.k) as defects
        from silver s join exceptions e on e.id=s.id and e.i between s.k-252 and s.k-1
        where not s.exact;
        create table queue as
        select b.id,b.code,b.isin,b.asset_class,b.session,b.status,
         count(*) as affected,
         count(*) filter(where defects=1 and not peer and liquid) as single_blocker,
         count(*) filter(where defects=1 and not peer and liquid and member) as member_single,
         count(*) filter(where cash5) as cash5_windows
        from blockers b
        group by all order by member_single desc,single_blocker desc,affected desc,b.id,b.session;
    """)
    if db.sql("""select count(*) from silver s where s.peer <>
                 exists(select 1 from peer_review p where p.id=s.id and p.k=s.k)""").fetchone()[0]:
        raise ValueError("Unreconciled Silver peer flags")
    if db.sql("""select count(*) from silver""").fetchone()[0] != (w.grade == "Silver").sum():
        raise ValueError("Incomplete Silver inventory")
    if db.sql("""select count(*) from silver where not exact and (id,k) not in
                 (select id,k from blockers)""").fetchone()[0]:
        raise ValueError("Missing evidence for Silver blocker")
