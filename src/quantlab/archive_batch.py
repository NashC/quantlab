"""Frozen exploratory archive comparisons. A trial can be resumed by batch ID and index."""
import fcntl
import json
import os
from types import SimpleNamespace

from quantlab import archive_engine, archive_matrix, explore_inputs
from quantlab.codec import json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.explore_variants import _folder
from quantlab.historian import require
from quantlab.lineage import _provenance


def _freeze(studio, folder, plans, creator):
    require(type(plans) is list and 1 <= len(plans) <= 36, "Choose one to 36 trials")
    matrices = _folder(studio.root / "archive-matrices")
    windows, available = {}, {}
    seen = set()
    for plan in plans:
        require(type(plan) is dict and set(plan) == {"matrix", "symbols", "settings"},
                "Expected a matrix, symbol list and strategy settings")
        key, symbols, settings = plan["matrix"], plan["symbols"], plan["settings"]
        require(type(key) is str and key in studio.archive_keys, "Qualify every window first")
        require(type(symbols) is list and 2 <= len(symbols) <= 10000
                and all(type(s) is str for s in symbols) and sorted(set(symbols)) == symbols
                and symbols == plans[0]["symbols"], "Use the same ordered funds for every trial")
        if key not in windows:
            packet = _get(matrices, key)
            if not windows:
                source = packet["source"]
            require(packet["creator"] == creator and packet["research_authorized"] is False
                    and json_bytes(packet["source"]) == json_bytes(source),
                    "Use one archive checkpoint and revision")
            require(set(symbols) <= set(packet["symbols"]), "Use only funds qualified in every window")
            windows[key] = packet["window"]
            available[key] = set(packet["symbols"])
        archive_engine.validate_settings(settings, len(symbols))
        require(not settings.get("benchmark") or settings["benchmark"] in available[key],
                "Benchmark must qualify in every window")
        require(all(settings[k] == v for k, v in windows[key].items()), "Dates differ from qualification")
        identity = json_bytes({"ranking": "momentum", "min_dollar_volume": 0, **settings})
        require(identity not in seen, "Duplicate strategy settings and dates")
        seen.add(identity)
    require(_provenance() == creator, "Checkout changed during freeze")
    batch = _put(folder, dict(schema=1, plans=plans, creator=creator, research_authorized=False))
    return dict(state="FROZEN", batch=batch, total=len(plans), research_authorized=False)


def _step(studio, folder, batch, index, before):
    require(type(batch) is str, "Expected a batch ID")
    frozen = _get(folder, batch)
    require(frozen.get("schema") == 1 and "plans" in frozen, "Expected a frozen batch")
    plans = frozen["plans"]
    require(type(index) is int and 0 <= index < len(plans), "Invalid trial index")
    plan = plans[index]
    path = folder / f"{batch}-{index}.index"
    result = None
    if path.exists() or path.is_symlink():
        key = json.loads(explore_inputs._read(path, 1024))
        require(type(key) is str, "Invalid trial pointer")
        receipt = _get(folder, key)
        require(receipt.get("batch") == batch and receipt.get("index") == index,
                "Mismatched trial receipt")
        if receipt["state"] == "COMPLETE":
            result = archive_matrix.browser(studio, dict(action="replay", sha256=receipt["sha256"]))
    else:
        require(before == frozen["creator"], "Resume unfinished trials on the frozen revision")
        # Grant exactly one frozen matrix to this invocation, even after a server restart.
        isolated = SimpleNamespace(root=studio.root, startup_provenance=before,
                                   archive_keys={plan["matrix"]})
        try:
            result = archive_matrix.browser(isolated, dict(action="run", **plan))
        except (ValueError, ArithmeticError) as exc:
            # Never persist paths or instrument data from exception messages.
            reason = "Trial failed archive validation or simulation."
            if str(exc).startswith("Too few liquid ETFs at "):
                reason = "Too few funds passed the liquidity threshold."
            elif str(exc) == "Risk-adjusted ranking requires positive volatility":
                reason = "Risk-adjusted ranking requires positive volatility."
            receipt = dict(batch=batch, index=index, state="FAILED", sha256=None, error=reason)
        else:
            receipt = dict(batch=batch, index=index, state="COMPLETE",
                           sha256=result["sha256"], error=None)
    if result is not None:
        require(result["sha256"] == receipt["sha256"] and json_bytes(result["plan"]) == json_bytes(plan)
                and result["original_commit"] == frozen["creator"]["commit"],
                "Result differs from the frozen trial")
    require(_provenance() == before, "Checkout changed during trial")
    if not path.exists():
        _replace(path, json_bytes(_put(folder, receipt)))
    return dict(receipt, total=len(plans), settings=plan["settings"], matrix=plan["matrix"],
                universe_size=len(plan["symbols"]), accounts=result["accounts"] if result else [],
                research_authorized=False)


def browser(studio, request):
    before = _provenance()
    require(before == studio.startup_provenance and not before["dirty"], "Use a clean studio revision")
    folder = _folder(studio.root / "archive-batches", create=True)
    if request.get("action") == "freeze":
        require(set(request) == {"action", "plans"}, "Expected complete trial plans")
        return _freeze(studio, folder, request["plans"], before)
    require(request.get("action") == "step" and set(request) == {"action", "batch", "index"},
            "Expected a batch and trial index")
    # Serialize publication across studio processes. The OS releases the lock on interruption.
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _step(studio, folder, request["batch"], request["index"], before)
    finally:
        os.close(fd)
