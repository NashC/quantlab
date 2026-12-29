"""Nested research screens on a frozen ranked universe, using only pre-fill rows.

A status of 10 accepts an alternate cash discount convention. Strict screens
exclude that convention and both sides of any peer match known at the signal.
Neither tier establishes historical identity or authorizes trading.
"""
import duckdb
import numpy as np
import pandas as pd

from quantlab.historian import require
from quantlab.universe_returns import export


def _positive(panel):
    return (np.isfinite(panel) & (panel > 0)).all(axis=0)


def classify(days, codes, data, flags, ranked, peers, root):
    """Filter each existing order without re-ranking or inspecting the fill."""
    require(len(codes) == len(set(codes)) and len(days) == len(set(days)) and
            list(days) == sorted(days) and ranked, "Invalid tier calendar or universe")
    shape = (len(days), len(codes))
    intervals = (len(days)-1, len(codes))
    require(flags.shape == intervals and all(data[k].shape == shape for k in ("close", "adj"))
            and all(data[k].shape == intervals for k in ("ret", "dollars")), "Misaligned tier input")
    result = {"reconciled": {}, "strict": {}}
    rows, counts = [], []
    for i, candidates in ranked.items():
        require(253 <= i < len(days), "Need 253 pre-fill prices")
        ids = np.asarray(candidates)
        require(ids.ndim == 1 and np.issubdtype(ids.dtype, np.integer) and
                len(ids) == len(np.unique(ids)) and ((ids >= 0) & (ids < len(codes))).all(),
                "Invalid ranked candidates")
        signal = days[i-1]
        matched = {code for edge in peers.get(signal, ()) for code in edge}
        names = [codes[j] for j in ids]
        peer = np.array([s in matched for s in names], dtype=bool)

        # Matrix row t is the return ending on price row t+1.
        section = slice(i-253, i-1)
        status = flags[section, ids]
        recovery = (flags[i-254, ids] == 254 if i > 253 else np.zeros(len(ids), bool))
        bad = ((status != 9) & (status != 10)).sum(axis=0)
        cash = (status == 10).sum(axis=0)
        prices = _positive(data["close"][i-253:i, ids]) & _positive(data["adj"][i-253:i, ids])
        volume = _positive(data["dollars"][section, ids])
        returns = _positive(1 + data["ret"][section, ids])
        reconciled = prices & volume & returns & ~recovery & (bad == 0)
        strict = reconciled & ~peer & (cash == 0)
        result["reconciled"][i] = ids[reconciled]
        result["strict"][i] = ids[strict]
        counts.append(dict(signal=signal, fill=days[i], candidates=len(ids),
                           reconciled=int(reconciled.sum()), strict=int(strict.sum()),
                           peer_only=int((reconciled & peer & (cash == 0)).sum()),
                           convention_only=int((reconciled & ~peer & (cash > 0)).sum()),
                           both=int((reconciled & peer & (cash > 0)).sum())))
        rows.append(pd.DataFrame(dict(signal=signal, fill=days[i], code=names,
            position=np.arange(1, len(ids)+1), valid_prices=prices, valid_volume=volume,
            valid_returns=returns, recovered_anchor=recovery, other_status_days=bad,
            cash_convention_days=cash, peer=peer, reconciled=reconciled, strict=strict,
            grade=np.select([strict,reconciled], ["strict","reconciled"], default="baseline"),
            research_authorized=False)))
    with duckdb.connect(config={"threads": 1}) as db:
        db.register("grades", pd.concat(rows, ignore_index=True))
        db.register("counts", pd.DataFrame(counts))
        export(db, "SELECT * FROM grades ORDER BY signal,position", root/"tier_grades.parquet")
        export(db, "SELECT * FROM counts ORDER BY signal", root/"tier_counts.csv")
    return result
