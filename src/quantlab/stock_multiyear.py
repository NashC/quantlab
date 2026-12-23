"""Two-year historical event basket. No continuous index membership inference."""
import argparse
from datetime import date
from decimal import Decimal, localcontext
import json

from quantlab import additions_pilot, explore, pilot_projection, stock_actions, stock_portfolio
from quantlab.codec import json_bytes
from quantlab.historian import require

NAMES = ("ABNB","BLDR","BX","FICO","JBL","PANW","UBER")
CODES = (*NAMES,"SPY")
ZERO = Decimal(0)


def panel():
    from quantlab import stock_long_actions, stock_long_identity, stock_notices
    days = explore.sessions_for(date(2023,12,29),date(2025,12,31))
    notices = [r for d,r in stock_notices.NOTICES.items() if d.startswith("2023-")]
    require(len(notices)==4 and all(r["verified"] for r in notices)
            and sorted(c for r in notices for c in r["added"])==list(NAMES),"Changed basket")
    with pilot_projection.open_panel(CODES) as db:
        require(not db.execute("SELECT 1 FROM rejects LIMIT 1").fetchone(),"Unassigned rows")
        identities = stock_long_identity.verify(db,CODES,days)
        require(set(identities)==set(CODES),"Incomplete identity coverage")
        events = stock_long_actions.extract(db,CODES,days)
        receipts = dict(db.execute("SELECT job,sha256 FROM receipts ORDER BY job").fetchall())
        prices, adjusted, dollars = {}, {}, {}
        for code in CODES:
            captures = db.execute("""SELECT source_rows,intake_state,issues FROM receipts
                WHERE job=?""",["eod US "+code]).fetchall()
            require(len(captures)==1,"Missing price delivery")
            n,state,flags = captures[0]
            require((state=="STORED" and json.loads(flags)=={}) or
                    (state=="REVIEW" and additions_pilot._outside_volume_flags(db,code,days,json.loads(flags))),
                    "Unreviewed intake for "+code)
            rows=db.execute("""WITH source AS (SELECT *,count(*) OVER () n FROM prices JOIN receipts USING(id)
                WHERE job=?) SELECT session::VARCHAR,close_price,adjusted_close,volume,n,
                low>0 AND open_price BETWEEN low AND high AND close_price BETWEEN low AND high
                AND adjusted_close>0 AND volume>0 FROM source
                WHERE session BETWEEN ? AND ? ORDER BY session""",
                ["eod US "+code,days[0],days[-1]]).fetchall()
            require([r[0] for r in rows]==days and all(r[4]==n and r[5] for r in rows),
                    "Incomplete history for "+code)
            prices[code]=[r[1] for r in rows]
            adjusted[code]=[r[2] for r in rows]
            dollars[code]=[r[1]*r[3] for r in rows]
    return dict(days=days,prices=prices,adjusted=adjusted,dollars=dollars,events=events,
                action_review=stock_long_actions.DIFFERENCES,policy_sources=stock_long_actions.POLICY,
                identities=identities,receipts=receipts,lineage=pilot_projection.LINEAGE)


def histories(data):
    paths = {s:[Decimal(1)] for s in data["prices"]}
    by_day = {day:[] for day in data["days"]}
    for e in data["events"]:
        require(e["kind"] in ("dividend","split") and e["security_id"] in paths
                and e["session"] in by_day,"Unsupported action")
        by_day[e["session"]].append(e)
    for i,day in enumerate(data["days"]):
        stock_actions.apply_actions({},ZERO,by_day[day],day)
        if not i:
            continue
        for s,p in data["prices"].items():
            ratio,cash = Decimal(1),ZERO
            for e in by_day[day]:
                if e["security_id"]==s:
                    if e["kind"]=="split":
                        ratio=Decimal(e["ratio"])
                    else:
                        cash=Decimal(e["cash_per_share"])
            adj=data["adjusted"][s]
            require(p[i-1]>cash and abs(p[i]*ratio/(p[i-1]-cash)-adj[i]/adj[i-1])<=Decimal(".0001"),
                    f"Unexplained adjusted path for {s} on {day}")
            paths[s].append(paths[s][-1]*(p[i]*ratio+cash)/p[i-1])
    return paths,by_day


def account(data,by_day,first,schedule,fee_bp):
    """Apply actions to opening shares, then execute the previous close's orders."""
    days=data["days"]
    holdings,cash,claims = {},Decimal(10000),[]
    marks, fills = [cash],[]
    peak,dd=cash,ZERO
    for i in range(first+1,len(days)):
        day=days[i]
        update=stock_actions.apply_actions(holdings,cash,by_day[day],day,receivables=claims)
        holdings,cash,claims=update["positions"],update["cash"],update["receivables"]
        price={s:p[i] for s,p in data["prices"].items()}
        marked={s:q*price[s] for s,q in holdings.items()}
        target=[] if i==len(days)-1 else schedule.get(i-1)
        if target is not None:
            holdings,cash,orders,fee=stock_portfolio._fill(marked,price,cash,target,Decimal(fee_bp)/10000)
            fills.append(dict(decision=days[i-1],execution=day,target=target,orders=orders,fee=fee))
        mark=cash+sum(q*price[s] for s,q in holdings.items())+sum(c["amount"] for c in claims)
        marks.append(mark)
        peak=max(peak,mark)
        dd=min(dd,mark/peak-1)
    return dict(first_decision=days[first],first_purchase_session=days[first+1],last_session=days[-1],
                marks=marks,fills=fills,ending_nav=marks[-1],ending_cash=cash,receivables=claims,
                net_return=marks[-1]/marks[0]-1,drawdown=dd,fees=sum(f["fee"] for f in fills))


def _window(days, scope, top, lookback):
    if scope is None:
        return NAMES, 0, len(days)
    require(type(scope) is dict and set(scope)=={"symbols","start","end"}, "Invalid stock scope")
    symbols = scope["symbols"]
    require(type(symbols) is list and 1 <= len(symbols) <= len(NAMES)
            and symbols == [s for s in NAMES if s in symbols],
            "Select distinct reviewed stocks in panel order")
    require(top <= len(symbols), "Reduce maximum stocks to the selected basket size")
    require(scope["start"] in days and scope["end"] in days, "Use trading dates within the reviewed panel")
    start, stop = days.index(scope["start"]), days.index(scope["end"])+1
    require(stop-start >= lookback+3, "Allow the lookback plus three sessions for decision, entry and exit")
    return tuple(symbols), start, stop


def compare(data, *, lookback=63, top=3, interval=21, fee_bp=5, minimum=0, scope=None):
    from quantlab.stock_selection import select
    days=data["days"]
    require(all(type(x) is int for x in (lookback,top,interval,fee_bp,minimum))
            and 0<lookback<len(days)-2 and 1<=top<=len(NAMES) and interval>0
            and 0<=fee_bp<=100 and minimum>=0,"Invalid settings")
    require(days==explore.sessions_for(date.fromisoformat(days[0]),date.fromisoformat(days[-1])),
            "Missing trading session")
    for field in ("prices","adjusted","dollars"):
        require(set(data[field])==set(CODES) and all(len(path)==len(days) and
                all(x.is_finite() and x>0 for x in path) for path in data[field].values()),
                "Incomplete panel")
    names, start, stop = _window(days, scope, top, lookback)
    with localcontext() as ctx:
        ctx.prec=80
        # Validate the entire original panel before restricting research choices.
        paths,events=histories(data)
        if scope is not None:
            days=days[start:stop]
            data=dict(data,days=days, **{field:{s:v[start:stop] for s,v in data[field].items()}
                                         for field in ("prices","adjusted","dollars")})
            # Rebase at the chosen close. Starting with no positions means no
            # dividend claims or splits from before the window are inherited.
            paths,events=histories(dict(data,events=[e for e in data["events"]
                                                      if days[0]<e["session"]<=days[-1]]))
        def run(first,rank):
            schedule={}
            for i in range(first,len(days)-2,interval):
                schedule[i]=(select({s:paths[s][i-lookback:i+1] for s in names},
                                   {s:data["dollars"][s][i-lookback:i+1] for s in names},
                                   lookback=lookback,top=top,min_dollar_volume=minimum)
                             if rank else list(names))
            return account(data,events,first,schedule,fee_bp)
        return dict(research_authorized=False,settings=dict(lookback=lookback,top=top,interval=interval,
                    fee_bp=fee_bp,minimum=minimum,**({"scope":scope} if scope else {})),full_equal=run(0,False),
                    full_spy=account(data,events,0,{0:["SPY"]},fee_bp),
                    ranked=run(lookback,True),matched_equal=run(lookback,False),
                    matched_spy=account(data,events,lookback,{lookback:["SPY"]},fee_bp))


def recorded(root, settings, replay=None, *, startup=None):
    """Save a private packet or reproduce it from the exact pinned source."""
    from quantlab import explore_studies, explore_variants
    from quantlab.lineage import _provenance
    revision=_provenance()
    require(not revision["dirty"] and (startup is None or startup==revision),
            "Restart Studio from a clean research revision")
    require((settings is None) != (replay is None), "Choose save or replay")
    folder=explore_variants._folder(root/"stock-multiyear",create=replay is None)
    if replay is not None:
        require(type(replay) is str and explore_variants._HASH.fullmatch(replay),"Invalid receipt")
        saved=explore_studies._get(folder,replay)
        require(saved["revision"]==revision,"Use the saved revision")
        settings=saved["settings"]
    data=panel()
    result=compare(data,**settings)
    require(_provenance()==revision,"Checkout changed during simulation")
    packet=dict(schema=1,revision=revision,inputs=data,settings=settings,result=result)
    key=replay or explore_studies._put(folder,packet)
    require(json_bytes(explore_studies._get(folder,key))==json_bytes(packet),"Different inputs or results")
    return dict(result,receipt=key)


def dispatch(studio, request):
    from quantlab import world_trade_dates as dates
    require(studio.source==dict(database=dates.DEFAULT_DATABASE,quality=dates.DEFAULT_QUALITY)
            and studio.startup_provenance is not None,"Use the default local archive")
    if request.get("action") in ("run", "preview"):
        settings=request.get("settings")
        keys = {"lookback","top","interval","fee_bp","minimum"}
        require(set(request)=={"action","settings"} and type(settings) is dict
                and (set(settings)==keys or (request["action"]=="run" and set(settings)==keys|{"scope"}
                                              and type(settings["scope"]) is dict))
                and all(type(settings[k]) is int for k in keys)
                and 1<=settings["lookback"]<=500 and 1<=settings["top"]<=len(NAMES)
                and 1<=settings["interval"]<=503 and 0<=settings["fee_bp"]<=100
                and 0<=settings["minimum"]<=10**12,"Invalid screen settings")
        if request["action"]=="preview":
            from quantlab.stock_sample_preview import preview
            return preview(studio.root, settings)
        if "scope" in settings:
            from quantlab.stock_archive_screen import sessions
            _window(sessions(),settings["scope"],settings["top"],settings["lookback"])
        result=recorded(studio.root,settings,startup=studio.startup_provenance)
    else:
        require(set(request)=={"action","receipt"} and request["action"]=="replay"
                and type(request["receipt"]) is str,"Expected a saved receipt")
        result=recorded(studio.root,None,request["receipt"],startup=studio.startup_provenance)
    fields=("first_decision","first_purchase_session","last_session","ending_nav","ending_cash",
            "net_return","drawdown","fees","marks")
    return dict(receipt=result["receipt"],settings=result["settings"],research_authorized=False,
                pending={k:sum((c["amount"] for c in result[k]["receivables"]),ZERO)
                         for k in ("ranked","matched_equal","matched_spy")},
                accounts={name:{f:result[name][f] for f in fields}
                          for name in ("ranked","matched_equal","matched_spy")},
                changes=[{k:fill[k] for k in ("decision","execution","target","fee")}
                         for fill in result["ranked"]["fills"]])


def add_settings(parser):
    for name,default in dict(lookback=63,top=3,interval=21,fee_bp=5,minimum=0).items():
        parser.add_argument("--"+name.replace("_","-"),type=int,default=default)
    parser.add_argument("--symbols",nargs="+",choices=NAMES,help="Stocks in the comparison basket")
    parser.add_argument("--start",help="First lookback close (YYYY-MM-DD)")
    parser.add_argument("--end",help="Liquidation close (YYYY-MM-DD)")


def settings_for_panel(args):
    from quantlab.stock_archive_screen import sessions
    args = args.copy()
    symbols,start,end = (args.pop(k,None) for k in ("symbols","start","end"))
    days = sessions()
    if any(v is not None for v in (symbols,start,end)):
        if symbols is None:
            symbols = list(NAMES)
        require(len(set(symbols))==len(symbols) and set(symbols)<=set(NAMES),
                "Use distinct reviewed stock symbols")
        args["scope"] = dict(symbols=[s for s in NAMES if s in symbols],
                             start=days[0] if start is None else start,
                             end=days[-1] if end is None else end)
    require(1<=args["lookback"]<=len(days)-3 and 1<=args["top"]<=len(NAMES)
            and 1<=args["interval"]<=len(days) and 0<=args["fee_bp"]<=100
            and 0<=args["minimum"]<=10**12,"Invalid comparison settings")
    _window(days,args.get("scope"),args["top"],args["lookback"])
    return args


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    add_settings(parser)
    parser.add_argument("--save",action="store_true")
    parser.add_argument("--replay",metavar="RECEIPT")
    args=vars(parser.parse_args())
    save=args.pop("save")
    replay=args.pop("replay")
    require(replay != "" and not (save and replay),"Choose either save or replay")
    if replay:
        import sys
        require(len(sys.argv)==3 and sys.argv[1]=="--replay","Replay uses only the saved settings")
    else:
        args=settings_for_panel(args)
    if save or replay:
        from quantlab import explore_studio
        root=explore_studio.prepare_root(explore_studio.DEFAULT_ROOT)
        result=recorded(root, args if save else None, replay)
    else:
        result=compare(panel(),**args)
    print(json_bytes({k:({f:v[f] for f in ("first_decision","first_purchase_session","last_session","ending_nav","ending_cash","net_return","drawdown","fees")}
                         if isinstance(v,dict) and "marks" in v else v) for k,v in result.items()}).decode())


if __name__=="__main__":
    main()
