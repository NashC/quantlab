"""Private, content-addressed columns of reconstructed close-to-close returns."""
from concurrent.futures import Future
import hashlib
from threading import Thread
from uuid import uuid4
import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
import sys

import numpy as np

from quantlab import explore_inputs, rotation_dates
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.explore_variants import _folder, _HASH
from quantlab.historian import require
from quantlab.lineage import _provenance
from quantlab.records import _sync


@contextmanager
def _snapshot(source):
    """Keep long scans off the scheduled Mac writer's file."""
    if sys.platform != "darwin" or "database" not in source:
        yield source
        return
    import ctypes
    import duckdb
    from quantlab import world_clean_dataset as clean
    db = source["database"]
    with TemporaryDirectory(prefix="archive-view-",dir=db.parent) as tmp:
        copy = Path(tmp)/"snapshot.duckdb"
        quality = Path(tmp)/"quality.json.gz"
        with duckdb.connect(str(db),read_only=True,config=clean.CONFIG):
            require(not Path(str(db)+".wal").exists(), "Wait for the archive writer to finish")
            # No full-copy fallback. Avoid silently consuming the recovery reserve.
            clone = ctypes.CDLL(None,use_errno=True).clonefile
            require(clone(os.fsencode(db),os.fsencode(copy),0)==0,
                    "Cannot clone the archive on this volume. Use a verified pin.")
            original = source["quality"]
            require(not original.is_symlink() and original.is_file()
                    and not original.stat().st_mode & 0o077, "Use a private quality snapshot")
            with os.fdopen(os.open(quality,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as out:
                out.write(original.read_bytes())
        yield dict(database=copy,quality=quality)


def _identity(source):
    # Validate current inputs even for cache hits. Never use the database path as identity.
    if "bundle" in source:
        data, info = explore_inputs.read_bundle(source["bundle"],source.get("handoff_sha256"))
        return dict(checkpoint=data["checkpoint"], pin=info["bundle_sha256"])
    from quantlab.explore_studio import catalog
    try:
        checkpoint, _ = catalog(**source)
    except ValueError as exc:
        raise ValueError("Archive and quality evidence could not be verified together. "
                         "Retry after maintenance or open a verified pin.") from exc
    return dict(checkpoint=checkpoint, pin=None)


def _ready(items):
    codes = [item["code"] for item in items]
    require(len(set(codes)) == len(codes), "Repeated archive address")
    require(all(item["state"] in ("READY","BLOCKED") and
                (item["state"]=="READY") == (not item.get("reasons")) for item in items),
            "Conflicting qualification evidence")
    return sorted(item["code"] for item in items if item["state"] == "READY")


def _column(rows, days):
    require([r["date"] for r in rows] == days and rows[0]["total_return"] is None,
            "Calendar or anchor mismatch")
    values = np.array([r["total_return"] for r in rows[1:]],dtype="<f8")
    levels = np.array([r["total_index"] for r in rows],dtype="<f8")
    require(np.isfinite(values).all() and (values > -1).all() and np.isfinite(levels).all()
            and levels[0] == 1 and (levels > 0).all()
            and np.allclose(levels[1:]/levels[:-1],1+values,rtol=1e-12,atol=0),
            "Return column does not reconcile to reconstructed levels")
    volume = np.array([r.get("dollar_volume") for r in rows[1:]],dtype="<f8")
    require(np.isfinite(volume).all() and (volume > 0).all(), "Invalid dollar volume")
    return values.tobytes() + volume.tobytes()


def _load(folder, key, selected=None, *, with_volume=False, benchmark=""):
    packet = _get(folder,key)
    days, codes = packet["days"], packet["symbols"]
    require(packet["schema"] in (1,2) and days == rotation_dates.sessions(packet["window"])
            and codes == _ready(packet["instruments"]), "Invalid archive manifest")
    if "policy" in packet or "publication" in packet:
        from quantlab.archive_publication import validate
        validate(packet)
    blob = packet["blob"]
    require(_HASH.fullmatch(blob), "Invalid return cache identity")
    if selected is not None:
        require(type(selected) is list and 2 <= len(selected) <= 10000 and
                all(type(s) is str for s in selected) and selected == sorted(set(selected))
                and set(selected) <= set(codes), "Choose distinct qualified funds in ticker order")
    positions = {s:i for i,s in enumerate(selected or [])}
    matrix = np.empty((len(days)-1,len(positions)),dtype=np.float64)
    require(not benchmark or benchmark in codes,"Benchmark must qualify for this window")
    benchmark_returns = None
    path = folder/(blob+".bin")
    width = len(days)-1
    stride = width*8*packet["schema"]
    volume = np.empty_like(matrix) if with_volume and packet["schema"] == 2 else None
    require(not path.is_symlink() and path.is_file() and not path.stat().st_mode & 0o077
            and path.stat().st_size == stride*len(codes), "Missing or truncated return cache")
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for symbol in codes:
            raw = stream.read(stride)
            require(len(raw)==stride, "Short return column")
            checksum.update(raw)
            if symbol == benchmark:
                benchmark_returns = np.frombuffer(raw,dtype="<f8",count=width)
            if symbol in positions:
                column = np.frombuffer(raw,dtype="<f8")
                matrix[:,positions[symbol]] = column[:width]
                if volume is not None:
                    volume[:,positions[symbol]] = column[width:]
        require(not stream.read(1) and checksum.hexdigest()==blob, "Changed return cache")
    if benchmark:
        return packet,matrix,volume,benchmark_returns
    return (packet,matrix,volume) if with_volume else (packet,matrix)


def prepare(folder, source, window, before):
    from quantlab import archive_publication
    from quantlab.archive_qualification import qualify
    from quantlab.archive_review import summary
    days = rotation_dates.sessions(window)
    identity = _identity(source)
    meta = dict(schema=2,source=identity,window=window,days=days,creator=before,policy=archive_publication.POLICY)
    index = folder/(digest(json_bytes(meta))+".index")
    cached = index.exists()
    if cached:
        key = json.loads(explore_inputs._read(index,1024))["matrix"]
    else:
        columns = []
        checksum = hashlib.sha256()
        with NamedTemporaryFile(dir=folder) as stream:
            def emit(symbol, rows):
                require(not columns or symbol > columns[-1], "Unordered or duplicate return column")
                raw = _column(rows,days)
                stream.write(raw)
                checksum.update(raw)
                columns.append(symbol)
            result = qualify(source,days,emit)
            require(json_bytes(identity["checkpoint"]) == json_bytes(result["checkpoint"])
                    and result["research_authorized"] is False
                    and identity["pin"] == result.get("bundle_sha256")
                    and columns == _ready(result["instruments"]), "Source or qualification changed")
            stream.flush()
            os.fsync(stream.fileno())
            packet = dict(meta,blob=checksum.hexdigest(),symbols=columns,
                          instruments=result["instruments"],research_authorized=False)
            width = len(days)-1
            values = (np.memmap(stream.name,mode="r",dtype="<f8",shape=(len(columns),2,width))[:,0,:].T
                      if columns else np.empty((width,0)))
            archive_publication.enrich(source, packet, values)
            del values
            dest = folder/(checksum.hexdigest()+".bin")
            try:
                os.link(stream.name,dest)
                _sync(folder)
            except FileExistsError:
                pass
        key = _put(folder,packet)
    packet,_ = _load(folder,key)
    require(json_bytes({k:packet[k] for k in meta})==json_bytes(meta), "Stale matrix reference")
    require(_provenance()==before, "Checkout changed during qualification")
    if not cached:
        _replace(index,json_bytes(dict(matrix=key)))
    return dict(state="READY",matrix=key,cached=cached,instruments=packet["instruments"],
                publication=packet["publication"],
                panel_bytes=(folder/(key+".json")).stat().st_size +
                            (folder/(packet["blob"]+".bin")).stat().st_size,
                window=window,review=summary(packet),research_authorized=False)


def browser(studio,request):
    from quantlab.archive_engine import run
    before = _provenance()
    require(before == studio.startup_provenance and not before["dirty"], "Use a clean studio revision")
    folder = _folder(studio.root/"archive-matrices",create=True)
    action = request.get("action")
    if action == "qualify":
        require(set(request)=={"action","start_year","end_year"}, "Expected a year range")
        window = dict(start_year=request["start_year"],end_year=request["end_year"])
        with _snapshot(studio.source) as source:
            reply = prepare(folder,source,window,before)
        studio.archive_keys.add(reply["matrix"])
        return reply
    runs = _folder(studio.root/"archive-runs",create=True)
    if action == "replay":
        require(set(request)=={"action","sha256"}, "Expected a saved comparison ID")
        saved = _get(runs,request["sha256"])
        plan = saved["plan"]
    else:
        require(action=="run" and set(request)=={"action","matrix","symbols","settings"}
                and request["matrix"] in studio.archive_keys, "Qualify the selection in this server first")
        plan = {k:v for k,v in request.items() if k!="action"}
    require(type(plan["symbols"]) is list, "Expected a frozen list of symbols")
    from quantlab.archive_engine import validate_settings
    settings = plan["settings"]
    validate_settings(settings,len(plan["symbols"]))
    packet,values,volume,*benchmark = _load(folder,plan["matrix"],plan["symbols"],
                                           with_volume=True,benchmark=settings.get("benchmark",""))
    creator = saved["creator"] if action == "replay" else before
    require(packet["creator"] == creator and creator["dirty"] is False and
            all(settings[k]==v for k,v in packet["window"].items()),
            "Use the original revision and dates or qualify again")
    result = run(packet["days"],plan["symbols"],values,settings,dollar_volume=volume,
                 benchmark=benchmark[0] if benchmark else None)
    require(_provenance()==before,"Checkout changed during simulation")
    schema = saved["schema"] if action=="replay" else 2
    require(schema in (1,2), "Unknown archive receipt version")
    # Version 1 did not retain the screening counts. Compare its exact original bytes.
    if schema==1:
        for row in result.get("rebalances",[]):
            row.pop("counts",None)
    receipt = dict(schema=schema,creator=creator,plan=plan,result=result,research_authorized=False)
    if action == "replay":
        key = request["sha256"]
        require(digest(json_bytes(receipt))==key,"Different archived result")
    else:
        key = _put(runs,receipt)
    flagged = {r["code"] for r in packet["instruments"] if r.get("warnings")}
    warning_summary = dict(funds=len(flagged.intersection(plan["symbols"])),
                           benchmark=settings.get("benchmark") in flagged)
    return dict(result,state="COMPLETE",sha256=key,plan=plan,research_authorized=False,
                warning_summary=warning_summary,
                original_commit=creator["commit"], verified_commit=before["commit"])


def _read_universe(folder, key):
    require(type(key) is str,"Expected a universe ID")
    item = _get(folder,key)
    require(type(item) is dict and item.get("schema")=="quantlab-etf-universe-v1"
            and type(item.get("name")) is str and 1<=len(item["name"])<=80
            and item["name"].isprintable() and item["name"].strip()==item["name"]
            and type(item.get("symbols")) is list and 2<=len(item["symbols"])<=10000
            and all(type(s) is str for s in item["symbols"])
            and item["symbols"]==sorted(set(item["symbols"])), "Invalid saved universe")
    return item


def _universes(studio, request):
    """Store immutable selection snapshots separately from strategy receipts."""
    folder = _folder(studio.root/"archive-universes",create=True)
    if request == {"action":"universes"}:
        rows, unavailable = [], 0
        for path in folder.glob("*.json"):
            try:
                item = _read_universe(folder,path.stem)
            except (ValueError, OSError, RecursionError):
                unavailable += 1
                continue
            rows.append(dict(name=item["name"],count=len(item["symbols"]),key=path.stem))
        return dict(items=sorted(rows,key=lambda r:(r["name"].casefold(),r["key"])), unavailable=unavailable)
    if request["action"]=="open_universe":
        require(set(request)=={"action","key"}, "Expected a universe ID")
        return _read_universe(folder,request["key"])
    require(set(request)=={"action","matrix","name","symbols"} and
            request["matrix"] in studio.archive_keys, "Qualify a date range first")
    name, symbols = request["name"], request["symbols"]
    require(type(name) is str and name==name.strip() and 1<=len(name)<=80 and name.isprintable(),
            "Choose a printable name up to 80 characters")
    packet = _get(_folder(studio.root/"archive-matrices"),request["matrix"])
    require(type(symbols) is list and 2<=len(symbols)<=10000 and
            all(type(s) is str for s in symbols) and symbols==sorted(set(symbols)) and
            set(symbols)<=set(packet["symbols"]), "Save only distinct eligible tickers")
    key = _put(folder,dict(schema="quantlab-etf-universe-v1",name=name,symbols=symbols))
    return dict(key=key)


def dispatch(studio, request):
    """One qualification per server. The HTTP handler serializes poll/start requests."""
    action = request.get("action")
    if action in ("save_universe","open_universe","universes"):
        return _universes(studio, request)
    if action in ("freeze","step"):
        from quantlab.archive_batch import browser as batch
        return batch(studio,request)
    job = studio.archive_job
    if action == "qualify":
        require(set(request)=={"action","start_year","end_year"}, "Expected a year range")
        rotation_dates.years(request)
        if job and not job[2].done():
            require(job[1] == request, "Another year range is being checked")
        else:
            future = Future()
            def work():
                try:
                    future.set_result(browser(studio,request))
                except Exception as exc:
                    future.set_exception(exc)
            job = (uuid4().hex,request.copy(),future)
            Thread(target=work,daemon=True).start()
            studio.archive_job = job
    elif action == "status":
        require(set(request)=={"action","job"} and job and request["job"] == job[0],
                "Check history again in this studio session")
    else:
        return browser(studio,request)
    if job[2].done():
        return job[2].result()
    return dict(state="CHECKING",job=job[0])
