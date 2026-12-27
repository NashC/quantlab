"""Translate the frozen Gold ranks and executable closes to local Lab replay inputs."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from math import isfinite
import json
from pathlib import Path

import duckdb

from quantlab.gold_execution import fingerprint
from quantlab.gold_universe import CAL
from quantlab.historian import require

RISK = {"inverse_volatility","risk_parity"}
BROAD = RISK | {"equal","custom"}
METRICS = BROAD | {"reversal_63","reversal_126","reversal_252","momentum_63", "momentum_126", "momentum_252", "volatility_63"}
FIELDS = {"market", "asset", "currency", "start", "end", "rule", "control", "count",
          "frequency", "bp", "members", "unique", "estimate", "symbols"}


@lru_cache(maxsize=64)
def _hash(path, stamp):
    return fingerprint(path)


def checked(path, expected):
    stat = path.stat()
    require(_hash(path, (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)) == expected,
            "Execution inputs changed. Rebuild the Gold package.")


def allocation(p):
    """Positive percentage weights in exactly the requested symbol order."""
    from decimal import Decimal, InvalidOperation
    codes=p["symbols"].upper().replace(","," ").split()
    require(isinstance(p["weights"],str) and len(p["weights"])<=600,
            "Enter target percentages")
    try:
        weights=[Decimal(x) for x in p["weights"].replace(","," ").split()]
    except InvalidOperation as exc:
        raise ValueError("Enter numeric percentages") from exc
    cap=p["cap"]
    require(type(cap) in (int,float) and 0<cap<=100,"Use a position cap above zero and at most 100%")
    require(1<=len(codes)<=50 and len(set(codes))==len(codes)==len(weights),
            "Enter one weight per distinct ticker, up to 50")
    require(all(w.is_finite() and w.as_tuple().exponent>=-6 and 0<w<=Decimal(str(cap))
                for w in weights) and sum(weights)==100,
            "Use positive weights within the cap, totaling 100% with up to six decimal places")
    return dict(zip(codes,[float(w/100) for w in weights],strict=True))


def validate(p, meta):
    require(isinstance(p,dict),"Check Gold settings")
    custom=p.get("rule")=="custom"
    optional={"flexible","international","benchmark_symbols","tier","min_adv","max_vol_pct","weighting"}
    require(set(p)-optional==(FIELDS|{"weights","cap"} if custom else FIELDS) and p["control"]!="custom",
            "Custom weights apply to the strategy only")
    for field,limit in (("min_adv",1e15),("max_vol_pct",10000)):
        if field in p:
            require(type(p[field]) in (int,float) and 0<p[field]<=limit,"Check eligibility limits")
    if "weighting" in p:
        require(isinstance(p["weighting"],str) and p["weighting"] in RISK
                and isinstance(p["rule"],str) and p["rule"] not in BROAD,"Risk weighting requires a ranked strategy")
    if "benchmark_symbols" in p:
        require(p["control"]=="passive" and isinstance(p["benchmark_symbols"],str)
                and len(p["benchmark_symbols"])<=1200,"Choose a fixed benchmark basket")
        codes=p["benchmark_symbols"].upper().replace(","," ").split()
        require(1<=len(codes)<=50 and len(set(codes))==len(codes),
                "Choose 1–50 distinct benchmark tickers")
    m = p["market"]
    require(m in CAL and m in meta["markets"], "Unknown Gold market")
    if "international" in p:
        require(p["international"] is True and p.get("tier")=="silver" and m not in ("US","TO"),
                "Select international Silver dividends")
    if "tier" in p:
        require(p["tier"]=="silver" and (m in ("US","TO","SA") or p.get("international")) and p["unique"] is True
                and p["estimate"] is False, "Silver requires supported evidence, unique lines and strict exits")
    scope = meta["markets"][m]
    require(any([p["asset"], p["currency"]] == row[:2] for row in scope["choices"]),
            "Unavailable asset or currency")
    require(all(isinstance(p[k],str) for k in ("rule","control")), "Invalid strategy name")
    require(p["rule"] in METRICS and (p["control"] in METRICS or (p["control"]=="passive" and "benchmark_symbols" in p)) and p["rule"] != p["control"],
            "Choose two different rules")
    if "flexible" in p:
        require(p["flexible"] is True and p["rule"] not in BROAD and p["control"] not in BROAD
                and p["control"] != "passive" and "weighting" not in p and p["unique"] is True
                and p["estimate"] is False and not p["symbols"],
                "Flexible sizing needs two equal-weight ranked rules, unique lines, strict exits and no ticker list")
    require(p["frequency"] in ("monthly", "quarterly"), "Check schedule")
    require(all(type(p[k]) is int for k in ("start","end","count")) and
            2011 <= p["start"] <= p["end"] <= 2020 and 1 <= p["count"] <= 50,
            "Use discovery years and 1–50 positions")
    require(type(p["bp"]) in (int,float) and 0 <= p["bp"] <= 100, "Check cost per side")
    require(all(type(p[k]) is bool for k in ("members","unique","estimate")), "Invalid filters")
    require(not (p["members"] or p["estimate"]) or (m == "US" and p["asset"] == "Common Stock"),
            "The historical stock screen and estimated cash terms apply to US stocks only")
    require(isinstance(p["symbols"], str) and len(p["symbols"]) <= 1200, "Check basket")
    if custom:
        allocation(p)
    return scope


def schedule(days, p):
    start, end = str(p["start"]), str(p["end"])
    require(all(a < b for a,b in zip(days,days[1:])), "Unordered calendar")
    active = [i for i,d in enumerate(days) if start <= d[:4] <= end]
    require(len(active)>1 and active[0]>0 and days[active[-1]] <= "2020-12-31", "Invalid calendar")
    expected = {f"{year}-{month:02}" for year in range(p["start"],p["end"]+1)
                for month in range(1,13)}
    require({days[i][:7] for i in active} == expected, "Incomplete monthly calendar")
    fills = [i for i in active if days[i][:7] != days[i-1][:7] and
             (p["frequency"]=="monthly" or days[i][5:7] in ("01","04","07","10"))]
    require(len(fills)==(p["end"]-p["start"]+1)*(12 if p["frequency"]=="monthly" else 4)
            and fills[0]==active[0], "Incomplete calendar")
    return fills, active[-1]


class BasketUnavailable(ValueError):
    """A requested ticker has no unique eligible history."""


def targets(db, p, days, fills):
    passive=None
    if p["control"]=="passive":
        bench=dict(p,rule="equal",control="momentum_63",symbols=p["benchmark_symbols"])
        try:
            passive=targets(db,bench,days,fills)["equal"]
        except BasketUnavailable as exc:
            raise BasketUnavailable(f"Fixed benchmark unavailable. {exc}") from exc
        required=set(bench["symbols"].upper().replace(","," ").split())
        for i in fills:
            require(len(passive[i])==len(required) and {c.upper() for _,c,_ in passive[i]}==required,
                    f"Fixed benchmark incomplete on {days[i]}. Every ticker must qualify.")
    codes = sorted(set(p["symbols"].upper().replace(",", " ").split()))
    require(codes or not p["symbols"].strip(), "Enter ticker symbols or leave the basket blank")
    db.execute("""create or replace temp table candidates as select * from gold where market=? and asset_class=?
               and currency=? and cash_flag='' and (not ? or us_member) and (not ? or isin_lines=1)
               and k in (select unnest(?))""",
               [p["market"],p["asset"],p["currency"],p["members"],p["unique"],fills])
    if codes:
        known = dict(db.sql("select upper(code),count(distinct id) from candidates group by all").fetchall())
        missing = [code for code in codes if known.get(code)!=1]
        duplicates=db.sql("""select upper(code) from candidates
            group by k,upper(code) having count(*)>1""").fetchall()
        missing.extend(sorted({code for code, in duplicates if code in codes and code not in missing}))
        if missing:
            raise BasketUnavailable("No eligible history or ambiguous ticker · "+", ".join(missing[:8]))
        db.execute("delete from candidates where upper(code) not in (select unnest(?))", [codes])
    # Apply the same lagged eligibility test to both legs, after identity checks.
    for field,column,op,scale in (("min_adv","adv",">=",1),("max_vol_pct","volatility_63","<=",100)):
        if field in p:
            db.execute(f"delete from candidates where {column} is null or not isfinite({column}) "
                       f"or not ({column} {op} ?)",[p[field]/scale])
    book = {}
    for metric in (p["rule"],p["control"]):
        if metric=="passive":
            book[metric]=passive
            continue
        column = metric.replace("reversal_", "momentum_")
        direction = " asc" if metric.startswith(("reversal_", "volatility_")) else " desc"
        order = "id" if metric in BROAD else column+direction+",id"
        selected = defaultdict(list)
        rows = db.sql(f"""select k,id,code,signal,fill,count(*) over(partition by k) as n
            from candidates qualify row_number() over(partition by k order by {order}) <=
            {'count(*) over(partition by k)' if metric in BROAD else p['count']} order by k,id""")
        for k,key,code,signal,fill,n in rows.fetchall():
            require(str(signal)==days[k-1] and str(fill)==days[k], "Mismatched signal calendar")
            selected[k].append((key,code,n))
        book[metric] = selected
    return book


def resolve(code, key, k, bars, days, last, terms, estimate):
    """No terminal inference from a normal missing quote. Never liquidate early."""
    if last != k-1:
        return None
    event = terms.get(str(key))
    if (not estimate or not event or event["code"]!=code or event["last"]!=days[last]
            or not days[last] <= event["effective"] <= days[k] or last not in bars
            or abs(event["price"]-bars[last][1]) > 1e-6):
        return None
    return dict(day=days[k], code=code, id=key, **{name:event[name] for name in
                ("cash","price","source","effective")})


def leg(selected, metric, p, scope, fills, end, data, terms, weights=None, *, mark_returns=None):
    days = scope["days"]
    orders, values, events = {}, defaultdict(dict), []
    used_marks = []
    def valid(value, floor):
        return type(value) in (int,float) and isfinite(value) and value>floor

    def block(code, k, message, kind="coverage", key=None):
        extra={"used_marks":used_marks} if used_marks and p.get("tier")=="silver" else {}
        return dict(**extra,reason=f"{code} · {days[k]} · {message}", events=events,
                    blocker=dict(code=code, day=days[k], kind=kind, id=key))
    for k, until in zip(fills, fills[1:]+[end], strict=True):
        names = selected[k]
        expected = p["count"]
        if p.get("flexible") and names:
            expected = min(expected, names[0][2])
            require(all(n == names[0][2] for _,_,n in names), "Inconsistent eligible counts")
        if not names or (metric!="passive" and metric not in BROAD and len(names)!=expected):
            return block(metric,k,f"Only {len(names)} eligible. No substitution.")
        ids = {str(key):code for key,code,_ in names}
        require(len(ids)==len(names), "Duplicate receipt")
        orders[days[k]] = dict(signal=days[k-1], eligible=names[0][2], ids=ids)
        if weights is not None:
            orders[days[k]]["weights"] = weights[k]
        current = data(names,k,until) if callable(data) else data
        held = {}
        for key,code,_ in names:
            if k not in current[key] or not valid(current[key][k][1],0):
                return block(code,k,"No strict traded close for entry or rebalance","execution",key)
            # A rebalance must preserve the previous position's return on the fill.
            values[str(key)].setdefault(k-fills[0], 0.0)
            held[key] = code
        for j in range(k+1,until+1):
            settled = []
            for key,code in held.items():
                bars = current[key]
                if j in bars:
                    if not valid(bars[j][1],0) or not valid(bars[j][0],-1):
                        return block(code,j,"Invalid price or return","mark",key)
                    values[str(key)][j-fills[0]] = bars[j][0]
                    continue
                # Supplemental marks only. No entry, rebalance or terminal estimates.
                last = scope["last"].get(str(key))
                # The outgoing holding must also trade when it is sold.
                if (last is not None and j<=last and mark_returns is not None
                        and (key,j) in mark_returns and not p["estimate"]):
                    if p.get("tier")=="silver" and j==end:
                        return block(code,j,"No strict closing price for terminal valuation","execution",key)
                    if j in fills:
                        return block(code,j,"No strict traded close for selling or rebalancing","execution",key)
                    if not valid(mark_returns[key,j],-1):
                        return block(code,j,"Invalid supplemental return","mark",key)
                    used_marks.append((key,code,j))
                    values[str(key)][j-fills[0]] = mark_returns[key,j]
                    continue
                event = resolve(code,key,j,bars,days,last,terms,p["estimate"])
                if event:
                    settled.append(event)
                    continue
                if last is not None and j>last:
                    return block(code,j,"History ended. Unresolved exit or delisting proceeds","exit",key)
                return block(code,j,"Missing strict traded close while held or selling","mark",key)
            for event in settled:
                del held[event["id"]]
                events.append(event)
    return dict(orders=orders, values=values, events=events, **({"used_marks":used_marks} if used_marks else {}))


@lru_cache(maxsize=3)
def _slice(path, digest, first, last, ids):
    """Private immutable bars. Call only after checked(path, digest) on this request."""
    checked(path,digest)
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(path)).create_view("bars")
        return tuple(db.execute("""select id,i,ret,px from bars where i between ? and ?
                               and id in (select unnest(?))""",[first,last,ids]).fetchall())


def _interval(db, tape, digest, needed, first, last):
    data = defaultdict(dict)
    if not needed:
        return data
    # Bound cached rows even for long windows and large equal-weight controls.
    if len(needed)*(last-first+1)<=120000:
        rows=_slice(tape,digest,first,last,tuple(needed))
    else:
        rows=db.execute("""select id,i,ret,px from tape where i between ? and ?
                        and id in (select unnest(?))""",[first,last,needed]).fetchall()
    for key,i,ret,px in rows:
        require(i not in data[key],"Duplicate daily observation")
        data[key][i]=(ret,px)
    return data


def dispatch(studio, request):
    root = Path(getattr(studio,"gold_folder",studio.root/"gold-execution"))
    manifest = root/"execution.json"
    require(manifest.is_file(), "No Gold execution package. Start the Lab with --gold-folder.")
    raw = manifest.read_bytes()
    meta = json.loads(raw)
    require(meta["version"]==1, "Unsupported Gold package")
    snapshot = sha256(raw).hexdigest()
    review = getattr(studio,"gold_reviewed",None)
    combined = getattr(studio,"gold_combined",None)
    require(combined is None or review is not None, "Combined marks require cash review")
    if review is not None:
        from quantlab import gold_reviewed
        snapshot = gold_reviewed.snapshot(snapshot,review)
        if combined is not None:
            from quantlab import gold_combined
            snapshot = gold_combined.snapshot(snapshot, combined)
    if request["action"] in ("gold_save","gold_saved","gold_template"):
        from quantlab.gold_workspace import library
        return library(studio,request,snapshot,meta)
    if request["action"]=="gold_expanded":
        from quantlab.gold_reviewed import PARENT
        require(hasattr(studio,"gold_expanded") and sha256(raw).hexdigest()==PARENT,
                "No matching issuer trials")
        data = studio.gold_expanded.read_bytes()
        require(sha256(data).hexdigest()=="120ca3c03a646194705bd671ff1a7faeb235462c47cf9f6d4d1e910a883dabae",
                "Issuer trial file changed")
        return json.loads(data)
    if request["action"]=="gold_inventory":
        from quantlab.gold_inventory import inventory
        require(request.get("snapshot")==snapshot, "Reload the Gold catalog")
        return inventory(root)
    extra_reports={"global":("global83.json","4ae751711f3e0c16d6fc5125b58b1bacec11cc846d56e77e1890c7fd96d5e158"),
                   "swiss":("evidence83.json","eaa6b647e5b069838b95a94e871999aa19ee9a40df3b8b701c45410086802cd1")}
    market_digest="f9de4dbec6e3454a04c18568858145e8dbb2f6aa5e6eae47828a4c557e378f73"
    interval_digest="6d9da9b829bee0654a44d7351d63c087316b915c3ebf15c01cf6e670705cc954"
    if request["action"]=="gold_intervals":
        from quantlab.gold_silver import inputs, RELEASE
        require(request.get("snapshot")==snapshot and hasattr(studio,"silver_folder")
                and review is None,"Reload the interval catalog")
        require("cohort" not in request or request.get("international") is True,
                "Interval cohort requires international evidence")
        inputs(studio.silver_folder,snapshot)
        if "international" in request:
            from quantlab.gold_silver import international_inputs,WORLD_RELEASE
            from quantlab.market_intervals import COVERAGE,COHORTS
            require(request["international"] is True,"Invalid interval selection")
            international_inputs(studio.silver_folder,snapshot)
            from quantlab.world_blockers import GRID
            checked(root/"gold.parquet",meta["signals"])
            checked(studio.silver_folder/"world74.json",GRID)
            checked(studio.silver_folder/"coverage77.json",COVERAGE)
            if "cohort" in request:
                group=request["cohort"]
                require(isinstance(group,str) and group in extra_reports,"Unknown interval cohort")
                file,digest=extra_reports[group]
                content=(studio.silver_folder/file).read_bytes()
                require(sha256(content).hexdigest()==digest,"Changed interval packet")
                packet=json.loads(content)
                if group=="swiss":
                    checked(studio.silver_folder/"global83.json",extra_reports["global"][1])
                    results=packet["swiss"]
                else:
                    results=[r for item in packet["markets"].values() for r in item["results"]]
                for venue in {r["plan"]["market"] for r in results}:
                    checked(root/f"{venue}.parquet",meta["markets"][venue]["sha256"])
                return dict(results=results,cash=packet.get("cash",[]))
            for venue in COHORTS:
                checked(root/f"{venue}.parquet",meta["markets"][venue]["sha256"])
            content=(studio.silver_folder/"market-intervals.json").read_bytes()
            require(sha256(content).hexdigest()==market_digest,"Changed international interval report")
            packet=json.loads(content)
            require(packet["source"]==COVERAGE and packet["release"]==WORLD_RELEASE
                    and packet["mode"]=="interval-only","Unexpected market interval release")
            return dict(results=[r for item in packet["markets"].values() for r in item["results"]])
        content=(studio.silver_folder/"interval-review.json").read_bytes()
        require(sha256(content).hexdigest()==interval_digest,"Changed interval evidence")
        packet=json.loads(content)
        require(packet["source"]==snapshot and packet["silver"]==RELEASE
                and packet["mode"]=="interval-only","Mismatched interval release")
        return packet
    if request["action"]=="gold_catalog":
        from quantlab.gold_scan import matched
        presets = matched(studio.gold_readiness, snapshot) if hasattr(studio,"gold_readiness") else []
        recovery={"workspace":True} if hasattr(studio,"gold_workspace") else {}
        from quantlab.gold_reviewed import PARENT as inventory_parent
        if sha256(raw).hexdigest()==inventory_parent:
            recovery["inventoryAvailable"]=True
        if hasattr(studio,"gold_continuous"):
            pins={2:"9cea3a04b7118df069c24fd058983b5e490440bebb9a80ebd148270fa0523b7b",
                  3:"92af8035f9aa0184e2791e6dc7dcbe19505e59048f4081e3d03c9b109e2c2e25",
                  5:"ac87c91af3b01f51756032c0294d0cdd23ce3efaf15cfb5e50808ff07085c232"}
            for span,digest in pins.items():
                path=studio.gold_continuous/f"continuous-{span}.csv"
                checked(path,digest)
                presets.extend([*entry,span] for entry in matched(path,snapshot))
            five=studio.gold_continuous/"five.json"
            if five.exists():
                checked(five,"632e2cfbc55300dd4d79cecccfd04a90c3c8c0dd9da78f9796d345a6cb03b1fd")
                trial=json.loads(five.read_bytes())
                require(trial["snapshot"]==snapshot,"Different five-year snapshot")
                recovery["fiveYear"]=trial["rows"]
            equity=studio.gold_continuous/"equity.json"
            if equity.exists():
                checked(equity,"33d095707ed435d72856cb81d7b0fd9067a73d646d3f8c5a56c0b0146cf7b858")
                screen=json.loads(equity.read_bytes())
                require(screen["snapshot"]==snapshot,"Different equity screen snapshot")
                recovery["equity"]=screen["rows"]
        if hasattr(studio,"gold_periods"):
            checked(studio.gold_periods,"79905cdaa89a95814f01f5e3baf844f3b7ff8d35e317efe59aa58e76be89327d")
            periods=json.loads(studio.gold_periods.read_bytes())
            require(periods["snapshot"]==snapshot,"Different fixed basket snapshot")
            recovery["periods"]=periods["rows"]
        if hasattr(studio,"gold_long"):
            checked(studio.gold_long,"a73e79046f556cb60ac0956d7606b6af45d2595a921b1108fa3afa7309c64892")
            report=json.loads(studio.gold_long.read_bytes())
            require(report["snapshot"]==snapshot,"Different long screen snapshot")
            recovery["longScreen"]=report["rows"]
        if hasattr(studio,"gold_expanded"):
            recovery["expandedAvailable"] = True
        if hasattr(studio, "gold_calendar_trials"):
            from quantlab.gold_calendar_trials import catalog
            recovery["calendarTrials"] = catalog(studio.gold_calendar_trials, sha256(raw).hexdigest())
        if hasattr(studio,"gold_recovery"):
            from quantlab.gold_reviewed import PARENT
            require(sha256(raw).hexdigest()==PARENT,"Unexpected recovery parent")
            source=(studio.gold_recovery/"experimental_packets.json").read_bytes()
            require(sha256(source).hexdigest()=="fa82d4803b4f06227111b61bc05cec1cf98415da395b4724c945e2c8ff509378",
                    "Unrecognized calendar replay")
            recovery["pse"],=json.loads(source)
        if hasattr(studio,"silver_folder") and review is None:
            from quantlab.gold_silver import inputs, RELEASE
            try:
                inputs(studio.silver_folder,snapshot)
                recovery["silverRelease"]=RELEASE
                if (studio.silver_folder/"dividend-expansion73.json").is_file():
                    from quantlab.gold_silver import international_inputs,international_counts
                    try:
                        paths,_=international_inputs(studio.silver_folder,snapshot)
                        available=set()
                        for venue in international_counts(paths):
                            tape=root/(venue+".parquet")
                            if tape.is_file():
                                try:
                                    checked(tape,meta["markets"][venue]["sha256"])
                                    available.add(venue)
                                except (ValueError,OSError):
                                    continue
                        recovery["international"]={k:v for k,v in international_counts(paths).items()
                                                   if k in available}
                        grid=studio.silver_folder/"world74.json"
                        if grid.is_file():
                            data=grid.read_bytes()
                            if sha256(data).hexdigest()=="081bc2319e5e9533aef23f8d0f5abd14ab9f4eb154516127f723bf31f233bdaf":
                                from quantlab.world_blockers import dashboard
                                recovery["worldCoverage"]=dashboard(studio.silver_folder)
                                pilot=studio.silver_folder/"market-intervals.json"
                                if (recovery["worldCoverage"] and pilot.is_file()
                                        and {"SW","KO","LSE","XETRA"}<=available):
                                    recovery["marketIntervals"]=fingerprint(pilot)==market_digest
                                if recovery.get("marketIntervals"):
                                    for name,(file,digest) in extra_reports.items():
                                        source=studio.silver_folder/file
                                        if not source.is_file() or fingerprint(source)!=digest:
                                            break
                                        recovery[name+"Intervals"]=True
                                recovery["worldPlans"]=[dict(x["plan"],tier="silver",international=True)
                                    for x in json.loads(data)["rows"] if x["status"]=="added"
                                    and x["plan"]["market"] in available]
                            else:
                                recovery["internationalError"]="International examples changed. Rebuild the coverage report."
                    except (ValueError,OSError):
                        recovery["internationalError"]="International dividend evidence changed."
                intervals=studio.silver_folder/"interval-review.json"
                if intervals.is_file():
                    try:
                        checked(intervals,interval_digest)
                        recovery["intervalAvailable"]=True
                    except (OSError,ValueError):
                        recovery["intervalError"]="Interval evidence changed. Replay disabled."
                if (studio.silver_folder/"chains.json").is_file():
                    from quantlab.gold_silver import BRIDGES, B3_RELEASE
                    try:
                        checked(studio.silver_folder/"chains.json",BRIDGES)
                        recovery["exchangeRelease"]=B3_RELEASE
                    except (ValueError,OSError):
                        recovery["exchangeError"]="Brazilian evidence changed."
            except (ValueError,OSError):
                recovery["silverError"]="Silver evidence is missing or changed. Gold remains available."
        return dict(**recovery,snapshot=snapshot, reviewed=review is not None, combined=combined is not None, presets=presets, markets={m:s["choices"] for m,s in meta["markets"].items()})
    require(request.get("snapshot")==snapshot, "Gold snapshot changed. Reload the Lab.")
    p = request["plan"]
    scope = validate(p,meta)
    silver=p.get("tier")=="silver"
    if silver:
        from quantlab.gold_silver import supplemental, RELEASE
        require(review is None and hasattr(studio,"silver_folder"),
                "Silver unavailable. Open the Lab with its matching dividend evidence.")
        if p.get("international"):
            from quantlab.gold_silver import international,WORLD_RELEASE
            silver_marks,silver_notes=international(studio.silver_folder,snapshot,p["market"],scope["days"])
            release=WORLD_RELEASE
        elif p["market"]=="SA":
            from quantlab.gold_silver import exchange_marks, B3_RELEASE
            require(p["currency"]=="BRL" and (studio.silver_folder/"chains.json").is_file(),
                    "Brazilian exchange evidence unavailable")
            release=B3_RELEASE
        else:
            release=RELEASE
            silver_marks,silver_notes=supplemental(studio.silver_folder,snapshot,p["market"],scope["days"])
    fills,end = schedule(scope["days"],p)
    tape = root/(p["market"]+".parquet")
    checked(root/"gold.parquet",meta["signals"])
    require(tape.is_file(), "Selected market data is unavailable in this local package.")
    checked(tape,scope["sha256"])
    with duckdb.connect(config={"threads":2}) as db:
        db.read_parquet(str(root/"gold.parquet")).create_view("gold")
        db.read_parquet(str(tape)).create_view("tape")
        book = targets(db,p,scope["days"],fills)
        if request["action"] == "gold_coverage":
            requested = set(p["symbols"].upper().replace(",", " ").split())
            counts = dict(db.sql("select k,count(*) from candidates group by k").fetchall())
            present = defaultdict(set)
            if requested:
                for k,code in db.sql("select k,upper(code) from candidates").fetchall():
                    present[k].add(code)
            return dict(snapshot=snapshot, dates=[
                [scope["days"][k], counts.get(k,0), sorted(requested-present[k])]
                for k in fills])
        keys = {key for group in book.values() for rows in group.values() for key,_,_ in rows}
        def interval(names,first,last):
            needed = sorted({key for key,_,_ in names})
            return _interval(db,tape,scope["sha256"],needed,first,last)

        # Avoid allocating years of daily bars for a broad comparison that
        # may stop on an unresolved exit in its first holding interval.
        data = (interval if len(keys)*(end-fills[0]+1)>500000 else
                interval([(key,None,None) for key in keys],fills[0],end))
        from quantlab.gold_weights import risk_orders
        marks = notes = None
        if review is not None:
            marks,notes = gold_reviewed.reviewed(db,review,p["market"],scope["days"])
            if combined is not None:
                gold_combined.extend(db, combined, p["market"], scope, marks, notes)
        if silver:
            if p["market"]=="SA" and not p.get("international"):
                marks,notes=exchange_marks(studio.silver_folder,snapshot,scope["days"],db)
            else:
                marks,notes=silver_marks,silver_notes
        legs = []
        strict = []
        for metric,rows in book.items():
            method = p.get("weighting",metric) if metric==p["rule"] else metric
            weights = risk_orders(db,rows,fills,method) if method in RISK else None
            if metric=="custom":
                targets_by_code=allocation(p)
                weights={}
                for i in fills:
                    selected=rows[i]
                    require(len(selected)==len(targets_by_code) and
                            {code.upper() for _,code,_ in selected}==set(targets_by_code),
                            f"Custom basket incomplete on {scope['days'][i]}. Check signal coverage.")
                    weights[i]={str(key):targets_by_code[code.upper()] for key,code,_ in selected}
            if silver:
                baseline=leg(rows,metric,p,scope,fills,end,data,meta["estimates"],weights)
                strict.append(baseline.get("reason"))
                if "reason" not in baseline:
                    legs.append(dict(baseline,distributions=[]))
                    continue
            result = leg(rows,metric,p,scope,fills,end,data,meta["estimates"],weights,mark_returns=marks)
            if notes is not None:
                result["distributions"] = [dict(notes[key,i],code=code) if silver else notes[key,i] for key,code,i in result.pop("used_marks",[])]
            legs.append(result)
        extra=dict(silverRelease=release,strictReasons=strict) if silver else {}
        return dict(**extra,snapshot=snapshot,days=scope["days"][fills[0]:end+1],legs=legs)
