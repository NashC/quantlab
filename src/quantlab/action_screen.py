"""Diagnostics for canonical action batches. Does not mutate return statuses."""


def reconcile(db,daily,events):
    return db.sql(f"""select e.id,e.ex_date,e.kind,e.amount,e.events,d.status,
        abs(d.vendor-d.economic)*10000 as gap_bp,
        case when e.events<>1 or e.wrong_unit or not coalesce(isfinite(e.amount) and e.amount>0,false) then 'terms'
             when d.id is null then 'no_exact_session'
             when d.recovered or d.status not in (9,10) or d.status is null then 'review'
             when not coalesce(isfinite(d.vendor) and isfinite(d.economic),false) then 'review'
             when d.status=9 and abs(d.vendor-d.economic)<=.0001 then 'matched'
             when d.status=10 and e.kind='cash' and abs(d.vendor-d.economic)<=.0005 then 'cash_within_5bp'
             else 'review' end as disposition
        from {events} e left join {daily} d on d.id=e.id and d.session=e.ex_date
        order by e.id,e.ex_date""")


def batch(db,root):
    files=sorted(str(p) for p in root.glob("daily-*.parquet"))
    if not files:
        db.execute("""create or replace temp view batch_daily as select null::bigint id,
            null::date as session,null::int status,false recovered,null::double economic,
            null::double vendor where false""")
    else:
        db.register("batch_daily",db.read_parquet(files))
    report=reconcile(db,"batch_daily","events")
    report.write_parquet(str(root/"action_screen.parquet"))
    counts=dict(db.read_parquet(str(root/"action_screen.parquet")).aggregate(
        "disposition,count(*)").fetchall())
    if sum(counts.values())!=db.sql("select count(*) from events").fetchone()[0]:
        raise ValueError("Ambiguous event join")
    return counts
