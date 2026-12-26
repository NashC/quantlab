"""Fixed retrospective ETF screens. Never drop failed baskets or substitute a missing trade."""
from pathlib import Path
from types import SimpleNamespace
import json
import sys

from quantlab.gold_five_year import screen

GROUPS=(
    ("US","USD","SPY QQQ IWM DIA"),
    ("US","USD","IVV VTI IJR IJH"),
    ("US","USD","VUG VTV IWF IWD"),
    ("US","USD","EFA EEM EWJ EWG EWU"),
    ("US","USD","VEA VWO VEU VXUS"),
    ("TO","CAD","XIU XIC XSP XIN"),
    ("TO","CAD","CDZ CEW XEI XFN"),
    ("AU","AUD","IVE IVV VAS"),
    ("XETRA","EUR","DBXD DBXJ DBXW DBXP"),
    ("XETRA","EUR","EXSA EXV1 EXV6 EXW1"),
)

if __name__=="__main__":
    package,review,calendar,out=map(Path,sys.argv[1:])
    studio=SimpleNamespace(root=package,gold_folder=package,gold_reviewed=review,gold_combined=calendar)
    data=screen(studio,GROUPS)
    out.write_text(json.dumps(data,sort_keys=True))
    print(len(data["rows"]),sum(not row["reason"] for row in data["rows"]))
