import duckdb, json, os
from pathlib import Path
from quantlab.gold_rebuild import build
from quantlab.volume_basis import schedules

from phase2 import load, repair
from collections import Counter
from hashlib import sha256
from functools import partial

mode = os.environ.get("W1_PHASE2", "0")
if mode not in ("0","1"):
    raise ValueError("Select 0 for Phase 1 or 1 for Phase 2")
data = None
if mode == "1":
    for filename, pin in {
        "receipts.jsonl": "a4f20f2d06aeac3b438e17f2587633eda78375b9a99dbb31e4cefaeb3fd08e22",
        "splits.csv": "31460b647a50b5dbde8933e765859d07074cf6b85af2651a8d2b8daee354c2ba",
    }.items():
        body = Path(filename).read_bytes()
        if filename == "receipts.jsonl":
            body = b"".join(sorted(body.splitlines(keepends=True)))
        if sha256(body).hexdigest() != pin:
            raise ValueError("Unverified action evidence")
    data = load("receipts.jsonl")
root = Path(os.environ["H"])
archive = Path(os.environ["G"])
meta = json.loads((archive / "execution.json").read_bytes())
d = duckdb.connect(config={"threads": 2})
basis = schedules("splits.csv")
for m, v in (
    d.read_parquet(str(archive / "gold.parquet"))
    .project("market,vintage")
    .distinct()
    .order("market='US' desc,market")
    .fetchall()
):
    folder = Path(f"breadth-v{v}") / ("" if m == "US" else m)
    if Path(f"{m}.parquet").exists():
        raise ValueError("Use a fresh output directory")
    days = meta["markets"][m]["days"]
    fills = [i for i, a in enumerate(days) if "2011" <= a and a[:7] != days[i - 1][:7]]
    counts = Counter()
    reconcile = partial(repair, receipts=data[m], counts=counts) if data is not None else None
    x = build(d, root / folder, days, fills, basis, Path("marks") / m, reconcile)
    d.from_df(x).write_parquet(f"{m}.parquet")
    print(m, len(x), x.old_exact.sum(), dict(counts), flush=True)
