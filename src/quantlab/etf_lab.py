"""Local ETF comparisons on qualified matrices, with content-addressed experiment replay."""
import argparse
import webbrowser
import numpy as np

from quantlab import archive_engine, archive_matrix as matrix, archive_publication, archive_strategy
from quantlab import explore_studio, rotation_dates
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


def _catalog(packet, key):
    require(packet["schema"] == 2 and packet.get("policy") == archive_publication.POLICY
            and packet["research_authorized"] is False, "Qualify with the current ETF policy")
    start = packet["days"].index(rotation_dates.entry(packet["window"]))
    funds = [dict(code=r["code"], name=r.get("name") or "", venue=r.get("venue") or "",
                  warnings=r.get("warnings") or [], exposure=r.get("exposure") or "")
             for r in packet["instruments"] if r["grade"]=="C"]
    return dict(matrix=key, funds=funds, dates=packet["days"][start:],
                publication=packet["publication"],window=packet["window"])


def _run(folder, plan, creator):
    require(type(plan) is dict and set(plan)=={"name","matrix","symbols","start","end","settings"},
            "Invalid experiment")
    name, symbols, spec = plan["name"], plan["symbols"], plan["settings"]
    require(type(name) is str and name==name.strip() and name.isprintable() and 0<len(name)<=80,
            "Name the experiment using 1–80 printable characters")
    require(type(symbols) is list and type(spec) is dict and "allocation" in spec,
            "Choose funds and strategy")
    archive_engine.validate_settings(spec,len(symbols))
    packet, values, volume, *external = matrix._load(folder,plan["matrix"],symbols,
                                                    with_volume=True,benchmark=spec["benchmark"])
    require(packet["creator"]==creator and not creator["dirty"] and
            all(spec[k]==v for k,v in packet["window"].items()), "Check history for these dates again")
    catalog = _catalog(packet, plan["matrix"])
    days = packet["days"]
    archive_engine._validate(days,symbols,values,spec,volume)
    require(type(plan["start"]) is str and type(plan["end"]) is str,
            "Choose start and end sessions")
    with np.errstate(over="raise",under="raise",invalid="raise",divide="raise"):
        result = archive_strategy.simulate(days,symbols,values,spec,volume,
                                          external[0] if external else None,
                                          window=(plan["start"],plan["end"]))
    return dict(schema=1, creator=creator, plan=plan, result=result, research_authorized=False),catalog


def dispatch(studio, request):
    action = request.get("action")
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
    if action=="replay":
        require(set(request)=={"action","id"} and type(request["id"]) is str,"Expected a receipt")
        saved = matrix._get(folder,request["id"])
        plan, creator = saved["plan"], saved["creator"]
    else:
        require(action=="run" and set(request)=={"action","plan"} and type(request["plan"]) is dict
                and request["plan"].get("matrix") in studio.archive_keys, "Check history first")
        plan, creator = request["plan"], before
    receipt,catalog = _run(matrix._folder(studio.root/"archive-matrices"),plan,creator)
    require(matrix._provenance()==before, "Code changed during simulation")
    raw = json_bytes(receipt)
    require(len(raw)<=64<<20, "Choose a smaller experiment to keep replay available")
    if action=="replay":
        key = request["id"]
        require(digest(raw)==key,"Replay differs from saved experiment")
    else:
        key = matrix._put(folder,receipt)
    return dict(id=key,plan=plan,result=receipt["result"],catalog=catalog,
                can_run=creator==before and plan["matrix"] in studio.archive_keys)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--no-browser",action="store_true")
    args = parser.parse_args()
    with explore_studio.server(explore_studio.Studio(explore_studio.DEFAULT_ROOT),args.port) as http:
        url = http.url+"/etf-lab"
        print(url,flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
