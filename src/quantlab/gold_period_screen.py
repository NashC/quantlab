"""Overlapping retrospective examples. Require the entire basket at each selection."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from quantlab.gold_long_screen import screen as compare

STOCKS=("AMZN ADBE", "ORLY AZO", "AMZN ORLY", "ADBE AZO", "AMZN AZO", "ADBE ORLY",
        "AMZN ADBE ORLY", "AMZN ADBE AZO", "AMZN ORLY AZO", "ADBE ORLY AZO",
        "AMZN ADBE ORLY AZO", "NFLX PCLN AMZN ADBE", "BIIB REGN GILD CELG")
GROUPS=(("US","USD","GLD SLV"),("US","USD","IAU GLD SLV"),("US","USD","XLY XLP XLE XLF XLV XLI XLB XLK XLU"))


def screen(studio):
    return compare(studio,stocks=STOCKS,etfs=GROUPS,count=1,fixed=True,
                   rules=("momentum_63","volatility_63","momentum_252"))


if __name__=="__main__":
    package,review,calendar,out=map(Path,sys.argv[1:])
    data=screen(SimpleNamespace(root=package,gold_folder=package,gold_reviewed=review,gold_combined=calendar))
    out.write_text(json.dumps(data,sort_keys=True))
