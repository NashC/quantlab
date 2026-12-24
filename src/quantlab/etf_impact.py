"""Experiment-only inputs for private browser-side funding comparisons."""
from base64 import b64encode

import numpy as np

from quantlab.historian import require


def inputs(plan,packet,values,result):
    days = result["days"]
    rows = result["rebalances"]
    require(days[-1]<="2020-12-31" and rows and len(rows)==result["fills"],
            "Choose a discovery period with complete trade records")
    start = packet["days"].index(days[0])
    entry = days.index(rows[0]["fill"])
    indices = {d:i for i,d in enumerate(days)}
    require(len(plan["symbols"])*(len(days)-entry-1)<=4_000_000,
            "Select fewer funds or a shorter window")
    block = values[start+entry:start+len(days)-1]
    require(block.shape==(len(days)-entry-1,len(plan["symbols"])) and np.isfinite(block).all(),
            "Missing experiment prices")
    trades = [[indices[r["fill"]],sum(abs(p["trade"]) for p in r["positions"])] for r in rows]
    return dict(days=days,symbols=plan["symbols"],entry=entry,fee_bp=plan["settings"]["fee_bp"],
                strategy=result["wealth"]["strategy"],charges=result["accounts"]["strategy"]["cost"],
                initial={p["symbol"]:p["weight"] for p in rows[0]["positions"]},turnover=trades,
                columns=[b64encode(col.astype("<f8",copy=False).tobytes()).decode("ascii") for col in block.T])
