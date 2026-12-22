"""Bounded portfolio grids. Freeze before scoring, then run one trial per request."""
import fcntl
import json
from itertools import product

from quantlab import explore_inputs, explore_studio_rule as rules, rotation_rules
from quantlab.codec import digest, json_bytes
from quantlab.explore_studies import _get, _put, _replace
from quantlab.explore_variants import _folder
from quantlab.historian import now, require
from quantlab.lineage import _provenance


def expand(spec, axes):
    base = rotation_rules.validate(spec)
    require("allocation" in base and "start_year" in base, "Specify sizing and calendar years")
    names = ("top_n", "allocation", "lookback", "frequency")
    if type(axes) is dict and "defense" in axes:
        names += ("defense",)
        require("defense" in base, "Supply the base defense")
    require(type(axes) is dict and set(axes) == set(names), "Invalid grid axes")
    size = 1
    for key in names:
        choices = axes[key]
        require(type(choices) is list and 1 <= len(choices) <= 11
                and all(type(v) is type(base[key]) for v in choices)
                and len(set(choices)) == len(choices), "Invalid or duplicate settings")
        size *= len(choices)
    require(2 <= size <= 144, "Choose between 2 and 144 trials")
    variants = []
    for values in product(*(axes[k] for k in names)):
        s = dict(base, **dict(zip(names, values, strict=True)))
        if s.get("defense") == "volatility":
            s.setdefault("target_pct", 10)
        else:
            s.pop("target_pct", None)
        variants.append(rotation_rules.validate(s))
    return variants


def distinct_rules(variants):
    """Count structurally distinct trading rules without consulting returns."""
    def identity(s):
        size = "equal" if s["top_n"] == 1 else s["allocation"]
        ranked = s["top_n"] < len(s["symbols"])
        defense = s.get("defense","none")
        window = s["lookback"] if ranked or size != "equal" or defense != "none" else None
        return s["top_n"], size, window, s["frequency"], defense, s.get("target_pct")
    return len({identity(s) for s in variants})


def _trial(root, grid, index):
    policy = dict(grid["policy"], spec=grid["variants"][index])
    child = dict(policy=policy, creator=grid["creator"], frozen_utc=grid["frozen_utc"])
    folder = _folder(root / "studio-rule", create=True)
    key = _put(folder, child)
    try:
        packet = rules._packet(root, folder, key, grid["creator"])
        html = rules.render(packet).encode()
    except (ValueError, ArithmeticError) as exc:
        reason = str(exc)
        return dict(state="FAILED", plan=key, reason=reason if "/" not in reason and len(reason)<200
                    else "Check panel, sizing window and ledger")
    require(_provenance() == grid["creator"], "Checkout changed during sweep")
    result = _put(folder, packet)
    _replace(folder / (result + ".html"), html)
    return dict(state="COMPLETE", plan=key, sha256=result, report_sha256=digest(html))


def _step(root, grids, key, index, before, *, read_only=False):
    grid = _get(grids, key)
    variants = expand(grid["policy"]["spec"], grid["axes"])
    require(json_bytes(variants) == json_bytes(grid["variants"])
            and type(index) is int and 0 <= index < len(variants), "Check trial or original revision")
    path = grids / f"{key}-{index}.json"
    if path.exists():
        saved = json.loads(explore_inputs._read(path, 1024))
        record = _get(grids, saved["receipt"])
        require(record["grid"] == key and record["index"] == index, "Changed trial reference")
        outcome = record["outcome"]
    else:
        require(not read_only, "Missing trial record")
        require(grid["creator"] == before, "Resume incomplete trials on the original clean revision")
        outcome = _trial(root, grid, index)
        require(before == _provenance(), "Changed checkout")
        receipt = _put(grids, dict(grid=key, index=index, outcome=outcome))
        _replace(path, json_bytes(dict(receipt=receipt)))
    spec = variants[index]
    folder = _folder(root / "studio-rule")
    plan = _get(folder, outcome["plan"])
    require(json_bytes(plan) == json_bytes(dict(policy=dict(grid["policy"], spec=spec),
            creator=grid["creator"], frozen_utc=grid["frozen_utc"])), "Trial does not match grid")
    response = dict(outcome, spec=spec, total=len(variants), index=index)
    if outcome["state"] == "COMPLETE":
        packet = _get(folder, outcome["sha256"])
        require(packet["plan_sha256"] == outcome["plan"] and
                json_bytes(packet["result"]["policy"]) == json_bytes(plan["policy"]),
                "Mismatched saved comparison")
        raw = explore_inputs._read(folder / (outcome["sha256"]+".html"), 64 << 20)
        require(digest(raw) == outcome["report_sha256"], "Report checksum mismatch")
        from quantlab.studio_statistics import paired
        response["statistics"] = paired(packet["result"]["accounts"], len(variants))
        response["path_id"] = digest(json_bytes(packet["result"]["accounts"]["strategy"]["wealth"]))
        response["metrics"] = {k:a["summary"] for k,a in packet["result"]["accounts"].items()}
    return response


def _walk(root, grids, key, before, mode="walk"):
    """Use every frozen trial. Never fill missing trials or silently select survivors."""
    grid = _get(grids,key)
    variants = expand(grid["policy"]["spec"], grid["axes"])
    require(json_bytes(variants) == json_bytes(grid["variants"]), "Changed grid")
    require(mode == "family" or all(s["frequency"] == "quarterly" for s in variants)
            and variants[0]["end_year"] - variants[0]["start_year"] >= 5,
            "Choose a quarterly sweep spanning at least six full years")
    require(all((grids/f"{key}-{i}.json").is_file() for i in range(len(variants))),
            "Finish the entire sweep before evaluating")
    rows = [_step(root,grids,key,i,before,read_only=True) for i in range(len(variants))]
    def review(section):
        require(before == _provenance(),"Checkout changed during review")
        page = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Sweep review</title>
<style>:root{color-scheme:light dark;font:16px/1.5 system-ui}section{overflow:auto}
th,td{padding:.5em;white-space:nowrap;text-align:right;border-bottom:1px solid #8888}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}</style>
<main>""" + section + "</main></html>"
        return dict(state="REVIEW",grid=key,html=page,report_sha256=digest(page.encode()))
    if mode == "family":
        from quantlab.studio_statistics import render_family
        return review(render_family(rows))
    require(all(row["state"]=="COMPLETE" for row in rows),"Cannot exclude failed trials")
    from quantlab import studio_walk
    p = grid["policy"]
    checked, _, panel = rules._checked(root/"pins"/p["bundle_sha256"],p["spec"],p["handoff_sha256"])
    require(checked == p,"Grid source changed")
    ids = [row["sha256"] for row in rows]
    results = [rules.replay(root,identifier)["result"] for identifier in ids]
    if mode == "windows":
        return review(studio_walk.windows(panel,results))
    result = studio_walk.evaluate(panel,results)
    html = studio_walk.render(result)
    require(before == _provenance(),"Checkout changed during evaluation")
    folder = _folder(root/"studio-walk",create=True)
    packet = dict(schema=1,grid=key,creator=before,source_results=ids,result=result,
                  report_sha256=digest(html.encode()),research_authorized=False,retrospective=True)
    identifier = _put(folder,packet)
    _replace(folder/(identifier+".html"),html.encode())
    return dict(state="HISTORICAL",sha256=identifier,html=html,report_sha256=packet["report_sha256"])


def browser(studio, request):
    before = _provenance()
    require(before == studio.startup_provenance and not before["dirty"], "Use a clean studio revision")
    root = studio.root
    action = request["action"]
    def report(title, section):
        require(before == _provenance(),"Checkout changed during analysis")
        html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Portfolio comparisons</title><style>:root{color-scheme:light dark;font:16px/1.5 system-ui}
section{overflow:auto}table{width:100%;font-variant-numeric:tabular-nums}
td,th{padding:.5rem;text-align:right;white-space:nowrap;border-bottom:1px solid #8888}
</style><main><h1>""" + title + "</h1>" + section + "</main></html>"
        return dict(sha256=request["sha256"],html=html,report_sha256=digest(html.encode()))

    if action == "history":
        from quantlab import studio_history
        require(set(request) == {"action","sha256"}, "Expected result ID")
        folder = _folder(root/"studio-rule")
        packet = _get(folder,request["sha256"])
        p = _get(folder,packet["plan_sha256"])["policy"]
        require(p == packet["result"]["policy"] and p["schema"] == 3, "Expected single saved portfolio")
        key = p["bundle_sha256"]
        require(isinstance(key,str) and len(key)==64 and all(c in "0123456789abcdef" for c in key),
                "Invalid bundle identity")
        data = studio_history.analyze(root/"pins"/key,p["spec"],p["handoff_sha256"])
        return report("History check",studio_history.render(data))

    if action in ("analyze","robustness","benchmark","joint","horizons"):
        require(set(request) == ({"action","sha256","weights"} if action=="benchmark"
                                 else {"action","sha256"}), "Unexpected comparison settings")
        from quantlab import studio_frontier, studio_attribution
        result = rules.replay(root, request["sha256"])["result"]
        p = result["policy"]
        require(p["schema"] == 3, "Choose a single portfolio result")
        spec = p["spec"]
        checked, _, panel = rules._checked(root/"pins"/p["bundle_sha256"], spec, p["handoff_sha256"])
        require(checked == p, "Changed portfolio inputs")
        if action == "benchmark":
            from quantlab import studio_benchmark
            data = studio_benchmark.compare(panel,result,request["weights"])
            return report("Custom benchmark",studio_benchmark.render(data))
        if action == "horizons":
            from quantlab import studio_horizons
            return report("Consistency",studio_horizons.render(studio_horizons.analyze(result)))
        if action == "joint":
            from quantlab import studio_delay
            return report("Combined costs and delays",studio_delay.combined(panel,spec,result))
        if action == "robustness":
            from quantlab import studio_fees, studio_delay
            fees = studio_fees.render(studio_fees.analyze(panel,spec,result))
            delays = studio_delay.render(studio_delay.analyze(panel,spec,result))
            return report("Trading sensitivity",fees + delays)
        i = next(j for j,r in enumerate(panel["BIL"]) if r["date"] == p["entry"])
        from quantlab import studio_stress
        shocks = studio_stress.analyze(panel, spec, result)
        holdings = dict(as_of=shocks["as_of"], shocks_pct=shocks["shocks_pct"], weights=shocks["accounts"]["strategy"]["weights"])
        stress = studio_stress.render(shocks)
        attribution = studio_attribution.analyze(panel, spec, result)
        try:
            frontier = studio_frontier.analyze(panel, spec, i)
        except (ArithmeticError, ValueError):
            frontier = dict(points=[], unavailable=True)
        require(before == _provenance(), "Checkout changed during analysis")
        return dict(html=attribution["html"], stress=stress, holdings=holdings, cap=spec["equity_cap_pct"], equities=spec["equities"], frontier=frontier, entry=p["entry"],
                    lookback=spec["lookback"], symbols=spec["symbols"])
    grids = _folder(root / "studio-grids", create=True)
    if action in ("walk","family","windows"):
        require(set(request) == {"action","grid"}, "Expected a saved grid ID")
        return _walk(root, grids, request["grid"], before, action)
    if action == "step":
        require(set(request) == {"action","grid","index"}, "Expected grid ID and index")
        with (grids / ".lock").open("a+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return _step(root, grids, request["grid"], request["index"], before)
    require(action in ("preview","freeze") and set(request) ==
            ({"action","spec","axes"} | ({"check"} if action == "freeze" else set())),
            "Unexpected grid request")
    spec = rotation_rules.validate(request["spec"])
    variants = expand(spec, request["axes"])
    policy, report = rules.portfolio_policy(studio, spec)
    if policy is None:
        return dict(state="BLOCKED", message=" ".join(report["blockers"]) or "Incomplete history")
    grid = dict(schema=1, creator=before, policy=policy, axes=request["axes"], variants=variants)
    check = digest(json_bytes(grid))
    require(before == _provenance(), "Changed checkout")
    if action == "preview":
        return dict(state="READY", check=check, variants=variants, source=policy["bundle_sha256"],
                    distinct=distinct_rules(variants))
    require(distinct_rules(variants) > 1, "All cases implement the same trading rule")
    require(request["check"] == check, "Changed inputs or settings. Preview again.")
    key = _put(grids, dict(grid, frozen_utc=now().isoformat()))
    return dict(state="FROZEN", grid=key, total=len(variants))
