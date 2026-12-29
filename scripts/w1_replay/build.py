import duckdb, json, os
from pathlib import Path
from quantlab.gold_rebuild import build
from quantlab.volume_basis import schedules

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
    x = build(d, root / folder, days, fills, basis, Path("marks") / m)
    d.from_df(x).write_parquet(f"{m}.parquet")
    print(m, len(x), x.old_exact.sum(), flush=True)
