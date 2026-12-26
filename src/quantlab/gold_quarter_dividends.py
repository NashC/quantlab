"""Join a new dated dividend sample without changing the frozen execution release."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from quantlab.gold_event_expansion import BASE, require
from quantlab.gold_event_readiness import lookup, match_cash
from quantlab.gold_lab import checked

WAVE="dda496e9bfd4481af7730ccc23ed58d49b2d5a566dd80d0fd96103e3de27616a"
PRIOR="da005e5507229e6c828e69c9722401c15f4acf5bb7d4e6196c7e481ff94f0587"


NEXT="6169e998faec1a8c3a6a62c248de14d1877d5f69526e7b839f55e6f0561fc620"


def refresh(folder,second=False):
    for name,digest in (("cash-wave",WAVE),("readiness",BASE),("expansion",PRIOR)):
        checked(folder/(name+".json"),digest)
    wave=json.loads((folder/"cash-wave.json").read_bytes())
    old=json.loads((folder/"expansion.json").read_bytes())["dividends"]
    report=json.loads((folder/"readiness.json").read_bytes())
    pending=set(map(tuple,old["remaining"]))
    attempted=set(map(tuple,wave["requests"]))
    require(len(attempted)==wave["attempted"]==len(wave["requests"]) and attempted<=pending)
    require(all(tuple(x[:3]) in attempted for x in wave["matches"]))
    rows=match_cash([x for x in report["dividends"] if lookup(x) in pending],wave["matches"])
    require(len(rows)==len(pending))
    previous=[]
    output="cash-progress.json"
    if second:
        checked(folder/"next-wave.json",NEXT)
        extra=json.loads((folder/"next-wave.json").read_bytes())
        remaining=[x for x in rows if not x.get("external_amount")]
        previous=[x for x in rows if x.get("external_amount")]
        keys={lookup(x) for x in remaining}
        targets=set(map(tuple,extra["requests"]))
        require(len(targets)==extra["attempted"]==len(extra["requests"]) and targets<=keys)
        require(all(tuple(x[:3]) in targets for x in extra["matches"]))
        rows=match_cash(remaining,extra["matches"])
        attempted=targets
        output="cash-progress-2.json"
    new=[x for x in rows if "external_amount" in x]
    final=[x for x in report["dividends"] if x["check"]!="needs independent source"]+old["matched"]+previous+rows
    require(len(final)==len(set(map(lookup,final)))==len(report["dividends"]))
    require({lookup(x) for x in final}=={lookup(x) for x in report["dividends"]})
    data=dict(execution_authorized=False,inputs=[BASE,PRIOR,WAVE]+([NEXT] if second else []),attempted=len(attempted),new=Counter(x["check"] for x in new),
              cumulative=Counter(x["check"] for x in final),
              source_digest=NEXT if second else WAVE,added=new,remaining=[lookup(x) for x in rows if "external_amount" not in x])
    with NamedTemporaryFile("w",dir=folder,delete=False) as f:
        f.write(json.dumps(data,allow_nan=False,sort_keys=True))
    Path(f.name).replace(folder/output)
    print(data["new"],data["cumulative"])


if __name__=="__main__":
    refresh(Path(sys.argv[1]),"--second" in sys.argv[2:])
