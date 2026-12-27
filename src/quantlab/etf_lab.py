"""Local ETF comparisons on qualified matrices, with content-addressed experiment replay."""
import argparse
from time import perf_counter
import webbrowser
import numpy as np

from quantlab import archive_engine, archive_matrix as matrix, archive_publication, archive_strategy
from quantlab import explore_studio, rotation_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


# Reviewed immutable EODHD publication. The manifest hash binds the creator,
# checkpoint, window, every grade and the digest of the binary columns.
FROZEN = "fa150523bdc6497f84100c794f7f7e669f83232b9d0580ac1bbc88cdfd4bdaa7"


EXPANDED = "bf2c3bd9bc6a4d68fbd78e1d2351edbc0c3503f00d3580723f27ed3c73e53744"


ONE_YEAR = "360d863ca2608835c0b0f21e8850f4c9fe652418b543edbb184f55b264ed53ae"
TEN_YEAR = "a510047f0ba9b6513770bee55cd151cac4706b4b74152a0ced9886998425beab"


def _samples():
    return {"frozen": FROZEN, "expanded": EXPANDED, "one_year": ONE_YEAR, "ten_year": TEN_YEAR}


def _frozen(studio, before, key):
    require("bundle" not in studio.source, "Use the local archive for the frozen comparison")
    folder = matrix._folder(studio.root/"archive-matrices")
    require((folder/(key+".json")).is_file(), "Restore the frozen ETF matrix or check live history")
    packet,_ = matrix._load(folder,key)
    catalog = _catalog(packet,key)
    require(not packet["creator"]["dirty"] and matrix._provenance()==before,
            "Restart with a verified ETF snapshot")
    # Keep permission separate from live-source qualification and other APIs.
    studio.etf_frozen = key
    return dict(state="READY", **catalog)


def _catalog(packet, key):
    require(packet["schema"] == 2 and packet.get("policy") == archive_publication.POLICY
            and packet["research_authorized"] is False, "Qualify with the current ETF policy")
    start = packet["days"].index(rotation_dates.entry(packet["window"]))
    funds = [dict(code=r["code"], name=r.get("name") or "", venue=r.get("venue") or "",
                  warnings=r.get("warnings") or [], exposure=r.get("exposure") or "")
             for r in packet["instruments"] if r["grade"]=="C"]
    from quantlab.etf_former import summary
    return dict(eligibility=summary(packet), matrix=key, frozen=key in _samples().values(), funds=funds, dates=packet["days"][start:],
                publication=packet["publication"],window=packet["window"])


def _run(folder, plan, creator, *, frozen=False, loaded=None):
    require(type(plan) is dict and set(plan)-{"risk","trial","portfolio","builder"}=={"name","matrix","symbols","start","end","settings"},
            "Invalid experiment")
    require(len(set(plan)&{"risk","trial","portfolio","builder"})<=1, "Choose one Lab mode")
    name, symbols, spec = plan["name"], plan["symbols"], plan["settings"]
    require(type(name) is str and name==name.strip() and name.isprintable() and 0<len(name)<=80,
            "Name the experiment using 1–80 printable characters")
    require(type(symbols) is list and type(spec) is dict and "allocation" in spec,
            "Choose funds and strategy")
    archive_engine.validate_settings(spec,len(symbols))
    packet, values, volume, *external = loaded or matrix._load(folder,plan["matrix"],symbols,
                                                    with_volume=True,benchmark=spec["benchmark"])
    require(not creator["dirty"] and not packet["creator"]["dirty"] and
            (plan["matrix"] in _samples().values() if frozen else packet["creator"]==creator) and
            packet["window"]=={k:spec[k] for k in ("start_year","end_year")},
            "Check history for these dates again")
    catalog = _catalog(packet, plan["matrix"])
    days = packet["days"]
    archive_engine._validate(days,symbols,values,spec,volume)
    require(type(plan["start"]) is str and type(plan["end"]) is str,
            "Choose start and end sessions")
    with np.errstate(over="raise",under="raise",invalid="raise",divide="raise"):
        def simulate(settings, adjust=None):
            return archive_strategy.simulate(days, symbols, values, settings, volume,
                                             external[0] if external else None,
                                             window=(plan["start"], plan["end"]), adjust=adjust)
        if "builder" in plan:
            from quantlab.etf_builder import run
            result = run(plan,simulate,packet)
        elif "portfolio" in plan:
            from quantlab.etf_portfolios import run
            result = run(plan,simulate)
        elif "trial" in plan:
            from quantlab.etf_trials import run
            result = run(plan,packet,values,external[0] if external else None,simulate)
        elif "risk" in plan:
            from quantlab.etf_comparison import compare
            result = compare(plan, packet, values, simulate)
        else:
            result = simulate(spec)
    receipt = dict(schema=1, creator=creator, plan=plan, result=result, research_authorized=False)
    if frozen:
        receipt.update(schema=2, qualification_commit=packet["creator"]["commit"])
    return receipt,catalog


def _batch(folder, cache, plan, creator, frozen, loaded):
    """Keep all configurations, in design order. Reuse the original plan where possible."""
    from quantlab.etf_grid import CASES, summarize
    rows = []
    for width, frequency in CASES:
        settings = dict(plan["settings"],lookback=width,frequency=frequency)
        suffix = f" · {width} {frequency}"
        name = plan["name"] if settings==plan["settings"] else plan["name"][:80-len(suffix)]+suffix
        variant = dict(plan,name=name,settings=settings)
        row = dict(lookback=width,frequency=frequency)
        require(matrix._provenance()==creator,"Code changed before batch case")
        try:
            receipt,_ = _run(cache,variant,creator,frozen=frozen,loaded=loaded)
            require(len(json_bytes(receipt))<=64<<20,"Experiment exceeds replay size limit")
        except (ValueError,ArithmeticError) as error:
            row["error"] = str(error)
        else:
            require(matrix._provenance()==creator,"Code changed during batch")
            accounts = receipt["result"]["accounts"]
            row.update(id=matrix._put(folder,receipt),account=accounts["strategy"],baseline=accounts["reset"])
        rows.append(row)
    return dict(rows=rows,summary=summarize(rows),retrospective=True,research_authorized=False)


def endpoint_report(path, *, allow_resolved=False):
    from hashlib import sha256
    import json
    raw = path.read_bytes()
    allowed = {"30ae7a4e1f68617e2e73b58108b5def810845268ce850bd3ba34575fffba4d4c"}
    if allow_resolved:
        allowed.add("69d0a741b943600b50dacf9ae04da1eb8f3b5f0d3c0bd89e536fe9e92c46350a")
    require(sha256(raw).hexdigest() in allowed,
            "Changed endpoint report. Restore the verified file.")
    return json.loads(raw)


def dispatch(studio, request):
    action = request.get("action")
    if action == "endpoint_grid":
        require(set(request)=={"action"} and getattr(studio,"endpoint_grid",None) is not None,
                "Open the Lab with a verified endpoint report")
        return studio.endpoint_grid
    if action in ("gold_intervals","gold_inventory","gold_catalog","gold_replay","gold_expanded","gold_coverage","gold_save","gold_saved","gold_template"):
        from quantlab.gold_lab import dispatch as gold_dispatch
        return gold_dispatch(studio, request)
    if action in ("qualify","status"):
        response = matrix.dispatch(studio,request)
        if response["state"]=="CHECKING":
            return response
        key = response["matrix"]
        packet = matrix._get(matrix._folder(studio.root/"archive-matrices"),key)
        return dict(state="READY",**_catalog(packet,key))
    folder = matrix._folder(studio.root/"etf-experiments",create=True)
    if action=="list":
        require(set(request)=={"action"}, "Unexpected library parameters")
        items = []
        for path in sorted(folder.glob("*.json"),key=lambda p:p.lstat().st_mtime_ns,reverse=True):
            try:
                saved = matrix._get(folder,path.stem)
                plan = saved["plan"]
                items.append(dict(id=path.stem,name=plan["name"],start=plan["start"],
                                  end=plan["end"],count=len(plan["symbols"])))
            except (KeyError,OSError,ValueError,TypeError):
                items.append(dict(id=path.stem,error=True))
        return dict(items=items)
    before = matrix._provenance()
    require(before==studio.startup_provenance and not before["dirty"], "Restart from a clean checkout")
    if type(action) is str and action in _samples():
        require(set(request)=={"action"}, "Frozen history has no overrides")
        return _frozen(studio,before,_samples()[action])
    opened = getattr(studio, "etf_frozen", None)
    if action == "inspect":
        from quantlab.studio_local_history import Reader
        key = request.get("matrix")
        require("bundle" not in studio.source and type(key) is str
                and ((key == opened and key in _samples().values()) or key in studio.archive_keys),
                "Open a qualified ETF panel first")
        packet = matrix._get(matrix._folder(studio.root/"archive-matrices"), key)
        _catalog(packet, key)
        if not hasattr(studio, "history_reader"):
            studio.history_reader = Reader()
        return studio.history_reader.inspect(packet, request)
    if action in ("batch","attribution","forward_grid","combinations","impact"):
        require(set(request)=={"action","id"} and type(request["id"]) is str, "Expected saved experiment")
        saved = matrix._get(folder,request["id"])
        plan = saved["plan"]
        frozen = saved["schema"]==2
        if action in ("forward_grid","combinations","impact"):
            require(plan["end"]<="2020-12-31","Discovery ends on 2020-12-31")
        cache = matrix._folder(studio.root/"archive-matrices")
        started = perf_counter()
        loaded = matrix._load(cache,plan["matrix"],plan["symbols"],with_volume=True,
                              benchmark=plan["settings"]["benchmark"])
        for column in loaded[1:]:
            if column is not None:
                column.setflags(write=False)
        loaded_at = perf_counter()
        receipt,_ = _run(cache,plan,saved["creator"],frozen=frozen,loaded=loaded)
        require(digest(json_bytes(receipt))==request["id"], "Saved strategy did not replay")
        if action!="batch":
            from quantlab.etf_attribution import attribute
            packet,values,volume,*external = loaded
            benchmark = external[0] if external else None
            if action=="impact":
                from quantlab.etf_impact import inputs
                report = inputs(plan,packet,values,receipt["result"])
            elif action=="combinations":
                from quantlab.etf_combinations import analyze
                report = analyze(plan,packet,values,volume,benchmark,include_paths=True)
                report.update(load_seconds=loaded_at-started,compute_seconds=perf_counter()-loaded_at)
            elif action=="forward_grid":
                from quantlab.etf_forward_grid import analyze
                from quantlab import etf_grid_account, etf_relative_risk
                report = analyze(plan,packet,values,volume,benchmark)
                account = etf_grid_account.run(plan,packet,values,volume,benchmark,report["folds"])
                report.update(summary=etf_relative_risk.compare(account,plan["settings"]["fee_bp"]),
                              switches=account["switches"],switch_fill_fees=account["switch_fill_fees"],
                              switches_log=[r for r in account["rebalances"] if r["switched"]],
                              load_seconds=loaded_at-started,compute_seconds=perf_counter()-loaded_at)
            else:
                report = attribute(plan,packet,values,receipt["result"],benchmark=benchmark)
            require(matrix._provenance()==before,"Code changed during analysis")
            return report
        require((frozen and opened==plan["matrix"] and "bundle" not in studio.source)
                or (not frozen and plan["matrix"] in studio.archive_keys and saved["creator"]==before),
                "Reopen the original market sample before running a batch")
        return _batch(folder,cache,plan,before,frozen,loaded)
    if action=="sensitivity":
        from quantlab.etf_robustness import analyze
        require(set(request)=={"action","id"} and type(request["id"]) is str,"Expected experiment ID")
        saved = matrix._get(folder,request["id"])
        plan = saved["plan"]
        require(plan["settings"]["benchmark"],"Choose a benchmark for regime comparisons")
        def variant(width):
            alternative = dict(plan,settings=dict(plan["settings"],lookback=width))
            receipt,_ = _run(matrix._folder(studio.root/"archive-matrices"),alternative,
                             saved["creator"],frozen=saved["schema"]==2)
            return receipt
        width = plan["settings"]["lookback"]
        original = variant(width)
        require(digest(json_bytes(original))==request["id"],"Original replay mismatch")
        result = original["result"]
        report = analyze(result["days"],result["wealth"]["strategy"],result["wealth"]["benchmark"])
        report["lookbacks"] = {str(n):(result if width==n else variant(n)["result"])["accounts"]["strategy"]
                                for n in (63,126,252)}
        require(matrix._provenance()==before,"Code changed during sensitivity check")
        return report
    if action=="compare_saved":
        keys = request.get("ids")
        require(set(request)=={"action","ids"} and type(keys) is list and 2<=len(keys)<=4 and
                all(type(k) is str for k in keys) and len(set(keys))==len(keys),
                "Choose two to four distinct experiments")
        rows = []
        for key in keys:
            saved = matrix._get(folder,key)
            plan = saved["plan"]
            replay,_ = _run(matrix._folder(studio.root/"archive-matrices"),plan,saved["creator"],
                            frozen=saved["schema"]==2)
            require(digest(json_bytes(replay))==key,"Comparison replay mismatch")
            result = replay["result"]
            last = result["rebalances"][-1]
            allocation = {p["symbol"]:p["weight"] for p in last["positions"] if p["weight"]>0}
            rows.append(dict(allocation=allocation,cash=last["cash"],fill=last["fill"],
                             id=key, name=plan["name"], matrix=plan["matrix"], start=plan["start"],
                             end=plan["end"], count=len(plan["symbols"]), fee=plan["settings"]["fee_bp"],
                             delay=plan["settings"]["delay"], frequency=plan["settings"]["frequency"],
                             benchmark=plan["settings"]["benchmark"], universe=digest(json_bytes(plan["symbols"])),
                             days=result["days"], wealth=result["wealth"]["strategy"],
                             passive={k: result["wealth"][k] for k in ("reset","hold","benchmark")
                                      if k in result["wealth"] and result["days"][-1] <= "2020-12-31"},
                             account=result["accounts"]["strategy"]))
        require(matrix._provenance()==before,"Code changed during comparison")
        differences = [k for k in ("start","end","matrix","universe","fee","delay","frequency","benchmark")
                       if len({r[k] for r in rows})>1]
        return dict(rows=rows,matched=not differences,differences=differences)
    if action=="replay":
        require(set(request)=={"action","id"} and type(request["id"]) is str,"Expected a receipt")
        saved = matrix._get(folder,request["id"])
        plan, creator = saved["plan"], saved["creator"]
        frozen = saved["schema"]==2
    else:
        require(action=="run" and set(request)=={"action","plan"} and type(request["plan"]) is dict
                and type(request["plan"].get("matrix")) is str, "Invalid experiment request")
        plan, creator = request["plan"], before
        frozen = opened == plan["matrix"] and opened in _samples().values()
        require(frozen or plan["matrix"] in studio.archive_keys, "Check history first")
    receipt,catalog = _run(matrix._folder(studio.root/"archive-matrices"),plan,creator,frozen=frozen)
    require(matrix._provenance()==before, "Code changed during simulation")
    raw = json_bytes(receipt)
    require(len(raw)<=64<<20, "Choose a smaller experiment to keep replay available")
    if action=="replay":
        key = request["id"]
        require(digest(raw)==key,"Replay differs from saved experiment")
    else:
        key = matrix._put(folder,receipt)
    if catalog["frozen"] and "bundle" not in studio.source:
        studio.etf_frozen = opened = plan["matrix"]
    return dict(id=key,plan=plan,result=receipt["result"],catalog=catalog,
                can_run=(opened == plan["matrix"] and catalog["frozen"]) or
                        (creator==before and plan["matrix"] in studio.archive_keys))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--gold-research", help="Frozen Strategy Builder input folder, opened read-only")
    parser.add_argument("--silver-folder",help="Frozen market-wide dividend evidence for exploratory comparisons")
    parser.add_argument("--gold-folder", help="Local frozen Gold execution package")
    parser.add_argument("--gold-readiness", help="Optional matching Gold trials CSV")
    parser.add_argument("--gold-expanded", help="Pinned issuer signal trials")
    parser.add_argument("--gold-calendar-trials", help="Pinned market-wide calendar trials")
    parser.add_argument("--gold-recovery", help="Verified PSE calendar replay directory")
    parser.add_argument("--gold-combined", help="Pinned calendar return CSV for reviewed mode")
    parser.add_argument("--gold-reviewed", help="Pinned reviewed gross cash supplement directory")
    parser.add_argument("--gold-deliveries",help="Read published local discovery reports")
    parser.add_argument("--gold-periods",help="Frozen fixed-basket comparison report")
    parser.add_argument("--gold-long",help="Five- and ten-year member comparison report")
    parser.add_argument("--gold-continuous",help="Reviewed continuous scan directory")
    parser.add_argument("--gold-workspace", help="Private recipes and verified dashboard sources")
    parser.add_argument("--endpoint-report",help="Verified, read-only discovery results")
    parser.add_argument("--lab-root",help="Separate private Lab workspace")
    args = parser.parse_args()
    from pathlib import Path
    studio = explore_studio.Studio(Path(args.lab_root) if args.lab_root else explore_studio.DEFAULT_ROOT)
    if args.endpoint_report:
        studio.endpoint_grid = endpoint_report(Path(args.endpoint_report).expanduser(),allow_resolved=True)
    if args.silver_folder:
        from pathlib import Path
        if not args.gold_folder or args.gold_reviewed or args.gold_combined:
            parser.error("--silver-folder requires a strict --gold-folder without scenario overlays")
        studio.silver_folder=Path(args.silver_folder).expanduser().resolve()
    if args.gold_folder:
        from pathlib import Path
        studio.gold_folder = Path(args.gold_folder).expanduser().resolve()
    if args.gold_research:
        if not args.gold_folder:
            parser.error("--gold-research requires --gold-folder")
        studio.gold_research=Path(args.gold_research).expanduser().resolve()
    if args.gold_expanded:
        if not args.gold_folder:
            parser.error("--gold-expanded requires --gold-folder")
        studio.gold_expanded = Path(args.gold_expanded).expanduser().resolve()
    if args.gold_calendar_trials:
        from pathlib import Path
        if not args.gold_folder:
            parser.error("--gold-calendar-trials requires --gold-folder")
        studio.gold_calendar_trials = Path(args.gold_calendar_trials).expanduser().resolve()
    if args.gold_recovery:
        from pathlib import Path
        studio.gold_recovery = Path(args.gold_recovery).expanduser().resolve()
    if args.gold_combined:
        from pathlib import Path
        if not args.gold_reviewed:
            parser.error("--gold-combined requires --gold-reviewed")
        studio.gold_combined = Path(args.gold_combined).expanduser().resolve()
    if args.gold_reviewed:
        from pathlib import Path
        studio.gold_reviewed = Path(args.gold_reviewed).expanduser().resolve()
    if args.gold_readiness:
        from pathlib import Path
        studio.gold_readiness = Path(args.gold_readiness).expanduser().resolve()
    if args.gold_periods:
        from pathlib import Path
        if not args.gold_folder:
            parser.error("Period comparison requires the Gold package")
        studio.gold_periods=Path(args.gold_periods).resolve()
    if args.gold_long:
        if not args.gold_folder:
            parser.error("Long comparisons require the Gold package")
        studio.gold_long=Path(args.gold_long).resolve()
    if args.gold_continuous or args.gold_deliveries:
        if not args.gold_workspace or not args.gold_folder:
            parser.error("Additional reports require a Gold workspace and package")
        if args.gold_continuous:
            studio.gold_continuous=Path(args.gold_continuous).resolve()
        if args.gold_deliveries:
            studio.gold_deliveries=Path(args.gold_deliveries).resolve()
    assets = {}
    if args.gold_workspace:
        from quantlab.gold_workspace import refresh
        if not args.gold_folder or not args.gold_readiness:
            parser.error("Workspace needs a Gold package and readiness scan")
        studio.gold_workspace = Path(args.gold_workspace).expanduser().resolve()
        assets = refresh(studio)
    with explore_studio.server(studio,args.port) as http:
        http.assets.update(assets)
        route = "/etf-lab" + ("#goldPanel" if args.gold_folder else "")
        if args.endpoint_report:
            route = "/etf-lab#endpoints"
        url = http.url + ("/gold-research#etf" if args.gold_research else route)
        print(url,flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
