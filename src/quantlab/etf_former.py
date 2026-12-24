"""Retrospective US directory coverage. Never change the membership of a backtest."""
from collections import Counter
from datetime import date

from quantlab import archive_exits
from quantlab.codec import digest, json_bytes
from quantlab.historian import require


# Reproduce these two annotations via summary(packet, directory), with directory
# keyed by code from the checksum-verified archive_catalog._read rows. Both
# matrices omit population and ISIN. Require an exact packet digest to reuse
# a prior join. This avoids depending on a separate private catalog at replay.
CATALOG = "bea91a33d80d0ac9813f7051f0f310ae4fd27399b1bbdb45f779d357c9dc6d4b"
_AUDITED = {
    "fa150523bdc6497f84100c794f7f7e669f83232b9d0580ac1bbc88cdfd4bdaa7":
        ("CLIX", "PXLG", "PXMV", "PXSG"),
    "a510047f0ba9b6513770bee55cd151cac4706b4b74152a0ced9886998425beab": (),
}


def screen(directory, through):
    """Inspect published exits and terms by date. A notice alone never authorizes a fill."""
    day = date.fromisoformat(through).isoformat()
    counts = Counter()
    terms = []
    for event in archive_exits.register():
        if event.published > day or event.code not in directory or event.kind == "non_fund":
            continue
        status = archive_exits.linkage(event, directory)
        if status != "matched":
            counts[status] += 1
        elif event.effective > day:
            counts["pending"] += 1
        elif event.kind == "rename":
            counts["rename"] += 1
        elif (event.terms_known and event.terms_known <= day and event.terms_source
              and (event.usd or (event.ratio and event.successor))):
            counts["terms"] += 1
            terms.append(event.code)
        else:
            counts["notice_only"] += 1
    return dict(counts=dict(counts), terms=sorted(terms))


def _reason(row):
    first = (row.get("reasons") or ["Other"])[0]
    if first.startswith("Insufficient price rows"):
        return "Incomplete prices or warm-up"
    if first[:4].isdigit():
        return "Dated price or adjustment issue"
    return first


def summary(packet, directory=None):
    """Count exclusions once per symbol. Optional directory is a verified catalog mapping."""
    rows, names = packet["instruments"], set(packet["symbols"])
    codes = {r["code"] for r in rows}
    require(len(codes) == len(rows) and len(names) == len(packet["symbols"])
            and names <= codes, "Ambiguous matrix coverage")
    excluded = [r for r in rows if r["code"] not in names]
    final_gaps = sum(any(h.startswith("Missing final ") for h in r.get("hygiene", []))
                     for r in excluded)
    former = selected = evidence = catalog = None
    if directory is not None:
        require(all(r["code"] in directory and all(
            directory[r["code"]][field] == r[field] for field in ("code", "name", "venue"))
            and directory[r["code"]]["population"] in ("active", "delisted") for r in rows),
            "Directory does not cover this matrix")
        removed = {s for s in codes if directory[s]["population"] == "delisted"}
        former, selected = len(removed), sorted(removed & names)
        evidence = screen({s:directory[s] for s in codes}, packet["days"][-1])
    elif len(rows) == 9045:
        key = digest(json_bytes(packet))
        if key in _AUDITED:
            catalog, former, selected = CATALOG, 3079, list(_AUDITED[key])
            evidence = dict(counts=dict(rename=11, identifier_conflict=2, missing_identity=1,
                                        notice_only=23, terms=3), terms=["NIB", "RUSL", "SLY"])
    return dict(eligible=len(names), excluded=len(excluded), former=former,
                reasons=dict(Counter(map(_reason, excluded))), missing_final=final_gaps,
                former_eligible=len(selected) if selected is not None else None,
                former_symbols=selected, catalog=catalog, exit_evidence=evidence,
                additions=0, retrospective=True, research_authorized=False,
                caveat="Later directory status includes renames. Missing final prices do not prove an exit. "
                       "Require dated identity, pre-exit history and settlement before adding a listing.")
