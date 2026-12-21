"""P55.3 Structural US ETF coverage for the studio's selected checkpoint."""
from collections import Counter
from decimal import Decimal
from itertools import chain

from quantlab import explore, explore_inputs, explore_search, explore_variants, world_quality
from quantlab.codec import json_bytes
from quantlab.historian import require


def _pinned(history, sessions):
    """Mirror the raw archive screen. Reviewed exclusions apply at panel preview."""
    listing = history["listing"]
    reasons = []
    if not (listing["isin"] or "").strip():
        reasons.append("ambiguous or missing identity")
    if listing["currency"] != "USD" or (listing["venue"] or "").upper().strip() not in world_quality.VENUES:
        reasons.append("unsupported units or venue")
    if history["screen_status"] != "SCREENED":
        reasons.append(history["screen_status"])
    observed = Counter()
    invalid = False
    for bar in chain(history["prices"], (x["original"] for x in history["exclusions"])):
        day = bar["session"]
        if day and sessions[0] <= day <= sessions[-1]:
            observed[day] += 1
            for field in ("close_price", "adjusted_close"):
                price = Decimal(bar[field] or 0)
                if not price.is_finite() or price <= 0:
                    invalid = True
    wanted = set(sessions)
    if wanted - observed.keys():
        reasons.append("missing_sessions")
    if observed.keys() - wanted:
        reasons.append("extra_sessions")
    if any(n > 1 for n in observed.values()):
        reasons.append("duplicates")
    if invalid:
        reasons.append("invalid")
    return dict(code=history["code"], venue=listing["venue"], currency=listing["currency"],
                reasons=reasons)


def screen(request, checkpoint, *, database=None, quality=None, bundle=None, handoff_sha256=None):
    """No simulation or return ranking. A candidate still needs an exact panel check."""
    require(isinstance(request, dict) and request.keys() == {"start", "through"},
            "Expected start and through dates")
    sessions = explore.sessions_for(*(explore_variants._date(request[k]) for k in ("start", "through")))
    if bundle is None:
        require(database is not None and quality is not None and handoff_sha256 is None,
                "Choose a verified archive and quality snapshot")
        data = explore_search.search(database, quality, sessions, None, explore.inspect_panel)
        rows = [{k: item[k] for k in ("code", "venue", "currency", "reasons")}
                for item in data["instruments"]]
    else:
        require(database is quality is None, "Choose only one coverage source")
        data, _ = explore_inputs.read_bundle(bundle, handoff_sha256)
        rows = [_pinned(h, sessions) for h in data["histories"]
                if h["market"] == "US" and h["listing"]["asset_class"] == "ETF"]
    require(json_bytes(data["checkpoint"]) == json_bytes(checkpoint),
            "Archive changed. Reload the ETF list before screening.")
    return dict(state="COVERAGE_ONLY", research_authorized=False, checkpoint=checkpoint,
                start=sessions[0], through=sessions[-1], expected_sessions=len(sessions),
                examined=len(rows), candidates=sum(not i["reasons"] for i in rows), instruments=rows,
                exclusion_counts=dict(Counter(x for row in rows for x in row["reasons"])))
